use super::*;
use crate::contract::ORDERS;
use std::collections::{BTreeMap, BTreeSet};

fn open(input: &[Triple]) -> Relation {
    open_with(input, Shape::Balanced)
}
fn open_with(input: &[Triple], shape: Shape) -> Relation {
    reopened(input, shape, Routing::Mirrored)
}
fn reopened(input: &[Triple], shape: Shape, route: Routing) -> Relation {
    roundtrip(Relation::routed(input, shape, route))
}

fn roundtrip(grammar: Relation) -> Relation {
    const { assert!(Relation::METERED) };
    let mut bytes = Vec::new();
    grammar.write(&mut bytes).unwrap();
    let Size {
        payload,
        navigation,
        replicas,
        framing,
    } = grammar.size();
    assert_eq!(
        bytes.len() as u64,
        payload + navigation + replicas + framing
    );
    let db = Relation::open(&bytes).unwrap();
    assert_eq!(db.size(), grammar.size());
    let mut roundtrip = Vec::new();
    db.write(&mut roundtrip).unwrap();
    assert_eq!(bytes, roundtrip);
    db
}

fn visit(db: &Relation, order: Order, key: &[u64], lo: u64, hi: Option<u64>) -> Vec<Triple> {
    let mut rows = Vec::new();
    let mut w = Work::default();
    db.visit(order, key, lo, hi, &mut w, &mut |row| {
        rows.push(row);
        true
    });
    assert_eq!(w.decoded, rows.len() as u64);
    rows
}

fn covers() -> [Cover; 5] {
    [
        Cover::Classes,
        Cover::Vertical,
        Cover::Horizontal,
        Cover::Best,
        Cover::Minimum,
    ]
}

fn check(source: &[Triple], exhaustive: bool) {
    for shape in [Shape::Balanced, Shape::Flat, Shape::Local, Shape::Runs] {
        for route in [
            Routing::Mirrored,
            Routing::Forward,
            Routing::Reverse,
            Routing::Grid,
        ] {
            check_index(source, exhaustive, reopened(source, shape, route));
        }
    }
    for cover in covers() {
        for route in [
            Routing::Mirrored,
            Routing::Forward,
            Routing::Reverse,
            Routing::Grid,
        ] {
            check_index(
                source,
                exhaustive,
                roundtrip(Relation::rectangles(source, cover, route)),
            );
        }
    }
}

fn check_index(source: &[Triple], exhaustive: bool, db: Relation) {
    let mut rows = source.to_vec();
    rows.dedup();
    let mut tails = Vec::new();
    let mut w = Work::default();
    for order in ORDERS {
        rows.sort_by_key(|r| order.map(|i| r[i]));
        assert_eq!(visit(&db, order, &[], 0, None), rows);
        let mut inputs = rows.clone();
        for x in [0, 1, 5, u64::MAX] {
            inputs.push([x, x, x]);
        }
        let mut checked = BTreeSet::new();
        for row in inputs {
            let query = order.map(|i| row[i]);
            for k in 0..=3 {
                let key = &query[..k];
                if !checked.insert(key.to_vec()) {
                    continue;
                }
                let expected: Vec<_> = rows
                    .iter()
                    .copied()
                    .filter(|r| order.map(|i| r[i]).starts_with(key))
                    .collect();
                assert_eq!(
                    db.count(order, key, &mut w),
                    expected.len() as u64,
                    "{key:?} {order:?}"
                );
                if k == 2 {
                    tails.push((
                        (order, [key[0], key[1]]),
                        expected
                            .iter()
                            .map(|r| r[order[2]])
                            .collect::<BTreeSet<_>>(),
                    ));
                }
                for (lo, hi) in [
                    (0, None),
                    (1, None),
                    (5, Some(5)),
                    (5, Some(2)),
                    (0, Some(u64::MAX)),
                    (u64::MAX, None),
                ] {
                    if k == 3 && (lo, hi) != (0, None) {
                        continue;
                    }
                    let part: Vec<_> = expected
                        .iter()
                        .copied()
                        .filter(|r| {
                            k == 3 || (r[order[k]] >= lo && hi.is_none_or(|b| r[order[k]] < b))
                        })
                        .collect();
                    assert_eq!(
                        visit(&db, order, key, lo, hi),
                        part,
                        "{key:?} {order:?} {lo} {hi:?}"
                    );
                    if hi.is_none() {
                        let before = w.decoded;
                        assert_eq!(db.seek(order, key, lo, &mut w), part.first().copied());
                        assert_eq!(w.decoded - before, u64::from(!part.is_empty()));
                    }
                }
            }
        }
    }
    for (i, &(a, ref l)) in tails.iter().enumerate() {
        for (j, &(b, ref r)) in tails.iter().enumerate() {
            if !exhaustive && (i * 97 + j) % 43 != 0 {
                continue;
            }
            let expected = l.intersection(r).copied().collect::<Vec<_>>();
            let mut answers = Vec::new();
            let mut work = Work::default();
            db.intersect(a, b, &mut work, &mut |id| {
                answers.push(id);
                true
            });
            assert_eq!(answers, expected);
            assert_eq!(db.intersect_count(a, b, &mut work), expected.len() as u64);
            assert_eq!(work.decoded, 0);
            let mut first = Vec::new();
            db.intersect(a, b, &mut work, &mut |id| {
                first.push(id);
                false
            });
            assert_eq!(first, expected.into_iter().take(1).collect::<Vec<_>>());
        }
    }
    let mut oracle = BTreeMap::new();
    for &[s, p, _] in &rows {
        *oracle.entry((s, p)).or_insert(0u128) += 1;
    }
    for keys in [
        vec![0],
        vec![0, u64::MAX],
        vec![5, 1],
        vec![0, 0, 5],
        vec![0, u64::MAX, 0, u64::MAX],
    ] {
        let expected = rows
            .iter()
            .map(|r| r[0])
            .collect::<BTreeSet<_>>()
            .into_iter()
            .map(|s| {
                keys.iter()
                    .map(|&p| oracle.get(&(s, p)).copied().unwrap_or(0))
                    .product::<u128>()
            })
            .sum();
        assert_eq!(db.witness_count(&keys, &mut w), Some(expected));
    }
}

