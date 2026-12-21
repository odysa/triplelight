//! Reversible ordinal replay. A demand directory already stores the
//! original pair for each ordinal. Borrow one or both bound endpoints
//! until the batch commits or has to restore the input.
use super::protocol::{SignRule, SlotMode};
use super::{Meter, Mode, Row, Searches, Space, Table, TermId, Verdict};
use std::ops::Range;

impl SlotMode {
    fn linked(self) -> bool {
        matches!(self, Self::Linked) || self.weighted()
    }

    fn weighted(self) -> bool {
        matches!(self, Self::Minority | Self::Prefix(_))
    }
}

impl SignRule {
    /// At least h known occurrences on one side leave at most n-h on the
    /// other. Mark the opposite side only when this proves the requested
    /// bound for *every* assignment of the remaining verdicts.
    fn decide(self, n: usize, unread: usize, [no, yes]: [usize; 2]) -> Option<bool> {
        if self == Self::Exact {
            // Full minority replay breaks ties by marking positives.
            return if yes > n / 2 {
                Some(true)
            } else if no >= n.div_ceil(2) {
                Some(false)
            } else {
                None
            };
        }
        let heavy = no.max(yes);
        if heavy < n.div_ceil(3) {
            return None;
        }
        // At worst all unseen labels oppose the known heavier side.
        // Excess marks are then max(0, n - 2h). The guarded rule allows
        // one extra mark per saved read. Each unread label has mass >= 1.
        if self == Self::Guard && heavy < (n - unread).div_ceil(2) {
            return None;
        }
        Some(yes > no)
    }
}

#[derive(Default)]
struct Choice {
    complement: bool,
    labels: usize,
    mass: [usize; 2],
}

/// The mapped range is always contiguous, even during stable compaction.
/// It contains only ordinals of permanent records in the append-only table.
/// A directory resize can fail, but restoration never needs the hash slots.
pub(super) struct Loan<'a> {
    rows: &'a mut Vec<Row>,
    source: usize,
    target: usize,
    mode: SlotMode,
    pending: Range<usize>,
    table: &'a mut Table<Verdict>,
}

