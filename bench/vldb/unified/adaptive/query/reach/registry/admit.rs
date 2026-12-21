//! Charge a registration to the current layer alone. Until then
//! the owning strip runs its original neighbor probes unchanged.
use super::{Access, Frontier, Registry, Relation, Residency, Stored, Work};
use crate::adaptive::Axis;
use std::io;

struct Probes([Vec<u64>; 2]);

impl Probes {
    fn new(front: &[Frontier; 2], w: &mut Work) -> Self {
        let keys = front
            .each_ref()
            .map(|f| f.keys().copied().collect::<Vec<_>>());
        w.buffered += (keys[0].len() + keys[1].len()) as u64;
        Self(keys)
    }

    /// Above the minimum, in-bounds probe floors are constant.
    /// The final comparator exists even on a hole before the end.
    fn credit(&self, side: usize, axis: &Axis, [lo, hi]: [u64; 2]) -> u64 {
        let keys = &self.0[side];
        let a = keys.partition_point(|&v| v < lo);
        let b = keys.partition_point(|&v| v <= hi);
        if a == b {
            return 0;
        }
        let first = axis.header().probe_floor(keys[a], true);
        let rest = axis.header().probe_floor(hi, true);
        // Reserve one head and one link even on misses.
        first - 12 + (b - a - 1) as u64 * (rest - 12)
    }
}

struct Trial<'a> {
    front: &'a [Frontier; 2],
    keys: Probes,
    fee: u64,
    predicate: u64,
    out: &'a mut [Frontier; 2],
}

impl Trial<'_> {
    fn accepts(&mut self, leaf: &Relation, w: &mut Work, stats: &mut Residency) -> bool {
        if leaf.fragmented {
            leaf.expand(
                self.predicate,
                self.front,
                super::Expansion::Neighbors,
                w,
                &mut super::Flow::default(),
                self.out,
            );
            return false;
        }
        let [part] = leaf.matching(self.predicate, None, w) else {
            return false;
        };
        w.read_bytes += 1;
        let bounds = std::array::from_fn::<_, 2, _>(|d| part.bounds(d, w));
        let mut credit = 0;
        let mut scan = leaf.registration_cost();
        let mut slots = 0;
        for (d, axis) in part.axes.both().iter().enumerate() {
            credit += self.keys.credit(d, axis, bounds[d]);
            scan += axis.header().sweep_bytes();
            slots += axis.len() as u64;
        }
        stats.considered += 1;
        if credit >= scan + self.fee * slots {
            stats.floor += credit;
            stats.setup += scan;
            stats.allowance += self.fee * slots;
            return true;
        }
        for (d, window) in bounds.into_iter().enumerate() {
            part.advance_in(d, window, &self.front[d], &mut self.out[d], w);
        }
        false
    }
}

impl Registry {
    pub(super) fn decide<'a>(
        &mut self,
        leaves: impl Iterator<Item = &'a Stored>,
        front: &[Frontier; 2],
        w: &mut Work,
        out: &mut [Frontier; 2],
    ) -> io::Result<u64> {
        let Access::Paid(rate) = self.mode else {
            unreachable!()
        };
        let mut test = Trial {
            front,
            keys: Probes::new(front, w),
            fee: u64::from(rate),
            predicate: self.predicate,
            out,
        };
        let mut n = 0;
        for leaf in leaves {
            n += 1;
            let Stored::Waiting(i) = leaf else {
                unreachable!()
            };
            let Some(candidate) = &self.pending[*i] else {
                continue;
            };
            if test.accepts(candidate, w, &mut self.stats) {
                let take = self.pending[*i].take().unwrap();
                self.register(take, w)?;
            }
        }
        Ok(n)
    }
}
