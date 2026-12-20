//! Opt-in alternatives for a mandatory, unsliced top-level projection.
//! Greedy scores a continuation using one sample. A high-degree key
//! elsewhere in a two-edge chain can force its second step over budget.
//! Prove that overrun with bounded degree probes before choosing the
//! other endpoint. The alternative is still subject to the same budget.
use super::{
    Bgp, Mode, OnceLock, Slot, Snapshot, TermId, Trace, event, member_key, storage_failure,
    unary_key,
};
use crate::bgp::{CHECK_ROWS, DISCONNECTED_COST, Perm};

#[derive(Clone, Copy)]
enum Policy {
    Guarded,
    Pair,
}

pub(in crate::bgp::nested) enum Start {
    Empty,
    Declined,
    Joined {
        slot: usize,
        rows: Vec<TermId>,
        consumed: [usize; 2],
    },
}

#[derive(Debug, PartialEq, Eq)]
enum Choice {
    Empty,
    Chain([usize; 2]),
    Pair([usize; 2]),
}

fn binary([s, p, o]: [Slot; 3]) -> Option<(usize, TermId, usize)> {
    match (s, p, o) {
        (Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)) => Some((s, p, o)),
        _ => None,
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(in crate::bgp::nested) fn bounded_start(
        &self,
        mode: Mode,
        pats: &[[Slot; 3]],
        first: usize,
        trace: Option<&mut Trace>,
    ) -> Option<Start> {
        static POLICY: OnceLock<Option<Policy>> = OnceLock::new();
        let policy = (*POLICY.get_or_init(|| match std::env::var("TL_PACKED_ORDER").as_deref() {
            Ok("guarded") => Some(Policy::Guarded),
            Ok("pair") => Some(Policy::Pair),
            _ => None,
        }))?;
        let capacity = self.budget?.available() / 8 / self.w as u64;
        let (consumed, route) = match self.choose_start(pats, first, capacity, policy)? {
            Choice::Empty => {
                event("diagonal-empty", 0);
                return Some(Start::Empty);
            }
            Choice::Pair(pair) => (pair, "pair"),
            Choice::Chain(pair) => (pair, "chain"),
        };
        let Some((slot, rows)) = self.seed_pair(mode, pats, consumed, trace) else {
            // Packed-only storage declined before emission. Resume the
            // ordinary unfused plan without retrying the same projection.
            return Some(Start::Declined);
        };
        event(route, rows.len() / self.w);
        Some(Start::Joined {
            slot,
            rows,
            consumed,
        })
    }

    fn choose_start(
        &self,
        pats: &[[Slot; 3]],
        first: usize,
        capacity: u64,
        policy: Policy,
    ) -> Option<Choice> {
        if let Some((v, (perm, key))) = member_key(&pats[first]) {
            // A repeated-variable pattern on a different slot may be
            // empty even if millions of rows share its predicate. Check
            // at most one, and only when its raw product is a memory risk.
            let diagonal = pats.iter().find_map(|pat| {
                let (x, p, y) = binary(*pat)?;
                (x == y && x != v).then_some(p)
            });
            if diagonal.is_none() && matches!(policy, Policy::Guarded) {
                return None;
            }
            let count = self.count(perm, &key);
            if count == 0 || count >= capacity {
                return None;
            }
            if let Some(p) = diagonal {
                let total = self.count(Perm::Pso, &[p]);
                if total <= capacity / 4
                    && total.saturating_mul(count) > capacity
                    && !self.has_diagonal(p)
                {
                    return Some(Choice::Empty);
                }
            }
            if !matches!(policy, Policy::Pair) {
                return None;
            }
            // Only advance a unary restriction on the same variable.
            // Its intersection cannot contain more IDs than the original
            // first step. Other join steps retain normal budget checks.
            let partner = pats
                .iter()
                .enumerate()
                .filter(|(i, _)| *i != first)
                .filter_map(|(i, pat)| {
                    let (perm, key) = unary_key(pat, v)?;
                    Some((self.count(perm, &key), i))
                })
                .min()?
                .1;
            return Some(Choice::Pair([first, partner]));
        }
        if pats.len() != 4 {
            return None;
        }
        let (s, p, o) = binary(pats[first])?;
        let mut unary = pats.iter().enumerate().filter_map(|(i, pat)| {
            let (v, (perm, key)) = member_key(pat)?;
            Some((self.count(perm, &key), i, v))
        });
        let a = unary.next()?;
        let b = unary.next()?;
        let (n, left, v) = a.min(b);
        let right = a.max(b).1;
        if s == o || v == s || v == o || a.2 != b.2 || n == 0 || n >= capacity {
            return None;
        }
        let other = (0..4).find(|&i| i != first && i != left && i != right)?;
        let (x, q, y) = binary(pats[other])?;
        let (join, lookup) = if x == v {
            (y, Perm::Pos)
        } else if y == v {
            (x, Perm::Pso)
        } else {
            return None;
        };
        let scan = if join == s {
            Perm::Pso
        } else if join == o {
            Perm::Pos
        } else {
            return None;
        };
        let input = self.count(scan, &[p]);
        let total = self.count(lookup, &[q]);
        // No more than 65,536 distinct degree probes. Even the largest
        // possible connected estimate must beat either disconnected list.
        if input == 0
            || input > (1 << 16)
            || total < input * 8
            || total >= n.saturating_mul(DISCONNECTED_COST)
        {
            return None;
        }
        self.chain_exceeds((scan, p), (lookup, q), capacity)
            .then_some(Choice::Chain([left, right]))
    }

    fn has_diagonal(&self, p: TermId) -> bool {
        self.check();
        for batch in self.snap.scan(Perm::Pso, &[p]) {
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            self.check();
            if batch.cols[1]
                .iter()
                .zip(&batch.cols[2])
                .any(|(s, o)| s == o)
            {
                return true;
            }
        }
        false
    }

    fn chain_exceeds(
        &self,
        (scan, p): (Perm, TermId),
        (lookup, q): (Perm, TermId),
        cap: u64,
    ) -> bool {
        let mut previous = None;
        let mut degree = 0;
        let mut sum = 0u64;
        let mut cursor = self.snap.probe(lookup);
        for batch in self.snap.scan(scan, &[p]) {
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            for (i, &key) in batch.cols[1].iter().enumerate() {
                if i.is_multiple_of(CHECK_ROWS) {
                    self.check();
                }
                if previous != Some(key) {
                    degree = cursor
                        .count(&[q, key])
                        .unwrap_or_else(|e| storage_failure(e));
                    previous = Some(key);
                }
                sum = sum.saturating_add(degree);
                if sum > cap {
                    return true;
                }
            }
        }
        false
    }
}