#[test]
fn exhaustive_binary_universe() {
    for bits in 0..256 {
        let mut rows = Vec::new();
        for i in 0..8 {
            if bits & (1 << i) != 0 {
                let row = [4, 2, 1].map(|mask| if i & mask == 0 { 0 } else { u64::MAX });
                rows.extend([row, row]);
            }
        }
        check(&rows, true)
    }
}

#[test]
fn nested_shared_labels_sparse_ids_and_mixed_widths() {
    let mut rows = Vec::new();
    for i in 0..23 {
        let s = (u64::MAX / 22) * i;
        for p in [0, 1, 5, 17, u64::MAX] {
            for o in [0, 1, 5, 9, 1 << 33, u64::MAX] {
                if p == 0 || (i ^ p ^ o) % 5 < 2 || (i < 12 && p == 5) {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    check(&rows, false);
}

#[test]
fn whole_interval_intersection_and_star_count() {
    let n = 8193;
    let rows: Vec<_> = (0..n)
        .flat_map(|s| [[s, 2, 3], [s, 2, 5], [s, 7, 9]])
        .collect();
    let db = open(&rows);
    assert_eq!(db.heads(), 1);
    assert_eq!(db.mapping.len(), 3);
    let mut w = Work::default();
    assert_eq!(
        db.intersect_count(([1, 2, 0], [2, 3]), ([2, 1, 0], [9, 7]), &mut w),
        n
    );
    assert_eq!((w.decoded, w.buffered, w.sorted), (0, 0, 0));
    assert_eq!(
        db.witness_count(&[2, 2, 7], &mut w),
        Some(u128::from(n) * 4)
    );
    assert_eq!(db.witness_count(&[2; 128], &mut w), None);
    assert_eq!(db.witness_count(&[], &mut w), None);
}

#[test]
fn reject_bad_frames() {
    let rows = [[0, 1, 2], [0, 1, 3], [u64::MAX, 2, 2]];
    let mut image = Vec::new();
    Relation::build(&rows).write(&mut image).unwrap();
    for i in 0..image.len() {
        assert!(Relation::open(&image[..i]).is_err())
    }
    image.push(0);
    assert!(Relation::open(&image).is_err());
    image.pop();
    image[0] ^= 1;
    assert!(Relation::open(&image).is_err())
}

#[test]
fn irregular_chunks_survive_reopening_in_all_orders() {
    let mut rows = Vec::new();
    for i in 0..133 {
        for p in [0, 5, u64::MAX] {
            rows.extend([[i, p, i / 5], [i, p, 100 + i]]);
        }
    }
    for shape in [Shape::Balanced, Shape::Local, Shape::Flat, Shape::Runs] {
        let db = open_with(&rows, shape);
        for order in ORDERS {
            let mut wanted = rows.clone();
            wanted.sort_by_key(|row| order.map(|i| row[i]));
            assert_eq!(visit(&db, order, &[], 0, None), wanted);
        }
        assert_eq!(
            db.witness_count(&[0, 5, u64::MAX], &mut Work::default()),
            Some(133 * 8)
        );
    }
}

#[test]
fn crossed_intervals_keep_weights_exact_and_reject_false_parent_mode() {
    let n = 47u64;
    let mut rows: Vec<_> = (0..n)
        .flat_map(|s| (1..n).map(move |cut| [s, cut % 3, 2 * cut + u64::from(s >= cut)]))
        .collect();
    rows.sort_unstable();
    for mode in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        let db = reopened(&rows, Shape::Runs, mode);
        assert!(db.ranges.crossing());
        assert_eq!(db.heads(), 2 * (n as usize - 1));
        let mut w = Work::default();
        // There are 15 multiples of 3 and 16 cuts congruent to 1.
        assert_eq!(
            db.witness_count(&[0, 1, 0], &mut w),
            Some(n as u128 * 15 * 16 * 15)
        );
        assert_eq!(w.decoded, 0);
        assert_eq!(w.sorted, db.heads() as u64);
        assert_eq!(w.buffered, w.sorted + 6);
        assert_eq!(db.witness_count(&[0; 128], &mut w), None);
        let mut impossible = vec![1; 128];
        impossible.push(u64::MAX);
        assert_eq!(db.witness_count(&impossible, &mut w), Some(0));
        for order in ORDERS {
            let mut oracle = rows.clone();
            oracle.sort_unstable_by_key(|t| order.map(|i| t[i]));
            assert_eq!(visit(&db, order, &[], 0, None), oracle);
        }
        for s in 0..n {
            assert_eq!(db.count(ORDERS[0], &[s], &mut w), n - 1);
            assert_eq!(db.count(ORDERS[2], &[0, s], &mut w), 15);
        }
        let mut image = Vec::new();
        db.write(&mut image).unwrap();
        assert!((b'4'..=b'6').contains(&image[7]));
        image[7] -= 3;
        assert!(Relation::open(&image).is_err());
    }
}

#[test]
fn adjacent_events_do_not_charge_transient_overflow() {
    // The second arm only becomes active once the first has expired.
    // Two unrelated labels force crossing mode.
    let rows = [
        [0, 0, 2],
        [0, 0, 3],
        [0, 4, 0],
        [1, 0, 2],
        [1, 0, 3],
        [1, 4, 0],
        [1, 5, 0],
        [2, 1, 0],
        [2, 5, 0],
        [3, 1, 0],
        [3, 5, 0],
    ];
    let db = open_with(&rows, Shape::Runs);
    assert!(db.ranges.crossing());
    let mut keys = vec![0; 128];
    keys.push(1);
    assert_eq!(db.witness_count(&keys, &mut Work::default()), Some(0));
}

fn positive_bfs(rows: &[Triple], p: u64, left: &[(u64, u64)], right: &[(u64, u64)]) -> u128 {
    let mut total = 0;
    for &(s, source) in left {
        let mut work = vec![s];
        let mut reached = BTreeSet::new();
        while let Some(x) = work.pop() {
            for &[u, r, v] in rows {
                if r == p && u == x && reached.insert(v) {
                    work.push(v);
                }
            }
        }
        for &(t, target) in right {
            if reached.contains(&t) {
                total += u128::from(source) * u128::from(target);
            }
        }
    }
    total
}

#[test]
fn every_three_vertex_digraph_has_exact_weighted_positive_closure() {
    let ids = [0, 7, u64::MAX];
    let left = [(0, 1), (0, 2), (7, 4), (99, 16), (u64::MAX, 8)];
    let right = [(0, 1), (7, 16), (7, 16), (99, 100), (u64::MAX, 1024)];
    for mask in 0..512 {
        let mut triples = vec![[99, 4, 0], [7, 4, u64::MAX]];
        for i in 0..9 {
            if mask & (1 << i) != 0 {
                let row = [ids[i / 3], u64::MAX, ids[i % 3]];
                triples.extend([row, row]);
            }
        }
        triples.sort_unstable();
        let answer = positive_bfs(&triples, u64::MAX, &left, &right);
        for cover in covers() {
            for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
                let db = roundtrip(Relation::rectangles(&triples, cover, route));
                let mut w = Work::default();
                let result = db.reach_count(u64::MAX, &left, &right, &mut w).unwrap();
                assert_eq!(result.count, answer, "mask={mask} {cover:?} {route:?}");
                assert_eq!(w.decoded, 0);
            }
        }
        for shape in [Shape::Flat, Shape::Balanced, Shape::Local, Shape::Runs] {
            for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
                let db = reopened(&triples, shape, route);
                let mut w = Work::default();
                let result = db.reach_count(u64::MAX, &left, &right, &mut w).unwrap();
                assert_eq!(result.count, answer, "mask={mask} {shape:?} {route:?}");
                assert_eq!(w.decoded, 0);
            }
        }
    }
}

#[test]
fn grouped_receivers_still_cross_roles_by_term_identity() {
    let rows = [
        [0, 1, 4],
        [0, 1, 5],
        [2, 1, 4],
        [2, 1, 5],
        [4, 1, 6],
        [5, 1, 7],
        [7, 1, 7],
    ];
    let db = open_with(&rows, Shape::Runs);
    let mut w = Work::default();
    let r = db
        .reach_count(1, &[(0, 3), (2, 2)], &[(6, 7), (7, 11)], &mut w)
        .unwrap();
    assert_eq!(r.count, 5 * 18);
    assert_eq!(r.classes, 3);
    assert_eq!(
        db.reach_count(1, &[(4, 1)], &[(7, 1)], &mut w)
            .unwrap()
            .count,
        0
    );
    assert_eq!(
        db.reach_count(1, &[(7, 3)], &[(7, 4)], &mut w)
            .unwrap()
            .count,
        12
    );
    let absent = db.reach_count(1, &[(4, 1)], &[(4, 1)], &mut w).unwrap();
    assert_eq!(absent.count, 0);
    assert_eq!(absent.flow.live_components, 0);
    assert_eq!(absent.flow.batches, 0);
    assert_eq!(absent.flow.mask_arcs, 0);
    assert_eq!(w.decoded, 0);
}

#[test]
fn many_batches_reverse_pruning_and_zero_cost_empty_arms() {
    let rows = (0..131).map(|s| [s, 3, s]).collect::<Vec<_>>();
    let db = open(&rows);
    let endpoints = (0..131).map(|s| (s, 1)).collect::<Vec<_>>();
    let mut w = Work::default();
    let result = db.reach_count(3, &endpoints, &endpoints, &mut w).unwrap();
    assert_eq!(result.count, 131);
    assert_eq!(result.flow.batches, 3);
    let only = db.reach_count(3, &endpoints, &[(99, 4)], &mut w).unwrap();
    assert_eq!(only.count, 4);
    assert_eq!(only.flow.source_components, 1);
    let before = w;
    for empty in [&[][..], &[(9, 0)][..]] {
        assert_eq!(
            db.reach_bounded(3, empty, &endpoints, 0, &mut w)
                .unwrap()
                .count,
            0
        );
        assert_eq!(
            db.reach_bounded(3, &endpoints, empty, 0, &mut w)
                .unwrap()
                .count,
            0
        );
    }
    assert_eq!(before, w);
    let rows = (1..=131).map(|i| [i, 1, i - 1]).collect::<Vec<_>>();
    let chain = open(&rows);
    let proof = chain.reach_count(1, &endpoints, &[(0, 2)], &mut w).unwrap();
    assert!(proof.flow.reverse);
    assert_eq!(proof.flow.batches, 1);
    assert_eq!(proof.count, 260);
    let mixed = chain
        .reach_count(1, &endpoints, &endpoints, &mut w)
        .unwrap();
    assert_eq!(mixed.count, 130 * 131 / 2);
    assert_eq!(mixed.flow.batches, 3);
}

#[test]
fn scratch_refusal_and_arithmetic_failure_are_distinct() {
    use super::reach::Failure;
    let db = open(&[[0, 1, 0], [1, 1, 1]]);
    let full = &[(0, u64::MAX)];
    let double = &[(0, u64::MAX), (0, u64::MAX)];
    let mut w = Work::default();
    let ok = db.reach_count(1, full, full, &mut w).unwrap();
    assert_eq!(ok.count, u128::from(u64::MAX).pow(2));
    let limit = ok.flow.scratch_bound;
    assert!(matches!(
        db.reach_bounded(1, full, full, limit - 1, &mut w),
        Err(Failure::Budget { .. })
    ));
    assert_eq!(
        db.reach_bounded(1, full, full, limit, &mut w)
            .unwrap()
            .count,
        ok.count
    );
    assert!(matches!(
        db.reach_bounded(1, double, full, usize::MAX, &mut w),
        Err(Failure::Overflow)
    ));
    assert_eq!(
        db.reach_count(1, double, &[(1, u64::MAX)], &mut w)
            .unwrap()
            .count,
        0
    );
    assert!(matches!(
        db.reach_bounded(1, full, full, 0, &mut w),
        Err(Failure::Budget { .. })
    ));
    assert_eq!(db.reach_bounded(6, full, full, 0, &mut w).unwrap().count, 0);
}

#[test]
fn a_complete_rectangle_collapses_before_reachability() {
    let n = 1024;
    let rows = (0..n)
        .flat_map(|s| (0..n).map(move |t| [s, 2, t]))
        .collect::<Vec<_>>();
    let all = (0..n).map(|v| (v, 1)).collect::<Vec<_>>();
    let db = open_with(&rows, Shape::Runs);
    let mut w = Work::default();
    let proof = db.reach_count(2, &all, &all, &mut w).unwrap();
    assert_eq!(proof.count, u128::from(n * n));
    assert_eq!(
        (proof.heads, proof.slabs, proof.classes, proof.bridges),
        (1, 1, 1, 1)
    );
    assert_eq!(proof.tokens, n as usize);
    assert_eq!(proof.flow.live_components, 1);
    assert_eq!(proof.flow.arcs, 3);
    assert_eq!(proof.flow.mask_arcs, 0);
    assert_eq!(w.decoded, 0);
}

#[test]
fn fixed_predicate_clips_rectangles_and_self_pairs_need_positive_paths() {
    let rows: Vec<_> = (0..20)
        .flat_map(|s| {
            [0, 5, u64::MAX]
                .into_iter()
                .flat_map(move |p| (9..30).map(move |o| [s, p, o]))
        })
        .collect();
    for cover in covers() {
        let db = roundtrip(Relation::rectangles(&rows, cover, Routing::Reverse));
        assert_eq!(db.mapping.len(), 1);
        let mut w = Work::default();
        assert_eq!(
            db.witness_count(&[0, 0, 5], &mut w),
            Some(20 * 21u128.pow(3))
        );
        let response = db
            .reach_count(
                5,
                &[(1, 2), (15, 1), (30, 7)],
                &[(1, 1), (15, 3), (29, 3)],
                &mut w,
            )
            .unwrap();
        assert_eq!(response.count, 3 * 6);
        assert_eq!(
            (
                response.tokens,
                response.bridges,
                response.classes,
                response.slabs
            ),
            (1, 1, 1, 1)
        );
        assert_eq!(response.flow.arcs, 4);
        assert_eq!(w.decoded, 0);
        let full = &[(15, u64::MAX)];
        let double = &[(15, u64::MAX), (15, u64::MAX)];
        let cap = response.flow.scratch_bound;
        assert_eq!(
            db.reach_bounded(0, full, full, cap, &mut w).unwrap().count,
            u128::from(u64::MAX).pow(2)
        );
        assert!(matches!(
            db.reach_bounded(0, full, full, cap - 1, &mut w),
            Err(reach::Failure::Budget { .. })
        ));
        assert_eq!(
            db.reach_bounded(0, double, full, cap, &mut w).unwrap_err(),
            reach::Failure::Overflow
        );
    }
}

#[test]
fn active_receiver_overlap_must_be_rejected_even_with_valid_marginals() {
    // The first two labels have one subject run, the third has another.
    // Extending the second receiver to the left creates exactly one
    // duplicate edge while preserving each axis and posting separately.
    let rows = [[0, 1, 0], [0, 1, 1], [1, 1, 0], [1, 1, 1], [1, 1, 2]];
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        let mut db = roundtrip(Relation::rectangles(&rows, Cover::Classes, route));
        assert_eq!(db.mapping.len(), 2);
        db.receivers = Spans::build(&[0, 1], &[2, 2]);
        db.total += 1;
        let mut image = Vec::new();
        db.write(&mut image).unwrap();
        assert!(Relation::open(&image).is_err());
        assert!(db.validate().is_err());
    }
}

