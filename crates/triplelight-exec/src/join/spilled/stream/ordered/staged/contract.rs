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
use crate::limits::spill::Trial;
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
        SpillGrowth::RepackFault {
            step: fail, tags, ..
        } if step == fail => {
            if tags {
                (c, usize::MAX)
            } else {
                (usize::MAX, c)
            }
        }
        SpillGrowth::PriceFault {
            step: Some(fail),
            tags,
            ..
        } if step == fail => {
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

fn propose(
    budget: &MemoryBudget,
    total: u128,
    available: u128,
    rows: usize,
    slots: usize,
    width: usize,
    (count, probes, packed): (u64, u64, Option<u64>),
    covered: usize,
) -> Option<(LastPair, [Option<u128>; 2])> {
    let pair = LastPair::new(total, width, (count, packed))?;
    let path = pair.path(
        budget.spill_growth(),
        rows as u128,
        slots as u128,
        available,
        // Kept rows have already consumed this many pairs. The
        // original Cartesian ceiling must not grow on restart.
        (count as u128 * probes as u128).checked_sub(covered as u128)?,
    );
    Some((pair, path))
}

/// Require a real, affordable improvement and enough room to read
/// the pair under the current reservation. Charge the whole path,
/// even when the intermediate capacity would suffice for some tails.
pub(in super::super) fn trial(
    budget: &MemoryBudget,
    held: u64,
    rows: usize,
    slots: usize,
    width: usize,
    current: (u64, u64, Option<u64>),
) -> Option<Trial> {
    let policy = budget.spill_growth();
    let weight = policy.trial_weight()?;
    let available = budget.available() as u128;
    let total = held as u128 + available;
    let (pair, path) = propose(budget, total, available, rows, slots, width, current, 0)?;
    let first = path[0]?;
    let (headers, peak, _) = pair.charges(policy, rows, slots, first);
    if peak as u128 > total || pair.reach(slots as u128) == 0 {
        return None;
    }
    let second = path[1].map_or(0, |end| pair.charges(policy, rows, first as usize, end).0);
    let price = headers as u128 + second as u128;
    let keep = if let Some((extra, protect)) = policy.header_allowance() {
        // Gate entry with the reference price. A higher allowance
        // affects only how much work survives an actual overflow.
        let goal = rows as u128 + current.0 as u128 * current.1 as u128;
        let prices = pair.prices(total, rows, slots, goal, path, extra, protect);
        if let Some((value, grouped)) = policy.observation() {
            let fixed = pair.retained(total, slots, path) - rows;
            return Some(Trial::fixed(weight, price, fixed).observe(prices, value, grouped));
        }
        prices.maximum()
    } else if policy.checkpoint() == Some(true) {
        pair.retained(total, slots, path)
    } else {
        rows
    };
    debug_assert!(keep >= rows);
    Some(Trial::fixed(weight, price, keep - rows))
}

pub(in super::super) fn apply(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    (rows, tags): (&mut Vec<Row>, &mut Vec<Tag>),
    slots: usize,
    width: usize,
    current: (u64, u64, Option<u64>),
    covered: usize,
    check: &impl Fn(),
) -> usize {
    let available = budget.available() as u128;
    let Some((pair, plan)) = propose(
        budget,
        held.bytes() as u128 + available,
        available,
        rows.len(),
        slots,
        width,
        current,
        covered,
    ) else {
        return slots;
    };
    debug_assert_eq!(rows.len(), tags.len());
    let policy = budget.spill_growth();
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
