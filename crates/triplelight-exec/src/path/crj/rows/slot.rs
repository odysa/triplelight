//! Reversible ordinal replay. A demand directory already stores the
//! original pair for each ordinal. Borrow one or both bound endpoints
//! until the batch commits or has to restore the input.
mod weights;

use super::protocol::{SignRule, SlotMode, WeightRule};
use super::{Meter, Mode, Row, Searches, Space, Table, TermId, Verdict};
use std::ops::Range;

impl SlotMode {
    fn linked(self) -> bool {
        matches!(self, Self::Linked | Self::Negative) || self.weighted()
    }

    fn weighted(self) -> bool {
        matches!(
            self,
            Self::Minority
                | Self::Prefix(_)
                | Self::List { .. }
                | Self::Bitmap { .. }
                | Self::Chunks { .. }
        )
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

/// Dense replay keeps masks in a tail and indexes signs at the front.
/// Interleaved replay uses opposite ends of each full 32-row chunk.
#[derive(Clone, Copy)]
struct Positions {
    base: usize,
    step: usize,
}

impl Positions {
    fn new(n: usize, mode: SlotMode) -> Self {
        if matches!(mode, SlotMode::Chunks { .. }) {
            Self { base: 0, step: 32 }
        } else {
            Self {
                base: n - n.div_ceil(32),
                step: 1,
            }
        }
    }

    fn mask(self, chunk: usize) -> usize {
        self.base + self.step * chunk
    }

    fn signs(self, chunk: usize) -> usize {
        self.step * (chunk + 1) - 1
    }
}

enum SignIndex {
    List([u32; 2]),
    Bitmap(u32),
}

#[derive(Default)]
struct Marks {
    rows: usize,
    labels: usize,
    covered: usize,
    selected: usize,
    writes: usize,
}

#[derive(Default)]
struct Choice {
    index: Option<SignIndex>,
    weighed: Option<[usize; 2]>,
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

    /// After inspecting a verdict, its count word becomes available. Never
    /// overwrite a later multiplicity. No row moves until the remaining
    /// verdicts have also been validated.
    fn indexed(&mut self, space: &Space<'_>, mut index: SignIndex, early: bool) -> Option<Choice> {
        let n = self.rows.len();
        let tail = n - n.div_ceil(32);
        let mut choice = Choice::default();
        let positions = Positions::new(n, self.mode);
        for id in 0..self.table.len() {
            if id.is_multiple_of(4096) {
                space.check()
            }
            let yes = self.table.answer(id as u32)?;
            // Like the full control, a full scan need only add positives.
            if early || yes {
                choice.mass[usize::from(yes)] += (self.rows[id][self.target].0 >> 32) as usize;
            }
            match &mut index {
                SignIndex::List(heads) => {
                    // The last ceil(n/32) words belong to the row masks.
                    // Validate their labels a second time in the suffix.
                    if id < tail {
                        let head = &mut heads[usize::from(yes)];
                        self.store(id, *head);
                        *head = id as u32 + 1;
                    }
                }
                SignIndex::Bitmap(partial) => {
                    *partial |= u32::from(yes) << (id % 32);
                    if id % 32 == 31 {
                        // Both placements preserve unconsumed counts.
                        self.store(positions.signs(id / 32), *partial);
                        *partial = 0;
                    }
                }
            }
            choice.labels = id + 1;
            if early
                && let Some(complement) =
                    SignRule::Exact.decide(n, self.table.len() - choice.labels, choice.mass)
            {
                choice.complement = complement;
                break;
            }
        }
        if !early {
            choice.complement = choice.mass[1] > n / 2;
            choice.mass[0] = n - choice.mass[1];
        }
        choice.index = Some(index);
        Some(choice)
    }

    fn store(&mut self, id: usize, high: u32) -> usize {
        let word = &mut self.rows[id][self.target].0;
        let old = *word;
        *word = (old & u64::from(u32::MAX)) | (u64::from(high) << 32);
        (old >> 32) as usize
    }

    /// Preserve the final label's head on every complete sign-word write.
    /// Moving a row-mask clear here also reveals the first label's weight.
    /// No ordinal or occurrence link is overwritten by either operation.
    fn anchored(&mut self, rule: WeightRule, space: &Space<'_>) -> Option<Choice> {
        let n = self.rows.len();
        let labels = self.table.len();
        let mut partial = 0u32;
        let mut weights = weights::Weights::default();
        let prefix = matches!(
            rule,
            WeightRule::MaskPrefix
                | WeightRule::MaskBudget
                | WeightRule::MaskInterleave
                | WeightRule::MaskGroups
                | WeightRule::MaskEager
        );
        let eager = rule.eager(n, labels);
        let mut reads = 0;
        let mut known_until = 0;
        let choice = |partial, labels, reads, chunks, (complement, mass)| Choice {
            index: Some(SignIndex::Bitmap(partial)),
            weighed: Some([reads, chunks]),
            complement,
            labels,
            mass,
        };
        for id in 0..labels {
            if id.is_multiple_of(4096) {
                space.check()
            }
            let yes = self.table.answer(id as u32)?;
            partial |= u32::from(yes) << (id % 32);
            match id % 32 {
                0 if rule.uses_masks() => weights.mask(yes, self.store(id, 0)),
                31 => {
                    weights.label(yes, Some(self.store(id, partial)));
                    partial = 0;
                }
                _ if yes && reads < eager => {
                    let count = (self.rows[id][self.target].0 >> 32) as usize;
                    weights.label(true, Some(count));
                    reads += 1;
                    known_until = id + 1;
                }
                _ => weights.label(yes, None),
            }
            // A decision at any earlier point in this chunk would use
            // the same number of index words. Keep the last 31 bits in
            // the scalar and validate the remaining suffix during marking.
            if prefix
                && id % 32 == 30
                && id + 1 < labels
                && let Some(result) = weights.prefix(n, labels)
            {
                return Some(choice(partial, id + 1, reads, 0, result));
            }
        }

        let [additional, chunks] = weights.weigh(
            n,
            rule,
            partial,
            known_until,
            |id| (self.rows[id][self.target].0 >> 32) as u32,
            || space.check(),
        );
        reads += additional;
        Some(choice(
            partial,
            labels,
            reads,
            chunks,
            weights.choose(n, rule)?,
        ))
    }

    fn choose(&mut self, space: &Space<'_>) -> Option<Choice> {
        match self.mode {
            SlotMode::Negative => {
                return Some(Choice {
                    complement: true,
                    ..Choice::default()
                });
            }
            SlotMode::Chunks {
                rule: WeightRule::Stride,
                ..
            } => return self.indexed(space, SignIndex::Bitmap(0), false),
            SlotMode::Chunks { rule, .. } => return self.anchored(rule, space),
            SlotMode::List { early } => return self.indexed(space, SignIndex::List([0, 0]), early),
            SlotMode::Bitmap { early } => return self.indexed(space, SignIndex::Bitmap(0), early),
            _ => {}
        }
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
                        index: None,
                        weighed: None,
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
            index: None,
            weighed: None,
        })
    }

