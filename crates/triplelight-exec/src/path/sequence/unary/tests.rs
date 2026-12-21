use super::*;
use crate::{MemoryBudget, bgp::sorted_probe_tests::Triples};

fn link(id: u64) -> P {
    P::Link(Some(TermId(id)))
}
fn inv(p: P) -> P {
    P::Rev(Box::new(p))
}
fn seq(a: P, b: P) -> P {
    P::Seq(Box::new(a), Box::new(b))
}
fn alt(a: P, b: P) -> P {
    P::Alt(Box::new(a), Box::new(b))
}
fn star(p: P) -> P {
    P::Star(Box::new(p))
}
fn plus(p: P) -> P {
    P::Plus(Box::new(p))
}
fn once(p: P) -> P {
    P::Opt(Box::new(p))
}

fn fixture(triples: &[[u64; 3]], bytes: u64, run: impl FnOnce(&Scope<'_, Triples>)) {
    let graph = Triples::new(triples);
    let budget = MemoryBudget::new(bytes).with_accounting();
    run(&Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    });
    assert_eq!(budget.used(), 0);
}

#[test]
fn interior_support_and_weights_match_a_boolean_matrix_on_every_three_node_graph() {
    let ids = [1, 3, u64::MAX];
    for mask in 0..512 {
        let mut triples = Vec::new();
        let mut edge = [[false; 3]; 3];
        for i in 0..3 {
            for j in 0..3 {
                if mask & (1 << (3 * i + j)) != 0 {
                    edge[i][j] = true;
                    triples.push([ids[i], 10, ids[j]]);
                    triples.push([ids[j], 11, ids[i]]);
                }
                if (i + j) % 2 == 0 {
                    triples.push([ids[i], 12, ids[j]]);
                }
            }
        }
        // Floyd-Warshall, starting without the identity. The diagonal
        // therefore recognizes cycles as well as explicit self-loops.
        let mut path = edge;
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    path[i][j] |= path[i][k] && path[k][j];
                }
            }
        }
        let step = || alt(link(10), alt(inv(link(11)), link(10)));
        let expr = || {
            alt(
                alt(plus(step()), once(step())),
                seq(alt(link(12), link(12)), star(step())),
            )
        };
        fixture(&triples, 4096, |scope| {
            for t in 0..3 {
                let expected = 1
                    + (0..3)
                        .filter(|&j| j != t && path[j][t] && edge.iter().any(|a| a[j]))
                        .count();
                for back in [false, true] {
                    let p = if back { inv(expr()) } else { expr() };
                    let plan = Plan::compile(&p, back, Mode::Bag).unwrap();
                    let mut f = Factors::new(scope, plan, TermId(ids[t])).unwrap();
                    assert_eq!(f.support.size(), expected);
                    for i in [0, 2, 1, 0, 0] {
                        let mid = (0..3)
                            .filter(|&j| (i + j) % 2 == 0 && (j == t || path[j][t]))
                            .count();
                        let weight =
                            usize::from(path[i][t]) + usize::from(i == t || edge[i][t]) + 2 * mid;
                        assert_eq!(
                            f.weight(TermId(ids[i]), || {}),
                            weight as u128,
                            "mask={mask} {i}->{t}"
                        );
                    }
                }
            }
        });
    }
}

#[test]
fn inverse_sequences_distribute_without_collapsing_alternatives() {
    let ids = [1, 2];
    for graph in 0..256 {
        let mut triples = Vec::new();
        let mut matrices = [[[0u128; 2]; 2]; 2];
        for i in 0..8 {
            if graph & (1 << i) != 0 {
                let (p, x, y) = (i / 4, (i / 2) % 2, i % 2);
                triples.push([ids[x], 10 + p as u64, ids[y]]);
                matrices[p][x][y] = 1;
            }
        }
        let [p, q] = matrices;
        fixture(&triples, 8192, |scope| {
            for t in 0..2 {
                let expr = alt(
                    link(10),
                    seq(alt(link(10), link(10)), alt(inv(link(11)), link(10))),
                );
                let plan = Plan::compile(&expr, true, Mode::Both).unwrap();
                let mut f = Factors::new(scope, plan, TermId(ids[t])).unwrap();
                for x in 0..2 {
                    let sum: u128 = (0..2).map(|j| p[t][j] * 2 * (q[x][j] + p[j][x])).sum();
                    assert_eq!(f.weight(TermId(ids[x]), || {}), p[t][x] + sum);
                }
            }
        });
    }
}