#[test]
fn complete_receiver_signatures_can_lose_an_unbounded_factor() {
    let (m, d) = (31, 128);
    let mut rows = Vec::new();
    for s in 0..=2 * m {
        if s % 2 == 1 {
            rows.push([s, 2, 0]);
        } else {
            for col in 0..d {
                if s < 2 * m || col % 2 == 0 {
                    rows.push([s, 1, col]);
                }
            }
        }
    }
    for (cover, count) in [
        (Cover::Classes, m * d + d / 2 + m),
        (Cover::Vertical, 2 * m + d / 2),
        (Cover::Best, 2 * m + d / 2),
    ] {
        let db = roundtrip(Relation::rectangles(&rows, cover, Routing::Mirrored));
        assert_eq!(db.mapping.len() as u64, count);
        assert_eq!(visit(&db, ORDERS[0], &[], 0, None), rows);
    }
}

#[test]
fn query_weight_can_exchange_more_rectangles_for_fewer_touched_slots() {
    let ids = [0, 3, 7, u64::MAX];
    let keys = [[0, 0], [0, 3], [5, 7], [u64::MAX, u64::MAX]];
    let forward = ids.map(|key| Probe {
        key,
        low: [0, 0],
        high: None,
        weight: 1,
    });
    let reverse = keys.map(|key| Probe {
        key,
        low: 0,
        high: None,
        weight: 1,
    });
    for (direction, objective) in [
        (false, Workload::Subjects(&forward)),
        (true, Workload::Labels(&reverse)),
    ] {
        let mut rows = Vec::new();
        for (i, &s) in ids.iter().enumerate() {
            for (j, &[p, o]) in keys.iter().enumerate() {
                let at = if direction { 4 * i + j } else { 4 * j + i };
                if 15996u16 >> at & 1 != 0 {
                    rows.extend([[s, p, o], [s, p, o]]);
                }
            }
        }
        for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
            for (unit, expected) in [(1, (6, 6)), (5, (4, 10))] {
                let (built, work) = Relation::weighted_rectangles(&rows, route, unit, objective);
                let db = roundtrip(built);
                let mut w = Work::default();
                let price = db.weighted_touches(objective, &mut w).unwrap();
                assert_eq!((work.incidences, price), expected);
                assert_eq!(w.decoded, 0);
                assert_eq!(
                    u128::from(unit) * work.incidences as u128 + price + work.savings,
                    u128::from(unit) * 6 + 6
                );
                check_index(&rows, true, db);
            }
        }
    }
}

