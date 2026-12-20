//! A mandatory product is empty if one component has no common center.
//! Reuse the bounded successor test from star counting before materializing
//! any of the other factors. An inconclusive test leaves the plan untouched.
use super::{Bgp, Perm, Slot, Snapshot, UNBOUND, unary_key};
use std::sync::OnceLock;

const MAX_PATTERNS: usize = 16;

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn disconnected_empty(&self, pats: &[[Slot; 3]]) -> bool {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        self.budget.is_some()
            && (3..=MAX_PATTERNS).contains(&pats.len())
            && *ENABLED.get_or_init(|| std::env::var("TL_CRJ_DISJOINT").as_deref() == Ok("1"))
            && self.empty_star_component(pats)
    }

    fn empty_star_component(&self, pats: &[[Slot; 3]]) -> bool {
        if !(3..=MAX_PATTERNS).contains(&pats.len())
            || !pats
                .iter()
                .all(|p| matches!(p[1], Slot::Const(Some(_))) && p[0] != p[2])
        {
            return false;
        }
        // Visit each potential center once. A spoke's other endpoint must
        // be constant or occur nowhere else, including other components.
        let mut prefixes = [(Perm::Spo, [UNBOUND; 3], 0); MAX_PATTERNS];
        for (first, pat) in pats.iter().enumerate() {
            'center: for candidate in [pat[0], pat[2]] {
                let Slot::Var(center) = candidate else {
                    continue;
                };
                if pats[..first].iter().any(|p| p.contains(&candidate)) {
                    continue;
                }
                let mut len = 0;
                for (i, p) in pats.iter().enumerate().skip(first) {
                    if !p.contains(&candidate) {
                        continue;
                    }
                    prefixes[len] = if let Some((perm, [a, b])) = unary_key(p, center) {
                        (perm, [a, b, UNBOUND], 2)
                    } else {
                        let [
                            s @ Slot::Var(_),
                            Slot::Const(Some(predicate)),
                            o @ Slot::Var(_),
                        ] = *p
                        else {
                            continue 'center;
                        };
                        let (leaf, order) = if s == candidate {
                            (o, Perm::Pso)
                        } else {
                            (s, Perm::Pos)
                        };
                        if pats
                            .iter()
                            .enumerate()
                            .any(|(j, p)| i != j && p.contains(&leaf))
                        {
                            continue 'center;
                        }
                        (order, [predicate, UNBOUND, UNBOUND], 1)
                    };
                    len += 1;
                }
                // Simple stars have a unique shared variable, so two
                // sweeps of each component use at most 2 * pats.len() seeks.
                if (2..pats.len()).contains(&len) && self.disjoint_centers(&prefixes[..len]) {
                    return true;
                }
            }
        }
        false
    }
}

#[cfg(test)]
mod tests {
    use super::super::sorted_probe_tests::Triples;
    use super::*;
    use crate::model::TermId;
    use Slot::{Const, Var};

    fn fixed(value: u64) -> Slot {
        Const(Some(TermId(value)))
    }

    fn test_plan(snap: &Triples) -> Bgp<'_, Triples> {
        Bgp {
            snap,
            w: 6,
            ranges: None,
            sorted_probe: false,
            interrupt: None,
            budget: None,
        }
    }

    fn spoke(predicate: u64, incoming: bool, anchored: bool, leaf: usize) -> [Slot; 3] {
        let end = if anchored { fixed(7) } else { Var(leaf) };
        if incoming {
            [end, fixed(predicate), Var(0)]
        } else {
            [Var(0), fixed(predicate), end]
        }
    }

    #[test]
    fn exhaustive_stars_never_prune_a_common_center() {
        // All ordered pairs of support sets on three keys, all orientations,
        // fixed and free leaves, and a nonempty disconnected factor.
        let mut pruned = 0;
        for a in 0..8 {
            for b in 0..8 {
                for flags in 0..16 {
                    let mut data = vec![[8, 30, 9]];
                    for (mask, incoming, predicate) in
                        [(a, flags & 1 != 0, 10), (b, flags & 2 != 0, 20)]
                    {
                        for key in 1..=3 {
                            if mask & (1 << (key - 1)) != 0 {
                                data.push(if incoming {
                                    [7, predicate, key]
                                } else {
                                    [key, predicate, 7]
                                });
                            }
                        }
                    }
                    let graph = Triples::new(&data);
                    let pats = [
                        spoke(10, flags & 1 != 0, flags & 4 != 0, 1),
                        [Var(3), fixed(30), Var(4)],
                        spoke(20, flags & 2 != 0, flags & 8 != 0, 2),
                    ];
                    let plan = test_plan(&graph);
                    let empty = plan.empty_star_component(&pats);
                    assert!(!empty || a & b == 0);
                    if a == 0 || b == 0 || a == 1 && b == 4 {
                        assert!(empty);
                    }
                    pruned += usize::from(empty);
                }
            }
        }
        assert!(pruned > 0);
    }

    #[test]
    fn misses_fall_back_for_dense_holes_and_nonstars() {
        let triples: Vec<_> = (1..=5)
            .flat_map(|i| [[2 * i, 10, 7], [7, 20, 2 * i + 1]])
            .collect();
        let graph = Triples::new(&triples);
        let plan = test_plan(&graph);
        let first = [Var(0), fixed(10), Var(1)];
        let second = [Var(2), fixed(20), Var(0)];
        let free = [Var(3), fixed(30), Var(4)];
        assert!(!plan.empty_star_component(&[first, second, free]));
        let absent = [Var(2), fixed(21), Var(0)];
        assert!(plan.empty_star_component(&[free, first, absent]));
        assert!(!plan.empty_star_component(&[first, absent]));
        assert!(!plan.empty_star_component(&[first, absent, [Var(0), fixed(40), Var(4)]]));
        assert!(!plan.empty_star_component(&[first, absent, [Var(1), fixed(40), Var(4)]]));
        assert!(!plan.empty_star_component(&[first, [Var(0), Var(2), Var(4)], free]));
        assert!(!plan.empty_star_component(&[first, [Var(0), fixed(21), Var(0)], free]));
        let mut too_many = vec![free; MAX_PATTERNS];
        too_many.extend([first, absent]);
        assert!(!plan.empty_star_component(&too_many));
    }

    #[test]
    fn interrupted_seek_does_not_certify_emptiness() {
        let graph = Triples::new(&[]);
        let stop = crate::Interrupt::new();
        stop.cancel();
        let plan = Bgp {
            interrupt: Some(&stop),
            ..test_plan(&graph)
        };
        let pats = [
            [Var(0), fixed(10), Var(1)],
            [Var(2), fixed(20), Var(0)],
            [Var(3), fixed(30), Var(4)],
        ];
        let error = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            plan.empty_star_component(&pats)
        }))
        .unwrap_err();
        assert!(error.is::<crate::Interrupted>());
    }
}
