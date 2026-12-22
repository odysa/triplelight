//! Project a fixed comparison tree onto still-possible ranks. Only
//! temporary masks move. The original pivot still chooses both children.
use super::{Lookup, Roster};
use std::cmp::Ordering::{self, Equal, Greater, Less};

#[derive(Default, Debug, Eq, PartialEq)]
pub struct Projection {
    pub skipped: u64,
    pub legacy: u64,
    pub clamped: u64,
    pub scheduled_skipped: u64,
    pub scheduled_clamped: u64,
}

/// An upper bound may equal 128. Keep it out of shift counts.
fn suffix(at: usize) -> u128 {
    u128::MAX.checked_shl(at as u32).unwrap_or(0)
}

/// The feasible gap interval [left, right] and candidate keys in
/// [left, right). A payment can leave the interval nonempty but its
/// owner set empty. The next call then needs only the right cut.
pub(super) struct Candidates {
    left: usize,
    right: usize,
    remaining: u128,
}

impl Candidates {
    pub(super) fn new(live: u128, left: usize, right: usize) -> Self {
        Self {
            left,
            right,
            remaining: live & suffix(left) & !suffix(right),
        }
    }

    pub(super) fn settled(&self) -> Option<usize> {
        (self.remaining == 0).then_some(self.right)
    }

    /// Return the paid rank on equality. On a forced branch no rank is
    /// loaded, and the returned index must not be used to move the tree.
    pub(super) fn compare<const TREE: bool>(
        &mut self,
        pivot: usize,
        extremes: (usize, usize),
        book: &mut Lookup,
        roster: Roster<'_>,
        id: u64,
    ) -> (usize, Ordering) {
        debug_assert!(self.remaining != 0);
        let (lo, hi) = extremes;
        let report = &mut book.projection;
        if pivot < self.left || pivot >= self.right {
            report.skipped += 1;
            report.legacy += u64::from(!TREE && pivot <= lo);
            report.scheduled_skipped += u64::from(TREE);
            return (pivot, if pivot < self.left { Greater } else { Less });
        }
        let first = self.remaining.trailing_zeros() as usize;
        let last = 127 - self.remaining.leading_zeros() as usize;
        let q = pivot.clamp(first, last);
        report.clamped += u64::from(q != pivot);
        report.scheduled_clamped += u64::from(TREE && q != pivot);
        let boundary = q == lo || q == hi;
        book.comparisons += u64::from(boundary);
        book.probes += u64::from(!boundary);
        let order = id.cmp(&roster.id(q));
        match order {
            Less => {
                self.right = q;
                self.remaining &= !suffix(q);
            }
            Greater => {
                self.left = q + 1;
                self.remaining &= suffix(self.left);
            }
            Equal => {}
        }
        (q, order)
    }
}
