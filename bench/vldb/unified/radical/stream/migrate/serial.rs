//! Each owner run can end only once. Count its labels against its first
//! subject, then push one geometry record on that start's stack. Traversing
//! these stacks in subject order yields decreasing end order at every tie.
use super::{
    distinct, domain::Domain, mismatch, Bounds, Column, Label, MigrationWork, Spans, Triple, Work,
    Writer,
};
use std::{io, ops::Range};

/// A pending word names either a count, or a chain of label ordinals
/// belonging to one start at the current expiry. Zero means empty.
pub(super) trait Recorder {
    const REPLAY: bool;
    fn expire(&mut self, label: Label, prior: u32) -> io::Result<u32>;
    fn flush(&mut self, chain: u32) -> io::Result<u32>;
    fn complete_rank(&mut self);
    fn direct(&mut self, label: Label) -> io::Result<()>;
    fn allocate(&mut self, heads: usize);
    fn bind(&mut self, record: usize, first: u32, len: u32);
}

pub(super) struct Counts;
impl Recorder for Counts {
    const REPLAY: bool = false;
    fn expire(&mut self, _: Label, prior: u32) -> io::Result<u32> {
        Ok(prior + 1)
    }
    fn flush(&mut self, chain: u32) -> io::Result<u32> {
        Ok(chain)
    }
    fn complete_rank(&mut self) {}
    fn direct(&mut self, _: Label) -> io::Result<()> {
        Ok(())
    }
    fn allocate(&mut self, _: usize) {}
    fn bind(&mut self, _: usize, _: u32, _: u32) {}
}

const EMPTY: u32 = u32::MAX;
struct Cell {
    end: u32,
    degree: u32,
    older: u32,
}

#[derive(Default)]
struct Starts {
    last: Vec<u32>,
    pending: Vec<u32>,
    touched: Vec<u32>,
    cells: Vec<Cell>,
    tokens: usize,
    final_start: u32,
    shortest: u32,
    longest: u32,
}
impl Starts {
    fn new_rank(&mut self) {
        self.last.push(EMPTY);
        self.pending.push(0);
    }
    fn expire(
        &mut self,
        (label, first): (Label, u32),
        record: &mut impl Recorder,
    ) -> io::Result<()> {
        let pending = &mut self.pending[first as usize];
        if *pending == 0 {
            self.touched.push(first);
        }
        *pending = record.expire(label, *pending)?;
        Ok(())
    }
    fn end(&mut self, stop: u32, record: &mut impl Recorder) -> io::Result<()> {
        while let Some(first) = self.touched.pop() {
            let bucket = std::mem::take(&mut self.pending[first as usize]);
            self.insert(first, stop, record.flush(bucket)?);
        }
        record.complete_rank();
        Ok(())
    }
    fn insert(&mut self, first: u32, end: u32, degree: u32) {
        let older = std::mem::replace(&mut self.last[first as usize], self.cells.len() as u32);
        let width = end - first;
        if self.shortest == 0 || self.shortest > width {
            self.shortest = width;
        }
        self.longest = self.longest.max(width);
        self.final_start = self.final_start.max(first);
        self.tokens += degree as usize;
        self.cells.push(Cell { end, degree, older });
    }

    fn seal<R: Recorder>(
        self,
        domain: Domain,
        report: &mut MigrationWork,
        record: &mut R,
    ) -> Outline {
        let Self {
            mut last,
            cells,
            tokens,
            final_start,
            shortest,
            longest,
            pending,
            touched,
        } = self;
        drop((pending, touched));
        let h = cells.len();
        record.allocate(h);
        report.counts.heads = h;
        report.counts.tokens = tokens;
        report.longest_span = longest;
        report.rank_bytes = domain.bytes();
        let explicit = longest > 1;
        let mut starts = Writer::new(0, final_start as u64);
        let mut lengths = Writer::new(shortest as u64, longest as u64);
        if explicit {
            starts.reserve(h);
            lengths.reserve(h);
        }
        let mut offsets = Writer::new(0, (tokens - h) as u64);
        offsets.reserve(h + 1);
        let mut at = 0;
        let mut head = 0;
        for (first, top) in last.iter_mut().enumerate() {
            let mut link = std::mem::replace(top, head as u32);
            while link != EMPTY {
                let cell = &cells[link as usize];
                if explicit {
                    starts.push(first as u64);
                    lengths.push((cell.end as usize - first) as u64);
                }
                record.bind(link as usize, at as u32, cell.degree);
                offsets.push((at - head) as u64);
                head += 1;
                at += cell.degree as usize;
                link = cell.older;
            }
            report.largest_bucket = report.largest_bucket.max(head - *top as usize);
        }
        drop(cells);
        assert_eq!((head, at), (h, tokens));
        // Append the sentinel after draining the cells to avoid a
        // simultaneous larger allocation of both large collections.
        if R::REPLAY {
            last = Vec::new();
        } else {
            last.push(h as u32);
        }
        offsets.push((tokens - h) as u64);
        let ranges = if explicit {
            Spans::indexed(starts.finish(), lengths.finish())
        } else {
            Spans::build(&[], &[])
        };
        Outline {
            domain,
            ranges,
            offsets: offsets.finish(),
            starts: last,
            used: if R::REPLAY { Vec::new() } else { vec![0; h] },
        }
    }
}

