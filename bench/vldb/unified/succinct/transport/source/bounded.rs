//! Full source orders without u32 predicate labels or a degree-size sort.
//! Translate SP to PS with one low half per row and one high histogram.
use super::{footprint, Sink, Source, Work};
use crate::contract::Order;
use std::{cmp::Reverse, collections::BinaryHeap};

type Candidate = Reverse<[u32; 3]>;

impl Source<'_> {
    pub(in super::super) fn bounded(
        &mut self,
        order: Order,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let n = self.cuts.len();
        let m = self.cuts.ones();
        let subjects = self.index.domain[0].len();
        let p = self.index.domain[1].len();
        if n == 0 || n > u32::MAX as usize || p > 1 << 16 || self.index.forest.is_some() {
            return false;
        }
        let half = m.div_ceil(2);
        let bins = subjects.div_ceil(1 << 16);
        let extra = match order {
            [0, 1, 2] => p,
            [0, 2, 1] => p * (1 + std::mem::size_of::<Candidate>() / 4),
            [1, 0, 2] => half + p * (bins + 1),
            _ => return false,
        };
        let needed = (n + half + half.max(extra)).max(footprint(n));
        if needed > self.budget {
            return false;
        }
        let objects = self.restore(w);
        let labels = self.index.predicates.short_labels(m, w);
        if order[0] == 1 {
            self.ps_owner_halves(&objects, &labels, bins, w, emit);
        } else {
            self.sp_lists(&objects, &labels, order[1] == 2, w, emit);
        }
        true
    }

    fn ps_owner_halves(
        &self,
        objects: &[u32],
        labels: &[u16],
        bins: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) {
        let p = self.index.domain[1].len();
        let mut counts = vec![0u32; p * bins];
        let mut cursor: Vec<_> = (0..p)
            .map(|j| self.index.p_rows(j, w).start as u32)
            .collect();
        let mut low = vec![0u16; labels.len()];
        let mut s = 0;
        self.index.subjects.runs(0..labels.len(), w, |row, _| {
            for &value in &labels[row] {
                let j = value as usize;
                let slot = &mut cursor[j];
                low[*slot as usize] = s as u16;
                *slot += 1;
                counts[j * bins + (s >> 16)] += 1;
            }
            s += 1usize;
            true
        });
        w.sorted += labels.len() as u64;
        w.buffered += (counts.len() + cursor.len() + 3 * labels.len()) as u64;
        let mut at = 0;
        for (j, histogram) in counts.chunks_exact(bins).enumerate() {
            let rows = self.index.p_rows(j, w);
            let edges = self.cuts.expand(rows, w);
            let base = edges.start;
            let mut high = 0;
            let mut left = 0;
            if !self.cuts.runs(edges, w, |r, w| {
                while left == 0 {
                    left = histogram[high];
                    high += 1;
                }
                left -= 1;
                let owner = (((high - 1) as u32) << 16) | u32::from(low[at]);
                at += 1;
                objects[base + r.start..base + r.end]
                    .iter()
                    .all(|&o| emit([owner, j as u32, o], w))
            }) {
                return;
            }
            debug_assert_eq!(at, cursor[j] as usize);
        }
    }

    fn sp_lists(&self, objects: &[u32], labels: &[u16], sop: bool, w: &mut Work, emit: &mut Sink) {
        let mut next = self.initial(w);
        let mut pending: BinaryHeap<Candidate> =
            BinaryHeap::with_capacity(if sop { next.len() } else { 0 });
        let mut s = 0;
        self.index.subjects.runs(0..labels.len(), w, |row, w| {
            let merge = sop && row.len() > 1;
            for &label in &labels[row] {
                let p = u32::from(label);
                let range = self.advance(&mut next, p, w);
                if merge {
                    w.sorted += range.len() as u64;
                    w.buffered += 1;
                    pending.push(Reverse([objects[range.start], p, range.end as u32]));
                    next[p as usize] = range.start as u32 + 1;
                } else if !objects[range].iter().all(|&o| emit([s, p, o], w)) {
                    return false;
                }
            }
            while let Some(Reverse([o, p, end])) = pending.pop() {
                if !emit([s, p, o], w) {
                    return false;
                }
                let at = &mut next[p as usize];
                if *at < end {
                    w.buffered += 1;
                    pending.push(Reverse([objects[*at as usize], p, end]));
                    *at += 1;
                }
            }
            s += 1;
            true
        });
    }
}
