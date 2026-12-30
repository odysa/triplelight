//! A join step retains one input plus the results of all its parallel tasks.
//! A per-task check can let each morsel spend the full query budget.
use super::{CHECK_ROWS, Slot, TermId, push_extension};
use crate::{MemoryBudget, OverBudget, limits::over_budget};
use std::sync::atomic::{AtomicUsize, Ordering};

pub(super) struct Expansion<'a> {
    budget: Option<&'a MemoryBudget>,
    ids: AtomicUsize,
}

impl<'a> Expansion<'a> {
    pub(super) fn new(budget: Option<&'a MemoryBudget>, input_ids: usize) -> Self {
        Self { budget, ids: AtomicUsize::new(input_ids) }
    }

    /// Account for a known group of extensions before appending any of them.
    /// The counter lives only as long as this step. It never publishes data.
    #[inline]
    pub(super) fn claim(&self, ids: usize) {
        let Some(budget) = self.budget else { return };
        if ids == 0 { return }
        let available = budget.available();
        let add = |before: usize| before.checked_add(ids).filter(|&n| n as u64 <= available / 8);
        if let Err(before) = self.ids.try_update(Ordering::Relaxed, Ordering::Relaxed, add) {
            let requested = (before.saturating_add(ids) as u64).saturating_mul(8);
            over_budget(OverBudget { requested, available });
        }
    }

    /// `through` includes all pending copies of the current run. The shared
    /// counter already includes those IDs, the input, and other tasks' claims.
    /// Clamp speculative growth to the remaining logical headroom. An allocator
    /// can still refuse a move while the old vector is live.
    fn grow_runs(&self, out: &mut Vec<TermId>, through: usize, hint: usize) {
        let Some(budget) = self.budget else { return };
        let available = usize::try_from(budget.available() / 8).unwrap_or(usize::MAX);
        let slack = available.saturating_sub(self.ids.load(Ordering::Relaxed));
        let desired = out.capacity().saturating_mul(2).max(hint).max(through);
        let target = desired.min(through.saturating_add(slack));
        // A speculative doubling can fail under the address-space limit
        // even if the rows already witnessed still fit. Retry only the
        // committed extent before issuing a typed resource refusal.
        if out.try_reserve_exact(target - out.len()).is_err()
            && (target == through || out.try_reserve_exact(through - out.len()).is_err())
        {
            budget.oversized_workspace();
        }
    }

