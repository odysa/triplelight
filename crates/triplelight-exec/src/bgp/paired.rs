//! A four-cycle with two identical arms compares two independent bindings
//! on the same pair of attributes. Materialize the smaller one-arm relation
//! once. Each attribute pair occurring k times contributes k² rows, including
//! the diagonal. Keep the ordinary leapfrog order on all four variables.

use super::{
    Bgp, LF_CHECK_ROWS, LF_PAR_MIN, Perm, Slot, Snapshot, TermId, UNBOUND, UnaryKey, member_key,
    storage_failure,
};
use rayon::prelude::*;

// Per witness: three IDs in source order, one index in attribute order,
// and a range of those indices. All offsets fit u32 by construction.
const BYTES: u64 = 3 * 8 + 4 + 2 * 4;
const MAX_ENTRIES: u64 = 4 << 20;
const MAX_RUN: usize = 16;

type Attribute = (Perm, TermId);

struct Arms {
    first: Attribute,
    last: Attribute,
    allowed: Option<UnaryKey>,
    rows: u64,
}

impl Arms {
    fn recognize(pats: &[[Slot; 3]], counts: &[u64], [x, a, y, b]: [usize; 4]) -> Option<Self> {
        let mut attributes = [[None; 2]; 2];
        let mut permitted = [None; 2];
        for (pat, &rows) in pats.iter().zip(counts) {
            if let Some((v, prefix)) = member_key(pat) {
                let arm = [x, y].iter().position(|&i| i == v)?;
                if permitted[arm].replace((prefix, rows)).is_some() {
                    return None;
                }
                continue;
            }
            let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pat else {
                return None;
            };
            let (key, column, perm) = if s == x || s == y {
                (s, o, Perm::Pso)
            } else {
                (o, s, Perm::Pos)
            };
            let arm = [x, y].iter().position(|&i| i == key)?;
            let col = [a, b].iter().position(|&i| i == column)?;
            if attributes[arm][col].replace(((perm, p), rows)).is_some() {
                return None;
            }
        }
        if attributes[0] != attributes[1] || permitted[0] != permitted[1] {
            return None;
        }
        let [Some((first, n)), Some((last, m))] = attributes[0] else {
            return None;
        };
        let rows = n.min(m);
        // Avoid scanning a large relation for the sake of a selective arm.
        if !(LF_PAR_MIN as u64..=MAX_ENTRIES).contains(&rows)
            || n.max(m) > rows * 8
            || permitted[0].is_some_and(|(_, k)| k < rows / 8 || k > rows * 8)
        {
            return None;
        }
        Some(Self {
            first,
            last,
            allowed: permitted[0].map(|p| p.0),
            rows,
        })
    }

