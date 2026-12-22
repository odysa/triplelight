//! A column may settle its unserved suffix by reaching individual
//! source IDs or by witnessing first edges shared across many rows.
//! Each column remembers where its previous proof first fell short.
use super::{
    Plan, Product, Searches, Shore, Space, TermId,
    ledger::{Coverage, Credit, Discharge, Order, Parking, Position, Review},
    window::Frozen,
};
use std::fmt::Write;

#[derive(Default)]
pub(super) struct Suffix {
    last: Vec<u32>,
    parking: Parking,
    hits: u64,
    misses: u64,
    columns: u64,
    declined: bool,
    groups: Option<Groups>,
}

/// A column covers all still active rows once the scan passes
/// the final open first-label group. Closed columns contribute their
/// combined weight to each subsequent active row. They need no replay
/// of reverse arrivals and cannot enter any active group again.
#[derive(Default)]
struct Groups {
    opened: usize,
    remaining: usize,
    labels: u64,
    expired: u64,
    future: u64,
    closed: Credit,
}

impl Groups {
    fn record(&self, out: &mut String) {
        write!(
            out,
            r#","saturation_opened":{},"saturation_labels":{},"saturation_expired":{},"saturation_prepaid":{}"#,
            self.opened, self.labels, self.expired, self.future
        )
        .unwrap();
    }
}

struct Pending<'a> {
    ledger: &'a [Credit],
    opening: &'a Frozen,
    from: usize,
    plan: Plan,
    at: Position,
    advanced: bool,
    column: TermId,
}

impl Searches<'_> {
    /// Bind one tape without exposing its directory or cursor ID.
    /// Both suffix checks use positive arrivals only.
    fn membership(&self, reverse: bool, column: TermId) -> Option<impl Fn(TermId) -> bool + '_> {
        let side = self.side(reverse);
        let id = side.lookup(column)?;
        Some(move |v| side.has(id, v))
    }
}

impl Pending<'_> {
    /// A false result leaves the first unresolved ordinal in place.
    /// The next check can resume there since discoveries only grow
    /// and deadlines only advance. An expired group head also bounds
    /// every later row, while an expired interior skips just its group.
    fn cover(
        &self,
        groups: &mut Groups,
        next: &mut u32,
        parking: &mut Parking,
        has: impl Fn(TermId) -> bool,
        rows: Shore<'_>,
        space: &Space<'_>,
    ) -> (bool, u64) {
        let order = Order::new(self.ledger, groups.opened);
        if self.plan.parking() {
            parking.resume(self.at.1, next, &self.ledger[self.at.1]);
            parking.reconsider(&order, self.from, self.advanced, |i| {
                self.opening.connects(i, self.column, &has) || has(rows.key(i))
            });
        }
        let mut at = *next as usize;
        let mut direct = 0;
        let mut steps = 0usize;
        while at < groups.opened {
            steps += 1;
            if steps.is_multiple_of(4096) {
                space.check();
            }
            let i = order.row(at);
            if i < self.from {
                if order.head(at) {
                    at = groups.opened;
                    break;
                }
                groups.expired += 1;
                at = order.next_group(at);
            } else if self.plan != Plan::Points && self.opening.connects(i, self.column, &has) {
                groups.labels += 1;
                at = order.next_group(at);
            } else if self.plan != Plan::Labels && has(rows.key(i)) {
                direct += 1;
                at += 1;
            } else if self.plan.parking() && parking.skip_first(at) {
                at += 1;
            } else {
                break;
            }
        }
        *next = at as u32;
        (at == groups.opened, direct)
    }

    fn direct(
        &self,
        next: &mut u32,
        rows: Shore<'_>,
        has: impl Fn(TermId) -> bool,
        space: &Space<'_>,
    ) -> (bool, u64) {
        let start = *next;
        while *next as usize > self.from {
            if next.is_multiple_of(4096) {
                space.check()
            }
            if !has(rows.key(*next as usize - 1)) {
                break;
            }
            *next -= 1;
        }
        (*next as usize <= self.from, u64::from(start - *next))
    }
}

impl Suffix {
    pub(super) fn prepare(
        &mut self,
        plan: Plan,
        n: usize,
        ledger: &mut [Credit],
        opening: &Frozen,
        space: &mut Space<'_>,
    ) {
        let Ok(m) = u32::try_from(ledger.len()) else {
            self.declined = true;
            return;
        };
        let bytes = (n * size_of::<u32>()) as u64;
        if space.input(bytes).is_none() {
            self.declined = true;
            return;
        }
        if self.last.try_reserve_exact(n).is_err() {
            space.release(std::mem::take(&mut self.last), bytes);
            self.declined = true;
            return;
        }
        let start = if plan.grouped_suffix() {
            let Some(opened) = opening.arrange(ledger, space) else {
                space.release(std::mem::take(&mut self.last), bytes);
                self.declined = true;
                return;
            };
            if plan.parking() {
                self.parking.prepare_for(opened, n, plan, space);
            }
            self.groups = Some(Groups {
                opened,
                remaining: opened,
                ..Groups::default()
            });
            0
        } else {
            m
        };
        while self.last.len() < n {
            space.check();
            self.last.resize((self.last.len() + 4096).min(n), start);
        }
    }

