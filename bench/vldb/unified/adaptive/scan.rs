//! Deleting the predicate from any permutation leaves one of two
//! directions. A multi-predicate heap is needed only while an unfixed
//! coordinate precedes the predicate in the requested order.
use super::{matrix::Stripe, Part, RangeIds, Relation};
use crate::contract::{Order, Triple, Work};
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

impl Relation {
    pub(super) fn scan(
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
        let parts = &self.parts[self.predicate_range(bounds[1], work)];
        if p <= prefix.len() || parts.len() <= 1 {
            for part in parts {
                let mut rows = Rows::new(part, side, &bounds, work);
                while let Some(row) = rows.next(work) {
                    if !emit(row) {
                        return;
                    }
                }
            }
            return;
        }
        let mut active = Vec::new();
        let mut heap = BinaryHeap::new();
        for part in parts {
            let mut rows = Rows::new(part, side, &bounds, work);
            if let Some(row) = rows.next(work) {
                heap.push(Reverse((order.map(|c| row[c]), active.len())));
                active.push(rows);
                work.buffered += 2;
                work.sorted += 1;
            }
        }
        while let Some(Reverse((key, i))) = heap.pop() {
            let mut row = [0; 3];
            for (c, v) in order.into_iter().zip(key) {
                row[c] = v;
            }
            if !emit(row) {
                return;
            }
            if let Some(row) = active[i].next(work) {
                heap.push(Reverse((order.map(|c| row[c]), i)));
                work.buffered += 1;
                work.sorted += 1;
            }
        }
    }
}
