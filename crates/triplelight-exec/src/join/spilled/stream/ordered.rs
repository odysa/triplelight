//! Separate tags keep the payload vector in its final representation.
//! Sorting tags and then permuting the rows needs no second row array.
use super::charge;
use crate::{MemoryBudget, Reservation, Row, limits::over_budget, model::TermId};

type Tag = (u64, u64, usize);

pub(super) struct Ordered<'a> {
    rows: Vec<Row>,
    tags: Vec<Tag>,
    held: Reservation<'a>,
    budget: &'a MemoryBudget,
}

impl<'a> Ordered<'a> {
    pub(super) fn new(budget: &'a MemoryBudget) -> Self {
        Self {
            rows: Vec::new(),
            tags: Vec::new(),
            held: charge(budget, 0),
            budget,
        }
    }

    fn grow(&mut self, width: usize) {
        let old = self.rows.len();
        let headers = (size_of::<Row>() + size_of::<Tag>()) as u128;
        let per = headers + width as u128 * size_of::<TermId>() as u128;
        // Count both array allocations during growth. The IDs themselves
        // stay in place. Under pressure grow only as far as the cap allows.
        let overlap = charge(self.budget, old as u128 * headers);
        let room = self.budget.available() as u128 / per;
        let add = (old.max(1) as u128).min(room.max(1)) as usize;
        let bytes = super::checked_bytes(self.budget, (old as u128 + add as u128) * per);
        self.held
            .try_resize(bytes)
            .unwrap_or_else(|e| over_budget(e));
        self.rows
            .try_reserve_exact(add)
            .unwrap_or_else(|_| self.budget.oversized_workspace());
        self.tags
            .try_reserve_exact(add)
            .unwrap_or_else(|_| self.budget.oversized_workspace());
        drop(overlap);
    }

    /// The caller holds the charge for one transient merged row.
    pub(super) fn push(&mut self, left: u64, right: u64, row: Row) {
        if self.rows.len() == self.rows.capacity() || self.tags.len() == self.tags.capacity() {
            self.grow(row.len());
        }
        self.tags.push((left, right, self.rows.len()));
        self.rows.push(row);
    }

    pub(super) fn finish(mut self, check: impl Fn()) -> Vec<Row> {
        let mut ticks = 0usize;
        let mut poll = || {
            if ticks.is_multiple_of(4096) {
                check()
            }
            ticks = ticks.wrapping_add(1);
        };
        self.tags.sort_unstable_by(|a, b| {
            poll();
            a.cmp(b)
        });
        // Each destination stores its source index. Traverse each cycle
        // once, moving the first payload around until it reaches its slot.
        for root in 0..self.tags.len() {
            let mut i = root;
            loop {
                poll();
                let source = std::mem::replace(&mut self.tags[i].2, i);
                if source == root {
                    break;
                }
                self.rows.swap(i, source);
                i = source;
            }
        }
        check();
        self.rows
    }
}
