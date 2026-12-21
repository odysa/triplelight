//! Charge one actual vector transition at a time. Full ID buffers belong
//! to existing rows and stay in place. A compatible input being emitted
//! still has its separate reader-workspace charge.
pub(super) mod contract;
mod future;
mod layout;
use super::{Row, Tag, over_budget};
use crate::{MemoryBudget, Reservation, model::TermId};
pub(super) use future::Future;
use layout::Layout;

pub(super) fn grow(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    rows: &mut Vec<Row>,
    tags: &mut Vec<Tag>,
    width: usize,
    margin: Option<u64>,
    future: Future,
) -> usize {
    let layout = Layout::new(width);
    let n = rows.len() as u128;
    debug_assert_eq!(rows.len(), tags.len());
    debug_assert_eq!(held.bytes() as u128, n * layout.slot());
    let space = held.bytes() as u128 + budget.available() as u128;
    let j = future.target(&layout, n, space.min(isize::MAX as u128), margin);
    let peak = super::super::checked_bytes(budget, layout.peak(n, j));
    held.try_resize(peak).unwrap_or_else(|e| over_budget(e));
    let add = (j - n) as usize;
    let failed = |_| budget.oversized_workspace();
    // Move the larger elements first, so during the second move only
    // the smaller old header array remains.
    if size_of::<Tag>() >= size_of::<Row>() {
        tags.try_reserve_exact(add).unwrap_or_else(failed);
        rows.try_reserve_exact(add).unwrap_or_else(failed);
    } else {
        rows.try_reserve_exact(add).unwrap_or_else(failed);
        tags.try_reserve_exact(add).unwrap_or_else(failed);
    }
    // The reservation returns to the ordinary logical capacity charge.
    held.try_resize((j * layout.slot()) as u64)
        .expect("shrinking a reservation");
    j as usize
}

#[cfg(test)]
mod tests;
