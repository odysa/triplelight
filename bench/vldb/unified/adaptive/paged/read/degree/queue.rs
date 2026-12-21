//! Lower bounds of unopened subtrees and exact heads of compressed
//! marginal runs share one frontier. Equal endpoints are summed before
//! emission. A dense rectangular marginal occupies one heap entry.
use super::{Mapping, Span, Traffic};
use std::{cmp::Ordering, collections::BinaryHeap};

pub(super) enum Step {
    Open(Span, Option<Mapping>),
    Count(u64),
}

enum Run {
    Unopened(Span, Option<Mapping>),
    Dense(u64, u64),
    Uniform(Box<[u64]>, usize, u64),
    Pairs(Box<[(u64, u64)]>, usize),
}

impl Run {
    fn bytes(&self) -> usize {
        match self {
            Self::Unopened(_, Some((_, ids))) => size_of_val(ids.as_ref()),
            Self::Uniform(ids, ..) => size_of_val(ids.as_ref()),
            Self::Pairs(items, _) => size_of_val(items.as_ref()),
            _ => 0,
        }
    }
    fn slots(&self) -> usize {
        match self {
            Self::Unopened(_, Some((_, ids))) => ids.len(),
            Self::Unopened(..) => 0,
            Self::Dense(..) => 1,
            Self::Uniform(ids, i, _) => ids.len() - i,
            Self::Pairs(items, i) => items.len() - i,
        }
    }
}

struct Head {
    low: u64,
    mask: u8,
    run: Run,
}

impl Head {
    fn priority(&self) -> (u64, u32, u64, u8) {
        // Drain known contributions first. Resolve equal-bound
        // subtrees deepest-first to avoid expanding pure ties en masse.
        let (rank, at) = match &self.run {
            Run::Unopened(span, _) => (span.height + 1, span.start),
            _ => (0, 0),
        };
        (self.low, rank, at, self.mask)
    }
}

impl PartialOrd for Head {
    fn partial_cmp(&self, rhs: &Self) -> Option<Ordering> {
        Some(self.cmp(rhs))
    }
}

impl Ord for Head {
    fn cmp(&self, rhs: &Self) -> Ordering {
        rhs.priority().cmp(&self.priority())
    }
}

impl Eq for Head {}
impl PartialEq for Head {
    fn eq(&self, rhs: &Self) -> bool {
        self.priority() == rhs.priority()
    }
}

#[derive(Default)]
pub(super) struct Queue {
    heap: BinaryHeap<Head>,
    bytes: usize,
    slots: usize,
    retained_pairs: usize,
}

impl Queue {
    fn push(&mut self, low: u64, mask: u8, run: Run, t: &mut Traffic) {
        self.slots += run.slots();
        self.bytes += run.bytes();
        if let Run::Pairs(items, _) = &run {
            // Charge the allocated prefix too, until this run expires.
            self.retained_pairs += items.len();
        }
        self.heap.push(Head { low, mask, run });
        t.local.sorted += 1;
        t.local.buffered += 1;
        let s = &mut t.schedule;
        s.pushes += 1;
        s.peak_heads = s.peak_heads.max(self.heap.len());
        s.peak_rows = s.peak_rows.max(self.slots);
        s.peak_marginal_pairs = s.peak_marginal_pairs.max(self.retained_pairs);
        let labels = self.bytes - self.retained_pairs * size_of::<(u64, u64)>();
        s.projection.peak = s.projection.peak.max(labels);
        let capacity = self.bytes + self.heap.capacity() * size_of::<Head>();
        s.peak_queue_bytes = s.peak_queue_bytes.max(capacity);
    }

    pub(super) fn open(
        &mut self,
        low: u64,
        mask: u8,
        span: Span,
        labels: Option<Mapping>,
        t: &mut Traffic,
    ) {
        self.push(low, mask, Run::Unopened(span, labels), t)
    }

    pub(super) fn dense(&mut self, range: [u64; 2], weight: u64, mask: u8, t: &mut Traffic) {
        self.push(range[0], mask, Run::Dense(range[1], weight), t)
    }

    pub(super) fn uniform(&mut self, ids: Box<[u64]>, weight: u64, mask: u8, t: &mut Traffic) {
        self.push(ids[0], mask, Run::Uniform(ids, 0, weight), t)
    }

    pub(super) fn pairs(&mut self, pairs: Vec<(u64, u64)>, mask: u8, t: &mut Traffic) {
        if let Some(&(first, _)) = pairs.first() {
            t.local.buffered += pairs.len() as u64;
            self.push(first, mask, Run::Pairs(pairs.into_boxed_slice(), 0), t)
        }
    }

    pub(super) fn pop(&mut self, t: &mut Traffic) -> Option<(u64, u8, Step)> {
        let Head { low, mask, run } = self.heap.pop()?;
        self.bytes -= run.bytes();
        self.slots -= run.slots();
        let step = match run {
            Run::Unopened(span, labels) => Step::Open(span, labels),
            Run::Dense(end, w) => {
                if low < end {
                    self.push(low + 1, mask, Run::Dense(end, w), t)
                }
                Step::Count(w)
            }
            Run::Uniform(ids, i, w) => {
                if i + 1 < ids.len() {
                    self.push(ids[i + 1], mask, Run::Uniform(ids, i + 1, w), t)
                }
                Step::Count(w)
            }
            Run::Pairs(items, i) => {
                self.retained_pairs -= items.len();
                let mass = items[i].1;
                if i + 1 < items.len() {
                    self.push(items[i + 1].0, mask, Run::Pairs(items, i + 1), t)
                }
                Step::Count(mass)
            }
        };
        Some((low, mask, step))
    }
}
