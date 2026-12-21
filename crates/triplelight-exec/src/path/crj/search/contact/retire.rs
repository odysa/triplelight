//! Retire only after a full positive-length traversal. A reversed
//! arrival can credit an unopened future *position* only when its row
//! cursor exists. The prelude already settled all unstarted cursors.
use super::{
    Meter, Product, Searches, Space,
    exceptions::{Index, Value},
};
use std::fmt::Write;

#[derive(Default, Clone)]
struct Credit {
    mass: u64,
    pairs: u32,
}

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

impl Product<'_> {
    /// A positive on a closed column is credited exactly once. Earlier
    /// rows and the pivot already counted their own results. Unopened
    /// rows are accounted for by reverse_count before this pass.
    fn close_column(
        &mut self,
        walks: &Searches<'_>,
        i: usize,
        j: usize,
        ledger: &mut [Credit],
        space: &Space<'_>,
    ) -> Option<()> {
        let column = self.columns.keys[j];
        for s in walks.arrivals(Some(column), !self.reverse, space) {
            let Some(&k) = self.rows.rank.get(&s) else {
                continue;
            };
            if k <= i || walks.first_contact(s, self.reverse, space).is_none() {
                continue;
            }
            ledger[k].mass = ledger[k].mass.checked_add(self.columns.mass[j])?;
            ledger[k].pairs += 1;
            self.trial.retired.future += 1;
        }
        self.trial.retired.columns += 1;
        Some(())
    }

    /// An exhausted row is authoritative, including paid columns,
    /// prior singletons and all groups already processed on this row.
    fn close_row(
        &mut self,
        walks: &Searches<'_>,
        i: usize,
        prior: &Credit,
        space: &Space<'_>,
    ) -> Option<u64> {
        let mut mass = 0u64;
        let row = self.rows.keys[i];
        for t in walks.arrivals(Some(row), self.reverse, space) {
            if let Some(&j) = self.columns.rank.get(&t) {
                mass = mass.checked_add(self.columns.mass[j])?;
                self.trial.retired.forward += 1;
            }
        }
        self.trial.retired.rows += 1;
        self.trial.retired.replaced += u64::from(prior.pairs);
        Some(mass)
    }

    pub(super) fn retire(
        &mut self,
        index: Index,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let (rows, columns) = (self.rows, self.columns);
        let mut active = index.activate(space)?;
        let mut ledger = Vec::new();
        ledger.try_reserve_exact(rows.keys.len()).ok()?;
        while ledger.len() < rows.keys.len() {
            space.check();
            ledger.resize(
                (ledger.len() + 4096).min(rows.keys.len()),
                Credit::default(),
            );
        }
        let mut sum = self.reverse_count(walks, space)?;
        for (i, &s) in rows.keys.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let Some(Some(first)) = walks.first_contact(s, self.reverse, space) else {
                continue;
            };
            let mass = active.row(s, first, columns.mass, ledger[i].mass, |j| {
                if columns.keys[j] == first {
                    return Some((Value::Cell(columns.mass[j]), false));
                }
                let answer = self.visit(walks, i, j, calls, meter, space)?;
                let (a, b) = self.pair(i, j);
                let (f, r) = walks.exhausted(a, b);
                let (row, column) = if self.reverse { (r, f) } else { (f, r) };
                if answer == 0 {
                    debug_assert!(row || column);
                    self.trial.retired.negatives += 1;
                }
                if column {
                    self.close_column(walks, i, j, &mut ledger, space)?;
                }
                let value = if row {
                    Value::Row(self.close_row(walks, i, &ledger[i], space)?)
                } else {
                    Value::Cell(answer)
                };
                Some((value, column))
            })?;
            sum = sum.checked_add(rows.mass[i].checked_mul(mass)?)?;
        }
        Some(sum)
    }
}
