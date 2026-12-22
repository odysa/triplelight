//! Deleting the predicate from any permutation leaves one of two
//! directions. A multi-predicate heap is needed only while an unfixed
//! coordinate precedes the predicate in the requested order.
mod broad;
pub(crate) use broad::{Sweep, SweepBill, SweepPlan};
mod ordered;
use super::super::matrix::Stripe;
use super::{Part, RangeIds, Relation};
use crate::contract::{Order, Triple, Work};
pub(crate) use ordered::OrderedRequest;
use std::{cmp::Reverse, collections::BinaryHeap, ops::Range};

struct Rows<'a> {
    part: &'a Part,
    side: usize,
    outer: Range<usize>,
    inner: Range<usize>,
    id: u64,
    stripe: Option<Stripe<'a>>,
}

impl<'a> Rows<'a> {
    fn new(part: &'a Part, side: usize, bounds: &[RangeIds; 3], work: &mut Work) -> Self {
        let outer = bounds[2 * side].ranks(&part.axes[side], work);
        let inner = bounds[2 * (1 - side)].ranks(&part.axes[1 - side], work);
        Self {
            part,
            side,
            outer,
            inner,
            id: 0,
            stripe: None,
        }
    }

    fn next(&mut self, work: &mut Work) -> Option<Triple> {
        if self.inner.is_empty() {
            return None;
        }
        loop {
            if let Some(stripe) = &mut self.stripe {
                if let Some(rank) = stripe.next(work) {
                    let id = self.part.axes[1 - self.side].id(rank, work);
                    work.decoded += 1;
                    work.read_bytes += 8;
                    return Some(if self.side == 0 {
                        [self.id, self.part.predicate, id]
                    } else {
                        [id, self.part.predicate, self.id]
                    });
                }
            }
            let rank = self.outer.next()?;
            self.id = self.part.axes[self.side].id(rank, work);
            self.stripe = Some(
                self.part
                    .grid
                    .stripe(self.side, rank, self.inner.clone(), work),
            );
        }
    }
}

fn cuts(order: Order, prefix: &[u64], lo: u64, hi: Option<u64>) -> ([RangeIds; 3], usize, usize) {
    let mut bounds = [RangeIds::default(); 3];
    for (k, &v) in prefix.iter().enumerate() {
        bounds[order[k]] = RangeIds {
            lo: v,
            hi: v.checked_add(1),
        };
    }
    if prefix.len() < 3 {
        bounds[order[prefix.len()]] = RangeIds { lo, hi };
    }
    let p = order.iter().position(|&v| v == 1).unwrap();
    let side = order[usize::from(p == 0)] / 2;
    (bounds, p, side)
}

impl Relation {
    pub(in super::super) fn scan(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if hi.is_some_and(|end| lo >= end) {
            return;
        }
        let (bounds, p, side) = cuts(order, prefix, lo, hi);
        let parts = &self.parts[self.predicate_range(bounds[1], work)];
        let one_predicate = self.fragmented
            && !parts.is_empty()
            && (p < prefix.len() || {
                work.read_bytes += 16;
                parts[0].predicate == parts[parts.len() - 1].predicate
            });
        if self.fragmented && (one_predicate || p <= prefix.len()) {
            // Fixed-object fragments concatenate by source even when
            // multiple neighboring windows share a boundary subject.
            let fixed = &order[..prefix.len()];
            let merge = side == 1 && !fixed.contains(&2);
            let mut rest = parts;
            while let Some(first) = rest.first() {
                let mut end = rest.len();
                if !one_predicate {
                    work.read_bytes += 8;
                    end = 1;
                    while end < rest.len() {
                        work.read_bytes += 8;
                        if rest[end].predicate != first.predicate {
                            break;
                        }
                        end += 1;
                    }
                }
                let (same, later) = rest.split_at(end);
                rest = later;
                if self.routes.is_some() && fixed.contains(&2) && !fixed.contains(&0) {
                    let mut candidates = self.candidates(same, Some(bounds[2].lo), work);
                    while let Some(part) = candidates.next(work) {
                        let mut rows = Rows::new(part, side, &bounds, work);
                        while let Some(row) = rows.next(work) {
                            if !emit(row) {
                                return;
                            }
                        }
                    }
                } else {
                    let part = if fixed.contains(&0) {
                        Self::at_subject(same, bounds[0].lo, work)
                    } else {
                        same
                    };
                    if !Self::visit_parts(order, side, bounds, part, merge, work, emit) {
                        break;
                    }
                }
            }
        } else {
            Self::visit_parts(order, side, bounds, parts, p > prefix.len(), work, emit);
        }
    }

    fn visit_parts(
        order: Order,
        side: usize,
        bounds: [RangeIds; 3],
        parts: &[Part],
        merge: bool,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        visit_streams(
            merge.then_some(order),
            parts.iter(),
            work,
            emit,
            |part, w| Rows::new(part, side, &bounds, w),
            Rows::next,
            &mut 0,
        )
    }
}

/// Prefixes fixing all earlier fields allow concatenation. Otherwise
/// each competing stream contributes only one pending key.
fn visit_streams<I: ExactSizeIterator, S>(
    merge: Option<Order>,
    parts: I,
    work: &mut Work,
    emit: &mut dyn FnMut(Triple) -> bool,
    mut start: impl FnMut(I::Item, &mut Work) -> S,
    mut next: impl FnMut(&mut S, &mut Work) -> Option<Triple>,
    bytes: &mut usize,
) -> bool {
    let Some(order) = merge.filter(|_| parts.len() > 1) else {
        for part in parts {
            let mut rows = start(part, work);
            while let Some(row) = next(&mut rows, work) {
                if !emit(row) {
                    return false;
                }
            }
        }
        return true;
    };
    let mut active = Vec::new();
    let mut heap = BinaryHeap::new();
    for part in parts {
        let mut rows = start(part, work);
        if let Some(row) = next(&mut rows, work) {
            heap.push(Reverse((order.map(|c| row[c]), active.len())));
            active.push(rows);
            work.buffered += 2;
            work.sorted += 1;
        }
    }
    *bytes = active.capacity() * size_of::<S>()
        + heap.capacity() * size_of::<Reverse<(Triple, usize)>>();
    while let Some(Reverse((key, i))) = heap.pop() {
        let mut row = [0; 3];
        for (c, v) in order.into_iter().zip(key) {
            row[c] = v;
        }
        if !emit(row) {
            return false;
        }
        if let Some(row) = next(&mut active[i], work) {
            heap.push(Reverse((order.map(|c| row[c]), i)));
            work.buffered += 1;
            work.sorted += 1;
        }
    }
    true
}
