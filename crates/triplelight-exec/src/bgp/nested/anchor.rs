//! A three-pattern suffix can test a small endpoint constraint before
//! expanding its middle edge. The probe order stays the same as the
//! greedy plan. Keep every matching pair, including hidden path variables.
use crate::bgp::{
    Bgp, CHECK_ROWS, DISCONNECTED_COST, PROBE_ROWS, Perm, Slot, Snapshot, TermId, UNBOUND,
    member_key, storage_failure,
};
use std::collections::HashSet;

struct Edge {
    key: usize,
    free: usize,
    predicate: TermId,
    order: Perm,
}

impl Edge {
    fn from(pat: &[Slot; 3], known: impl Fn(usize) -> bool) -> Option<Self> {
        let [Slot::Var(s), Slot::Const(Some(predicate)), Slot::Var(o)] = *pat else {
            return None;
        };
        let (key, free, order) = match (known(s), known(o)) {
            (true, false) => (s, o, Perm::Pso),
            (false, true) => (o, s, Perm::Pos),
            _ => return None,
        };
        Some(Self {
            key,
            free,
            predicate,
            order,
        })
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Starting with a bound key, follow two edges to a unary constraint.
    /// Read the last edge backwards for the admissible endpoint IDs, then
    /// intersect each first edge list with the surviving middle IDs.
    pub(super) fn anchored_tail(
        &self,
        first: &[Slot; 3],
        a: &[Slot; 3],
        b: &[Slot; 3],
        bound: &HashSet<usize>,
        rows: &[TermId],
    ) -> Option<Vec<TermId>> {
        let budget = self.budget?;
        let w = self.w;
        if w == 0 || rows.len() / w < 128 {
            return None;
        }
        let front = Edge::from(first, |v| bound.contains(&v))?;
        let (last, (end, (order, prefix))) = if let Some(key) = member_key(a) {
            (b, key)
        } else {
            (a, member_key(b)?)
        };
        let back = Edge::from(last, |v| v == end)?;
        if back.free != front.free || bound.contains(&end) {
            return None;
        }
        let n = rows.len() / w;
        let seeds = self.count(order, &prefix);
        if seeds == 0 || seeds > n.min(4096) as u64 {
            return None;
        }
        let total = self.count(back.order, &[back.predicate]);
        // For every possible first output the connected estimate is at
        // most 'total'. Thus the ordinary greedy plan selects the second
        // edge before the still-disconnected unary list, even on ties
        // elsewhere in the query.
        if total < seeds * PROBE_ROWS || total >= seeds * DISCONNECTED_COST {
            return None;
        }
        let spare = (budget.available() / 8).saturating_sub(rows.len() as u64);
        // Allow for temporary IDs, sorted pairs, keys and vector growth.
        // Decline speculation before allocating an unbounded reverse list.
        let limit = (spare / 16)
            .min((n as u64).saturating_mul(PROBE_ROWS))
            .min(1 << 16) as usize;
        if limit == 0 {
            return None;
        }
        for (i, row) in rows.chunks_exact(w).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) {
                self.check()
            }
            if row[front.key] == UNBOUND || row[front.free] != UNBOUND || row[end] != UNBOUND {
                return None;
            }
        }

