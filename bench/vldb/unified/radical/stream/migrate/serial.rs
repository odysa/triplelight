//! Each owner run can end only once. Count its labels against its first
//! subject, then push one geometry record on that start's stack. Traversing
//! these stacks in subject order yields decreasing end order at every tie.
use super::{
    distinct, domain::Domain, mismatch, Bounds, Column, Label, MigrationWork, Spans, Triple, Work,
    Writer,
};
use std::{io, ops::Range};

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
    fn expire(&mut self, first: u32) {
        let pending = &mut self.pending[first as usize];
        if *pending == 0 {
            self.touched.push(first);
        }
        *pending += 1;
    }
    fn end(&mut self, stop: u32) {
        while let Some(first) = self.touched.pop() {
            let degree = std::mem::take(&mut self.pending[first as usize]);
            self.insert(first, stop, degree);
        }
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

    fn seal(self, domain: Domain, report: &mut MigrationWork) -> Outline {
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
        report.counts.heads = h;
        report.counts.tokens = tokens;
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
        last.push(h as u32);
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
            used: vec![0; h],
        }
    }
}

#[derive(Default)]
struct Active {
    live: Vec<(Label, u32)>,
    next: Vec<(Label, u32)>,
}

impl Active {
    fn move_to(&mut self, star: &[Label], rank: u32, table: &mut Starts) {
        let mut before = self.live.drain(..).peekable();
        for &label in star {
            while before.peek().is_some_and(|&(key, _)| key < label) {
                table.expire(before.next().unwrap().1);
            }
            let first = before
                .next_if(|&(key, _)| key == label)
                .map_or(rank, |(_, i)| i);
            self.next.push((label, first));
        }
        for (_, first) in before {
            table.expire(first);
        }
        table.end(rank);
        std::mem::swap(&mut self.live, &mut self.next);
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
    fn close(&mut self, id: u64, star: &[Label], degree: u32) {
        let rank = self.ids.len() as u32;
        self.largest = self.largest.max(degree);
        self.ids.push(id);
        self.table.new_rank();
        if star.len() < degree as usize {
            self.active.move_to(&[], rank, &mut self.table);
            self.table.insert(rank, rank + 1, degree);
            self.giants.push(rank);
        } else {
            self.active.move_to(star, rank, &mut self.table);
        }
    }
    fn seal(mut self, report: &mut MigrationWork) -> Outline {
        self.active
            .move_to(&[], self.ids.len() as u32, &mut self.table);
        drop(self.active);
        report.counts.subjects = self.ids.len();
        report.counts.giant_stars = self.giants.len();
        report.largest_star = self.largest;
        self.table
            .seal(Domain::build(self.ids, self.giants), report)
    }
}

pub(super) fn outline(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    cap: usize,
    report: &mut MigrationWork,
) -> io::Result<(Outline, Bounds)> {
    let mut owners = Owners::default();
    let mut previous = None;
    let mut degree = 0;
    let mut star = Vec::new();
    let mut bounds = Bounds::default();
    let (source, n) = distinct(input, [0, 1, 2], |[s, p, o]| {
        if previous != Some(s) {
            if let Some(id) = previous {
                owners.close(id, &star, degree);
            }
            previous = Some(s);
            degree = 0;
            star.clear();
        }
        degree += 1;
        bounds.add([p, o]);
        if star.len() < cap {
            star.push([p, o]);
        }
        Ok(())
    })?;
    if let Some(id) = previous {
        owners.close(id, &star, degree);
    }
    report.counts.source = source;
    report.counts.distinct = u64::from(n);
    Ok((owners.seal(report), bounds))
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
