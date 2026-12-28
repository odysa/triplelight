use super::*;
use crate::{Interrupt, MemoryBudget, bgp::sorted_probe_tests::Triples};

fn link(id: u64) -> P {
    P::Link(Some(TermId(id)))
}

fn alt(a: P, b: P) -> P {
    P::Alt(Box::new(a), Box::new(b))
}

fn seq(a: P, b: P) -> P {
    P::Seq(Box::new(a), Box::new(b))
}

fn edge(predicate: u64, leaf: usize) -> [Slot; 3] {
    [
        Slot::Var(0),
        Slot::Const(Some(TermId(predicate))),
        Slot::Var(leaf),
    ]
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
fn powers_share_suffixes_and_count_every_walk_on_all_three_node_graphs() {
    let ids = [1, 3, u64::MAX];
    let square = || seq(link(10), link(10));
    let path = alt(
        alt(link(10), alt(square(), square())),
        alt(seq(square(), link(10)), seq(square(), square())),
    );
    let trie = Trie::compile(&path, true).unwrap();
    assert_eq!(trie.len, 5);
    for mask in 0..512 {
        let mut triples = Vec::new();
        let mut edge = [[0usize; 3]; 3];
        for x in 0..3 {
            for y in 0..3 {
                if mask & (1 << (3 * x + y)) != 0 {
                    triples.push([ids[x], 10, ids[y]]);
                    edge[x][y] = 1;
                }
            }
        }
        fixture(&triples, 8192, |scope| {
            for t in 0..3 {
                let mut expected = Vec::new();
                // Independent forward matrix-vector products from each start.
                for (x, &id) in ids.iter().enumerate() {
                    let mut row = [0usize; 3];
                    row[x] = 1;
                    let mut total = 0;
                    for copies in [1, 2, 1, 1] {
                        row = std::array::from_fn(|j| (0..3).map(|i| row[i] * edge[i][j]).sum());
                        total += copies * row[t];
                    }
                    if total > 0 {
                        expected.push((TermId(id), total))
                    }
                }
                let mut work = 128;
                let actual = trie.preimage(scope, TermId(ids[t]), &mut work).unwrap();
                assert_eq!(&*actual, expected.as_slice(), "mask={mask}, t={t}");
            }
        });
    }
}

#[test]
fn mixed_links_nested_alternatives_and_inverse_orientation() {
    let inverse = || P::Rev(Box::new(link(11)));
    let path = alt(
        seq(alt(link(10), link(10)), inverse()),
        seq(link(11), inverse()),
    );
    for graph in 0..256 {
        let mut triples = Vec::new();
        let mut edges = [[[0usize; 2]; 2]; 2];
        for i in 0..8 {
            if graph & (1 << i) != 0 {
                let (p, x, y) = (i / 4, (i / 2) % 2, i % 2);
                edges[p][x][y] = 1;
                triples.push([x as u64 + 1, p as u64 + 10, y as u64 + 1]);
            }
        }
        let [p, q] = edges;
        fixture(&triples, 4096, |scope| {
            for reverse in [false, true] {
                let trie = Trie::compile(&path, reverse).unwrap();
                for t in 0..2 {
                    let mut work = 128;
                    let actual = trie.preimage(scope, TermId(t + 1), &mut work).unwrap();
                    let mut expected = Vec::new();
                    for x in 0..2 {
                        let (a, b) = if reverse {
                            (x, t as usize)
                        } else {
                            (t as usize, x)
                        };
                        let n = (0..2)
                            .map(|i| (2 * p[a][i] + q[a][i]) * q[b][i])
                            .sum::<usize>();
                        if n != 0 {
                            expected.push((TermId(x as u64 + 1), n))
                        }
                    }
                    assert_eq!(
                        &*actual,
                        expected.as_slice(),
                        "graph={graph}, t={t}, rev={reverse}"
                    );
                }
            }
        });
    }
}

#[test]
fn star_replays_the_unfiltered_greedy_order_and_independent_spokes() {
    let triples = [
        // Driver 20 first binds 1. It fails the finite path, but its
        // smaller 30 posting fixes order 20,30,10. At 2 it would flip.
        [1, 20, 99],
        [1, 10, 70],
        [1, 10, 71],
        [1, 30, 100],
        [2, 20, 8],
        [2, 20, 10],
        // 4 lies on no successful path. It remains a visible binding.
        [2, 10, 3],
        [2, 10, 4],
        [2, 10, 9],
        [3, 10, 9],
        [2, 30, 50],
        [2, 30, 51],
        [2, 30, 52],
        [2, 30, 53],
        // 50 matches by identity. Both routes from 51 and its cycle
        // jointly supply just one match of the closure.
        [51, 40, 54],
        [51, 40, 55],
        [54, 40, 50],
        [55, 40, 50],
        [55, 40, 51],
    ];
    let square = || seq(link(10), link(10));
    let trie = Trie::compile(&alt(link(10), alt(square(), square())), true).unwrap();
    let star = Star::read(0, [edge(10, 1), edge(20, 2), edge(30, 3)].into_iter()).unwrap();
    let walk = Walk::from_path(&P::Star(Box::new(link(40))), true).unwrap();
    fixture(&triples, 1 << 16, |scope| {
        let rows = star
            .execute(
                scope,
                &vec![UNBOUND; 5],
                &trie,
                TermId(9),
                Some((3, TermId(50), walk)),
                None,
                None,
            )
            .unwrap();
        let mut expected = Vec::new();
        for value in [8, 10] {
            for class in [50, 51] {
                for parent in [3, 4, 9] {
                    for _ in 0..3 {
                        expected.push(vec![
                            TermId(2),
                            TermId(parent),
                            TermId(value),
                            TermId(class),
                            UNBOUND,
                        ]);
                    }
                }
            }
        }
        assert_eq!(rows, expected);
    });
}

#[test]
fn shape_limits_and_missing_predicates() {
    let repeated = edge(10, 1);
    assert!(Star::read(0, [edge(10, 0)].into_iter()).is_none());
    assert!(Star::read(0, [repeated, repeated].into_iter()).is_none());
    assert!(Star::read(2, [repeated].into_iter()).is_none());
    assert!(Star::read(0, (1..5).map(|i| edge(10, i))).is_none());
    let too_wide = (0..WORDS).fold(link(10), |p, _| alt(p, link(10)));
    assert!(Trie::compile(&too_wide, true).is_none());
    assert!(Trie::compile(&alt(link(10), P::Star(Box::new(link(10)))), true).is_none());
    let path = alt(link(10), seq(P::Link(None), link(10)));
    let trie = Trie::compile(&path, true).unwrap();
    fixture(&[[1, 10, 2]], 4096, |scope| {
        let mut work = 16;
        let actual = trie.preimage(scope, TermId(2), &mut work).unwrap();
        assert_eq!(&*actual, &[(TermId(1), 1)]);
    });
}

#[test]
fn declines_discard_partial_rows_and_release_every_reservation() {
    let star = Star::read(0, [edge(10, 1)].into_iter()).unwrap();
    let path = alt(link(10), link(10));
    let trie = Trie::compile(&path, true).unwrap();
    let template = vec![UNBOUND; 2];
    let triples = [[1, 10, 3], [2, 10, 3], [2, 10, 4]];
    for bytes in [0, 63, 127] {
        fixture(&triples, bytes, |scope| {
            let mut work = 128;
            assert!(trie.preimage(scope, TermId(3), &mut work).is_none());
        });
    }
    fixture(&triples, 8192, |scope| {
        let mut work = 1;
        assert!(trie.preimage(scope, TermId(3), &mut work).is_none());
        // The second key exhausts work after the first row was staged.
        let hits = [(TermId(1), 1), (TermId(2), 1)];
        let mut work = 2;
        assert!(
            star.rows(scope, &template, &hits, |_, _| true, &mut work)
                .is_none()
        );
        let mut work = 32;
        let huge = [(TermId(2), usize::MAX)];
        assert!(
            star.rows(scope, &template, &huge, |_, _| true, &mut work)
                .is_none()
        );
        let mut overflow = scope.list::<Hit>(size_of::<Hit>() as u64);
        overflow.stage(|| (TermId(1), usize::MAX)).unwrap();
        overflow.stage(|| (TermId(1), 1)).unwrap();
        assert!(coalesce(&mut overflow, || {}).is_none());
    });
}

#[test]
fn cancellation_propagates_and_releases_the_frontier() {
    let graph = Triples::new(&[[1, 10, 2]]);
    let interrupt = Interrupt::new();
    interrupt.cancel();
    let budget = MemoryBudget::new(4096).with_accounting();
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: Some(&interrupt),
    };
    let trie = Trie::compile(&alt(link(10), link(10)), true).unwrap();
    let err = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let mut work = 16;
        let _ = trie.preimage(&scope, TermId(2), &mut work);
    }))
    .unwrap_err();
    assert!(err.is::<crate::limits::Interrupted>());
    assert_eq!(budget.used(), 0);
}