#[test]
fn opposing_probes_share_the_same_checked_rectangle_partition() {
    let ids = [0, 3, 7, u64::MAX];
    let keys = [[0, 0], [0, 3], [5, 7], [u64::MAX, u64::MAX]];
    let mut forward = ids
        .map(|key| Probe {
            key,
            low: [0, 0],
            high: None,
            weight: 1,
        })
        .to_vec();
    let mut reverse = keys
        .map(|key| Probe {
            key,
            low: 0,
            high: None,
            weight: 1,
        })
        .to_vec();
    for clipped in [false, true] {
        if clipped {
            for (s, o, low, high, weight) in [
                (0, [0, 0], 1, Some(10), 3),
                (0, [0, 0], 1, Some(10), 3),
                (7, [0, 3], u64::MAX, None, u32::MAX),
                (6, [7, 5], 0, None, 8),
                (3, [5, 7], 7, Some(2), 9),
                (u64::MAX, [u64::MAX; 2], 0, None, 0),
            ] {
                forward.push(Probe {
                    key: s,
                    low: [0, low],
                    high: high.map(|value| [5, value]),
                    weight,
                });
                reverse.push(Probe {
                    key: o,
                    low,
                    high,
                    weight,
                });
            }
        }
        for mask in [0u16, 1, 4415, 32766, 0x9ff9, 0xf99f, 0x8421, 0xffff] {
            let mut rows = Vec::new();
            for (i, &s) in ids.iter().enumerate() {
                for (j, &[p, o]) in keys.iter().enumerate() {
                    if mask >> (4 * j + i) & 1 != 0 {
                        rows.extend([[s, p, o]; 2]);
                    }
                }
            }
            for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
                let mut prior = None;
                for budget in [0, 1_000_000] {
                    let unit = if clipped { 0 } else { 1 };
                    let goal = JointGoal {
                        coefficient: unit,
                        subjects: &forward,
                        labels: &reverse,
                        transfer_limit: budget,
                        reuse_limit: 0,
                        peel: false,
                    };
                    let (db, report) = Relation::joint_rectangles(&rows, route, goal).unwrap();
                    let db = roundtrip(db);
                    assert_eq!(report.tiles, db.mapping.len());
                    let mut work = Work::default();
                    let f = db
                        .weighted_touches(Workload::Subjects(&forward), &mut work)
                        .unwrap();
                    let r = db
                        .weighted_touches(Workload::Labels(&reverse), &mut work)
                        .unwrap();
                    assert_eq!(work.decoded, 0);
                    assert_eq!(
                        f + r + u128::from(unit) * report.tiles as u128,
                        report.objective
                    );
                    assert!(report.certificate <= report.lower && report.lower <= report.objective);
                    assert!(report.work <= budget);
                    assert_eq!(report.deferred + report.expanded, report.irregular);
                    if budget == 0 {
                        assert_eq!(report.lower, report.certificate);
                        assert_eq!(report.deferred, report.irregular);
                        prior = Some(report.objective);
                    } else {
                        assert_eq!(report.deferred, 0);
                        assert_eq!(report.lower, report.objective);
                        assert!(report.objective <= prior.unwrap());
                        if !clipped {
                            if mask == 4415 {
                                assert_eq!(
                                    (report.fixed, report.certificate, report.objective),
                                    (8, 13, 13)
                                );
                                assert_eq!(prior, Some(14));
                            }
                            if mask == 32766 {
                                assert_eq!(report.certificate + 3, report.objective);
                            }
                        }
                    }
                    check_index(&rows, false, db);
                }
            }
        }
    }
}

