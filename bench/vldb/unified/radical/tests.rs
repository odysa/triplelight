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
    let grammar = Relation::routed(input, shape, route);
    assert!(Relation::METERED);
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

fn check(source: &[Triple], exhaustive: bool) {
    for shape in [Shape::Balanced, Shape::Flat, Shape::Local, Shape::Runs] {
        for route in [Routing::Mirrored, Routing::Forward, Routing::Reverse] {
            check_shape(source, exhaustive, shape, route);
        }
    }
}

fn check_shape(source: &[Triple], exhaustive: bool, shape: Shape, route: Routing) {
    let db = reopened(source, shape, route);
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
