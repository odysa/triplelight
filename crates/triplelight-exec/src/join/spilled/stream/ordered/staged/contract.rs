//! Install transactional replacements at the final partition boundary.
//! All capacity planning stays separate from the ownership transfer.
mod plan;
#[cfg(test)]
mod tests;
#[cfg(test)]
use super::{Layout, TermId};
use super::{Row, Tag};
#[cfg(test)]
use crate::limits::SpillGrowth;
use crate::{MemoryBudget, Reservation, limits::Replacement};
use plan::LastPair;

/// The old reservation stays in force until both new arrays are
/// available. Only after installation may it fall below the old charge.
fn replacement(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    c: usize,
    step: usize,
    headers: u64,
    peak: u64,
) -> Option<(Vec<Row>, Vec<Tag>)> {
    debug_assert!(step < 2);
    let previous = held.bytes();
    debug_assert!(previous <= peak);
    budget.replacement(Replacement::Requested, headers);
    if held.try_resize(peak).is_err() {
        budget.replacement(Replacement::Denied, headers);
        return None;
    }
    let (nr, nt) = (c, c);
    #[cfg(test)]
    let (nr, nt) = match budget.spill_growth() {
        SpillGrowth::DenyRows => (usize::MAX, c),
        SpillGrowth::DenyTags => (c, usize::MAX),
        SpillGrowth::RepackFault { step: fail, tags } if step == fail => {
            if tags {
                (c, usize::MAX)
            } else {
                (usize::MAX, c)
            }
        }
        SpillGrowth::Unguarded { fail: true } if step == 1 => (c, usize::MAX),
        _ => (nr, nt),
    };
    let mut rows = Vec::new();
    let mut tags = Vec::new();
    if rows.try_reserve_exact(nr).is_err()
        || tags.try_reserve_exact(nt).is_err()
        || rows.capacity() != c
        || tags.capacity() != c
    {
        drop((rows, tags));
        held.try_resize(previous)
            .expect("restoring a smaller reservation");
        budget.replacement(Replacement::Failed, headers);
        return None;
    }
    Some((rows, tags))
}

pub(in super::super) fn apply(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    (rows, tags): (&mut Vec<Row>, &mut Vec<Tag>),
    slots: usize,
    width: usize,
    (count, probes, packed): (u64, u64, Option<u64>),
    check: &impl Fn(),
) -> usize {
    let available = budget.available() as u128;
    let Some(pair) = LastPair::new(held.bytes() as u128 + available, width, (count, packed)) else {
        return slots;
    };
    debug_assert_eq!(rows.len(), tags.len());
    let policy = budget.spill_growth();
    let plan = pair.path(
        policy,
        rows.len() as u128,
        slots as u128,
        available,
        count as u128 * probes as u128,
    );
    let mut installed = slots;
    for (step, c) in plan.into_iter().flatten().enumerate() {
        check();
        let (headers, peak, retained) = pair.charges(policy, rows.len(), installed, c);
        let Some((mut next, mut order)) =
            replacement(budget, held, c as usize, step, headers, peak)
        else {
            break;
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
        budget.replacement(Replacement::Committed, headers);
        installed = c as usize;
        check();
    }
    installed
}