#[test]
fn too_many_internal_seams_declines_even_the_largest_allowance() {
    let rows: Vec<_> = (0..133)
        .flat_map(|s| (0..132).map(move |o| [s, 1, o]))
        .skip(1)
        .collect();
    let goal = JointGoal {
        coefficient: 1,
        subjects: &[],
        labels: &[],
        transfer_limit: u64::MAX,
        reuse_limit: 0,
        peel: false,
    };
    let (db, report) = Relation::joint_rectangles(&rows, Routing::Reverse, goal).unwrap();
    assert_eq!((report.components, report.deferred, report.work), (1, 1, 0));
    assert!(report.max_width >= 128);
    assert_eq!((report.lower, report.objective), (2, 2));
    assert_eq!(visit(&roundtrip(db), ORDERS[0], &[], 0, None), rows);
}

#[test]
fn repeated_patches_require_both_equal_geometry_and_equal_seam_prices() {
    let rows: Vec<_> = (0..10)
        .flat_map(|k| {
            let mut part = vec![];
            for s in 0..4 {
                for x in 0..4 {
                    if 4415u16 >> (4 * x + s) & 1 != 0 {
                        part.push([k * 4 + s, 1, k * 4 + x]);
                    }
                }
            }
            part
        })
        .collect();
    let f: Vec<_> = (0..40)
        .map(|key| Probe {
            key,
            low: [0, 0],
            high: None,
            weight: 1,
        })
        .collect();
    let r: Vec<_> = (0..40)
        .map(|x| Probe {
            key: [1, x],
            low: 0,
            high: None,
            weight: 1 + u32::from(x == 20),
        })
        .collect();
    let build = |limit, reuse| {
        let goal = JointGoal {
            subjects: &f,
            labels: &r,
            coefficient: 1,
            transfer_limit: limit,
            reuse_limit: reuse,
            peel: false,
        };
        let (db, report) = Relation::joint_rectangles(&rows, Routing::Reverse, goal).unwrap();
        let db = roundtrip(db);
        let mut w = Work::default();
        let f = db.weighted_touches(Workload::Subjects(&f), &mut w).unwrap();
        let r = db.weighted_touches(Workload::Labels(&r), &mut w).unwrap();
        assert_eq!(report.objective, f + r + report.tiles as u128);
        assert_eq!(visit(&db, ORDERS[0], &[], 0, None), rows);
        report
    };
    let full = build(1_000_000, 0);
    assert_eq!(full.expanded, 10);
    let two = full.work / 5;
    let partial = build(two, 7);
    assert_eq!(
        (partial.expanded, partial.reused, partial.deferred),
        (2, 0, 8)
    );
    let shared = build(two, 16);
    assert_eq!((shared.expanded, shared.reused, shared.deferred), (2, 8, 0));
    assert_eq!(shared.cached_cells, 16);
    assert_eq!(shared.objective, full.objective);
    assert!(partial.objective > shared.objective);
}

