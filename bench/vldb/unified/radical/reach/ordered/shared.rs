//! Factor each head transition through the terminal that witnesses it.
//! Cache the two factors independently and retire a terminal only for
//! the current FIFO search. No head-to-head adjacency is materialized.
use super::{budget::Pages, Budget, Exploration, Failure, Relation};
use crate::contract::Work;
use std::ops::Range;

const NONE: usize = usize::MAX;

#[derive(Default, Debug)]
pub struct Reuse {
    /// Distinct expanded heads whose outgoing intervals were read.
    pub heads: u64,
    /// Local grammar incidences examined before coalescing touching ranges.
    pub slots: u64,
    /// Intervals retained after coalescing.
    pub ranges: u64,
    /// Distinct terminals whose object and successor list were fetched.
    pub objects: u64,
    /// Stored successor IDs, excluding any head-to-head pairs.
    pub successors: u64,
    /// Candidates eliminated because their terminal was already expanded.
    pub skipped: u64,
    /// Parent edges walked in successor queries before path compression.
    pub hops: u64,
}

#[derive(Clone, Copy)]
struct Bridge {
    term: u64,
    owners: [usize; 2],
    epoch: usize,
    next: usize,
}

impl Bridge {
    const EMPTY: Self = Self {
        term: 0,
        owners: [0, 0],
        epoch: NONE,
        next: 0,
    };
}

pub(super) struct Projection<'a> {
    db: &'a Relation,
    terms: Range<usize>,
    rows: Pages<[usize; 2]>,
    windows: Vec<Range<usize>>,
    directory: Pages<Bridge>,
    heads: Vec<usize>,
    usage: Reuse,
}

impl<'a> Projection<'a> {
    pub fn new(
        db: &'a Relation,
        terms: Range<usize>,
        budget: &mut Budget,
    ) -> Result<Self, Failure> {
        Ok(Self {
            db,
            rows: Pages::new(db.incidence_dimensions()[0], [NONE, NONE], budget)?,
            windows: Vec::new(),
            directory: Pages::new(terms.len(), Bridge::EMPTY, budget)?,
            heads: Vec::new(),
            terms,
            usage: Reuse::default(),
        })
    }
    pub fn finish(self) -> Reuse {
        self.usage
    }

    fn capture(
        &mut self,
        h: usize,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<Range<usize>, Failure> {
        let record = self.rows.write(h, budget)?;
        if record[0] == NONE {
            let first = self.windows.len();
            let mut status = Ok(());
            self.db.local_spans(
                h,
                &self.terms,
                |span| {
                    self.usage.slots += 1;
                    if self.windows.len() > first && self.windows.last().unwrap().end == span.start
                    {
                        self.windows.last_mut().unwrap().end = span.end;
                    } else {
                        status = budget.push(&mut self.windows, span);
                        self.usage.ranges += 1;
                    }
                    status.is_ok()
                },
                w,
            );
            status?;
            *record = [first, self.windows.len()];
            self.usage.heads += 1;
        }
        Ok(record[0]..record[1])
    }

    /// At epoch e each deleted t points strictly right across a known
    /// deleted range. Old epochs behave as roots, without an array clear.
    fn available(
        &mut self,
        mut t: usize,
        epoch: usize,
        budget: &mut Budget,
    ) -> Result<usize, Failure> {
        let mut root = t;
        while root < self.terms.end {
            let bridge = self.directory.read(root - self.terms.start);
            if bridge.epoch != epoch {
                break;
            }
            self.usage.hops += 1;
            root = bridge.next;
        }
        while t < root {
            let bridge = self.directory.write(t - self.terms.start, budget)?;
            t = bridge.next;
            bridge.next = root;
        }
        Ok(root)
    }

    fn take(
        &mut self,
        t: usize,
        epoch: usize,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<Bridge, Failure> {
        let bridge = self.directory.write(t - self.terms.start, budget)?;
        debug_assert_ne!(bridge.epoch, epoch);
        if bridge.epoch == NONE {
            let first = self.heads.len();
            let mut status = Ok(());
            bridge.term = self.db.successors(
                t,
                |h| {
                    status = budget.push(&mut self.heads, h);
                    status.is_ok()
                },
                w,
            );
            status?;
            bridge.owners = [first, self.heads.len()];
            self.usage.objects += 1;
            self.usage.successors += (self.heads.len() - first) as u64;
        }
        bridge.epoch = epoch;
        bridge.next = t + 1;
        Ok(*bridge)
    }

    pub fn follow(
        &mut self,
        h: usize,
        epoch: usize,
        emit: &mut dyn FnMut(usize, u64, &mut Budget) -> bool,
        stats: &mut Exploration,
        budget: &mut Budget,
        w: &mut Work,
    ) -> Result<(), Failure> {
        for slot in self.capture(h, budget, w)? {
            let range = self.windows[slot].clone();
            let mut at = range.start;
            while at < range.end {
                let t = self.available(at, epoch, budget)?;
                self.usage.skipped += (t.min(range.end) - at) as u64;
                if t >= range.end {
                    break;
                }
                stats.probes += 1;
                let bridge = self.take(t, epoch, budget, w)?;
                let [a, b] = bridge.owners;
                for &next in &self.heads[a..b] {
                    stats.transitions += 1;
                    if !emit(next, bridge.term, budget) {
                        return Ok(());
                    }
                }
                at = t + 1;
            }
        }
        Ok(())
    }
}
