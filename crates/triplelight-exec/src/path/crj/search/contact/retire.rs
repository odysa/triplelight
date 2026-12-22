//! Retire a column when its tape settles every future row. A reversed
//! arrival can credit an unopened future *position* only when its row
//! cursor exists. The prelude already settled all unstarted cursors.
use super::{
    Meter, Product, Searches, Space,
    exceptions::{Active, Value},
    ledger::{Coverage, Discharge},
};
use std::fmt::Write;

pub(super) use super::ledger::Credit;

#[derive(Default)]
pub(super) struct Totals {
    rows: u64,
    columns: u64,
    future: u64,
    replaced: u64,
    forward: u64,
    negatives: u64,
}

impl Totals {
    fn column(&mut self, prepaid: u64) {
        self.columns += 1;
        self.future += prepaid;
    }

    /// Confirm a previously suspended positive obligation.
    fn ratify(&mut self) {
        self.future += 1;
    }

    fn row(&mut self, prior: &Credit, count: u64) {
        self.rows += 1;
        self.forward += count;
        self.replaced += prior.pairs();
    }

    pub(super) fn negative(&mut self) {
        self.negatives += 1;
    }

    pub(super) fn record(&self, s: &mut String) {
        write!(
            s,
            r#","contact_closed_rows":{},"contact_closed_columns":{},"contact_negative_pairs":{}"#,
            self.rows, self.columns, self.negatives
        )
        .unwrap();
        write!(
            s,
            r#","contact_future_pairs":{},"contact_replaced_pairs":{},"contact_forward_pairs":{}"#,
            self.future, self.replaced, self.forward
        )
        .unwrap();
    }
}

pub(super) fn extra(rows: usize, labels: usize) -> u64 {
    (rows * size_of::<Credit>() + (labels + 1) * size_of::<u32>()) as u64
}

/// The frozen prefix and every future credit cross the boundary
/// together. The first unfinished row is always a complete row cut.
pub(super) struct Progress {
    ledger: Vec<Credit>,
    sum: u64,
    next: usize,
}

impl Progress {
    pub(super) fn resume(self) -> (Vec<Credit>, u64, usize) {
        (self.ledger, self.sum, self.next)
    }
}

pub(super) enum Linked {
    Complete(u64),
    Boundary { live: usize, progress: Progress },
}

fn credits(rows: usize, space: &Space<'_>) -> Option<Vec<Credit>> {
    let mut ledger = Vec::new();
    ledger.try_reserve_exact(rows).ok()?;
    while ledger.len() < rows {
        space.check();
        ledger.resize((ledger.len() + 4096).min(rows), Credit::default());
    }
    Some(ledger)
}

