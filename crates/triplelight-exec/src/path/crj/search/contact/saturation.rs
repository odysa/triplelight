//! Saturation only uses positive arrivals on a private reverse tape.
//! The last missing index is an upper bound on a column's unproven
//! suffix. Future rows below the completed suffix still need a proof.
//! A successful decrement consumes a distinct (column, arrival). At
//! most one unsuccessful lookup is made per explicit visit.
use super::{Product, Searches, Shore, Space, TermId};
use std::fmt::Write;
use std::ops::Range;

#[derive(Default)]
pub(super) struct Suffix {
    last: Vec<u32>,
    hits: u64,
    misses: u64,
    columns: u64,
    declined: bool,
}

impl Searches<'_> {
    fn missing_end(
        &self,
        reverse: bool,
        column: TermId,
        rows: Shore<'_>,
        mut due: Range<usize>,
        space: &Space<'_>,
    ) -> Option<usize> {
        let side = self.side(reverse);
        let id = side.lookup(column)?;
        while due.end > due.start {
            if due.end.is_multiple_of(4096) {
                space.check()
            }
            if !side.has(id, rows.key(due.end - 1)) {
                break;
            }
            due.end -= 1;
        }
        Some(due.end)
    }
}

impl Suffix {
    pub(super) fn prepare(&mut self, n: usize, m: usize, space: &mut Space<'_>) {
        let Ok(m) = u32::try_from(m) else {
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
        while self.last.len() < n {
            space.check();
            self.last.resize((self.last.len() + 4096).min(n), m);
        }
    }

    pub(super) fn record(&self, out: &mut String) {
        let bytes = size_of_val(self.last.as_slice());
        write!(out,r#","saturation_bytes":{bytes},"saturation_declined":{},"saturation_columns":{},"saturation_hits":{},"saturation_misses":{}"#,self.declined,self.columns,self.hits,self.misses).unwrap();
    }
}

impl Product<'_> {
    /// Even a non-exhausted column may retire if it has already
    /// discovered every remaining row ID. The normal column ledger
    /// handles skipped rows and whole-row replacement exactly once.
    pub(super) fn saturated(
        &mut self,
        walks: &Searches<'_>,
        from: usize,
        j: usize,
        space: &Space<'_>,
    ) -> Option<bool> {
        let coverage = &mut self.trial.suffix;
        if from == self.rows.len() || coverage.declined {
            return Some(false);
        }
        let last = &mut coverage.last[j];
        let missing = walks.missing_end(
            !self.reverse,
            self.columns.key(j),
            self.rows,
            from..*last as usize,
            space,
        )?;
        coverage.hits += (*last as usize - missing) as u64;
        *last = missing as u32;
        if missing <= from {
            coverage.columns += 1;
        } else {
            coverage.misses += 1;
        }
        Some(missing <= from)
    }
}