    /// Probe adjacent equal keys only once. A value for the first row
    /// guarantees exactly one extension per input in the run. Charge a
    /// short batch of values at a time, then use that first output group
    /// as the template, keeping input order and each match's index order.
    pub(super) fn runs(
        &self,
        mut rows: &[TermId],
        width: usize,
        key: usize,
        free: usize,
        check: impl Fn(),
        mut end: impl FnMut(usize),
        mut visit: impl FnMut(TermId, &mut dyn FnMut(TermId)),
    ) -> Vec<TermId> {
        let hint = rows.len();
        let mut out = if self.budget.is_some() { Vec::new() } else { Vec::with_capacity(hint) };
        let mut values = Vec::with_capacity(CHECK_ROWS);
        let mut probes = 0usize;
        while !rows.is_empty() {
            if probes.is_multiple_of(CHECK_ROWS) { check() }
            probes += 1;
            let id = rows[key];
            let mut n = width;
            while n < rows.len() && rows[n + key] == id { n += width }
            let (group, rest) = rows.split_at(n);
            rows = rest;
            let start = out.len();
            let mut through = start;
            let mut append = |values: &[TermId]| {
                let added = values.len().saturating_mul(n);
                self.claim(added);
                if self.budget.is_some() {
                    through = through.saturating_add(added);
                    if through > out.capacity() {
                        self.grow_runs(&mut out, through, hint);
                    }
                }
                for &value in values {
                    let slot = out.len() + free;
                    out.extend_from_slice(&group[..width]);
                    out[slot] = value;
                }
            };
            visit(id, &mut |value| {
                values.push(value);
                if values.len() == CHECK_ROWS {
                    check();
                    append(&values);
                    values.clear();
                }
            });
            append(&values);
            values.clear();
            let stop = out.len();
            end(stop);
            for (i, row) in group[width..].chunks_exact(width).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { check() }
                for (j, pos) in (start..stop).step_by(width).enumerate() {
                    if j != 0 && j.is_multiple_of(4096) { check() }
                    let slot = out.len() + free;
                    out.extend_from_slice(row);
                    out[slot] = out[pos + free];
                }
                end(out.len());
            }
        }
        out
    }

    /// A bound prefix is already known to match. A remaining slot repeated
    /// in the tail can still discard a candidate, so only charge its hits.
    #[inline]
    pub(super) fn append(
        &self,
        out: &mut Vec<TermId>,
        row: &[TermId],
        pat: &[Slot; 3],
        order: &[usize; 3],
        n: usize,
        count: usize,
        value: impl Fn(usize, usize) -> TermId,
    ) {
        let equal = |i: usize, j: usize| pat[order[i]] == pat[order[j]];
        if self.budget.is_some() && n < 2
            && (equal(1, 2) || (n == 0 && (equal(0, 1) || equal(0, 2))))
        {
            for i in 0..count {
                let same = |a, b| !equal(a, b) || value(i, a) == value(i, b);
                if same(1, 2) && (n == 1 || (same(0, 1) && same(0, 2))) {
                    self.claim(row.len());
                    push_extension(out, row, pat, order, n, |k| value(i, k));
                }
            }
        } else {
            self.claim(row.len().saturating_mul(count));
            for i in 0..count {
                push_extension(out, row, pat, order, n, |k| value(i, k));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::super::{
        Bgp, MERGE_MIN_ROWS, ObjRange, PAR_EXTEND_MIN_ROWS, Ranges, Slot, TermId,
        UNBOUND, sorted_probe_tests::Triples,
    };
    use crate::{MemoryBudget, OverBudgetStop};
    use std::panic::{AssertUnwindSafe, catch_unwind};

    #[test]
    fn cursor_run_reserves_repeated_copies_across_batches_at_a_tight_boundary() {
        let input: Vec<_> = (1..=209).flat_map(|i| {
            [TermId(1), TermId(i), UNBOUND, TermId(2), TermId(3)]
        }).collect();
        let expected = input.len() * 129;
        let bytes = (input.len() + expected) as u64 * 8;
        let run = |budget: &MemoryBudget| {
            super::Expansion::new(Some(budget), input.len()).runs(
                &input, 5, 0, 2, || {}, |_| {}, |_, visit| {
                    for i in 1..=129 { visit(TermId(i)); }
                },
            )
        };
        let budget = MemoryBudget::new(bytes);
        let ids = run(&budget);
        assert_eq!(ids.len(), expected);
        assert_eq!(ids.capacity(), expected);
        for (i, row) in ids.as_chunks::<5>().0.iter().enumerate() {
            assert_eq!(row[1], TermId(1 + (i / 129) as u64));
            assert_eq!(row[2], TermId(1 + (i % 129) as u64));
        }
        let _held = budget.try_charge(1).unwrap();
        let stop = catch_unwind(AssertUnwindSafe(|| run(&budget))).unwrap_err();
        let refused = stop.downcast::<OverBudgetStop>().unwrap().0;
        assert_eq!((refused.requested, refused.available), (bytes, bytes - 1));
    }

    #[test]
    fn cursor_retries_only_the_committed_extent_if_the_hint_cannot_fit() {
        let budget = MemoryBudget::new(u64::MAX);
        let size = super::Expansion::new(Some(&budget), 0);
        size.claim(5);
        let mut ids = Vec::new();
        size.grow_runs(&mut ids, 5, usize::MAX);
        assert_eq!(ids.capacity(), 5);
    }

    #[test]
    fn cursor_allocation_failure_uses_the_resource_limit_signal() {
        // A layout larger than isize::MAX fails before touching the allocator.
        let cells = isize::MAX as usize / size_of::<TermId>() + 1;
        let budget = MemoryBudget::new(u64::MAX);
        let size = super::Expansion::new(Some(&budget), 0);
        size.claim(cells);
        let mut ids = Vec::new();
        let stop = catch_unwind(AssertUnwindSafe(|| size.grow_runs(&mut ids, cells, 0))).unwrap_err();
        assert!(stop.is::<OverBudgetStop>());
        assert!(ids.is_empty());
    }

    fn boundary(
        plan: &Bgp<'_, Triples>,
        rows: &[TermId],
        pattern: [Slot; 3],
        run: impl Fn(&Bgp<'_, Triples>, &[Slot; 3], &[TermId]) -> Vec<TermId>,
    ) {
        let expected = plan.extend_seq(&pattern, rows);
        assert!(!expected.is_empty());
        let needed = ((rows.len() + expected.len()) * 8) as u64;
        let limit = MemoryBudget::new(needed + 19);
        let _held = limit.try_charge(19).unwrap();
        let bounded = Bgp { budget: Some(&limit), ..*plan };
        assert_eq!(run(&bounded, &pattern, rows), expected);
        let extra = limit.try_charge(1).unwrap();
        let failure = catch_unwind(AssertUnwindSafe(|| run(&bounded, &pattern, rows))).unwrap_err();
        let refusal = failure.downcast::<OverBudgetStop>().unwrap().0;
        assert_eq!(refusal.available, needed - 1);
        assert_eq!(refusal.requested, needed);
        drop(extra);
        assert_eq!(limit.used(), 19);
    }

    #[test]
    fn parallel_expansions_share_the_exact_input_and_output_budget() {
        let snap = Triples::new(&[[7, 9, 9], [7, 9, 2], [7, 9, 4], [8, 9, 5]]);
        let plan = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: true, interrupt: None, budget: None };
        let ordered: Vec<_> = (0..PAR_EXTEND_MIN_ROWS as u64)
            .flat_map(|i| [TermId(7), UNBOUND, TermId(20 + i)]).collect();
        let mut scattered = ordered.clone();
        for row in scattered.as_chunks_mut::<6>().0 { row[3] = TermId(8) }
        let pattern = [Slot::Var(0), Slot::Const(Some(TermId(9))), Slot::Var(1)];
        boundary(&plan, &ordered, pattern, |b, p, r| b.extend_merge(p, r).unwrap());
        boundary(&plan, &scattered, pattern, |b, p, r| b.extend_hash(p, r).unwrap());
        boundary(&plan, &ordered, pattern, |b, p, r| b.extend_pairs(p, r).unwrap());
        boundary(&plan, &scattered, pattern, |b, p, r| b.extend_sorted(p, r).unwrap());
        let repeated = [Slot::Var(0), Slot::Var(1), Slot::Var(1)];
        boundary(&plan, &ordered, repeated, |b, p, r| {
            let (ids, path) = b.extend_via(p, r);
            assert_eq!(path, "probe-par");
            ids
        });
        boundary(&plan, &scattered, repeated, |b, p, r| b.extend_sorted(p, r).unwrap());
    }

    #[test]
    fn unique_merge_uses_the_full_interval_only_as_an_upper_bound() {
        let mut triples = Vec::new();
        let mut ordered = Vec::new();
        for i in 1..=MERGE_MIN_ROWS as u64 {
            triples.push([i, 9, i * 2]);
            ordered.extend([TermId(i), UNBOUND]);
        }
        let snap = Triples::new(&triples);
        let plan = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: true, interrupt: None, budget: None };
        let pat = [Slot::Var(0), Slot::Const(Some(TermId(9))), Slot::Var(1)];
        // First every input key hits. Then half the interval is unreachable:
        // the interval estimate exceeds the exact acceptance boundary.
        for _ in 0..2 {
            boundary(&plan, &ordered, pat, |b, p, r| b.extend_merge(p, r).unwrap());
            for id in ordered.iter_mut().step_by(2) { id.0 *= 2 }
        }
    }

    #[test]
    fn merge_charges_the_entire_first_group_and_every_repeated_key() {
        let snap = Triples::new(&(1..=4097).map(|i| [7, 9, i]).collect::<Vec<_>>());
        let plan = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: true, interrupt: None, budget: None };
        let rows: Vec<_> = (0..MERGE_MIN_ROWS).flat_map(|i| {
            [TermId(if i < 2 { 7 } else { 8 }), UNBOUND]
        }).collect();
        let pat = [Slot::Var(0), Slot::Const(Some(TermId(9))), Slot::Var(1)];
        boundary(&plan, &rows, pat, |b, p, r| b.extend_merge(p, r).unwrap());
    }

    #[test]
    fn range_products_filter_equalities_before_reserving_the_output() {
        let snap = Triples::new(&[[7, 9, 7], [7, 9, 2], [8, 9, 7]]);
        let mut ranges = Ranges::new();
        ranges.insert((TermId(9), 1), ObjRange { objects: vec![TermId(2), TermId(7)], rows: 3 });
        let plan = Bgp { snap: &snap, w: 2, ranges: Some(&ranges), sorted_probe: true, interrupt: None, budget: None };
        let pat = [Slot::Var(1), Slot::Const(Some(TermId(9))), Slot::Var(1)];
        for n in [3, PAR_EXTEND_MIN_ROWS] {
            let rows: Vec<_> = (0..n as u64).flat_map(|i| [TermId(10 + i), UNBOUND]).collect();
            boundary(&plan, &rows, pat, |b, p, r| b.extend_range(p, r).unwrap());
        }
    }
}