    fn scan<S: Snapshot + ?Sized>(
        &self,
        snap: &S,
        limit: usize,
        check: impl Fn(),
    ) -> Option<Vec<[TermId; 3]>> {
        let pairs = |(perm, pred): Attribute| {
            snap.scan(perm, &[pred])
                .flat_map(|batch| {
                    check();
                    let [_, keys, values] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
                    keys.into_iter().zip(values)
                })
                .peekable()
        };
        let mut first = pairs(self.first);
        let mut last = pairs(self.last);
        let mut allowed = self.allowed.map(|(perm, key)| {
            snap.scan(perm, &key)
                .flat_map(|batch| {
                    check();
                    let [_, _, ids] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
                    ids
                })
                .peekable()
        });
        let mut table = Vec::with_capacity(limit);
        let mut values = [UNBOUND; MAX_RUN];
        while let Some(&(x, _)) = first.peek() {
            if let Some(keys) = &mut allowed {
                while keys.next_if(|&id| id < x).is_some() {}
                if keys.peek() != Some(&x) {
                    first.next();
                    continue;
                }
            }
            while last.next_if(|&(id, _)| id < x).is_some() {}
            let mut n = 0;
            while let Some((_, b)) = last.next_if(|&(id, _)| id == x) {
                *values.get_mut(n)? = b;
                n += 1;
            }
            while let Some((_, a)) = first.next_if(|&(id, _)| id == x) {
                if table.len() + n > limit {
                    return None;
                }
                table.extend(values[..n].iter().map(|&b| [x, a, b]));
            }
        }
        Some(table)
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn paired_cycle(
        &self,
        pats: &[[Slot; 3]],
        order: &[usize],
        counts: &[u64],
        row: Option<&[TermId]>,
    ) -> Option<(Vec<TermId>, u64)> {
        let budget = self.budget?;
        let vars: [usize; 4] = order.try_into().ok()?;
        if row.is_some_and(|r| vars.iter().any(|&v| r[v] != UNBOUND)) {
            return None;
        }
        let arms = Arms::recognize(pats, counts, vars)?;
        let available = budget.available();
        let limit = (2 * arms.rows)
            .min(MAX_ENTRIES)
            .min(available / (BYTES * 2));
        if limit < arms.rows {
            return None;
        }
        let mut held = budget.try_charge(limit * BYTES).ok()?;
        self.check();
        let mut table = arms.scan(self.snap, limit as usize, || self.check())?;
        let mut index: Vec<_> = (0..table.len() as u32).collect();
        self.check();
        index.par_sort_unstable_by_key(|&i| {
            let [_, a, b] = table[i as usize];
            (a, b, i)
        });
        self.check();
        let mut ranges = if row.is_some() {
            vec![0..0; table.len()]
        } else {
            Vec::new()
        };
        let mut count = 0;
        let mut start = 0;
        for (i, group) in index
            .chunk_by(|&l, &r| table[l as usize][1..] == table[r as usize][1..])
            .enumerate()
        {
            if i.is_multiple_of(LF_CHECK_ROWS) {
                self.check()
            }
            let n = group.len() as u64;
            count += n * n;
            if row.is_some() {
                let stop = start + group.len() as u32;
                for &j in group {
                    ranges[j as usize] = start..stop;
                }
                start = stop;
            }
        }
        let Some(row) = row else {
            return Some((Vec::new(), count));
        };
        let ids = usize::try_from(count).ok()?.checked_mul(self.w)?;
        // Reclaim unused table space when it could change admission.
        let output_bytes = (ids as u64).saturating_mul(8);
        if output_bytes > budget.available() {
            table.shrink_to_fit();
        }
        let occupied =
            (table.capacity() * 24 + index.capacity() * 4 + ranges.capacity() * 8) as u64;
        if held
            .try_resize(occupied.saturating_add(output_bytes))
            .is_err()
        {
            // Only the complete result can prove a refusal. If holding
            // our table would put us over, resume the ordinary traversal.
            drop(held);
            self.check_budget(ids);
            return None;
        }
        let [x, a, y, b] = vars;
        let mut output = Vec::with_capacity(ids);
        let mut from = 0;
        for group in table.chunk_by(|l, r| l[..2] == r[..2]) {
            let runs = &mut ranges[from..from + group.len()];
            from += group.len();
            // For a fixed first attribute, increasing witness index
            // orders matches by source and then by the second attribute.
            while let Some(run) = runs
                .iter_mut()
                .filter(|r| r.start < r.end)
                .min_by_key(|r| index[r.start as usize])
            {
                if output.len().is_multiple_of(LF_CHECK_ROWS) {
                    self.check()
                }
                let [right, first, last] = table[index[run.start as usize] as usize];
                run.start += 1;
                let offset = output.len();
                output.extend_from_slice(row);
                output[offset + x] = group[0][0];
                output[offset + a] = first;
                output[offset + y] = right;
                output[offset + b] = last;
            }
        }
        debug_assert_eq!(output.len(), ids);
        Some((output, count))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{MemoryBudget, OverBudgetStop, bgp::sorted_probe_tests::Triples};
    use std::panic::{AssertUnwindSafe, catch_unwind};

    const ORDER: [usize; 4] = [3, 1, 4, 2];

    fn orient<T>(mut t: [T; 3], backward: bool) -> [T; 3] {
        if backward {
            t.swap(0, 2)
        }
        t
    }

    fn fixture(mask: u8) -> (Triples, Vec<[Slot; 3]>) {
        let mut triples = Vec::new();
        for i in 1..=LF_PAR_MIN as u64 {
            triples.push(orient([i, 10, i / 4 + 1], mask & 1 != 0));
            triples.push(orient([i, 11, i / 3 + 1], mask & 2 != 0));
            if i % 5 == 0 {
                triples.push(orient([i, 11, i + 50_000], mask & 2 != 0));
            }
            if i % 7 == 0 {
                triples.push(orient([i, 10, i + 60_000], mask & 1 != 0));
            }
            if i % 11 != 0 {
                triples.push(orient([i, 12, 13], mask & 4 != 0));
            }
        }
        let c = |i| Slot::Const(Some(TermId(i)));
        let v = Slot::Var;
        let mut pats = Vec::new();
        for center in [3, 4] {
            pats.push(orient([v(center), c(10), v(1)], mask & 1 != 0));
            pats.push(orient([v(center), c(11), v(2)], mask & 2 != 0));
            pats.push(orient([v(center), c(12), c(13)], mask & 4 != 0));
        }
        (Triples::new(&triples), pats)
    }

    #[test]
    fn paired_cycle_matches_ordinary_traversal_in_order_with_duplicates_and_hidden_slots() {
        for mask in [0, 3, 5, 6] {
            let (snap, pats) = fixture(mask);
            let plan = Bgp {
                snap: &snap,
                w: 5,
                ranges: None,
                sorted_probe: true,
                interrupt: None,
                budget: None,
            };
            let mut initial = [UNBOUND; 5];
            initial[0] = TermId(42);
            let counts: Vec<_> = plan.const_counts(&pats).collect();
            let expected = plan.leapfrog(&pats, &initial, Some(ORDER.to_vec()));
            let limit = MemoryBudget::new(8 << 20);
            let bounded = Bgp {
                budget: Some(&limit),
                ..plan
            };
            let (out, n) = bounded
                .paired_cycle(&pats, &ORDER, &counts, Some(&initial))
                .unwrap();
            assert_eq!(out, expected);
            assert_eq!(n * 5, expected.len() as u64);
            assert_eq!(bounded.count_leapfrog(&pats, Some(ORDER.to_vec())), n);
            assert!(n > LF_PAR_MIN as u64);
            assert_eq!(limit.used(), 0);
        }
    }

    #[test]
    fn paired_cycle_charges_only_exact_output_on_refusal_and_declines_uncertain_plans() {
        let (snap, pats) = fixture(0);
        let initial = [UNBOUND; 5];
        let limit = MemoryBudget::new(8 << 20);
        let plan = Bgp {
            snap: &snap,
            w: 5,
            ranges: None,
            sorted_probe: true,
            interrupt: None,
            budget: Some(&limit),
        };
        let counts: Vec<_> = plan.const_counts(&pats).collect();
        let (expected, n) = plan
            .paired_cycle(&pats, &ORDER, &counts, Some(&initial))
            .unwrap();
        let bytes = n * 40;
        let _keep = limit.try_charge(limit.available() - bytes).unwrap();
        let before = limit.used();
        let run = || plan.paired_cycle(&pats, &ORDER, &counts, Some(&initial));
        // The result alone fits, so the temporary table must release its
        // charge and let the ordinary traversal complete.
        assert!(run().is_none());
        assert_eq!(limit.used(), before);
        assert_eq!(
            plan.leapfrog(&pats, &initial, Some(ORDER.to_vec())),
            expected
        );
        let extra = limit.try_charge(1).unwrap();
        let err = catch_unwind(AssertUnwindSafe(run)).unwrap_err();
        let refusal = err.downcast::<OverBudgetStop>().unwrap().0;
        assert_eq!((refusal.requested, refusal.available), (bytes, bytes - 1));
        drop(extra);
        assert_eq!(limit.used(), before);
        assert!(Arms::recognize(&pats[..5], &counts[..5], ORDER).is_none());
        let mut miss = pats.clone();
        miss[4].swap(0, 2);
        assert!(Arms::recognize(&miss, &counts, ORDER).is_none());
        assert!(Arms::recognize(&pats, &counts, [3, 4, 1, 2]).is_none());
        let mut skew = counts.clone();
        skew[1] = counts[0] * 10;
        skew[4] = skew[1];
        assert!(Arms::recognize(&pats, &skew, ORDER).is_none());
        let mut bound = initial;
        bound[1] = TermId(1);
        assert!(
            plan.paired_cycle(&pats, &ORDER, &counts, Some(&bound))
                .is_none()
        );
        let interrupt = crate::Interrupt::new();
        interrupt.cancel();
        let cancelled = Bgp {
            interrupt: Some(&interrupt),
            ..plan
        };
        let err = catch_unwind(AssertUnwindSafe(|| {
            cancelled.paired_cycle(&pats, &ORDER, &counts, None)
        }))
        .unwrap_err();
        assert!(err.is::<crate::Interrupted>());
        assert_eq!(limit.used(), before);
    }

    #[test]
    fn unfiltered_arms_cross_disjoint_runs_and_stop_on_skew_or_full_table() {
        // Both input lists have gaps. The two hits in each list give
        // four witnesses for the only shared source.
        let mut triples = vec![
            [1, 10, 5],
            [2, 10, 3],
            [2, 10, 4],
            [4, 10, 5],
            [6, 11, 2],
            [7, 11, 2],
            [9, 11, 3],
            [1, 11, 8],
        ];
        let arms = Arms {
            first: (Perm::Pso, TermId(10)),
            last: (Perm::Pos, TermId(11)),
            allowed: None,
            rows: 4,
        };
        let snap = Triples::new(&triples);
        let out = arms.scan(&snap, 4, || {}).unwrap();
        assert_eq!(
            out,
            [[2, 3, 6], [2, 3, 7], [2, 4, 6], [2, 4, 7]].map(|r| r.map(TermId))
        );
        assert!(arms.scan(&snap, 3, || {}).is_none());
        triples.extend((20..=20 + MAX_RUN as u64).map(|b| [b, 11, 4]));
        assert!(arms.scan(&Triples::new(&triples), 1000, || {}).is_none());
    }
}
