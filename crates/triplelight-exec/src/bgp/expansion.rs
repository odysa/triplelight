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
        let mut out = Vec::with_capacity(rows.len());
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
            let mut append = |values: &[TermId]| {
                self.claim(values.len().saturating_mul(n));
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
        ranges.insert((TermId(9), 1), ObjRange::Objects { objects: vec![TermId(2), TermId(7)], rows: 3 });
        let plan = Bgp { snap: &snap, w: 2, ranges: Some(&ranges), sorted_probe: true, interrupt: None, budget: None };
        let pat = [Slot::Var(1), Slot::Const(Some(TermId(9))), Slot::Var(1)];
        for n in [3, PAR_EXTEND_MIN_ROWS] {
            let rows: Vec<_> = (0..n as u64).flat_map(|i| [TermId(10 + i), UNBOUND]).collect();
            boundary(&plan, &rows, pat, |b, p, r| b.extend_range(p, r).unwrap().0);
        }
    }
}
