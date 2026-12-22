//! A pending sibling holds a monotone sequence of owner ordinals.
//! Different live siblings cover disjoint outputs, even when their
//! source rows overlap. A parent can be dropped before recursion.
//! An optional bounded suffix reuses the ordinary dense carry kernel.
mod handoff;
mod queue;
mod source;
mod suffix;
#[cfg(test)]
mod tests;
use super::super::super::bits::width;
use super::{Bands, Clip, Matrix, Projection, Span, Work};
use handoff::{Mode, Visit};
use queue::Queue;
use suffix::Suffix;

type Sink<'a> = dyn FnMut(u32, u32, &mut Work) -> bool + 'a;

pub(in super::super::super) struct Monotone {
    groups: usize,
    edges: usize,
    mode: Mode,
    limit: usize,
    dense: usize,
}

#[derive(Default)]
pub(in super::super::super) struct MonotoneWork {
    pub heap_bytes: usize,
    pub queue_bytes: usize,
    pub queued: u64,
    pub dense: u64,
    pub finished: bool,
    pub probes: u64,
    pub census_edges: u64,
    pub census_reads: u64,
    pub batches: u64,
}

struct Frontier<'a> {
    plan: &'a Monotone,
    live: usize,
    stats: MonotoneWork,
    scratch: Vec<u32>,
}

impl Monotone {
    /// For at most d+1 sibling lists and the current child, the
    /// sum of the list lengths is <= n. Concavity bounds their bits
    /// by n*(log2(d+1)+2), plus 126 bits per list for rounding.
    /// During the split one extra parent costs at most 2n+126 bits.
    pub(in super::super::super) fn new(
        n: usize,
        groups: usize,
        objects: usize,
        cap: usize,
    ) -> Self {
        debug_assert!(groups > 0 && groups <= n && n <= u32::MAX as usize);
        let depth = width(objects);
        let bits = n * (4 + width(depth + 1));
        let mut limit = 8 * (bits.div_ceil(64) + 2 * (depth + 2));
        static SPLIT: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        if *SPLIT.get_or_init(|| {
            std::env::var("TL_SUCCINCT_MONOTONE_FRONTIER").as_deref() == Ok("split")
        }) {
            limit = limit.min(Queue::split_limit(n, groups, depth));
        }
        let cap = cap.min(n);
        Self {
            groups,
            edges: n,
            mode: Mode::requested(),
            limit,
            dense: cap + cap / 2,
        }
    }

    /// Charge the dense suffix against only the slots left after
    /// compressed siblings and resident owner information. If the base
    /// cost already exceeds a dense carry floor, do not reserve an arena.
    pub(in super::super::super) fn fit(&mut self, live: usize) {
        let available = (self.edges + self.edges / 2).saturating_sub(live + self.limit / 4);
        let cap = (2 * available + 1) / 3;
        self.dense = self.dense.min(cap + cap / 2);
    }

    pub(in super::super::super) fn slots(&self) -> usize {
        self.limit / 4 + self.dense
    }

    pub(in super::super::super) fn run(
        &self,
        index: &Bands,
        rows: Span,
        w: &mut Work,
        out: &mut Sink,
    ) -> MonotoneWork {
        debug_assert_eq!(rows.len(), self.groups);
        let mut frontier = Frontier {
            plan: self,
            live: 0,
            stats: MonotoneWork::default(),
            scratch: vec![0; self.dense],
        };
        let root = Queue::root(self.groups);
        w.sorted += self.groups as u64;
        let done = if let Some(projection) = index.branch() {
            projection.stream(
                Visit::root(self.edges, self.mode),
                rows,
                root,
                &mut frontier,
                w,
                out,
            )
        } else {
            debug_assert!(index.flat().is_some() || index.is_clipped());
            let edges = index.axis().expand(rows, w);
            let suffix = Suffix::new(&index.labels, index.clip(), 0);
            suffix.report(index.starts(), edges, root, &mut frontier, w, out)
        };
        debug_assert_eq!(frontier.live, 0);
        let mut stats = frontier.stats;
        stats.finished = done;
        stats.heap_bytes = stats.queue_bytes + frontier.scratch.capacity() * 4;
        assert!(stats.heap_bytes <= self.slots() * 4);
        stats
    }
}

impl Frontier<'_> {
    fn open(&mut self, n: usize, w: &mut Work) -> Queue {
        let list = Queue::new(self.plan.groups, n);
        self.live += list.bytes();
        self.stats.queue_bytes = self.stats.queue_bytes.max(self.live);
        self.stats.queued += n as u64;
        assert!(self.live <= self.plan.limit);
        w.buffered += n as u64;
        list
    }

    fn release(&mut self, q: Queue) {
        self.live -= q.bytes();
    }
}

impl Projection<'_> {
    fn stream(
        &self,
        mut position: Visit,
        rows: Span,
        owners: Queue,
        frontier: &mut Frontier,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let Visit { depth, base, .. } = position;
        debug_assert_eq!(owners.len(), rows.len());
        let Some(level) = self.tree.levels.get(depth) else {
            if self.tree.suffix == 0 {
                let done = owners.values().all(|r| emit(base, r, w));
                frontier.release(owners);
                return done;
            }
            let edges = self.axis().expand(rows, w);
            let suffix = Suffix::new(self.suffix, self.clip(), base);
            return suffix.report(self.packets, edges, owners, frontier, w, emit);
        };
        if self.fits(&mut position, &rows, frontier, w) {
            return self.handoff(position, rows, owners, frontier, w, emit);
        }
        let left = level.child(&rows, false, w);
        let right = level.child(&rows, true, w);
        let split = (self.unit() << (self.tree.levels.len() - depth - 1)) as u32;
        let below = position.child(base, right.len());
        let above = position.child(base + split, left.len());
        if left.is_empty() {
            return self.stream(above, right, owners, frontier, w, emit);
        }
        if right.is_empty() {
            return self.stream(below, left, owners, frontier, w, emit);
        }
        w.sorted += (left.len() + right.len() - rows.len()) as u64;
        let mut a = frontier.open(left.len(), w);
        let mut b = frontier.open(right.len(), w);
        {
            let mut values = owners.values();
            level.digits::<false>(rows, w, |_, l, r| {
                let v = values.next().unwrap();
                if l {
                    a.push(v);
                }
                if r {
                    b.push(v);
                }
            });
        }
        frontier.release(owners);
        if !self.stream(below, left, a, frontier, w, emit) {
            frontier.release(b);
            return false;
        }
        self.stream(above, right, b, frontier, w, emit)
    }
}
