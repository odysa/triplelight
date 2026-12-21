//! A single run probed in left-input order needs no tags. Otherwise
//! restore order by sorting tags and permuting row headers in place.
mod staged;
use super::charge;
use crate::{MemoryBudget, Reservation, Row, limits::over_budget, model::TermId};

type Tag = (u64, u64, usize);

enum Order {
    Direct { maximum: u128 },
    Tagged(Vec<Tag>),
}

pub(super) struct Ordered<'a> {
    rows: Vec<Row>,
    order: Order,
    slots: usize,
    future: staged::Future,
    held: Reservation<'a>,
    budget: &'a MemoryBudget,
}

impl<'a> Ordered<'a> {
    pub(super) fn new(budget: &'a MemoryBudget, bound: Option<u128>) -> Self {
        let order = match bound {
            Some(maximum) => Order::Direct { maximum },
            None => Order::Tagged(Vec::new()),
        };
        Self {
            rows: Vec::new(),
            order,
            slots: 0,
            future: staged::Future::Keep,
            held: charge(budget, 0),
            budget,
        }
    }

    /// Called before charging this pair's index, while only the prior
    /// output, fixed run metadata and outer reservations are live.
    pub(super) fn begin_pair(
        &mut self,
        width: usize,
        current: (u64, u64, Option<u64>),
        remaining: impl Iterator<Item = (u64, Option<u64>)>,
        check: &impl Fn(),
    ) -> Option<(usize, usize, u8, u128)> {
        if !matches!(self.order, Order::Tagged(_)) {
            return None;
        }
        self.future = staged::Future::plan(self.budget, self.held.bytes(), width, remaining);
        if self.budget.spill_growth().replaces_headers()
            && matches!(self.future, staged::Future::Last)
            && self.slots > 0
        {
            if let Some((weight, price, keep)) = staged::contract::trial(
                self.budget,
                self.held.bytes(),
                self.rows.len(),
                self.slots,
                width,
                current,
            ) {
                return Some((self.rows.len(), keep, weight, price));
            }
            self.replace(width, current, 0, check);
        }
        None
    }

    /// The original budget may have changed while the reader was
    /// alive. Compute the installable path from current reservations.
    pub(super) fn replace(
        &mut self,
        width: usize,
        current: (u64, u64, Option<u64>),
        covered: usize,
        check: &impl Fn(),
    ) {
        let Order::Tagged(tags) = &mut self.order else {
            unreachable!("only tagged outputs plan replacements")
        };
        self.slots = staged::contract::apply(
            self.budget,
            &mut self.held,
            (&mut self.rows, tags),
            self.slots,
            width,
            current,
            covered,
            check,
        );
    }

    /// The charge and both capacities stay live. Drop only the
    /// private rows appended during this pass.
    pub(super) fn rollback(&mut self, mark: usize, check: &impl Fn()) -> usize {
        let Order::Tagged(tags) = &mut self.order else {
            unreachable!("only tagged outputs start a trial")
        };
        debug_assert!(mark <= self.rows.len() && self.rows.len() <= self.slots);
        let discarded = self.rows.len() - mark;
        while self.rows.len() - mark > 4096 {
            self.rows.truncate(self.rows.len() - 4096);
            check();
        }
        self.rows.truncate(mark);
        tags.truncate(mark);
        discarded
    }

    fn grow(&mut self, width: usize, margin: Option<u64>) {
        if self.budget.spill_growth() != crate::limits::SpillGrowth::Together
            && let Order::Tagged(tags) = &mut self.order
        {
            self.slots = staged::grow(
                self.budget,
                &mut self.held,
                &mut self.rows,
                tags,
                width,
                margin,
                self.future,
            );
            return;
        }
        let old = self.slots as u128;
        let (maximum, tag) = match self.order {
            Order::Direct { maximum } => (maximum, 0),
            Order::Tagged(_) => (u128::MAX, size_of::<Tag>() as u128),
        };
        let headers = size_of::<Row>() as u128 + tag;
        let per = headers + width as u128 * size_of::<TermId>() as u128;
        // The ID payloads stay in place. Old and new header arrays can
        // coexist during a resize. Double unless the cap forces less.
        let overlap = charge(self.budget, old * headers);
        let free = self.budget.available() as u128;
        // A larger capacity can consume the next partition's index
        // budget. When another pair follows, copy the flat plan's exact
        // growth step if it could still append. Only spend the savings
        // once that plan would have refused this required output.
        let baseline = free.saturating_sub(margin.unwrap_or(0) as u128) / per;
        let room = if baseline == 0 { free / per } else { baseline };
        let remaining = maximum
            .checked_sub(old)
            .filter(|x| *x > 0)
            .unwrap_or_else(|| self.budget.oversized_workspace());
        let mut add = old.max(1).min(room.max(1)).min(remaining);
        // All possible results still fit now, but after doubling the
        // old header array would be too large to grow to that bound.
        // Reserve the bound while this is still possible.
        if remaining <= room && remaining * per + add * headers > free {
            add = remaining;
        }
        let bytes = super::checked_bytes(self.budget, (old + add) * per);
        self.held
            .try_resize(bytes)
            .unwrap_or_else(|e| over_budget(e));
        self.rows
            .try_reserve_exact(add as usize)
            .unwrap_or_else(|_| self.budget.oversized_workspace());
        if let Order::Tagged(tags) = &mut self.order {
            tags.try_reserve_exact(add as usize)
                .unwrap_or_else(|_| self.budget.oversized_workspace());
        }
        self.slots += add as usize;
        drop(overlap);
    }

    /// Stop on the first compatible overflow. A rejected row is only
    /// the transient candidate already paid for by the reader.
    pub(super) fn append<const TRIAL: bool>(
        &mut self,
        left: u64,
        right: u64,
        row: Row,
        margin: Option<u64>,
        replay: Option<&crate::limits::spill::Replay<'_>>,
    ) -> bool {
        if let Some(replay) = replay
            && !replay
                .deliver(left, right)
                .unwrap_or_else(|e| crate::storage_failure(e))
        {
            return true;
        }
        if TRIAL && self.rows.len() == self.slots {
            return false;
        }
        self.push(left, right, row, margin);
        true
    }

    /// The caller holds the charge for one transient merged row.
    pub(super) fn push(&mut self, left: u64, right: u64, row: Row, margin: Option<u64>) {
        if self.rows.len() == self.slots {
            self.grow(row.len(), margin);
        }
        if let Order::Tagged(tags) = &mut self.order {
            tags.push((left, right, self.rows.len()));
        }
        self.rows.push(row);
    }

    pub(super) fn finish(mut self, check: impl Fn()) -> Vec<Row> {
        check();
        let Order::Tagged(mut tags) = self.order else {
            return self.rows;
        };
        let mut ticks = 0usize;
        let mut poll = || {
            if ticks.is_multiple_of(4096) {
                check()
            }
            ticks = ticks.wrapping_add(1);
        };
        tags.sort_unstable_by(|a, b| {
            poll();
            a.cmp(b)
        });
        // Each destination stores its source index. Traverse each cycle
        // once, moving the first payload around until it reaches its slot.
        for root in 0..tags.len() {
            let mut i = root;
            loop {
                poll();
                let source = std::mem::replace(&mut tags[i].2, i);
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