    /// Call after resume and before the first visit, so columns
    /// settled in this row can only pay later rows.
    pub(super) fn enter(
        &mut self,
        plan: Plan,
        i: usize,
        ledger: &mut [Credit],
        columns: Shore<'_>,
        space: &Space<'_>,
    ) -> Option<Credit> {
        if let Some(groups) = &mut self.groups {
            groups.remaining = groups.remaining.checked_sub(1)?;
            if plan.parking() {
                return self.parking.enter(
                    i,
                    ledger,
                    columns,
                    &mut self.last,
                    &groups.closed,
                    space,
                );
            }
            ledger[i].merge(&groups.closed)?;
        }
        Some(ledger[i].clone())
    }

    pub(super) fn deposit(&mut self, row: &mut Credit, weight: u64) -> Option<()> {
        self.parking.deposit(row, weight)
    }

    pub(super) fn before(&mut self, stop: Option<Position>, ledger: &[Credit]) -> Option<usize> {
        self.parking.before(stop, &self.last, ledger)
    }

    pub(super) fn superseded(&mut self, ledger: &[Credit]) -> Option<usize> {
        self.parking.superseded(&self.last, ledger)
    }

    pub(super) fn settled(&mut self, yes: bool) {
        self.parking.settled(yes);
    }

    pub(super) fn finish(&self) -> Option<()> {
        self.parking.finish()
    }

    pub(super) fn prepay(&mut self, weight: u64, debts: usize) -> Option<u64> {
        let groups = self.groups.as_mut()?;
        let count = groups.remaining.checked_sub(debts)? as u64;
        if count > 0 {
            groups.closed.add(weight)?;
            groups.future += count;
        }
        Some(count)
    }

    pub(super) fn record(&self, out: &mut String, plan: Plan) {
        if plan.grouped_suffix() {
            self.groups
                .as_ref()
                .unwrap_or(&Groups::default())
                .record(out);
        }
        if plan.parking() {
            self.parking.record(out, plan);
        }
        let bytes = size_of_val(self.last.as_slice());
        write!(out,r#","saturation_bytes":{bytes},"saturation_declined":{},"saturation_columns":{},"saturation_hits":{},"saturation_misses":{}"#,self.declined,self.columns,self.hits,self.misses).unwrap();
    }
}

impl Product<'_> {
    /// An unlinked column belongs solely to its due jobs. Only the
    /// first job can advance it before the second row opens. Refresh
    /// then, or requeue unchanged if no payment occurred. The second
    /// credit is already in the global sum, never add its mass twice.
    pub(super) fn discharge(
        &mut self,
        walks: &Searches<'_>,
        j: usize,
        ledger: &mut [Credit],
        advanced: Option<bool>,
    ) -> Option<Discharge> {
        let target = self.columns.key(j);
        let suffix = &mut self.trial.suffix;
        let result = suffix.parking.discharge(j, &mut suffix.last, ledger, |i| {
            let Some(exhausted) = advanced else {
                return Some(Review::Unchanged);
            };
            let has = walks.membership(!self.reverse, target)?;
            Some(if self.trial.window.connects(i, target, &has) {
                Review::Label
            } else if has(self.rows.key(i)) {
                Review::Direct
            } else if exhausted {
                Review::Negative
            } else {
                Review::Unresolved
            })
        })?;
        if let Discharge::Prepay = result {
            suffix.groups.as_mut()?.future += 1;
        }
        Some(result)
    }

    /// A non-exhausted column can retire on direct evidence alone,
    /// or on grouped evidence for every remaining open row.
    pub(super) fn saturated(
        &mut self,
        walks: &Searches<'_>,
        from: usize,
        at: Position,
        ledger: &mut [Credit],
        advanced: bool,
        space: &Space<'_>,
    ) -> Option<Coverage> {
        let (_, j) = at;
        let coverage = &mut self.trial.suffix;
        if from == self.rows.len() || coverage.declined {
            return Some(Coverage::Open);
        }
        let last = &mut coverage.last[j];
        let column = self.columns.key(j);
        let has = walks.membership(!self.reverse, column)?;
        let pending = Pending {
            ledger,
            opening: &self.trial.window,
            from,
            plan: self.plan,
            at,
            advanced,
            column,
        };
        let (done, hits) = if let Some(groups) = &mut coverage.groups {
            pending.cover(groups, last, &mut coverage.parking, has, self.rows, space)
        } else {
            pending.direct(last, self.rows, has, space)
        };
        coverage.hits += hits;
        let result = if self.plan.parking() {
            coverage
                .parking
                .settle(at, coverage.groups.as_ref()?.remaining, done, last, ledger)
        } else if done {
            Coverage::Complete
        } else {
            Coverage::Open
        };
        match result {
            Coverage::Open => coverage.misses += 1,
            Coverage::Complete => coverage.columns += 1,
            Coverage::Parked(_) => (),
        }
        Some(result)
    }
}