#[test]
fn framed_core_closes_the_directional_gap_without_transfer_work() {
    let n = 40;
    let mut rows = vec![];
    let mut f = vec![];
    let mut r = vec![];
    for s in 0..n {
        for o in 0..n {
            let occupied = match (s == 0 || s == n - 1, o == 0 || o == n - 1) {
                (true, true) => false,
                (true, false) => o % 2 == 1,
                (false, true) => s % 2 == 1,
                _ => true,
            };
            if occupied {
                rows.push([s, 1, o]);
            }
        }
        let weight = if s / 4 % 3 == 0 { 5 } else { 1 };
        f.push(Probe {
            key: s,
            low: [0, 0],
            high: None,
            weight,
        });
        r.push(Probe {
            key: [1, s],
            low: 0,
            high: None,
            weight,
        });
    }
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        let mut previous = u128::MAX;
        for peel in [false, true] {
            let goal = JointGoal {
                coefficient: 3,
                subjects: &f,
                labels: &r,
                transfer_limit: 0,
                reuse_limit: 0,
                peel,
            };
            let (db, j) = Relation::joint_rectangles(&rows, route, goal).unwrap();
            let db = roundtrip(db);
            let mut w = Work::default();
            let a = db.weighted_touches(Workload::Subjects(&f), &mut w).unwrap();
            let b = db.weighted_touches(Workload::Labels(&r), &mut w).unwrap();
            assert_eq!(j.objective, a + b + 3 * j.tiles as u128);
            assert_eq!(j.work, 0);
            assert!(j.objective < previous);
            if peel {
                assert_eq!((j.peeled, j.improved, j.resolved), (76, 1, 1));
                assert_eq!((j.certificate, j.lower, j.objective), (987, 987, 987));
            } else {
                assert!(j.objective > j.lower);
            }
            previous = j.objective;
            assert_eq!(visit(&db, ORDERS[0], &[], 0, None), rows);
        }
    }
}

