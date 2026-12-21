//! Reachable contiguous capacities at a given charge. No file-order
//! decisions or budget mutations belong to this arithmetic.
use super::{Row, Tag, TermId};
use std::ops::RangeInclusive;

pub(super) struct Layout {
    ids: u128,
    large: u128,
    small: u128,
}

impl Layout {
    pub(super) fn new(width: usize) -> Self {
        let row = size_of::<Row>() as u128;
        let tag = size_of::<Tag>() as u128;
        Self {
            ids: width as u128 * size_of::<TermId>() as u128,
            large: row.max(tag),
            small: row.min(tag),
        }
    }

    pub(super) fn slot(&self) -> u128 {
        self.ids + self.headers()
    }

    pub(super) fn headers(&self) -> u128 {
        self.large + self.small
    }

    /// The payload limit and the tighter of the two movement limits.
    /// The old capacity must fit independently.
    pub(super) fn ceilings(&self, n: u128, space: u128) -> (u128, u128) {
        let by_first = (space - self.slot() * n) / self.large;
        let by_second = (space - (self.ids + self.small) * n) / self.headers();
        (space / self.slot(), by_first.min(by_second))
    }

    /// Reserve the maximum requested payload over the two possible
    /// moves and the eventual fully occupied result. Either move may
    /// hold both the old and the replacement allocation.
    pub(super) fn peak(&self, n: u128, j: u128) -> u128 {
        let first = self.slot() * n + self.large * j;
        let second = (self.ids + self.small) * n + (self.large + self.small) * j;
        first.max(second).max(self.slot() * j)
    }

    pub(super) fn options(
        &self,
        n: u128,
        space: u128,
        margin: Option<u64>,
    ) -> RangeInclusive<u128> {
        let end = n + n.max(1);
        let headers = self.large + self.small;
        if let Some(margin) = margin {
            // A truncated protected prefix must stay identical. A full
            // doubling can grow further only with a suffix certificate.
            let old = space.saturating_sub(margin as u128 + headers * n) / self.slot();
            if old > n && old < end {
                return old..=old;
            }
        }
        // Invert each term in peak. If even one slot fails, ask for
        // that transition so the normal ledger records the refusal.
        let (by_full, by_moves) = self.ceilings(n, space);
        let largest = by_full.min(by_moves).max(n + 1);
        end.min(largest)..=largest
    }
}
