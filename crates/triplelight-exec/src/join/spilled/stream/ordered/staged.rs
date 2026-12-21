//! Charge one actual vector transition at a time. Full ID buffers belong
//! to existing rows and stay in place. A compatible input being emitted
//! still has its separate reader-workspace charge.
use super::{Row, Tag, over_budget};
use crate::{MemoryBudget, Reservation, model::TermId};

struct Layout {
    ids: u128,
    large: u128,
    small: u128,
}

impl Layout {
    fn new(width: usize) -> Self {
        let row = size_of::<Row>() as u128;
        let tag = size_of::<Tag>() as u128;
        Self {
            ids: width as u128 * size_of::<TermId>() as u128,
            large: row.max(tag),
            small: row.min(tag),
        }
    }

    fn slot(&self) -> u128 {
        self.ids + self.large + self.small
    }

    /// Reserve the maximum requested payload over the two possible
    /// moves and the eventual fully occupied result. Either move may
    /// hold both the old and the replacement allocation.
    fn peak(&self, n: u128, j: u128) -> u128 {
        let first = self.slot() * n + self.large * j;
        let second = (self.ids + self.small) * n + (self.large + self.small) * j;
        first.max(second).max(self.slot() * j)
    }

    fn target(&self, n: u128, space: u128, margin: Option<u64>) -> u128 {
        let end = n + n.max(1);
        let headers = self.large + self.small;
        if let Some(margin) = margin {
            // Preserve the former flat plan while it can still append
            // and a subsequent file may need its spare capacity.
            let old = space.saturating_sub(margin as u128 + headers * n) / self.slot();
            if old > n {
                return old.min(end);
            }
        }
        // Invert each term in peak. If even one slot fails, ask for
        // that transition so the normal ledger records the refusal.
        let by_first = (space - self.slot() * n) / self.large;
        let by_second = (space - (self.ids + self.small) * n) / headers;
        let by_full = space / self.slot();
        end.min(by_first).min(by_second).min(by_full).max(n + 1)
    }
}

pub(super) fn grow(
    budget: &MemoryBudget,
    held: &mut Reservation<'_>,
    rows: &mut Vec<Row>,
    tags: &mut Vec<Tag>,
    width: usize,
    margin: Option<u64>,
) -> usize {
    let layout = Layout::new(width);
    let n = rows.len() as u128;
    debug_assert_eq!(rows.len(), tags.len());
    debug_assert_eq!(held.bytes() as u128, n * layout.slot());
    let space = held.bytes() as u128 + budget.available() as u128;
    let j = layout.target(n, space, margin);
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