#[test]
fn both_folded_axes_survive_serialization_joins_and_positive_reachability() {
    let rows = (0..256)
        .flat_map(|s| (0..2).map(move |j| [s, 9, (s / 2) * 2 + j]))
        .collect::<Vec<_>>();
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        for method in [SpanIndex::Search, SpanIndex::Rank] {
            let db = Relation::rectangles(&rows, Cover::Minimum, route).fold_spans(method);
            let db = roundtrip(db);
            assert_eq!(db.span_indexes(), [Some((method, 1)); 2]);
            let mut w = Work::default();
            assert_eq!(db.witness_count(&[9, 9], &mut w), Some(1024));
            let reach = db
                .reach_count(
                    9,
                    &[(0, 1), (0, 3), (255, 2)],
                    &[(1, 5), (3, 7), (255, 11)],
                    &mut w,
                )
                .unwrap();
            assert_eq!(reach.count, 42);
            for order in ORDERS {
                let mut oracle = rows.clone();
                oracle.sort_unstable_by_key(|r| order.map(|i| r[i]));
                assert_eq!(visit(&db, order, &[], 0, None), oracle);
                for i in [0, 2, 126, 128, 254, 256, 510] {
                    let key = order.map(|k| oracle[i][k]);
                    for n in 1..3 {
                        let want = oracle
                            .iter()
                            .copied()
                            .filter(|r| order.map(|t| r[t]).starts_with(&key[..n]))
                            .collect::<Vec<_>>();
                        assert_eq!(visit(&db, order, &key[..n], 0, None), want);
                        assert_eq!(db.count(order, &key[..n], &mut w), want.len() as u64);
                    }
                }
            }
            let left = ([0, 1, 2], [255, 9]);
            let right = ([2, 1, 0], [254, 9]);
            assert_eq!(db.intersect_count(left, right, &mut w), 2);
            let mut full = vec![];
            db.write(&mut full).unwrap();
            for pos in [4, 5, 6, 7] {
                let mut bad = full.clone();
                bad[pos] = b'Q';
                assert!(Relation::open(&bad).is_err());
            }
            assert!(Relation::open(&full[..full.len() - 1]).is_err());
            // The final extent or rank-prefix population is checked on read.
            *full.last_mut().unwrap() ^= 1;
            assert!(Relation::open(&full).is_err());
        }
    }
}

#[test]
fn the_one_exception_directory_cost_is_bounded() {
    for k in [10, 12, 16] {
        let n = 1u64 << k;
        let rows: Vec<_> = (0..n).map(|t| [t.saturating_sub(1), 0, t]).collect();
        let db = Relation::rectangles(&rows, Cover::Minimum, Routing::Reverse)
            .fold_spans(SpanIndex::Search);
        let db = roundtrip(db);
        assert_eq!(db.span_indexes(), [None, Some((SpanIndex::Search, 2))]);
        let mut image = vec![];
        db.write(&mut image).unwrap();
        assert_eq!(image.len() as u64, 329 + 3 * n * k / 8);
        let mut base = vec![];
        Relation::routed(&rows, Shape::Runs, Routing::Reverse)
            .write(&mut base)
            .unwrap();
        assert!(base.len() > image.len());
        assert_eq!(visit(&db, ORDERS[0], &[], 0, None), rows);
    }
}

#[test]
fn strided_bags_intersections_clipped_windows_and_missing_keys() {
    let ids = [
        0,
        1,
        2,
        3,
        5,
        11,
        15,
        19,
        27,
        100,
        101,
        256,
        1 << 60,
        u64::MAX,
    ];
    let mut rows = Vec::new();
    for (i, &s) in ids.iter().enumerate() {
        let receiver = ids[i % 3];
        rows.extend([
            [s, 0, receiver],
            [s, 0, receiver],
            [s, 1, s],
            [s, u64::MAX, 3],
            [s, u64::MAX, receiver],
        ]);
        if [0, 3, 9, 12].contains(&i) {
            rows.push([s, 5, 0]);
        }
        if [1, 2, 4, 5, 10, 11].contains(&i) {
            rows.push([s, 5, 5]);
        }
    }
    rows.sort_unstable();
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        for forced in [None, Some(2), Some(3), Some(100)] {
            let db = roundtrip(Relation::strided(&rows, route, forced));
            assert_eq!(
                db.stride(),
                if forced == Some(3) || forced.is_none() {
                    Some(3)
                } else {
                    None
                }
            );
            let mut w = Work::default();
            if db.stride().is_some() {
                for a in 0..ids.len() {
                    for b in a..=ids.len() {
                        let q = Probe {
                            key: [0, 0],
                            low: ids[a],
                            high: ids.get(b).copied(),
                            weight: 7,
                        };
                        let want = u128::from((a..b).any(|k| k % 3 == 0)) * 7;
                        assert_eq!(
                            db.weighted_touches(Workload::Labels(&[q]), &mut w),
                            Some(want)
                        );
                    }
                }
            }
            check_index(&rows, true, db);
        }
    }
}

#[test]
fn duplicate_sources_crossing_both_subject_orders_count_each_target_once() {
    let ids = [0, 7, u64::MAX];
    let left = [(0, 1), (0, 2), (7, 4), (99, 16), (u64::MAX, 8)];
    let right = [(0, 1), (7, 16), (7, 16), (99, 100), (u64::MAX, 1024)];
    for mask in 0..512 {
        let mut rows = Vec::new();
        for (i, s) in [0, 1, 7, 8, u64::MAX].into_iter().enumerate() {
            for p in 0..3 {
                rows.push([s, p, (i % 2) as u64]);
            }
        }
        rows.extend([
            [0, 9, 1],
            [1, 9, 7],
            [0, 9, 8],
            [7, 9, 8],
            [u64::MAX, 9, 8],
            [8, 9, 7],
        ]);
        for k in 0..9 {
            if mask >> k & 1 != 0 {
                rows.extend([[ids[k / 3], 9, ids[k % 3]]; 2]);
            }
        }
        rows.sort_unstable();
        let expected = positive_bfs(&rows, 9, &left, &right);
        let db = roundtrip(Relation::strided(&rows, Routing::Reverse, None));
        assert_eq!(db.stride(), Some(2));
        let mut w = Work::default();
        let result = db.reach_count(9, &left, &right, &mut w).unwrap();
        assert_eq!(result.count, expected, "{mask}");
        assert_eq!(w.decoded, 0);
        if mask == 0 {
            let cap = result.flow.scratch_bound;
            assert!(matches!(
                db.reach_bounded(9, &left, &right, cap - 1, &mut w),
                Err(reach::Failure::Budget { .. })
            ));
            assert_eq!(
                db.reach_bounded(9, &left, &right, cap, &mut w)
                    .unwrap()
                    .count,
                expected
            );
        }
    }
}

