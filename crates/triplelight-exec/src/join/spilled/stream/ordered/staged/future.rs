//! Guaranteed output capacities using file counts and available lengths.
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
        counts: impl Iterator<Item = (u64, Option<u64>)>,
    ) -> Self {
        let policy = budget.spill_growth();
        if matches!(policy, SpillGrowth::Together | SpillGrowth::Staged) {
            return Self::Keep;
        }
        let mut counts = counts.filter(|&(n, _)| n != 0);
        let Some(first) = counts.next() else {
            return Self::Last;
        };
        if policy == SpillGrowth::Terminal {
            return Self::Keep;
        }
        // No file metadata calls or speculative reservations. If a
        // length was unavailable, use both conservative count bounds.
        let interval = |(n, bytes): (u64, Option<u64>)| {
            let (_, ring) = ring_shape(usize::try_from(n).ok()?)?;
            let flat = (n as u128 * width as u128)
                .saturating_mul(size_of::<crate::model::TermId>() as u128);
            let (lower, upper) = if !budget.try_packed_index() {
                (flat, flat)
            } else if let Some(bytes) = bytes {
                let cost = flat.min(bytes as u128);
                (cost, cost)
            } else {
                (packed::ordinal_minimum(n, width).min(flat), flat)
            };
            #[cfg(test)]
            let lower = if policy == SpillGrowth::RingOnly {
                0
            } else {
                lower
            };
            Some((ring.saturating_add(lower), ring.saturating_add(upper)))
        };
        // With counts alone each endpoint is monotone in n. Preserve
        // the two-extrema fast path for those files. Exact payloads
        // need individual checks because they need not be monotone.
        let (mut low, mut high) = (u128::MAX, 0);
        let (mut smallest, mut largest) = (u64::MAX, 0);
        for (n, bytes) in std::iter::once(first).chain(counts) {
            if bytes.is_none() {
                smallest = smallest.min(n);
                largest = largest.max(n);
                continue;
            }
            let Some((lo, hi)) = interval((n, bytes)) else {
                return Self::Keep;
            };
            low = low.min(lo);
            high = high.max(hi);
        }
        if largest != 0 {
            let (Some((lo, _)), Some((_, hi))) =
                (interval((smallest, None)), interval((largest, None)))
            else {
                return Self::Keep;
            };
            low = low.min(lo);
            high = high.max(hi);
        }
        let total = budget.available() as u128 + held as u128;
        let room = total.saturating_sub(minimum_reader(width));
        Self::Later {
            coexist: room.saturating_sub(high),
            ceiling: room.saturating_sub(low),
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
            SpillGrowth::Smaller => return old.saturating_sub(1).max(n + 1),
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