        let mut pairs = Vec::new();
        {
            let mut reverse = self.snap.probe(back.order);
            let mut ids = Vec::new();
            for batch in self.snap.scan(order, &prefix) {
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &id in &batch.cols[2] {
                    self.check();
                    if !reverse
                        .collect_tail(&[back.predicate, id], limit - pairs.len(), &mut ids)
                        .unwrap_or_else(|e| storage_failure(e))
                    {
                        return None;
                    }
                    pairs.extend(ids.iter().map(|&middle| [middle, id]));
                }
            }
        }
        if pairs.is_empty() {
            return Some(Vec::new());
        }
        pairs.sort_unstable();
        let mut keys: Vec<_> = pairs.iter().map(|p| p[0]).collect();
        keys.dedup();
        let bytes = (pairs.capacity() * 2 + keys.capacity()) as u64 * 8;
        let _support = budget.try_charge(bytes).ok()?;
        let room = (budget.available() / 8).checked_sub(rows.len() as u64)?;
        let mut probe = self.snap.probe(front.order);
        let mut out = Vec::new();
        let mut visits = 0usize;
        for (i, row) in rows.chunks_exact(w).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) {
                self.check()
            }
            let prefix = [front.predicate, row[front.key]];
            let mut fits = true;
            let mut emit = |middle| {
                visits += 1;
                if visits.is_multiple_of(4096) {
                    self.check()
                }
                if !fits {
                    return;
                }
                let at = pairs.partition_point(|p| p[0] < middle);
                for &[key, endpoint] in &pairs[at..] {
                    if key != middle {
                        break;
                    }
                    let start = out.len();
                    if start.saturating_add(w) as u64 > room {
                        fits = false;
                        break;
                    }
                    if start.is_multiple_of(4096) {
                        self.check()
                    }
                    out.extend_from_slice(row);
                    out[start + front.free] = middle;
                    out[start + end] = endpoint;
                }
            };
            if !probe
                .intersect_tail(&prefix, &keys, &mut emit)
                .unwrap_or_else(|e| storage_failure(e))
            {
                probe
                    .visit(&prefix, &mut emit)
                    .unwrap_or_else(|e| storage_failure(e));
            }
            // A later join can drop its own input sooner. Release all
            // speculative data and use that plan for a close budget.
            if !fits {
                return None;
            }
        }
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        MemoryBudget, OverBudgetStop,
        bgp::{Consumer, sorted_probe_tests::Triples},
    };
    use std::panic::{AssertUnwindSafe, catch_unwind};

    fn orient<T>(mut triple: [T; 3], reverse: bool) -> [T; 3] {
        if reverse {
            triple.swap(0, 2);
        }
        triple
    }

    fn fixture(mask: u8) -> (Triples, [[Slot; 3]; 3], Vec<TermId>) {
        let mut edges = Vec::new();
        for key in 1..=8 {
            for middle in 100..116 {
                edges.push(orient([key, 11, middle], mask & 1 != 0));
            }
        }
        for middle in 100..116 {
            for tail in 200..208 {
                edges.push(orient([middle, 12, tail], mask & 2 != 0));
            }
        }
        for end in 300..304 {
            edges.push(orient([end, 13, 14], mask & 4 != 0));
        }
        for (middle, end) in [(101, 301), (101, 300), (115, 302)] {
            edges.push(orient([middle, 12, end], mask & 2 != 0));
        }
        let c = |k| Slot::Const(Some(TermId(k)));
        let v = Slot::Var;
        let pats = [
            orient([v(2), c(11), v(0)], mask & 1 != 0),
            orient([v(0), c(12), v(3)], mask & 2 != 0),
            orient([v(3), c(13), c(14)], mask & 4 != 0),
        ];
        let input = (0..256)
            .flat_map(|i| [UNBOUND, TermId(500 + i), TermId(1 + i * 7 % 10), UNBOUND])
            .collect();
        (Triples::new(&edges), pats, input)
    }

    #[test]
    fn all_directions_keep_multiplicity_row_order_and_hidden_slots() {
        for mask in 0..8 {
            let (snap, [first, last, test], input) = fixture(mask);
            let plan = Bgp {
                snap: &snap,
                w: 4,
                ranges: None,
                sorted_probe: true,
                interrupt: None,
                budget: None,
            };
            let rows = plan.extend_seq(&first, &input);
            let rows = plan.extend_seq(&last, &rows);
            let expected = plan.extend_seq(&test, &rows);
            assert_eq!(
                expected.len(),
                input
                    .as_chunks::<4>()
                    .0
                    .iter()
                    .filter(|r| r[2].0 <= 8)
                    .count()
                    * 12
            );
            let limit = MemoryBudget::new(48 << 10);
            let bounded = Bgp {
                budget: Some(&limit),
                ..plan
            };
            let failure = catch_unwind(AssertUnwindSafe(|| bounded.extend(&first, &input)));
            assert!(failure.unwrap_err().is::<OverBudgetStop>());
            for pats in [[first, last, test], [test, first, last]] {
                let mut consumer = Consumer {
                    filter: None,
                    distinct: None,
                };
                let actual = bounded.eval_greedy_with(
                    &pats,
                    &[],
                    false,
                    input.clone(),
                    &mut consumer,
                    &mut None,
                    None,
                );
                assert_eq!(actual, expected);
                assert_eq!(limit.used(), 0);
            }
        }
    }

    #[test]
    fn declines_uncertain_shapes_and_releases_the_table_on_fallback() {
        let (snap, [first, last, test], input) = fixture(0);
        let bound = HashSet::from([1, 2]);
        let budget = MemoryBudget::new(16 << 10);
        let plan = Bgp {
            snap: &snap,
            w: 4,
            ranges: None,
            sorted_probe: false,
            interrupt: None,
            budget: Some(&budget),
        };
        // The table fits, but the admitted output does not.
        assert!(
            plan.anchored_tail(&first, &last, &test, &bound, &input)
                .is_none()
        );
        assert_eq!(budget.used(), 0);
        let _held = budget.try_charge((8 << 10) - 128).unwrap();
        // One reverse value fits; the next must abandon speculation.
        assert!(
            plan.anchored_tail(&first, &last, &test, &bound, &input)
                .is_none()
        );
        assert_eq!(budget.used(), (8 << 10) - 128);
        let large = MemoryBudget::new(1 << 20);
        let wide = Bgp {
            budget: Some(&large),
            ..plan
        };
        for (slot, id) in [(0, TermId(101)), (2, UNBOUND), (3, TermId(301))] {
            let mut partial = input.clone();
            partial[4 * 201 + slot] = id;
            assert!(
                wide.anchored_tail(&first, &last, &test, &bound, &partial)
                    .is_none()
            );
        }
        let mut loop_edge = last;
        loop_edge[2] = last[0];
        assert!(
            wide.anchored_tail(&first, &loop_edge, &test, &bound, &input)
                .is_none()
        );
        let interrupt = crate::Interrupt::new();
        interrupt.cancel();
        let cancelled = Bgp {
            interrupt: Some(&interrupt),
            ..wide
        };
        let stop = catch_unwind(AssertUnwindSafe(|| {
            cancelled.anchored_tail(&first, &last, &test, &bound, &input)
        }));
        assert!(stop.unwrap_err().is::<crate::Interrupted>());
        assert_eq!(large.used(), 0);
    }

    #[test]
    fn filters_and_path_selections_keep_their_own_consumption_points() {
        let (snap, pats, input) = fixture(0);
        let budget = MemoryBudget::new(1 << 20);
        let plan = Bgp {
            snap: &snap,
            w: 4,
            ranges: None,
            sorted_probe: true,
            interrupt: None,
            budget: Some(&budget),
        };
        let mut after_first = 0;
        let mut filter = |rows: &mut Vec<TermId>, bound: &HashSet<usize>| {
            if bound.contains(&0) && !bound.contains(&3) {
                after_first += rows.len();
                rows.clear();
            }
        };
        let mut post = Consumer {
            filter: Some(&mut |rows, bound, _| filter(rows, bound)),
            distinct: None,
        };
        let empty =
            plan.eval_greedy_with(&pats, &[], false, input.clone(), &mut post, &mut None, None);
        assert!(empty.is_empty());
        assert!(after_first > input.len());

        let mut selected: Option<crate::bgp::Selection<'_>> =
            Some((3, Box::new(|v| v == TermId(301))));
        let mut plain = Consumer {
            filter: None,
            distinct: None,
        };
        let actual = plan.eval_greedy_with(
            &pats,
            &[],
            false,
            input.clone(),
            &mut plain,
            &mut selected,
            None,
        );
        let expected: Vec<_> = input
            .as_chunks::<4>()
            .0
            .iter()
            .filter(|r| r[2].0 <= 8)
            .flat_map(|r| [TermId(101), r[1], r[2], TermId(301)])
            .collect();
        assert_eq!(actual, expected);
        assert!(selected.is_none());
        assert_eq!(budget.used(), 0);
    }
}