impl<'a> Loan<'a> {
    pub(super) fn group(
        rows: &'a mut Vec<Row>,
        (source, target): (usize, usize),
        table: &'a mut Table<Verdict>,
        space: &mut Space<'_>,
        meter: &mut Meter,
        mode: SlotMode,
    ) -> Option<Self> {
        let mut loan = Self {
            rows,
            source,
            target,
            mode,
            pending: 0..0,
            table,
        };
        if mode.linked() {
            loan.link(space, meter)?;
            return Some(loan);
        }
        for (i, row) in loan.rows.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let pair = (row[source], row[target]);
            let id = loan.table.register(pair, space, meter)?;
            row[source] = TermId(u64::from(id));
            loan.pending.end += 1;
        }
        Some(loan)
    }

    /// Link duplicates without a heap allocation. Source.low holds the
    /// ordinal and source.high its previous occurrence plus one. The low
    /// target at row d holds the head of ordinal d, again one-based.
    /// First-occurrence numbering guarantees d <= i. A head update can
    /// never overwrite a target that we still need to read for grouping.
    fn link(&mut self, space: &mut Space<'_>, meter: &mut Meter) -> Option<()> {
        u32::try_from(self.rows.len()).ok()?;
        for i in 0..self.rows.len() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let pair = (self.rows[i][self.source], self.rows[i][self.target]);
            let next = self.table.len();
            let id = self.table.register(pair, space, meter)? as usize;
            let previous = if id == next {
                0
            } else {
                self.rows[id][self.target].0
            };
            self.rows[i][self.source] = TermId((previous << 32) | id as u64);
            // Until marking starts, the head has room for the exact count.
            // Both the one-based head and count are bounded by N <= u32::MAX.
            let weight = if self.mode.weighted() {
                ((previous >> 32) + 1) << 32
            } else {
                0
            };
            self.rows[id][self.target] = TermId(weight | (i as u64 + 1));
            self.pending.end += 1;
        }
        Some(())
    }

    fn choose(&self, space: &Space<'_>) -> Option<Choice> {
        let n = self.rows.len();
        let labels = self.table.len();
        if let SlotMode::Prefix(rule) = self.mode {
            let mut mass = [0; 2];
            for id in 0..labels {
                if id.is_multiple_of(4096) {
                    space.check()
                }
                let yes = self.table.answer(id as u32)?;
                mass[usize::from(yes)] += (self.rows[id][self.target].0 >> 32) as usize;
                let k = id + 1;
                if let Some(complement) = rule.decide(n, labels - k, mass) {
                    return Some(Choice {
                        complement,
                        labels: k,
                        mass,
                    });
                }
            }
            return (n == 0).then(Choice::default);
        }
        if self.mode != SlotMode::Minority {
            return Some(Choice::default());
        }
        // Preserve the full control's single accumulator and skip reading
        // multiplicities for negative verdicts.
        let mut yes = 0usize;
        for id in 0..labels {
            if id.is_multiple_of(4096) {
                space.check()
            }
            if self.table.answer(id as u32)? {
                yes += (self.rows[id][self.target].0 >> 32) as usize;
            }
        }
        Some(Choice {
            complement: yes > n / 2,
            labels,
            mass: [n - yes, yes],
        })
    }

    /// Store 32 acceptance bits per target high word in a dense tail.
    /// The low words remain available as list heads, including when all
    /// pairs are distinct. Visit each occurrence of the selected side once.
    fn mark(&mut self, complement: bool, space: &Space<'_>) -> Option<usize> {
        let target = self.target;
        let tail = self.rows.len() - self.rows.len().div_ceil(32);
        for (i, row) in self.rows[tail..].iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            row[target].0 &= u32::MAX as u64;
        }
        let mut visits = 0usize;
        for id in 0..self.table.len() {
            if id.is_multiple_of(4096) {
                space.check()
            }
            if self.table.answer(id as u32)? == complement {
                continue;
            }
            let mut head = self.rows[id][target].0 as u32;
            while head != 0 {
                if visits.is_multiple_of(4096) {
                    space.check()
                }
                let i = head as usize - 1;
                self.rows[tail + i / 32][target].0 |= 1 << (32 + i % 32);
                head = (self.rows[i][self.source].0 >> 32) as u32;
                visits += 1;
            }
        }
        Some(visits)
    }

    /// Read chunk c before moving any of its rows. Its mask lives at
    /// N-ceil(N/32)+c >= 32*c, so earlier chunks cannot have moved it.
    /// Every unprocessed ordinal stays in the suffix for rollback on drop.
    fn compact(&mut self, complement: bool, space: &Space<'_>) {
        let target = self.target;
        let chunks = self.rows.len().div_ceil(32);
        let tail = self.rows.len() - chunks;
        for c in 0..chunks {
            if c.is_multiple_of(128) {
                space.check()
            }
            let mut mask = (self.rows[tail + c][target].0 >> 32) as u32;
            if complement {
                // Only real rows invert. Padding in the final chunk stays zero.
                let count = (self.rows.len() - c * 32).min(32);
                mask = !mask & (u32::MAX >> (32 - count));
            }
            while mask != 0 {
                let i = c * 32 + mask.trailing_zeros() as usize;
                let id = self.rows[i][self.source].0 as u32;
                let pair = self.table.demand(id);
                let keep = self.pending.start;
                self.rows.swap(i, keep);
                self.rows[keep][self.source] = pair.0;
                self.rows[keep][target] = pair.1;
                self.pending.start += 1;
                mask &= mask - 1;
            }
        }
        self.discard_rejected(space);
    }

    pub(super) fn finish(
        mut self,
        searches: &mut Searches<'_>,
        mode: Mode,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let started = meter.begin();
        let result = searches.schedule(self.table, mode, meter, space);
        meter.end(started);
        result?;
        let started = meter.begin();
        if self.mode.linked() {
            let Choice {
                complement,
                labels,
                mass,
            } = self.choose(space)?;
            if self.mode.weighted() {
                meter.sign_prefix(started, labels, mass);
            }
            // The certificate decides only cost. Marking still validates
            // every verdict, even past the prefix, before compaction.
            let marked = self.mark(complement, space)?;
            meter.marked(marked, complement);
            meter.replayed(started);
            self.compact(complement, space);
            return Some(());
        }
        let accept = if self.mode == SlotMode::Bits {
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
        self.discard_rejected(space);
    }

    fn discard_rejected(&mut self, space: &Space<'_>) {
        // Only negative rows still hold ordinals. Drop them together
        // without fetching the original source of each rejected row.
        loop {
            // Dropping a large rejected suffix may free millions of row
            // buffers. Keep the rollback range exact before every poll.
            self.pending.end = self
                .pending
                .end
                .saturating_sub(4096)
                .max(self.pending.start);
            self.rows.truncate(self.pending.end);
            space.check();
            if self.pending.is_empty() {
                break;
            }
        }
    }
}

