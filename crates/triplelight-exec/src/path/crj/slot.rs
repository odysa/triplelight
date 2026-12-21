//! Reversible ordinal replay. A demand directory already stores the
//! original pair for each ordinal. Lend one bound endpoint slot to its
//! ordinal until the batch either commits or has to restore the input.
use super::{Meter, Mode, Row, Searches, Space, Table, TermId, Verdict};
use std::ops::Range;

/// The mapped range is always contiguous, even during stable compaction.
/// It contains only ordinals of permanent records in the append-only table.
/// A directory resize can fail, but restoration never needs the hash slots.
pub(super) struct Loan<'a> {
    rows: &'a mut Vec<Row>,
    source: usize,
    pending: Range<usize>,
    table: &'a mut Table<Verdict>,
}

impl<'a> Loan<'a> {
    pub(super) fn group(
        rows: &'a mut Vec<Row>,
        (source, target): (usize, usize),
        table: &'a mut Table<Verdict>,
        space: &mut Space<'_>,
    ) -> Option<Self> {
        let mut loan = Self {
            rows,
            source,
            pending: 0..0,
            table,
        };
        for (i, row) in loan.rows.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let pair = (row[source], row[target]);
            let id = loan.table.register(pair, space)?;
            row[source] = TermId(u64::from(id));
            loan.pending.end += 1;
        }
        Some(loan)
    }

    pub(super) fn finish(
        self,
        searches: &mut Searches<'_>,
        mode: Mode,
        meter: &mut Meter,
        space: &mut Space<'_>,
        mask: bool,
    ) -> Option<()> {
        let started = meter.begin();
        let result = searches.schedule(self.table, mode, meter, space);
        meter.end(started);
        result?;
        let started = meter.begin();
        let accept = if mask {
            Some(self.table.accepted(space)?)
        } else {
            // An unfinished verdict must fail before any row can be moved.
            for i in 0..self.table.len() {
                if i.is_multiple_of(4096) {
                    space.check()
                }
                self.table.answer(i as u32)?;
            }
            None
        };
        meter.replayed(started);
        self.retain(accept.as_deref(), space);
        Some(())
    }

    /// All proofs and allocations are complete. No refusal is possible
    /// from this point. At visit i the kept prefix is in order, followed
    /// by rejected rows still in ordinal form, then the unread suffix.
    /// Swapping over the first rejection never crosses an unread binding.
    fn retain(mut self, accept: Option<&[u64]>, space: &Space<'_>) {
        for i in 0..self.pending.end {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let id = self.rows[i][self.source].0 as u32;
            let yes = match accept {
                None => self.table.answer(id).expect("validated batch"),
                Some(bits) => bits[id as usize / 64] & (1 << (id % 64)) != 0,
            };
            if yes {
                let keep = self.pending.start;
                self.rows.swap(i, keep);
                self.rows[keep][self.source] = self.table.demand(id).0;
                self.pending.start += 1;
            }
        }
        // Only negative rows still hold ordinals. Drop them together
        // without fetching the original source of each rejected row.
        self.rows.truncate(self.pending.start);
        self.pending.end = self.pending.start;
        space.check();
    }
}

impl Drop for Loan<'_> {
    fn drop(&mut self) {
        // No allocation, cancellation point, hash lookup or second search.
        // Every refusal restores the original order and values. A query
        // cancellation after commit aborts the query, with no leaked codes.
        for row in &mut self.rows[self.pending.clone()] {
            let id = row[self.source].0 as u32;
            row[self.source] = self.table.demand(id).0;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Interrupt, MemoryBudget};

    fn bindings() -> Vec<Row> {
        (0..300)
            .flat_map(|n| [n, n, 0])
            .enumerate()
            .map(|(i, n)| vec![TermId(i as u64), TermId(n + 1), TermId(u64::MAX - n)])
            .collect()
    }

    #[test]
    fn interrupted_directory_growth_rolls_back_without_hashing_the_original_rows() {
        let input = bindings();
        // Cross both record and hash directory growth boundaries. Each
        // refusal may have replaced a different length of the prefix.
        let mut refusals = 0;
        let mut accepted = 0;
        for limit in (0..32768).step_by(127) {
            let mut rows = input.clone();
            let budget = MemoryBudget::new(limit);
            {
                let mut table = Table::new();
                let mut space = Space::new(Some(&budget), 0, None).unwrap();
                if Loan::group(&mut rows, (2, 1), &mut table, &mut space).is_none() {
                    refusals += 1;
                } else {
                    accepted += 1;
                }
            }
            assert_eq!(rows, input);
            assert_eq!(budget.used(), 0);
        }
        assert!(refusals > 0 && accepted > 0);
    }

    #[test]
    fn cancellation_does_not_publish_any_temporary_ordinal() {
        let input = bindings();
        let mut rows = input.clone();
        let interrupt = Interrupt::new();
        let budget = MemoryBudget::new(1 << 20);
        let error = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let mut table = Table::new();
            let mut space = Space::new(Some(&budget), 0, Some(&interrupt)).unwrap();
            let loan = Loan::group(&mut rows, (2, 1), &mut table, &mut space).unwrap();
            interrupt.cancel();
            space.check();
            drop(loan);
        }))
        .unwrap_err();
        assert!(error.is::<crate::limits::Interrupted>());
        assert_eq!(rows, input);
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn negative_rows_can_be_dropped_without_restoring_their_endpoint() {
        let input = bindings();
        let expected: Vec<_> = input
            .iter()
            .filter(|row| row[1].0 % 3 == 2)
            .cloned()
            .collect();
        for mask in [true, false] {
            let mut rows = input.clone();
            let mut table = Table::new();
            let mut space = Space::new(None, 0, None).unwrap();
            let loan = Loan::group(&mut rows, (2, 1), &mut table, &mut space).unwrap();
            for id in 0..loan.table.len() as u32 {
                loan.table.commit(id, id % 3 == 1);
            }
            let bits = mask.then(|| loan.table.accepted(&mut space).unwrap());
            loan.retain(bits.as_deref(), &space);
            assert_eq!(rows, expected);
        }
    }
}