#[test]
fn productive_domain_does_not_keep_external_sources() {
    // All leaves reach the target through 2000, but only 2000 and
    // the target can appear as a destination of a real first edge.
    let mut triples: Vec<_> = (1..=512).map(|x| [x, 10, 2000]).collect();
    triples.push([2000, 10, 3000]);
    let p = plus(link(10));
    fixture(&triples, 4096, |scope| {
        let mut f = Factors::new(
            scope,
            Plan::compile(&p, false, Mode::Tail).unwrap(),
            TermId(3000),
        )
        .unwrap();
        assert_eq!(f.support.size(), 2);
        assert!(f.support.probes() <= 6);
        for i in 1..=512 {
            assert_eq!(f.weight(TermId(i), || {}), 1);
        }
        assert_eq!(f.weight(TermId(3000), || {}), 0);
        assert_eq!(f.support.size(), 2);
    });
}

#[test]
fn refusal_unsupported_shapes_missing_steps_and_direct_map_collisions() {
    let p = plus(link(10));
    let triples = [[1, 10, 2], [2, 10, 3], [3, 10, 4], [4, 10, 5], [5, 10, 6]];
    for bytes in [0, 191, 192, 255, 800] {
        fixture(&triples, bytes, |scope| {
            let plan = Plan::compile(&p, false, Mode::Tail).unwrap();
            assert!(Factors::new(scope, plan, TermId(6)).is_none());
        });
    }
    let empty = alt(
        once(P::Link(None)),
        alt(star(P::Link(None)), plus(P::Link(None))),
    );
    fixture(&triples, 4096, |scope| {
        let mut f = Factors::new(
            scope,
            Plan::compile(&empty, false, Mode::Bag).unwrap(),
            TermId(17),
        )
        .unwrap();
        for (id, n) in [(17, 2), (19, 0), (17, 2), (17, 2)] {
            assert_eq!(f.weight(TermId(id), || {}), n);
        }
        assert_eq!(f.hits, 1);
    });
    let wide = (0..8).fold(link(11), |p, _| alt(p, link(11)));
    let multi = alt(plus(link(10)), star(link(11)));
    let many = alt(link(11), seq(link(10), seq(link(11), link(12))));
    for expr in [wide, multi, many] {
        assert!(Plan::compile(&expr, false, Mode::Both).is_none())
    }
    assert!(Plan::compile(&p, false, Mode::Bag).is_none());
    assert!(Plan::compile(&empty, false, Mode::Tail).is_none());
}

#[test]
fn a_reverse_component_can_cost_more_than_one_dead_source() {
    let triples: Vec<_> = (1..=128).map(|i| [i, 10, i + 1]).collect();
    let snap = Triples::new(&triples);
    let target = TermId(129);
    let source = TermId(333);
    let better = MemoryBudget::new(1 << 20).with_accounting();
    let worse = MemoryBudget::new(1 << 20).with_accounting();
    {
        let steps = Links::compile(&link(10), false).unwrap();
        let held = Some(
            better
                .try_charge(4 * crate::path::Membership::NODE_BYTES)
                .unwrap(),
        );
        let mut baseline = crate::path::Membership::new(&snap, steps, target, true, held);
        assert!(!baseline.reaches(source, || {}));
        let plan = Plan::compile(&star(link(10)), false, Mode::Tail).unwrap();
        let scope = Scope {
            graph: &snap,
            budget: Some(&worse),
            interrupt: None,
        };
        let mut factor = Factors::new(&scope, plan, target).unwrap();
        assert_eq!(factor.weight(source, || {}), 0);
        assert_eq!(factor.support.size(), 128);
        // One predecessor hit, one incoming-domain probe, then
        // one exhaustion probe for every visited vertex.
        assert_eq!(factor.support.probes(), 3 * 128);
    }
    assert_eq!((better.used(), worse.used()), (0, 0));
    let old = better.report().unwrap().peak_reserved_bytes;
    let new = worse.report().unwrap().peak_reserved_bytes;
    assert_eq!((old, new), (768, 12288));
}

#[test]
fn cancellation_during_a_prefix_never_commits_its_partial_count() {
    use crate::{Interrupt, limits::Interrupted};
    use std::{
        cell::Cell,
        panic::{AssertUnwindSafe, catch_unwind},
    };
    let triples: Vec<_> = (1..=1024).map(|i| [77, 10, i]).collect();
    fixture(&triples, 65536, |scope| {
        let plan =
            Plan::compile(&alt(link(10), seq(link(10), link(11))), false, Mode::Bag).unwrap();
        let mut f = Factors::new(scope, plan, TermId(77)).unwrap();
        let stop = Interrupt::new();
        let calls = Cell::new(0usize);
        let failed = catch_unwind(AssertUnwindSafe(|| {
            f.weight(TermId(77), || {
                if calls.replace(calls.get() + 1) > 0 {
                    stop.cancel()
                }
                stop.check();
            })
        }));
        assert!(failed.unwrap_err().is::<Interrupted>());
        assert_eq!(f.hits, 0);
        assert_eq!(f.weight(TermId(77), || {}), 1);
        assert_eq!(f.hits, 0);
    });
}