    /// The selected label's low word still heads its occurrence chain.
    /// Source links never share space with a sign index or acceptance mask.
    fn mark_chain(
        &mut self,
        mut head: u32,
        positions: Positions,
        visits: &mut usize,
        space: &Space<'_>,
    ) {
        while head != 0 {
            if visits.is_multiple_of(4096) {
                space.check()
            }
            let i = head as usize - 1;
            self.rows[positions.mask(i / 32)][self.target].0 |= 1 << (32 + i % 32);
            head = (self.rows[i][self.source].0 >> 32) as u32;
            *visits += 1;
        }
    }

    /// The index covers only labels already checked during sign selection.
    /// Validate the entire remaining suffix even when no rows can survive.
    fn mark(&mut self, choice: &Choice, space: &Space<'_>) -> Option<Marks> {
        let target = self.target;
        let tail = self.rows.len() - self.rows.len().div_ceil(32);
        let positions = Positions::new(self.rows.len(), self.mode);
        let cleared = match self.mode {
            SlotMode::Chunks { rule, .. } if rule.uses_masks() => choice.labels.div_ceil(32),
            _ => 0,
        };
        for (i, row) in self.rows[positions.base..]
            .iter_mut()
            .step_by(positions.step)
            .skip(cleared)
            .enumerate()
        {
            if i.is_multiple_of(4096) {
                space.check()
            }
            row[target].0 &= u64::from(u32::MAX);
        }
        let mut marks = Marks::default();
        match choice.index {
            None => {}
            Some(SignIndex::List(heads)) => {
                marks.covered = choice.labels.min(tail);
                marks.writes = marks.covered;
                let mut current = heads[usize::from(!choice.complement)];
                while current != 0 {
                    let id = current as usize - 1;
                    let label = self.rows[id][target].0;
                    current = (label >> 32) as u32;
                    self.mark_chain(label as u32, positions, &mut marks.rows, space);
                    marks.selected += 1;
                }
            }
            Some(SignIndex::Bitmap(partial)) => {
                marks.covered = choice.labels;
                marks.writes = choice.labels / 32;
                for c in 0..choice.labels.div_ceil(32) {
                    if c.is_multiple_of(128) {
                        space.check()
                    }
                    let mut signs = if c < marks.writes {
                        (self.rows[positions.signs(c)][target].0 >> 32) as u32
                    } else {
                        partial
                    };
                    if choice.complement {
                        let count = (choice.labels - c * 32).min(32);
                        signs = !signs & (u32::MAX >> (32 - count));
                    }
                    while signs != 0 {
                        let id = c * 32 + signs.trailing_zeros() as usize;
                        let head = self.rows[id][target].0 as u32;
                        self.mark_chain(head, positions, &mut marks.rows, space);
                        marks.selected += 1;
                        signs &= signs - 1;
                    }
                }
            }
        }
        marks.labels = marks.selected;
        for id in marks.covered..self.table.len() {
            if id.is_multiple_of(4096) {
                space.check()
            }
            if self.table.answer(id as u32)? != choice.complement {
                marks.labels += 1;
                let head = self.rows[id][target].0 as u32;
                self.mark_chain(head, positions, &mut marks.rows, space);
            }
        }
        Some(marks)
    }

