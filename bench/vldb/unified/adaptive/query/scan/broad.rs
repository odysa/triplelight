//! Whole-predicate and whole-relation scans. A local rank exposes an
//! ordered tail. The scheduler orders the ranks across predicates and
//! orders their tails together only when the requested key requires it.
mod merge;
#[cfg(test)]
mod tests;
use super::{cuts, visit_streams, Order, Part, Relation, Rows, Triple, Work};
use crate::adaptive::{
    bands::{BandCursor, Space},
    matrix::Matrix,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum SweepPlan {
    Current,
    Ranks,
    Turns,
    Combined,
}

impl SweepPlan {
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
    pub(crate) fallback: bool,
    pub(crate) predicates: usize,
    pub(crate) inspected: u64,
    pub(crate) controls: usize,
    pub(crate) heads: u64,
    pub(crate) tails: u64,
    pub(crate) heap: u64,
    pub(crate) ties: u64,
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
    next: usize,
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
            active: None,
        }
    }

    fn peek(&self, w: &mut Work) -> Option<u64> {
        let support = &self.part.axes[self.outer];
        (self.next < support.len()).then(|| support.id(self.next, w))
    }

    fn start(&mut self, id: u64, w: &mut Work, s: &mut Space) {
        self.cursor.begin(self.next, w, s);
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
        if self.next == self.part.axes[self.outer].len() {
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
        let turn = matches!(plan, SweepPlan::Turns | SweepPlan::Combined);
        let levels = matches!(plan, SweepPlan::Ranks | SweepPlan::Combined);
        let merge = (p != 0).then_some(order);
        let before = w.sorted;
        if levels && merge.is_some() && parts.len() > 1 {
            merge::visit(parts, side, p, turn, w, bill, emit);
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
        bill.heap = w.sorted - before - bill.space.links;
    }
}