#[test]
fn a_dense_closure_or_unrelated_key_declines_instead_of_truncating() {
    let mut triples = vec![[1, 10, 2], [1, 20, 3]];
    triples.extend((4..=40).map(|x| [x, 30, 3]));
    let trie = Trie::compile(&alt(link(10), link(10)), true).unwrap();
    fixture(&triples, 8192, |scope| {
        for key in [1, 2] {
            let star = Star::read(0, [edge(20, 1)].into_iter()).unwrap();
            let walk = Walk::from_path(&P::Star(Box::new(link(30))), true).unwrap();
            assert!(
                star.execute(
                    scope,
                    &vec![UNBOUND; 3],
                    &trie,
                    TermId(2),
                    Some((key, TermId(3), walk)),
                    None,
                    None,
                )
                .is_none()
            );
        }
    });
}

#[test]
fn a_cyclic_positive_anchor_is_an_answer_but_not_a_second_expansion() {
    let dense: Vec<_> = (1..=8)
        .flat_map(|a| (1..=8).map(move |b| [a, 50, b]))
        .collect();
    fixture(&dense, 8192, |scope| {
        for reverse in [false, true] {
            let walk = || Walk::from_path(&P::Plus(Box::new(link(50))), reverse).unwrap();
            let hits = members(scope, walk(), TermId(1), 8).unwrap();
            assert!(hits.contains(&TermId(1)));
            assert_eq!(hits.len(), 8);
            assert!(members(scope, walk(), TermId(1), 7).is_none());
        }
    });
}