    /// A mask at the first row of its chunk can be carried through
    /// retain_mut. Commit only after all fallible work and a final poll.
    /// The owned vector is private until complete. On a later interrupt
    /// it is dropped with the aborted query, without publishing ordinals
    /// or depending on retain_mut's internal panic-recovery layout.
    fn retain_chunks(&mut self, complement: bool, mut poll: impl FnMut()) {
        poll();
        let mut committed = std::mem::take(self.rows);
        self.pending = 0..0;
        let mut index = 0usize;
        let mut mask = 0u32;
        committed.retain_mut(|row| {
            if index.is_multiple_of(32) {
                if index != 0 && index.is_multiple_of(4096) {
                    poll();
                }
                mask = (row[self.target].0 >> 32) as u32;
            }
            let keep = (mask & 1 != 0) != complement;
            mask >>= 1;
            index += 1;
            if keep {
                let pair = self.table.demand(row[self.source].0 as u32);
                row[self.source] = pair.0;
                row[self.target] = pair.1;
            }
            keep
        });
        *self.rows = committed;
    }

    /// Read chunk c before moving any of its rows. Its mask lives at
    /// 32*c or N-ceil(N/32)+c, so earlier chunks cannot have moved it.
    /// Every unprocessed ordinal stays in the suffix for rollback on drop.
    fn compact(&mut self, complement: bool, space: &Space<'_>) {
        if matches!(self.mode, SlotMode::Chunks { retain: true, .. }) {
            return self.retain_chunks(complement, || space.check());
        }
        let target = self.target;
        let chunks = self.rows.len().div_ceil(32);
        let positions = Positions::new(self.rows.len(), self.mode);
        for c in 0..chunks {
            if c.is_multiple_of(128) {
                space.check()
            }
            let mut mask = (self.rows[positions.mask(c)][target].0 >> 32) as u32;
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
        self,
        searches: &mut Searches<'_>,
        mode: Mode,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Result<(), &'static str> {
        let started = meter.begin();
        let result = searches.schedule(self.table, mode, meter, space);
        meter.end(started);
        result?;
        self.replay(meter, space).ok_or("capacity")
    }

    fn replay(mut self, meter: &mut Meter, space: &mut Space<'_>) -> Option<()> {
        let started = meter.begin();
        if self.mode.linked() {
            let choice = self.choose(space)?;
            if self.mode.weighted() {
                meter.sign_prefix(started, choice.labels, choice.mass, choice.weighed);
            }
            let mark_started = meter.begin();
            let marked = self.mark(&choice, space)?;
            meter.marked(mark_started, marked.rows, marked.labels, choice.complement);
            if choice.index.is_some() {
                meter.sign_index(marked.covered, marked.selected, marked.writes);
            }
            meter.replayed(started);
            let retain_started = meter.begin();
            self.compact(choice.complement, space);
            meter.compacted(retain_started);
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

    const LINKED: [SlotMode; 6] = [
        SlotMode::Linked,
        SlotMode::Minority,
        SlotMode::List { early: false },
        SlotMode::List { early: true },
        SlotMode::Bitmap { early: false },
        SlotMode::Bitmap { early: true },
    ];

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
        for (mode, limit) in std::iter::once(SlotMode::Direct)
            .chain(LINKED)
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
            assert_eq!(loan.mark(&Choice::default(), &space).unwrap().rows, 0);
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
                for (residue, mode) in LINKED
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
                        let choice = loan.choose(&space).unwrap();
                        let complement = choice.complement;
                        let marks = loan.mark(&choice, &space).unwrap();
                        let marked = marks.rows;
                        let k = choice.labels;
                        let (covered, writes) = match mode {
                            SlotMode::List { .. } => {
                                let z = k.min(input.len() * 31 / 32);
                                (z, z)
                            }
                            SlotMode::Bitmap { .. } => (k, k / 32),
                            _ => (0, 0),
                        };
                        let selected = (0..covered)
                            .filter(|&id| (id as u64 % 3 < residue) != complement)
                            .count();
                        assert_eq!(
                            (marks.covered, marks.writes, marks.selected),
                            (covered, writes, selected)
                        );
                        assert!(selected <= k.saturating_sub(1).min(marked));
                        let all = (0..loan.table.len())
                            .filter(|&id| (id as u64 % 3 < residue) != complement)
                            .count();
                        assert_eq!(all, marks.labels);
                        assert_eq!(
                            complement,
                            mode.weighted() && expected.len() > input.len() / 2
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
            assert!(loan.mark(&Choice::default(), &space).is_none());
        }
        assert_eq!(rows, input);
    }
}

#[cfg(test)]
mod sign_tests;

#[cfg(test)]
impl Loan<'_> {
    /// Plant a complete or partial verdict fixture in directory order.
    fn seed(&mut self, answer: impl Fn(usize) -> Option<bool>) -> usize {
        for id in 0..self.table.len() {
            if let Some(yes) = answer(id) {
                self.table.commit(id as u32, yes);
            }
        }
        self.table.len()
    }

    /// Rehearse indexed replay without moving or releasing any row.
    /// Only this owner mutates the layout or restores spent weights.
    /// Observers receive immutable inputs and the finished counters.
    fn rehearse<T: Copy>(
        &mut self,
        space: &Space<'_>,
        trials: impl IntoIterator<Item = (SlotMode, T)>,
        expected: impl Fn(usize) -> bool,
        mut prepare: impl FnMut(T, &[Row], &Table<Verdict>),
        mut emit: impl FnMut(T, [usize; 6], u128),
    ) {
        let weights: Vec<_> = self.rows.iter().map(|row| row[self.target]).collect();
        for (mode, trial) in trials {
            self.mode = mode;
            let positions = Positions::new(self.rows.len(), mode);
            for (r, &weight) in self.rows.iter_mut().zip(&weights) {
                r[self.target] = weight;
            }
            prepare(trial, self.rows, self.table);
            let t = std::time::Instant::now();
            let choice = self.choose(space).unwrap();
            let marks = self.mark(&choice, space).unwrap();
            std::hint::black_box(&self.rows);
            let ns = t.elapsed().as_nanos();
            for i in 0..self.rows.len() {
                let mask = self.rows[positions.mask(i / 32)][self.target].0;
                let marked = mask & (1 << (32 + i % 32)) != 0;
                assert_eq!(marked ^ choice.complement, expected(i));
            }
            emit(
                trial,
                [
                    choice.labels,
                    marks.rows,
                    marks.labels,
                    marks.covered,
                    marks.selected,
                    marks.writes,
                ],
                ns,
            );
        }
    }
}

#[cfg(test)]
mod locality;

#[cfg(test)]
mod chunk_tests;