impl Drop for Loan<'_> {
    fn drop(&mut self) {
        // No allocation, cancellation point, hash lookup or second search.
        // Every refusal restores the original order and values. A query
        // cancellation after commit aborts the query, with no leaked codes.
        for row in &mut self.rows[self.pending.clone()] {
            let id = row[self.source].0 as u32;
            let pair = self.table.demand(id);
            row[self.source] = pair.0;
            if self.mode.linked() {
                row[self.target] = pair.1;
            }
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
        for (mode, limit) in [SlotMode::Direct, SlotMode::Linked, SlotMode::Minority]
            .into_iter()
            .flat_map(|mode| (0..32768).step_by(127).map(move |n| (mode, n)))
        {
            let mut rows = input.clone();
            let budget = MemoryBudget::new(limit);
            {
                let mut table = Table::new();
                let mut space = Space::new(Some(&budget), 0, None).unwrap();
                if Loan::group(
                    &mut rows,
                    (2, 1),
                    &mut table,
                    &mut space,
                    &mut Meter::default(),
                    mode,
                )
                .is_none()
                {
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
            let loan = Loan::group(
                &mut rows,
                (2, 1),
                &mut table,
                &mut space,
                &mut Meter::default(),
                SlotMode::Direct,
            )
            .unwrap();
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
    fn cancelled_negative_drops_restore_only_the_remaining_loan() {
        let input = vec![vec![TermId(1), TermId(2)]; 8193];
        let mut rows = input.clone();
        let interrupt = Interrupt::new();
        let budget = MemoryBudget::new(1 << 20);
        let error = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let mut table = Table::new();
            let mut space = Space::new(Some(&budget), 0, Some(&interrupt)).unwrap();
            let mut loan = Loan::group(
                &mut rows,
                (0, 1),
                &mut table,
                &mut space,
                &mut Meter::default(),
                SlotMode::Minority,
            )
            .unwrap();
            loan.table.commit(0, false);
            assert_eq!(loan.mark(false, &space), Some(0));
            interrupt.cancel();
            loan.discard_rejected(&space);
        }))
        .unwrap_err();
        assert!(error.is::<crate::limits::Interrupted>());
        assert_eq!(rows, input[..4097]);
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
            let loan = Loan::group(
                &mut rows,
                (2, 1),
                &mut table,
                &mut space,
                &mut Meter::default(),
                SlotMode::Direct,
            )
            .unwrap();
            for id in 0..loan.table.len() as u32 {
                loan.table.commit(id, id % 3 == 1);
            }
            let bits = mask.then(|| loan.table.accepted(&mut space).unwrap());
            loan.retain(bits.as_deref(), &space);
            assert_eq!(rows, expected);
        }
    }

    #[test]
    fn linked_tail_survives_early_moves_and_coincident_heads() {
        for n in [0, 1, 2, 31, 32, 33, 63, 64, 65, 1024, 1025, 4097] {
            for distinct in [1, 5, 64, 4097] {
                let input: Vec<Row> = (0..n)
                    .map(|i| {
                        let id = i % distinct;
                        vec![TermId(i), TermId(u64::MAX - id), TermId(id << 44)]
                    })
                    .collect();
                for (residue, mode) in [SlotMode::Linked, SlotMode::Minority]
                    .into_iter()
                    .flat_map(|mode| [0, 1, 2, 3].map(|r| (r, mode)))
                {
                    let expected: Vec<Row> = input
                        .iter()
                        .filter(|row| (row[2].0 >> 44) % 3 < residue)
                        .cloned()
                        .collect();
                    let mut rows = input.clone();
                    let mut table = Table::new();
                    let mut space = Space::new(None, 0, None).unwrap();
                    {
                        let mut loan = Loan::group(
                            &mut rows,
                            (2, 1),
                            &mut table,
                            &mut space,
                            &mut Meter::default(),
                            mode,
                        )
                        .unwrap();
                        for id in 0..loan.table.len() as u32 {
                            loan.table.commit(id, u64::from(id) % 3 < residue);
                        }
                        let complement = loan.choose(&space).unwrap().complement;
                        let marked = loan.mark(complement, &space).unwrap();
                        assert_eq!(
                            complement,
                            mode == SlotMode::Minority && expected.len() > input.len() / 2
                        );
                        assert_eq!(
                            marked,
                            if complement {
                                input.len() - expected.len()
                            } else {
                                expected.len()
                            }
                        );
                        loan.compact(complement, &space);
                    }
                    assert_eq!(rows, expected);
                }
            }
        }
    }

    #[test]
    fn linked_unfinished_proof_rolls_back_both_columns_even_after_marking() {
        let input = bindings();
        let mut rows = input.clone();
        let mut table = Table::new();
        let mut space = Space::new(None, 0, None).unwrap();
        {
            let mut loan = Loan::group(
                &mut rows,
                (2, 1),
                &mut table,
                &mut space,
                &mut Meter::default(),
                SlotMode::Linked,
            )
            .unwrap();
            for id in 0..loan.table.len() as u32 - 1 {
                loan.table.commit(id, true);
            }
            assert!(loan.mark(false, &space).is_none());
        }
        assert_eq!(rows, input);
    }
}

#[cfg(test)]
mod sign_tests;
