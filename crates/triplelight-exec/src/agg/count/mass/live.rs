//! Stream the positive weights of a mandatory join in root order.
//! Both consumers see one binding per distinct root. The source owns
//! only mandatory work, including probes on keys that fail the join.
use super::{Mass, Spoke, Star, TermId, Work};
use crate::storage::Snapshot;

pub(super) struct Source<'a> {
    first: usize,
    counts: &'a [u64],
    packed: bool,
}

impl<'a> Source<'a> {
    pub(super) fn new(first: usize, counts: &'a [u64], packed: bool) -> Self {
        Self {
            first,
            counts,
            packed,
        }
    }

    pub(super) fn sum<S: Snapshot + ?Sized>(
        self,
        star: &Star<'_, S>,
        work: &mut Work,
        check: &dyn Fn(),
        mut contribution: impl FnMut(TermId, Mass, &mut Work) -> Mass,
    ) -> Mass {
        let mut total = Mass::ZERO;
        let mut add = |key, weight, work: &mut Work| {
            work.live += 1;
            total = total.plus(contribution(key, weight, work));
        };
        work.joined += 1;
        // Every mandatory total was resolved and positive on entry.
        work.base_probes += star.mandatory.len() as u128;
        if self.packed
            && let Some(keys) =
                super::super::ordered::TailJoin::new(star.mandatory.iter().map(Spoke::unary))
        {
            work.root_requests += 1;
            work.root_lists += self.counts.len();
            // Fixed prefixes have set-valued tails. Repeated restrictions
            // do not increase the weight of an intersection key.
            if let Some(n) = keys.visit(star.graph, self.counts, check, |key| {
                add(key, Mass::ONE, work)
            }) {
                work.root_keys += u128::from(n);
                return total;
            }
            work.root_declines += 1;
        }
        let mut left = star.mandatory[self.first].roots(star.graph);
        let mut start = work.probes();
        while let Some((key, n)) = left.next(work, check) {
            let weight = star.weight(key, Some((self.first, n)), work);
            if weight == Mass::ZERO {
                continue;
            }
            work.base_probes += work.probes() - start;
            add(key, weight, work);
            start = work.probes();
        }
        work.base_probes += work.probes() - start;
        total
    }
}
