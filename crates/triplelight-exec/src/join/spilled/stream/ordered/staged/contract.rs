//! At the last file boundary a smaller tagged output may admit a
//! longer suffix. Size the existing reader exactly as usual. Its
//! adaptive buffer can make the smallest possible output suboptimal.
use super::super::super::{minimum_reader, reader_fixed, reader_window, ring_shape};
use super::{Layout, Row, Tag, TermId};
#[cfg(test)]
use crate::limits::SpillGrowth;
use crate::{MemoryBudget, Reservation, limits::Replacement};

struct LastPair {
    layout: Layout,
    net: u128,
    fixed: u128,
    opening: u128,
}

/// First true point of a monotone predicate, or the right endpoint.
fn first(mut lo: u128, mut hi: u128, predicate: impl Fn(u128) -> bool) -> u128 {
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if predicate(mid) {
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    lo
}

impl LastPair {
    fn new(total: u128, width: usize, (count, packed): (u64, Option<u64>)) -> Option<Self> {
        let payload = match packed {
            Some(bytes) => bytes as u128,
            None => (count as u128 * width as u128).checked_mul(size_of::<TermId>() as u128)?,
        };
        let (_, headers) = ring_shape(usize::try_from(count).ok()?)?;
        let table = headers.checked_add(payload)?;
        let reader = minimum_reader(width);
        if table.max(reader) > isize::MAX as u128 {
            return None;
        }
        let layout = Layout::new(width);
        let net = total.checked_sub(table)?;
        Some(Self {
            opening: net.checked_sub(reader)? / layout.slot(),
            layout,
            net,
            fixed: reader_fixed(width),
        })
    }

    /// Increasing capacity by one reduces the buffer by at most
    /// ceil(slot/8) bytes. Full-result room is monotone increasing,
    /// while the two movement bounds are monotone decreasing.
    fn ceilings(&self, c: u128) -> (u128, u128) {
        debug_assert!(c <= self.opening);
        let free = self.net - self.layout.slot() * c;
        let room = self.net - self.fixed - reader_window(free as u64) as u128;
        self.layout.ceilings(c, room.min(isize::MAX as u128))
    }

    fn reach(&self, c: u128) -> u128 {
        if c > self.opening {
            return 0;
        }
        let (full, movement) = self.ceilings(c);
        c.max(full.min(movement))
    }

    /// Maximize max(c, min(full, movement)). Only the upper endpoint
    /// and the two neighbors of the crossing are candidates for the
    /// value. Among ties find the least costly replacement.
    fn best(&self, lo: u128, hi: u128) -> u128 {
        let crossing = first(lo, hi, |c| {
            let (full, movement) = self.ceilings(c);
            full >= movement
        });
        let mut best = hi.max(self.reach(crossing));
        if crossing > lo {
            best = best.max(self.reach(crossing - 1));
        }
        let early = first(lo, hi, |c| self.ceilings(c).0 >= best);
        if self.reach(early) == best { early } else { hi }
    }

    /// Price both phases together. The executor only needs to know
    /// what to acquire before a move and what to retain on success.
    fn charges(&self, slots: usize, original: u64, c: u128) -> (u64, u64) {
        debug_assert_eq!(original as u128, slots as u128 * self.layout.slot());
        debug_assert!(c < slots as u128);
        // Both products fit the original output charge.
        (
            (c * self.layout.headers()) as u64,
            (c * self.layout.slot()) as u64,
        )
    }

    fn choose(&self, rows: u128, slots: u128, available: u128) -> Option<u128> {
        let hi = self.opening.min(slots.checked_sub(1)?);
        if rows > hi {
            return None;
        }
        let before = self.reach(slots);
        let fits = hi.min(available / self.layout.headers());
        if rows <= fits {
            let choice = self.best(rows, fits);
            if self.reach(choice) > before {
                return Some(choice);
            }
        }
        if fits == hi {
            return None;
        }
        // No affordable improvement. Offer the best unconstrained
        // transition to the actual ledger so its refusal is visible.
        let desired = self.best(rows, hi);
        (self.reach(desired) > before).then_some(desired)
    }
}

/// Obtain both arrays before taking any element from either source.
/// The two test failures force the real fallible reservation to fail
/// deterministically, without needing an exhausted machine.
fn replacement(
    budget: &MemoryBudget,
    c: usize,
    bytes: u64,
) -> Option<(Reservation<'_>, Vec<Row>, Vec<Tag>)> {
    budget.replacement(Replacement::Requested, bytes);
    let Ok(temporary) = budget.try_charge(bytes) else {
        budget.replacement(Replacement::Denied, bytes);
        return None;
    };
    let (nr, nt) = (c, c);
    #[cfg(test)]
    let (nr, nt) = match budget.spill_growth() {
        SpillGrowth::DenyRows => (usize::MAX, c),
        SpillGrowth::DenyTags => (c, usize::MAX),
        _ => (nr, nt),
    };
    let mut rows = Vec::new();
    let mut tags = Vec::new();
    if rows.try_reserve_exact(nr).is_err()
        || tags.try_reserve_exact(nt).is_err()
        || rows.capacity() != c
        || tags.capacity() != c
    {
        budget.replacement(Replacement::Failed, bytes);
        return None;
    }
    Some((temporary, rows, tags))
}

pub(in super::super) fn apply(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    (rows, tags): (&mut Vec<Row>, &mut Vec<Tag>),
    slots: usize,
    width: usize,
    build: (u64, Option<u64>),
    check: &impl Fn(),
) -> usize {
    let available = budget.available() as u128;
    let Some(pair) = LastPair::new(held.bytes() as u128 + available, width, build) else {
        return slots;
    };
    debug_assert_eq!(rows.len(), tags.len());
    let choice = pair.choose(rows.len() as u128, slots as u128, available);
    #[cfg(test)]
    let choice = if budget.spill_growth() == SpillGrowth::Shrink {
        Some(rows.len() as u128)
    } else {
        choice
    };
    let Some(c) = choice else {
        return slots;
    };
    check();
    let (bytes, retained) = pair.charges(slots, held.bytes(), c);
    let Some((temporary, mut next, mut order)) = replacement(budget, c as usize, bytes) else {
        return slots;
    };
    // No further allocation is needed. Only cancellation can stop
    // the copy and it unwinds the entire private result.
    for (i, (row, tag)) in rows.drain(..).zip(tags.drain(..)).enumerate() {
        if i.is_multiple_of(4096) {
            check();
        }
        next.push(row);
        order.push(tag);
    }
    *rows = next;
    *tags = order;
    held.try_resize(retained).expect("shrinking a reservation");
    drop(temporary);
    budget.replacement(Replacement::Committed, bytes);
    check();
    c as usize
}

#[cfg(test)]
mod tests;
