//! Whole-predicate and whole-relation scans. A local rank exposes an
//! ordered tail. The scheduler orders the ranks across predicates and
//! orders their tails together only when the requested key requires it.
mod chains;
mod merge;
mod runs;
#[cfg(test)]
mod tests;
mod window;
use super::{cuts, visit_streams, Order, Part, Relation, Rows, Triple, Work};
use crate::adaptive::{
    bands::{BandCursor, BandRule, Space},
    matrix::Matrix,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum SweepPlan {
    Current,
    Ranks,
    Turns,
    Combined,
    Batch,
    Deferred,
    Released,
    Rectangles,
    Missing,
    Search,
    Direct1024,
    Owner64,
    Owner1024,
    Owner4096,
    Replay1024,
    Chain1024,
    Cached1024,
    Cached4096,
}

impl SweepPlan {
    pub(crate) const CHAINS: [Self; 6] = [
        Self::Combined,
        Self::Owner1024,
        Self::Replay1024,
        Self::Chain1024,
        Self::Cached1024,
        Self::Cached4096,
    ];

    fn chain(self) -> Option<(usize, chains::Mode)> {
        use chains::Mode;
        match self {
            Self::Replay1024 => Some((1024, Mode::Replay)),
            Self::Chain1024 => Some((1024, Mode::Sorted)),
            Self::Cached1024 => Some((1024, Mode::Cache)),
            Self::Cached4096 => Some((4096, Mode::Cache)),
            _ => None,
        }
    }

    pub(crate) const WINDOWS: [Self; 5] = [
        Self::Combined,
        Self::Direct1024,
        Self::Owner64,
        Self::Owner1024,
        Self::Owner4096,
    ];

    fn window(self) -> Option<(usize, bool)> {
        match self {
            Self::Direct1024 => Some((1024, false)),
            Self::Owner64 => Some((64, true)),
            Self::Owner1024 => Some((1024, true)),
            Self::Owner4096 => Some((4096, true)),
            _ => None,
        }
    }

    pub(crate) const DENSE: [Self; 4] = [
        Self::Combined,
        Self::Rectangles,
        Self::Missing,
        Self::Search,
    ];

    pub(crate) const RUNS: [Self; 5] = [
        Self::Turns,
        Self::Combined,
        Self::Batch,
        Self::Deferred,
        Self::Released,
    ];

    pub(crate) const ALL: [Self; 4] = [Self::Current, Self::Ranks, Self::Turns, Self::Combined];
}

pub(crate) struct Sweep<'a> {
    pub(crate) order: Order,
    pub(crate) prefix: &'a [u64],
    pub(crate) lo: u64,
    pub(crate) hi: Option<u64>,
    pub(crate) plan: SweepPlan,
}

#[derive(Default)]
pub(crate) struct SweepBill {
    pub(crate) space: Space,
    pub(crate) window: window::Cost,
    pub(crate) fallback: bool,
    pub(crate) predicates: usize,
    pub(crate) inspected: u64,
    pub(crate) controls: usize,
    pub(crate) heads: u64,
    pub(crate) tails: u64,
    pub(crate) heap: u64,
    pub(crate) ties: u64,
    pub(crate) runs: u64,
    pub(crate) bursts: u64,
    pub(crate) empty: u64,
    pub(crate) probes: u64,
    pub(crate) retired: u64,
}

impl SweepBill {
    pub(crate) fn new(limit: usize) -> Self {
        Self {
            space: Space {
                limit,
                ..Default::default()
            },
            ..Default::default()
        }
    }
}

struct Series<'a> {
    part: &'a Part,
    cursor: BandCursor<'a>,
    outer: usize,
    // One predicate is limited to u32 slots at build and open.
    next: u32,
    sibling: Option<std::num::NonZeroU32>,
    active: Option<u64>,
}

impl<'a> Series<'a> {
    fn new(part: &'a Part, side: usize, optimized: bool) -> Self {
        let Matrix::Bands(bands) = &part.grid else {
            unreachable!()
        };
        let dims = part.axes.both().each_ref().map(|axis| axis.len());
        let cursor = BandCursor::new(bands, side, dims, part.count, optimized);
        Self {
            part,
            cursor,
            outer: side,
            next: 0,
            sibling: None,
            active: None,
        }
    }

    /// A pending rank has no active tail. Attach one follower only
    /// after the predecessor has drained and consume it before reuse.
    fn attach(&mut self, next: u32) {
        debug_assert!(self.active.is_none());
        let id = std::num::NonZeroU32::new(next + 1).expect("lane number fits");
        assert!(self.sibling.replace(id).is_none(), "second outgoing link");
    }

    fn unlink(&mut self) -> u32 {
        debug_assert!(self.active.is_none());
        self.sibling.take().expect("missing outgoing link").get() - 1
    }

