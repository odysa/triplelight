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
        for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
            check_index(source, exhaustive, reopened(source, shape, route));
        }
    }
    for cover in covers() {
        for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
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
