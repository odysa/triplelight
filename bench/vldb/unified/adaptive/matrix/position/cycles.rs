//! A sparse permutation as a list of moved positions. Every new
//! left-to-right maximum begins another cycle. Direction only changes
//! which endpoint of each routed arc is the lookup key.
use super::{
    fit::Offset,
    mask::width,
    mask::{canonical, Mask, Runs},
};
use crate::contract::Work;
use std::ops::Range;

pub(super) struct Cycles<'a> {
    slots: &'a [u8],
    moved: usize,
    n: usize,
}

impl<'a> Cycles<'a> {
    pub(super) fn new(slots: &'a [u8], moved: usize, n: usize) -> Self {
        Self { slots, moved, n }
    }

    fn visit(&self, w: &mut Work, mut arc: impl FnMut(usize, usize)) -> bool {
        let bits = width(self.n);
        let mut prev = 0;
        let mut leader = 0;
        let mut visited = Mask::default();
        for i in 0..self.moved {
            let bit = i * bits;
            let mut value = usize::from(self.slots[bit / 8]);
            w.read_bytes += 1;
            if bit % 8 + bits > 8 {
                value |= usize::from(self.slots[bit / 8 + 1]) << 8;
                w.read_bytes += 1;
            }
            let slot = (value >> (bit % 8)) & ((1 << bits) - 1);
            if slot >= self.n || visited.contains(slot) {
                return false;
            }
            visited.insert(slot);
            if i == 0 || slot > leader {
                if i > 0 {
                    if prev == leader {
                        return false;
                    }
                    arc(prev, leader);
                }
                leader = slot;
            } else {
                arc(prev, slot);
            }
            prev = slot;
        }
        if prev == leader {
            return false;
        }
        arc(prev, leader);
        true
    }

    pub(super) fn valid(&self, f: Offset, runs: [Runs<'_>; 2], a: usize, w: &mut Work) -> bool {
        if !canonical(self.slots, self.moved * width(self.n)) {
            return false;
        }
        let mut map: [u8; super::LIMIT] = std::array::from_fn(|x| x as u8);
        if !self.visit(w, |x, y| map[x] = y as u8) {
            return false;
        }
        // The permutation preserves degrees. Distinct objects in each
        // subject row establish that the corrected relation is simple.
        (0..a).all(|s| {
            let mut seen = Mask::default();
            runs[0].interval(s, w).all(|x| {
                let y = usize::from(map[x]);
                let object = runs[1].owner(f.start(0, y, y + 1, self.n), w);
                if seen.contains(object) {
                    return false;
                }
                seen.insert(object);
                true
            })
        })
    }

    pub(super) fn stripe(
        &self,
        f: Offset,
        side: usize,
        r: Range<usize>,
        other: Runs<'_>,
        w: &mut Work,
    ) -> Mask {
        let mut natural = Mask::default();
        let mut targets = Mask::default();
        natural.interval(r.clone());
        let valid = self.visit(w, |x, y| {
            let obj = f.start(0, y, y + 1, self.n);
            let (from, to) = if side == 0 { (x, obj) } else { (obj, x) };
            if r.contains(&from) {
                natural.remove(from);
                targets.insert(to);
            }
        });
        debug_assert!(valid);
        while let Some(span) = natural.span() {
            let lo = f.start(side, span.start, span.end, self.n);
            let end = lo + span.len();
            targets.interval(lo..end.min(self.n));
            targets.interval(0..end.saturating_sub(self.n));
        }
        let mut labels = Mask::default();
        while let Some(span) = targets.span() {
            let lo = other.owner(span.start, w);
            let hi = lo + span.len();
            // No duplicate targets are permitted in a validated stripe.
            // Consecutive positions therefore visit consecutive ranks.
            labels.interval(lo..hi);
        }
        labels
    }
}