impl Product<'_> {
    /// A positive on a closed column is credited exactly once. Earlier
    /// rows and the pivot already counted their own results. Unopened
    /// rows are accounted for by reverse_count before this pass.
    pub(super) fn close_column(
        &mut self,
        walks: &Searches<'_>,
        from: usize,
        j: usize,
        ledger: &mut [Credit],
        space: &Space<'_>,
    ) -> Option<()> {
        let mut prepaid = 0;
        let column = self.columns.key(j);
        for s in walks.arrivals(Some(column), !self.reverse, space) {
            let Some(k) = self.rows.position(s) else {
                continue;
            };
            if k < from || !self.trial.window.opened(k, s, self.reverse, walks, space) {
                continue;
            }
            self.trial
                .suffix
                .deposit(&mut ledger[k], self.columns.weight(j))?;
            prepaid += 1;
        }
        self.trial.history.close(j);
        self.trial.retired.column(prepaid);
        Some(())
    }

    /// An exhausted row is authoritative, including paid columns,
    /// prior singletons and all groups already processed on this row.
    pub(super) fn close_row(
        &mut self,
        walks: &Searches<'_>,
        i: usize,
        prior: &Credit,
        space: &Space<'_>,
    ) -> Option<u64> {
        let mut mass = 0u64;
        let mut count = 0;
        let row = self.rows.key(i);
        for t in walks.arrivals(Some(row), self.reverse, space) {
            if let Some(j) = self.columns.position(t) {
                mass = mass.checked_add(self.columns.weight(j))?;
                count += 1;
            }
        }
        self.trial.retired.row(prior, count);
        Some(mass)
    }

    pub(super) fn account(&mut self, walks: &Searches<'_>, space: &Space<'_>) -> Option<Progress> {
        Some(Progress {
            ledger: credits(self.rows.len(), space)?,
            sum: self.reverse_count(walks, space)?,
            next: 0,
        })
    }

    /// Only this layer decides when an unlinked column's tape
    /// can be released and who now owns any remaining credit.
    fn finish_deadline(
        &mut self,
        walks: &mut Searches<'_>,
        j: usize,
        ledger: &mut [Credit],
        advanced: Option<bool>,
        space: &Space<'_>,
    ) -> Option<()> {
        match self.discharge(walks, j, ledger, advanced)? {
            Discharge::Retain => return Some(()),
            Discharge::Prepay => self.trial.retired.ratify(),
            Discharge::Release => {}
        }
        walks.release_column(
            !self.reverse,
            self.columns.key(j),
            true,
            &mut self.trial.reclamation,
            space,
        )
    }

    /// If a suspended key never needs a visit because its row has
    /// exhausted, the exact answer still replaces every earlier credit.
    /// A later obligation keeps its tape. No cursor advances here.
    fn replace_row(
        &mut self,
        walks: &mut Searches<'_>,
        i: usize,
        prior: &Credit,
        ledger: &mut [Credit],
        space: &Space<'_>,
    ) -> Option<u64> {
        if self.plan.parking() {
            let mut skipped = 0usize;
            while let Some(j) = self.trial.suffix.superseded(ledger) {
                skipped += 1;
                if skipped.is_multiple_of(4096) {
                    space.check();
                }
                self.finish_deadline(walks, j, ledger, None, space)?;
            }
        }
        self.close_row(walks, i, prior, space)
    }

    /// The linked worker owns no knowledge of another representation.
    /// It may yield at most once, just after a fully settled row.
    pub(super) fn linked(
        &mut self,
        active: &mut Active,
        progress: Progress,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Linked> {
        let (rows, columns) = (self.rows, self.columns);
        let (mut ledger, mut sum, next) = progress.resume();
        if self.plan.suffix() {
            debug_assert_eq!(next, 0);
            self.trial.suffix.prepare(
                self.plan,
                columns.len(),
                &mut ledger,
                &self.trial.window,
                space,
            );
        }
        for (i, s) in rows.entries().skip(next) {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let Some(first) = self.trial.window.begin(i, s, self.reverse, walks, space)? else {
                continue;
            };
            let prior = if self.plan.grouped_suffix() {
                self.trial
                    .suffix
                    .enter(self.plan, i, &mut ledger, columns, space)?
            } else {
                ledger[i].clone()
            };
            let mass = active.row(s, first, columns, prior.mass(), |at| {
                // Merge due exceptions into the surviving ordered stream.
                // None is the boundary after the last active position.
                let mut extra = 0u64;
                if self.plan.parking() {
                    while let Some(j) = self.trial.suffix.before(at, &ledger) {
                        let prior_events =
                            (self.plan == super::Plan::Twin).then(|| meter.contact_work()[0]);
                        let answer = self.visit(walks, i, j, calls, meter, space)?;
                        let (a, b) = self.pair(i, j);
                        let (f, r) = walks.exhausted(a, b);
                        let (row, column) = if self.reverse { (r, f) } else { (f, r) };
                        self.trial.suffix.settled(answer != 0);
                        if answer == 0 {
                            self.trial.retired.negative();
                        }
                        let advanced = prior_events
                            .filter(|&before| meter.contact_work()[0] > before)
                            .map(|_| column);
                        self.finish_deadline(walks, j, &mut ledger, advanced, space)?;
                        if row {
                            let exact = self.replace_row(walks, i, &prior, &mut ledger, space)?;
                            return Some((Value::Row(exact), false));
                        }
                        extra = extra.checked_add(answer)?;
                    }
                }
                let Some((group, j)) = at else {
                    return Some((Value::Cell(extra), false));
                };
                if columns.key(j) == first {
                    return Some((Value::Cell(extra.checked_add(columns.weight(j))?), false));
                }
                let before = meter.contact_work()[0];
                let answer = self.visit(walks, i, j, calls, meter, space)?;
                if answer != 0 && self.trial.history.tracking() {
                    self.trial.history.nominate(
                        (s, first),
                        (j, columns.key(j)),
                        meter.contact_work()[0] > before,
                        walks,
                        space,
                    )?;
                }
                let (a, b) = self.pair(i, j);
                let (f, r) = walks.exhausted(a, b);
                let (row, column) = if self.reverse { (r, f) } else { (f, r) };
                if answer == 0 {
                    debug_assert!(row || column);
                    self.trial.retired.negative();
                }
                let coverage = if !column && self.plan.suffix() {
                    self.saturated(
                        walks,
                        i + 1,
                        (group, j),
                        &mut ledger,
                        meter.contact_work()[0] > before,
                        space,
                    )?
                } else {
                    Coverage::Open
                };
                let debts = match coverage {
                    Coverage::Parked(count) => count,
                    _ => 0,
                };
                let parked = debts != 0;
                let saturated = coverage == Coverage::Complete;
                let closed = column || parked || saturated;
                if closed {
                    if !column && self.plan.grouped_suffix() {
                        let due = self.trial.suffix.prepay(columns.weight(j), debts)?;
                        self.trial.retired.column(due);
                    } else {
                        self.close_column(walks, i + 1, j, &mut ledger, space)?;
                    }
                    if self.plan.collects() && !parked {
                        walks.release_column(
                            !self.reverse,
                            columns.key(j),
                            saturated,
                            &mut self.trial.reclamation,
                            space,
                        )?;
                    }
                }
                let value = if row {
                    Value::Row(self.replace_row(walks, i, &prior, &mut ledger, space)?)
                } else {
                    Value::Cell(extra.checked_add(answer)?)
                };
                Some((value, closed))
            })?;
            sum = sum.checked_add(rows.contribution(i, mass)?)?;
            if self.trial.guard.watching()
                && let Some(live) = self.trial.guard.consider(
                    rows.len(),
                    i + 1,
                    self.trial.retired.columns,
                    *calls,
                    meter.contact_work()[0],
                )
            {
                return Some(Linked::Boundary {
                    live,
                    progress: Progress {
                        ledger,
                        sum,
                        next: i + 1,
                    },
                });
            }
            if !self.trial.guard.watching() {
                self.trial.history.release(space)
            }
        }
        if self.plan.parking() {
            self.trial.suffix.finish()?;
        }
        Some(Linked::Complete(sum))
    }
}