#[derive(Default)]
struct Active {
    live: Vec<(Label, u32)>,
    next: Vec<(Label, u32)>,
}

impl Active {
    /// Descending star merge. Chaining each expired key at the front
    /// yields ascending label order when a run group is flushed.
    fn move_to(
        &mut self,
        star: &[Label],
        rank: u32,
        table: &mut Starts,
        record: &mut impl Recorder,
    ) -> io::Result<()> {
        let mut before = self.live.drain(..).peekable();
        for &label in star.iter().rev() {
            while before.peek().is_some_and(|&(key, _)| key > label) {
                table.expire(before.next().unwrap(), record)?;
            }
            let first = before
                .next_if(|&(key, _)| key == label)
                .map_or(rank, |(_, i)| i);
            self.next.push((label, first));
        }
        for item in before {
            table.expire(item, record)?;
        }
        table.end(rank, record)?;
        std::mem::swap(&mut self.live, &mut self.next);
        Ok(())
    }
}

#[derive(Default)]
struct Owners {
    ids: Vec<u64>,
    giants: Vec<u32>,
    active: Active,
    table: Starts,
    largest: u32,
}

impl Owners {
    fn boundary(&mut self, record: &mut impl Recorder) -> io::Result<()> {
        self.active
            .move_to(&[], self.ids.len() as u32, &mut self.table, record)
    }
    fn close(
        &mut self,
        id: u64,
        star: &[Label],
        degree: u32,
        record: &mut impl Recorder,
    ) -> io::Result<()> {
        let rank = self.ids.len() as u32;
        self.largest = self.largest.max(degree);
        self.ids.push(id);
        self.table.new_rank();
        if star.len() < degree as usize {
            self.table.insert(rank, rank + 1, degree);
            self.giants.push(rank);
        } else {
            self.active.move_to(star, rank, &mut self.table, record)?;
        }
        Ok(())
    }
    fn seal<R: Recorder>(
        mut self,
        report: &mut MigrationWork,
        record: &mut R,
    ) -> io::Result<Outline> {
        self.boundary(record)?;
        drop(self.active);
        report.counts.subjects = self.ids.len();
        report.counts.giant_stars = self.giants.len();
        report.largest_star = self.largest;
        report.subject_range = match self.ids.as_slice() {
            [first, .., last] => last - first,
            _ => 0,
        };
        Ok(self.table.seal(
            Domain::build(self.ids, self.giants, !R::REPLAY),
            report,
            record,
        ))
    }
}

pub(super) fn outline(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    cap: usize,
    report: &mut MigrationWork,
    record: &mut impl Recorder,
) -> io::Result<(Outline, Bounds)> {
    if cap == 0 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "zero star limit",
        ));
    }
    let mut owners = Owners::default();
    let mut previous = None;
    let mut degree = 0;
    let mut star = Vec::new();
    let mut bounds = Bounds::default();
    let (source, n) = distinct(input, [0, 1, 2], |[s, p, o]| {
        if previous != Some(s) {
            if let Some(id) = previous {
                owners.close(id, &star, degree, record)?;
            }
            previous = Some(s);
            degree = 0;
            star.clear();
        }
        degree += 1;
        bounds.add([p, o]);
        if degree as usize <= cap {
            star.push([p, o]);
        } else {
            // Close the previous rank before streaming a singleton head.
            if !star.is_empty() {
                owners.boundary(record)?;
                for key in star.drain(..) {
                    record.direct(key)?;
                }
            }
            record.direct([p, o])?;
        }
        Ok(())
    })?;
    if let Some(id) = previous {
        owners.close(id, &star, degree, record)?;
    }
    report.counts.source = source;
    report.counts.distinct = u64::from(n);
    Ok((owners.seal(report, record)?, bounds))
}

/// The posting stream consumes one slot from the exact matching head.
/// Reaching the total capacity proves every head has been exhausted.
pub(super) struct Outline {
    domain: Domain,
    ranges: Spans,
    offsets: Column,
    starts: Vec<u32>,
    used: Vec<u32>,
}
impl Outline {
    pub fn rank(&self, s: u64, w: &mut Work) -> io::Result<(usize, bool)> {
        let rank = self.domain.rank(s, w)?;
        Ok((rank, self.domain.separated(rank)))
    }
    pub fn slot(&mut self, run: Range<usize>, w: &mut Work) -> io::Result<usize> {
        let start = run.start;
        let mut lo = self.starts[start] as usize;
        let stop = self.starts[start + 1] as usize;
        let mut hi = stop;
        if run.len() == 1 {
            if lo == hi {
                return Err(mismatch());
            }
            lo = hi - 1;
        } else {
            while hi - lo > 1 {
                let mid = lo + (hi - lo) / 2;
                if self.ranges.span(mid, w).end >= run.end {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
        }
        if lo == stop || self.ranges.span(lo, w) != run {
            return Err(mismatch());
        }
        let at = self.offsets.at(lo, w) + self.used[lo] as u64;
        if at >= self.offsets.at(lo + 1, w) {
            return Err(mismatch());
        }
        self.used[lo] += 1;
        Ok(at as usize)
    }
    pub fn finish(self) -> (Column, Spans, Column) {
        (self.domain.finish(), self.ranges, self.offsets)
    }
}
