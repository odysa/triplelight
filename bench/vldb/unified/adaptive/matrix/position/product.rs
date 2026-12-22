//! A predicate fragment is a pair of set systems on one coordinate.
//! A rank pair exists exactly when the two associated sets intersect.
//! Compile active frontier masks into terms on this coordinate, then
//! test opposite ranks without expanding edges into endpoint pairs.
mod basis;
mod matching;
#[cfg(test)]
mod tests;
use super::{Mask, Positions, Shape, Work};
use basis::Basis;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(in crate::adaptive) enum Partition {
    Classes,
    Lanes,
    Cover,
}

#[derive(Default)]
pub(crate) struct FactorCost {
    pub(crate) parts: u64,
    pub(crate) rows: [u64; 6],
    pub(crate) ranks: u64,
    pub(crate) updates: u64,
    pub(crate) active: u64,
    pub(crate) classes: u64,
    pub(crate) columns: u64,
    pub(crate) chosen: u64,
    pub(crate) row_terms: u64,
    pub(crate) hybrid: u64,
    pub(crate) strict: u64,
    pub(crate) deposits: u64,
    pub(crate) tests: u64,
    pub(crate) arcs: u64,
    pub(crate) frozen: u64,
    pub(crate) planning: u64,
    pub(crate) splits: u64,
    pub(crate) reads: u64,
    pub(crate) writes: u64,
    pub(crate) peak: usize,
}

impl FactorCost {
    fn work(&self) -> u64 {
        8 * (self.planning + self.arcs) + 32 * (self.deposits + self.splits) + 40 * self.tests
    }
}

/// Group equal carrier codes by branching on one preloaded plane at
/// a time. Prefixes are disjoint subsets of the same at-most-256 slots.
fn radix(planes: &[Mask], set: Mask, prefix: usize, visit: &mut impl FnMut(usize, Mask)) -> u64 {
    let Some((&lane, rest)) = planes.split_last() else {
        visit(prefix, set);
        return 0;
    };
    let mut splits = 1;
    for (bit, subset) in set.split(lane).into_iter().enumerate() {
        if subset.count() != 0 {
            splits += radix(rest, subset, 2 * prefix + bit, visit);
        }
    }
    splits
}

impl Positions {
    /// The side revisited after all opposite ranks have been processed.
    /// On plane images it supplies run intervals in slot coordinates.
    /// On all others the coordinate is the object rank itself.
    fn anchor(&self, w: &mut Work, mut visit: impl FnMut(usize, Mask)) {
        if let Shape::Planes { major, .. } = self.shape {
            self.runs(major).visit(w, |id, interval| {
                let mut set = Mask::default();
                set.interval(interval);
                visit(id, set);
            });
        } else {
            for id in 0..self.dims[1] {
                let mut set = Mask::default();
                set.insert(id);
                visit(id, set);
            }
        }
    }

    fn opposite(&self, w: &mut Work, mut visit: impl FnMut(usize, Mask)) -> u64 {
        if matches!(self.shape, Shape::Planes { .. }) {
            let mut planes = [Mask::default(); 8];
            let mut full = Mask::default();
            full.interval(0..self.n);
            let mut depth = 0;
            for (i, lane) in self.lanes().enumerate() {
                planes[i] = full;
                planes[i].filter(lane, true, w);
                depth += 1;
            }
            return radix(&planes[..depth], full, 0, &mut visit);
        }
        let d = self.dims[1];
        for id in 0..self.dims[0] {
            let positions = if self.shape == Shape::Dense {
                Mask::row(&self.data, id * d, d, w)
            } else {
                self.stripe(0, id, 0..d, w)
            };
            visit(id, positions);
        }
        0
    }

    /// Inputs and outputs are indexed by their own axis, independently
    /// of the orientation of a physical plane. The caller retains axes.
    pub(in crate::adaptive) fn project(
        &self,
        input: [&[u64]; 2],
        plan: Partition,
        retained: usize,
        cost: &mut FactorCost,
        w: &mut Work,
    ) -> [Vec<u64>; 2] {
        debug_assert_eq!(input.map(<[u64]>::len), self.dims);
        let before = cost.work();
        let initial = w.read_bytes;
        let kind = match self.shape {
            Shape::Dense => 0,
            Shape::Product => 1,
            Shape::Interval(_) => 2,
            Shape::Planes { .. } => 3,
            Shape::Aligned { moved: 0, .. } => 4,
            Shape::Aligned { .. } => 5,
        };
        cost.parts += 1;
        cost.rows[kind] += self.n as u64;
        let ranks = (self.dims[0] + self.dims[1]) as u64;
        cost.ranks += ranks;
        cost.writes += 24 * ranks;
        let anchor = if let Shape::Planes { major, .. } = self.shape {
            major
        } else {
            1
        };
        let other = 1 - anchor;
        let mut output = self.dims.map(|d| vec![0; d]);
        let held = retained + 8 * (output[0].capacity() + output[1].capacity());
        cost.peak = cost.peak.max(held);
        w.buffered += ranks;
        w.read_bytes += 1 + 8 * ranks;
        let mut a = Basis::build(input[anchor], plan, held, w, cost);
        let mut b = Basis::build(input[other], plan, held + a.memory(), w, cost);
        self.anchor(w, |i, set| a.deposit(input[anchor][i], set, cost));
        let splits = self.opposite(w, |i, set| {
            output[other][i] = a.apply(set, cost);
            b.deposit(input[other][i], set, cost);
        });
        cost.splits += splits;
        self.anchor(w, |i, set| output[anchor][i] = b.apply(set, cost));
        w.read_bytes += cost.work() - before;
        cost.reads += w.read_bytes - initial;
        output
    }
}
