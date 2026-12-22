//! Expand a set of forward and reverse root masks on the same
//! predicate. Directions have independent lane namespaces.
mod registry;
mod transmit;
use crate::{
    adaptive::{Expansion, Flow, Matrix, Part, Relation},
    contract::Work,
};
pub(crate) use registry::{Access, Registry, Residency, Stored};
use std::collections::{btree_map::Entry, BTreeMap};
pub(crate) use transmit::{Delivery, Exchange, Totals};

type Frontier = BTreeMap<u64, u64>;

fn insert(output: &mut Frontier, id: u64, mask: u64, w: &mut Work) {
    if mask == 0 {
        return;
    }
    match output.entry(id) {
        Entry::Vacant(e) => {
            e.insert(mask);
            w.buffered += 1;
            w.sorted += 1;
        }
        Entry::Occupied(mut e) => {
            *e.get_mut() |= mask;
            w.sorted += 1;
        }
    }
}

impl Part {
    fn bounds(&self, axis: usize, w: &mut Work) -> [u64; 2] {
        let a = &self.axes[axis];
        w.read_bytes += 8;
        [a.id(0, w), a.id(a.len() - 1, w)]
    }

    fn advance(&self, axis: usize, front: &Frontier, out: &mut Frontier, w: &mut Work) {
        let range = self.bounds(axis, w);
        self.advance_in(axis, range, front, out, w);
    }

    fn advance_in(
        &self,
        axis: usize,
        [lo, hi]: [u64; 2],
        front: &Frontier,
        out: &mut Frontier,
        w: &mut Work,
    ) {
        let a = &self.axes[axis];
        let b = &self.axes[1 - axis];
        for (&x, &mask) in front.range(lo..=hi) {
            let Some(rank) = a.rank(x, w) else {
                continue;
            };
            let mut tail = self.grid.stripe(axis, rank, 0..b.len(), w);
            while let Some(j) = tail.next(w) {
                let id = b.id(j, w);
                w.decoded += 1;
                insert(out, id, mask, w);
            }
        }
    }
}

impl Relation {
    pub(crate) fn expand(
        &self,
        predicate: u64,
        front: &[Frontier; 2],
        mode: Expansion,
        w: &mut Work,
        cost: &mut Flow,
        out: &mut [Frontier; 2],
    ) {
        for part in self.matching(predicate, None, w) {
            w.read_bytes += 1;
            if let (true, Matrix::Bands(bands)) = (mode != Expansion::Neighbors, &part.grid) {
                let ids = part
                    .axes
                    .both()
                    .each_ref()
                    .map(|axis| axis.sweep(w).collect::<Vec<_>>());
                let requests: [Vec<u64>; 2] = std::array::from_fn(|side| {
                    ids[side]
                        .iter()
                        .map(|v| front[side].get(v).copied().unwrap_or(0))
                        .collect()
                });
                w.buffered += 2 * (ids[0].len() + ids[1].len()) as u64;
                if requests.iter().flatten().all(|&mask| mask == 0) {
                    continue;
                }
                let mut forward = vec![0u64; ids[1].len()];
                let mut reverse = vec![0u64; ids[0].len()];
                w.buffered += (forward.len() + reverse.len()) as u64;
                bands.transfer(
                    [&requests[0], &requests[1]],
                    [&mut forward, &mut reverse],
                    mode,
                    w,
                    cost,
                );
                for (side, values) in [forward, reverse].into_iter().enumerate() {
                    for (&id, mask) in ids[1 - side].iter().zip(values) {
                        insert(&mut out[side], id, mask, w);
                    }
                }
            } else {
                for side in 0..2 {
                    part.advance(side, &front[side], &mut out[side], w);
                }
            }
        }
    }
}

#[cfg(test)]
mod tests;