#[test]
fn bounded_membership_matches_complete_ordinary_walks() {
    let triples = [[1, 50, 2], [2, 50, 3], [2, 50, 4], [3, 50, 2], [3, 50, 3]];
    fixture(&triples, 8192, |scope| {
        for p in [
            P::Plus(Box::new(link(50))),
            P::Star(Box::new(link(50))),
            P::Opt(Box::new(link(50))),
            P::Plus(Box::new(P::Link(None))),
            P::Star(Box::new(P::Link(None))),
        ] {
            for reverse in [false, true] {
                for start in (1..=5).map(TermId) {
                    let walk = Walk::from_path(&p, reverse).unwrap();
                    let (_, expected) = walk
                        .reachable(scope.graph, start, crate::path::Demand::Complete(32), || {})
                        .unwrap();
                    assert_eq!(members(scope, walk, start, 8).unwrap(), expected);
                }
            }
        }
    });
}

#[test]
fn every_planned_permutation_controls_probe_and_mixed_radix_order() {
    let triples: Vec<_> = [10, 20, 30]
        .into_iter()
        .flat_map(|p| [[1, p, p + 1], [1, p, p + 2]])
        .collect();
    fixture(&triples, 8192, |scope| {
        for order in [
            [0, 1, 2],
            [0, 2, 1],
            [1, 0, 2],
            [1, 2, 0],
            [2, 1, 0],
            [2, 0, 1],
        ] {
            let mut star =
                Star::read(0, [edge(10, 1), edge(20, 2), edge(30, 3)].into_iter()).unwrap();
            assert_eq!(star.order(scope, Some(&order)), Some(2));
            let mut left = 32;
            let got = star
                .rows(
                    scope,
                    &vec![UNBOUND; 4],
                    &[(TermId(1), 2)],
                    |_, _| true,
                    &mut left,
                )
                .unwrap();
            let mut expected = Vec::new();
            for x in 11..=12 {
                for y in 21..=22 {
                    for z in 31..=32 {
                        let row = vec![TermId(1), TermId(x), TermId(y), TermId(z)];
                        expected.push(row.clone());
                        expected.push(row);
                    }
                }
            }
            expected.sort_by_key(|row| order.map(|index| row[index + 1]));
            assert_eq!(got, expected);
        }
    });
}
