//! Guaranteed output capacities using only future file counts.
//! A reader and a table coexist with all existing output slots.
//! The old output's reachable length and the new one's required
//! admission space use opposite ends of the table-size interval.
use super::super::super::{minimum_reader, ring_shape};
use super::layout::Layout;
use crate::{
    MemoryBudget,
    limits::{SpillGrowth, spill::packed},
};

#[derive(Clone, Copy)]
pub(in super::super) enum Future {
    Keep,
    Last,
    Later {
        // A result of this size can open every later index and reader.
        coexist: u128,
        // No later index and reader can leave more than this for output.
        ceiling: u128,
        #[cfg(test)]
        policy: SpillGrowth,
    },
}

impl Future {
    pub(in super::super) fn plan(
        budget: &MemoryBudget,
        held: u64,
        width: usize,
        counts: impl Iterator<Item = u64>,
    ) -> Self {
        let policy = budget.spill_growth();
        if matches!(policy, SpillGrowth::Together | SpillGrowth::Staged) {
            return Self::Keep;
        }
        let mut counts = counts.filter(|&n| n != 0);
        let Some(first) = counts.next() else {
            return Self::Last;
        };
        if policy == SpillGrowth::Terminal {
            return Self::Keep;
        }
        // At most MAX_PARTITIONS counts, no file metadata calls or
        // speculative reservations. Both size bounds increase with n.
        let (small, large) = counts.fold((first, first), |(lo, hi), n| (lo.min(n), hi.max(n)));
        let headers = |n| usize::try_from(n).ok().and_then(ring_shape).map(|(_, h)| h);
        let (Some(low), Some(high)) = (headers(small), headers(large)) else {
            return Self::Keep;
        };
        let flat = |n: u64| {
            (n as u128 * width as u128).saturating_mul(size_of::<crate::model::TermId>() as u128)
        };
        let payload = if budget.try_packed_index() {
            packed::ordinal_minimum(small, width).min(flat(small))
        } else {
            flat(small)
        };
        #[cfg(test)]
        let payload = if policy == SpillGrowth::RingOnly {
            0
        } else {
            payload
        };

        let total = budget.available() as u128 + held as u128;
        let room = total.saturating_sub(minimum_reader(width));
        Self::Later {
            coexist: room.saturating_sub(high).saturating_sub(flat(large)),
            ceiling: room.saturating_sub(low).saturating_sub(payload),
            #[cfg(test)]
            policy,
        }
    }

    /// Reserve the full reachable bound on the last step from which
    /// it is reachable. Any larger occupied prefix can only increase
    /// the cost of moving to that same bound.
    pub(super) fn target(self, layout: &Layout, n: u128, space: u128, margin: Option<u64>) -> u128 {
        let (old, largest) = layout.options(n, space, margin).into_inner();
        if old == largest || matches!(self, Self::Keep) || layout.peak(old, largest) <= space {
            return old;
        }
        let Self::Later {
            coexist,
            ceiling,
            #[cfg(test)]
            policy,
        } = self
        else {
            return largest;
        };
        let target = largest.min(coexist / layout.slot()).max(old);
        #[cfg(test)]
        let target = match policy {
            SpillGrowth::Eager => return largest,
            SpillGrowth::FitsOnly => return target,
            SpillGrowth::CoverageOnly => largest,
            _ => target,
        };
        // If the old result could ever exceed the proposed capacity,
        // its first such move would have to cost at least this much.
        let beyond = target + 1;
        #[cfg(test)]
        let beyond = if policy == SpillGrowth::NoGrowth {
            old + 1
        } else {
            beyond
        };
        if layout.peak(old, beyond) > space.max(ceiling) {
            target
        } else {
            old
        }
    }
}

#[cfg(test)]
mod tests;