#[test]
fn spliced_owners_keep_physical_order_and_exact_mixed_intersections() {
    let ranks = [0, 1, 3, 5, 7, 9, 11, 12];
    let mut rows = Vec::new();
    for s in 0..14 {
        rows.extend([[s, 0, s % 2], [s, 1, s], [s, u64::MAX, 3]]);
        if ranks.contains(&s) {
            rows.extend([[s, 5, 7]; 2]);
        }
        if s % 3 == 0 {
            rows.push([s, 5, 9]);
        }
    }
    rows.sort_unstable();
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        let db = roundtrip(Relation::spliced(&rows, route, None));
        assert_eq!(db.stride(), Some(2));
        let mut w = Work::default();
        for (p, o, expected) in [
            (0, 0, vec![0, 12]),
            (0, 1, vec![1, 3, 5, 7, 9, 11]),
            (5, 9, vec![0, 3, 9, 12]),
        ] {
            let mut out = Vec::new();
            db.intersect(
                ([1, 2, 0], [5, 7]),
                ([2, 1, 0], [o, p]),
                &mut w,
                &mut |id| {
                    out.push(id);
                    true
                },
            );
            assert_eq!(out, expected);
        }
        for low in 0..14 {
            for high in low..=14 {
                let q = Probe {
                    key: [5, 7],
                    low,
                    high: Some(high),
                    weight: 1,
                };
                let window = low..high;
                let expected = u128::from(window.contains(&0))
                    + u128::from((1..12).step_by(2).any(|s| window.contains(&s)))
                    + u128::from(window.contains(&12));
                assert_eq!(
                    db.weighted_touches(Workload::Labels(&[q]), &mut w),
                    Some(expected)
                );
            }
        }
        assert_eq!(w.decoded, 0);
        check_index(&rows, true, db);
    }
}

#[test]
fn all_three_virtual_addresses_preserve_positive_pair_weights() {
    let left = [(0, 1), (0, 2), (1, 4), (7, 8), (12, 16), (2, 99)];
    let right = [(0, 1), (7, 16), (7, 16), (99, 100), (12, 1024)];
    for mask in 0..512 {
        let mut rows = (0..13).map(|s| [s, 4, 0]).collect::<Vec<_>>();
        for s in [0, 1, 3, 5, 7, 9, 11, 12] {
            rows.push([s, 9, 12]);
        }
        let ids = [0, 7, 11];
        for i in 0..9 {
            if mask >> i & 1 != 0 {
                rows.extend([[ids[i / 3], 9, ids[i % 3]]; 2]);
            }
        }
        rows.extend([[12, 9, 7], [1, 9, 0], [0, 9, 1]]);
        rows.sort_unstable();
        let expected = positive_bfs(&rows, 9, &left, &right);
        let db = roundtrip(Relation::spliced(&rows, Routing::Forward, Some(2)));
        let mut w = Work::default();
        let result = db.reach_count(9, &left, &right, &mut w).unwrap();
        assert_eq!(result.count, expected, "mask {mask}");
        assert_eq!(w.decoded, 0);
    }
}

#[test]
fn reject_unordered_physical_hulls_bad_buckets_and_missing_subjects() {
    let subjects = [0, 1, 2, 3, 4, 5];
    let bad = |intervals: &[(Range<usize>, u64)], split| {
        let rules = intervals.iter().map(|(r, p)| (r.clone(), vec![[*p, 0]]));
        let mut db = Relation::encode(&subjects, rules, Routing::Mirrored);
        db.layout = SubjectOrder::from_stride(6, 2, split).unwrap();
        let mut image = vec![];
        db.write(&mut image).unwrap();
        assert!(Relation::open(&image).is_err());
    };
    bad(&[(0..6, 0), (7..10, 1)], false);
    bad(&[(0..6, 0), (6..8, 1), (10..12, 1)], true);
    bad(&[(0..6, 0), (6..9, 1), (15..16, 1)], true);
    bad(&[(6..9, 0)], false);
    bad(&[(0..6, 0), (6..7, 1)], true);
    bad(&[(0..6, 0), (5..7, 1)], false);
}

#[test]
fn periodic_layouts_charge_the_stride_only_when_it_earns_a_token() {
    let image = |db: Relation| {
        let mut bytes = Vec::new();
        db.write(&mut bytes).unwrap();
        bytes
    };
    let mut rows = (0..18)
        .flat_map(|s| [[s, 2, 0], [s, 2, 0], [s, 3, s]])
        .collect::<Vec<_>>();
    for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
        for subset in [&rows[..0], &rows[..3], &rows[..]] {
            let raw = image(Relation::routed(subset, Shape::Runs, route));
            assert_eq!(raw, image(Relation::strided(subset, route, None)));
            assert_eq!(raw, image(Relation::spliced(subset, route, None)));
        }
    }
    rows.extend((0..18).map(|s| [s, 4, s % 3]));
    rows.sort_unstable();
    for build in [Relation::strided, Relation::spliced] {
        let db = build(&rows, Routing::Reverse, None);
        assert_eq!(db.stride(), Some(3));
        let mut bytes = image(db);
        assert_eq!(&bytes[16..24], &3u64.to_le_bytes());
        for d in [0, 1, 18, u64::MAX] {
            bytes[16..24].copy_from_slice(&d.to_le_bytes());
            assert!(Relation::open(&bytes).is_err());
        }
    }
}

mod catalogs;
