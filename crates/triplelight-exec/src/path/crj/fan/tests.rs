use super::*;
use crate::bgp::sorted_probe_tests::Triples;
use crate::path::crj::{Config, Crj, MemoryBudget, Mode, Walk, protocol::Tariff};

#[test]
fn code_stream_round_trips_ordinal_boundaries_and_decreasing_centers() {
    let cases = [
        (u64::MAX, u32::MAX - 1),
        (1, 0),
        (128, 127),
        (256, 128),
        (256, 65536),
        (1 << 63, 1 << 28),
        (u64::MAX, 0),
    ]
    .map(|(c, i)| (TermId(c), i));
    let mut tape = Tape::default();
    let mut space = Space::new(None, 0, None).unwrap();
    for (c, i) in cases {
        tape.push(c, i, &mut space).unwrap()
    }
    assert_eq!(tape.entries().collect::<Vec<_>>(), cases);
}

#[test]
fn every_three_node_graph_matches_nested_loops_in_both_orientations() {
    let ids = [1, 1 << 56, u64::MAX];
    let groups: [&[usize]; 6] = [&[0, 1], &[0], &[0, 2], &[0, 1, 2], &[0, 1, 2], &[2]];
    for bits in 0..512 {
        let mut edges = vec![];
        let mut reach = [0u8; 3];
        for (i, &v) in ids.iter().enumerate() {
            for (j, &w) in ids.iter().enumerate() {
                if (bits >> (3 * i + j)) & 1 == 1 {
                    edges.push([v, 8, w]);
                    reach[i] |= 1 << j;
                }
            }
        }
        for k in 0..3 {
            let next = reach[k];
            for row in &mut reach {
                if *row & (1 << k) != 0 {
                    *row |= next
                }
            }
        }
        let graph = Triples::new(&edges);
        for normal in [false, true] {
            for reverse in [false, true] {
                for zero in [false, true] {
                    let mut expected = vec![];
                    let mut order = vec![];
                    for (c, group) in groups.iter().enumerate() {
                        for &i in *group {
                            for &j in *group {
                                let (x, y) = (TermId(ids[i]), TermId(ids[j]));
                                let key = if normal { (x, y) } else { (y, x) };
                                if !order.contains(&key) {
                                    order.push(key)
                                }
                                let (a, b) = if normal != reverse { (i, j) } else { (j, i) };
                                let present =
                                    edges.iter().any(|e| e[0] == ids[a] || e[2] == ids[a]);
                                if reach[a] & (1 << b) != 0 || (zero && a == b && present) {
                                    expected.push((TermId(c as u64 + 1), x, y));
                                }
                            }
                        }
                    }
                    for mode in [
                        Mode::Meeting,
                        Mode::Sink {
                            wide: true,
                            solo: true,
                        },
                        Mode::Bid {
                            wide: false,
                            tariff: Tariff::Four,
                        },
                    ] {
                        let cfg = Config {
                            mode,
                            log: None,
                            trace: None,
                        };
                        let walk = Walk {
                            predicate: Some(TermId(8)),
                            reverse,
                            zero,
                            once: false,
                        };
                        let mut crj = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
                        let plan = if mode == Mode::Meeting {
                            Plan::Online
                        } else {
                            Plan::Prefix
                        };
                        let mut actual = vec![];
                        let count = crj.prefixed_fan(
                            plan,
                            normal,
                            &mut Vec::with_capacity(3),
                            |_, visit| {
                                for (i, group) in groups.iter().enumerate() {
                                    let v: Vec<_> = group.iter().map(|&j| TermId(ids[j])).collect();
                                    visit(TermId(i as u64 + 1), &v)?;
                                }
                                Some(())
                            },
                            |c, x, y| actual.push((c, x, y)),
                        );
                        assert_eq!(count, Some(28));
                        assert_eq!(
                            actual, expected,
                            "graph={bits} normal={normal} rev={reverse} zero={zero}"
                        );
                        let emitted: Vec<_> = (0..crj.verdicts.len() as u32)
                            .map(|i| crj.verdicts.demand(i))
                            .collect();
                        assert_eq!(emitted, order);
                        for share in [false, true] {
                            let walk = Walk {
                                predicate: Some(TermId(8)),
                                reverse,
                                zero,
                                once: false,
                            };
                            let engine = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
                            actual.clear();
                            let mut passes = 0;
                            let count = engine.rescan_fan(
                                share,
                                normal,
                                |visit| {
                                    passes += 1;
                                    for (i, group) in groups.iter().enumerate() {
                                        let v: Vec<_> =
                                            group.iter().map(|&j| TermId(ids[j])).collect();
                                        visit(TermId(i as u64 + 1), &v)?;
                                    }
                                    Some(())
                                },
                                |c, x, y| actual.push((c, x, y)),
                            );
                            assert_eq!((count, passes), (Some(28), 2));
                            assert_eq!(actual, expected, "rescan {share} graph={bits}");
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn wide_fans_keep_order_and_all_memory_is_released_on_refusal() {
    let graph = Triples::new(&[[2, 8, 1], [2, 8, 8], [8, 8, 9], [9, 8, 1]]);
    let cfg = Config {
        mode: Mode::Sink {
            wide: true,
            solo: false,
        },
        log: None,
        trace: None,
    };
    let walk = || Walk {
        predicate: Some(TermId(8)),
        reverse: false,
        zero: false,
        once: false,
    };
    let terms: Vec<_> = (1..=9).map(TermId).collect();
    for share in [false, true] {
        let run = |budget: &MemoryBudget| {
            let mut crj = Crj::new(&graph, walk(), &cfg, Some(budget), 0, None)?;
            let mut result = vec![];
            let plan = if share { Plan::Prefix } else { Plan::Bag };
            let count = crj.prefixed_fan(
                plan,
                true,
                &mut Vec::with_capacity(9),
                |_, visit| {
                    for c in [1, 2] {
                        visit(TermId(c), &terms)?
                    }
                    Some(())
                },
                |c, x, y| result.push((c.0, x.0, y.0)),
            )?;
            assert_eq!(count, 162);
            let expected: Vec<_> = [1, 2]
                .into_iter()
                .flat_map(|c| {
                    [(2, 1), (2, 8), (2, 9), (8, 1), (8, 9), (9, 1)].map(|(x, y)| (c, x, y))
                })
                .collect();
            assert_eq!(result, expected);
            Some(crj.space.peak())
        };
        let budget = MemoryBudget::new(1 << 20);
        let peak = run(&budget).unwrap();
        assert_eq!(budget.used(), 0);
        for n in [1, 128, peak - 1] {
            let cap = MemoryBudget::new(n);
            assert!(run(&cap).is_none());
            assert_eq!(cap.used(), 0);
        }
    }
}

#[test]
fn streamed_wide_centers_publish_their_leading_square_for_later_groups() {
    let mut edges = vec![];
    for n in 1..=9 {
        edges.push([n, 8, if n == 9 { 1 } else { n + 1 }]);
    }
    let graph = Triples::new(&edges);
    let cfg = Config {
        mode: Mode::Meeting,
        log: None,
        trace: None,
    };
    let walk = Walk {
        predicate: Some(TermId(8)),
        reverse: false,
        zero: false,
        once: false,
    };
    let terms: Vec<_> = (1..=9).map(TermId).collect();
    let mut crj = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
    let mut expected = vec![];
    let mut actual = vec![];
    let count = crj.prefixed_fan(
        Plan::Online,
        false,
        &mut vec![],
        |_, visit| {
            for (i, n) in [9, 8, 2, 1, 9, 3].into_iter().enumerate() {
                let c = TermId(i as u64 + 1);
                for &x in &terms[..n] {
                    for &y in &terms[..n] {
                        expected.push((c, x, y))
                    }
                }
                visit(c, &terms[..n])?;
            }
            Some(())
        },
        |c, x, y| actual.push((c, x, y)),
    );
    assert_eq!(actual, expected);
    assert_eq!(count, Some(expected.len()));
}

#[test]
fn cached_squares_charge_only_first_occurrences_and_suppress_online_tape() {
    let groups: [&[u64]; 6] = [&[1, 2], &[1], &[1, 3], &[1, 2, 3], &[1, 2, 3], &[3]];
    for plan in [Plan::Bag, Plan::Prefix, Plan::Online] {
        let mut fan = Fan::new(plan);
        let mut space = Space::new(None, 0, None).unwrap();
        let mut calls = 0;
        for (i, group) in groups.iter().enumerate() {
            let v: Vec<_> = group.iter().copied().map(TermId).collect();
            let c = TermId(i as u64 + 1);
            let square = fan.insert(c, &v, &mut space).unwrap();
            if plan == Plan::Online {
                square
                    .stream(
                        c,
                        |_, _, _| {
                            calls += 1;
                            Some(false)
                        },
                        |_, _, _| unreachable!(),
                    )
                    .unwrap()
            } else {
                square
                    .defer(|_, _| {
                        calls += 1;
                        Some(())
                    })
                    .unwrap()
            }
        }
        // Prefixes [1], [1,2], [1,3], [1,2,3], [3].
        let (rows, [centers, nodes, bytes, skipped]) = fan.summary();
        assert_eq!((rows, centers, nodes), (28, 6, 5));
        assert_eq!(
            calls,
            if plan == Plan::Bag {
                28
            } else {
                1 + 3 + 3 + 5 + 1
            }
        );
        assert_eq!(skipped, rows - calls);
        assert_eq!(bytes == 0, plan == Plan::Online);
    }
}

#[test]
fn releasing_the_solver_preserves_only_exact_exceptions() {
    let cfg = Config {
        mode: Mode::Sink {
            wide: true,
            solo: false,
        },
        log: None,
        trace: None,
    };
    for dense in [false, true] {
        let graph = Triples::new(if dense {
            &[[1, 8, 2], [2, 8, 1]][..]
        } else {
            &[[1, 8, 2]][..]
        });
        let terms = [TermId(1), TermId(2)];
        for share in [false, true] {
            for capacity in [1, 1 << 20] {
                let budget = MemoryBudget::new(capacity);
                let walk = Walk {
                    predicate: Some(TermId(8)),
                    reverse: false,
                    zero: false,
                    once: false,
                };
                let join = Crj::new(&graph, walk, &cfg, Some(&budget), 0, None).unwrap();
                let mut outputs = 0;
                let count = join.rescan_fan(
                    share,
                    true,
                    |visit| visit(TermId(10), &terms),
                    |_, _, _| {
                        // One retained pair uses a four-entry record allocation
                        // and eight slots. A uniform verdict needs no table.
                        assert_eq!(budget.used(), if dense { 0 } else { 4 * 16 + 8 * 4 });
                        outputs += 1;
                    },
                );
                assert_eq!(budget.used(), 0);
                if capacity == 1 {
                    assert_eq!((count, outputs), (None, 0))
                } else {
                    assert_eq!((count, outputs), (Some(4), if dense { 4 } else { 1 }))
                }
            }
        }
    }
}

#[test]
fn unfinished_or_lost_replay_cannot_publish_any_output() {
    let mut space = Space::new(None, 0, None).unwrap();
    assert!(
        Selection::compile(
            2,
            |i| (i == 0).then_some(((TermId(1), TermId(2)), true)),
            &mut space
        )
        .is_none()
    );
    let cfg = Config {
        mode: Mode::Meeting,
        log: None,
        trace: None,
    };
    let graph = Triples::new(&[[1, 8, 2]]);
    for fail in [true, false] {
        let walk = Walk {
            predicate: Some(TermId(8)),
            reverse: false,
            zero: false,
            once: false,
        };
        let mut pass = 0;
        let join = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
        let mut rows = vec![];
        let ok = join.rescan_fan(
            true,
            true,
            |visit| {
                pass += 1;
                visit(TermId(4), &[TermId(1), TermId(2)])?;
                if pass == 1 {
                    visit(TermId(5), &[TermId(2)])?
                } else if fail {
                    return None;
                }
                Some(())
            },
            |c, x, y| rows.push((c, x, y)),
        );
        assert_eq!(rows.len(), 1);
        assert!(ok.map(|_| rows).is_none());
    }
}