#[cfg(test)]
mod tests {
    use super::super::tests::{fixture, plan};
    use super::*;
    use crate::bgp::sorted_probe_tests::Triples;

    fn c(id: u64) -> Slot {
        Slot::Const(Some(TermId(id)))
    }

    #[test]
    fn degree_bound_counts_all_duplicates_in_either_direction() {
        for mask in 0..4 {
            let orient = |mut row: [u64; 3], bit| {
                if mask & bit != 0 {
                    row.swap(0, 2)
                }
                row
            };
            let mut triples = vec![
                orient([2, 10, 7], 1),
                orient([2, 10, 8], 1),
                orient([3, 10, 9], 1),
            ];
            for key in 1..=32 {
                triples.push(orient([key, 11, 2], 2));
                if key <= 8 {
                    triples.push([key, 12, 1])
                }
                if key <= 6 {
                    triples.push([key, 13, 1])
                }
            }
            let snap = Triples::new(&triples);
            let bgp = plan(&snap);
            let [v, x, y] = [Slot::Var(0), Slot::Var(1), Slot::Var(2)];
            let mut pats = [
                [v, c(12), c(1)],
                [x, c(10), y],
                [v, c(11), x],
                [v, c(13), c(1)],
            ];
            if mask & 1 != 0 {
                pats[1].swap(0, 2)
            }
            if mask & 2 != 0 {
                pats[2].swap(0, 2)
            }
            assert_eq!(bgp.choose_start(&pats, 1, 64, Policy::Guarded), None);
            assert_eq!(
                bgp.choose_start(&pats, 1, 63, Policy::Guarded),
                Some(Choice::Chain([3, 0]))
            );
            assert_eq!(bgp.choose_start(&pats, 1, 6, Policy::Guarded), None);
            pats[2][0] = Slot::Var(3);
            assert_eq!(bgp.choose_start(&pats, 1, 63, Policy::Guarded), None);
        }
    }

    #[test]
    fn empty_diagonal_is_proof_only_after_complete_predicate_scan() {
        let [v, u] = [Slot::Var(0), Slot::Var(1)];
        let mut pats = [[v, c(12), c(1)], [u, c(10), u], [v, c(13), c(1)]];
        let mut triples = Vec::new();
        for i in 1..=20 {
            triples.push([i, 10, i + 1]);
            triples.push([i, 12, 1]);
            triples.push([i, 13, 1]);
        }
        let empty = Triples::new(&triples);
        let bgp = plan(&empty);
        assert_eq!(
            bgp.choose_start(&pats, 0, 100, Policy::Guarded),
            Some(Choice::Empty)
        );
        assert_eq!(bgp.choose_start(&pats, 0, 400, Policy::Guarded), None);
        assert_eq!(bgp.choose_start(&pats, 0, 79, Policy::Guarded), None);
        triples.push([99, 10, 99]);
        let nonempty = Triples::new(&triples);
        assert_eq!(
            plan(&nonempty).choose_start(&pats, 0, 100, Policy::Guarded),
            None
        );
        pats[1][2] = Slot::Var(2);
        assert_eq!(bgp.choose_start(&pats, 0, 100, Policy::Guarded), None);
    }

    #[test]
    fn pair_first_is_an_independent_policy_with_a_checked_row_bound() {
        let (snap, pats) = fixture(2);
        let bgp = plan(&snap);
        assert_eq!(bgp.choose_start(&pats, 1, 184, Policy::Guarded), None);
        assert_eq!(
            bgp.choose_start(&pats, 1, 184, Policy::Pair),
            Some(Choice::Pair([1, 0]))
        );
        assert_eq!(bgp.choose_start(&pats, 1, 183, Policy::Pair), None);
    }
}