    fn peek(&self, w: &mut Work) -> Option<u64> {
        let support = &self.part.axes[self.outer];
        let next = self.next as usize;
        (next < support.len()).then(|| support.id(next, w))
    }

    /// A deferred rank can release its subject slab once the old
    /// group is exhausted. Object order carries state between ranks.
    fn resume(&mut self, release: bool, w: &mut Work, bill: &mut SweepBill) -> Option<u64> {
        let id = self.peek(w)?;
        if release && self.outer == 0 {
            bill.probes += 1;
            w.read_bytes += 1;
            bill.retired += u64::from(self.cursor.retire(self.next as usize, &mut bill.space));
        }
        Some(id)
    }

    fn start(&mut self, id: u64, w: &mut Work, s: &mut Space) {
        debug_assert!(self.sibling.is_none());
        self.cursor.begin(self.next as usize, w, s);
        self.active = Some(id);
        self.next += 1;
    }

    fn row(&self, first: u64, last: u64) -> Triple {
        if self.outer == 0 {
            [first, self.part.predicate, last]
        } else {
            [last, self.part.predicate, first]
        }
    }

    fn tail(&mut self, w: &mut Work, s: &mut Space) -> Option<u64> {
        if let Some(rank) = self.cursor.next(w, s) {
            w.decoded += 1;
            w.read_bytes += 8;
            return Some(self.part.axes[1 - self.outer].id(rank, w));
        }
        self.active = None;
        if self.next as usize == self.part.axes[self.outer].len() {
            self.cursor.release(s);
        }
        None
    }

    fn advance(&mut self, w: &mut Work, s: &mut Space) -> Option<Triple> {
        loop {
            let first = if let Some(x) = self.active {
                x
            } else {
                let id = self.peek(w)?;
                self.start(id, w, s);
                id
            };
            if let Some(last) = self.tail(w, s) {
                return Some(self.row(first, last));
            }
        }
    }
}

impl Relation {
    /// One bill per call. Restrict the fast path to complete bands.
    /// Partial scans and fragmented images retain the regular reader.
    pub(crate) fn sweep(
        &self,
        request: Sweep<'_>,
        w: &mut Work,
        bill: &mut SweepBill,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let Sweep {
            order,
            prefix,
            lo,
            hi,
            plan,
        } = request;
        let (bounds, p, side) = cuts(order, prefix, lo, hi);
        let complete = lo == 0
            && hi.is_none()
            && !self.fragmented
            && (prefix.is_empty() || (p == 0 && prefix.len() == 1));
        if !complete {
            bill.fallback = true;
            self.scan(order, prefix, lo, hi, w, emit);
            return;
        }
        let parts = &self.parts[self.predicate_range(bounds[1], w)];
        bill.predicates = parts.len();
        let plan = if plan != SweepPlan::Current
            && !parts.iter().all(|part| {
                bill.inspected += 1;
                w.read_bytes += 1;
                matches!(part.grid, Matrix::Bands(_))
            }) {
            bill.fallback = true;
            SweepPlan::Current
        } else {
            plan
        };
        bill.space.rule = match plan {
            SweepPlan::Rectangles => BandRule::Full,
            SweepPlan::Missing => BandRule::Missing,
            SweepPlan::Search => BandRule::Search,
            _ => BandRule::Edges,
        };
        let plan = if bill.space.rule == BandRule::Edges {
            plan
        } else {
            SweepPlan::Combined
        };
        let scheduled = matches!(
            plan,
            SweepPlan::Batch | SweepPlan::Deferred | SweepPlan::Released
        );
        let windows = plan.window().is_some() || plan.chain().is_some();
        let turn = scheduled || windows || matches!(plan, SweepPlan::Turns | SweepPlan::Combined);
        let levels = windows || matches!(plan, SweepPlan::Ranks | SweepPlan::Combined);
        let merge = (p != 0).then_some(order);
        let before = w.sorted;
        if scheduled && merge.is_some() && parts.len() > 1 {
            runs::visit(parts, side, order, plan, w, bill, emit);
        } else if levels && merge.is_some() && parts.len() > 1 {
            merge::visit(parts, side, p, plan, w, bill, emit);
        } else if turn {
            visit_streams(
                merge,
                parts.iter(),
                w,
                emit,
                |part, _| Series::new(part, side, true),
                |series, w| series.advance(w, &mut bill.space),
                &mut bill.controls,
            );
        } else {
            visit_streams(
                merge,
                parts.iter(),
                w,
                emit,
                |part, w| Rows::new(part, side, &bounds, w),
                Rows::next,
                &mut bill.controls,
            );
        }
        // Early cancellation drops every local vector along with the cursors.
        bill.space.live = 0;
        bill.heap = w.sorted - before - bill.space.links - bill.window.followers;
        w.sorted += bill.window.replayed;
        w.buffered += bill.window.replayed;
        w.read_bytes += bill.window.reads;
    }
}
