use super::*;
use crate::contract::ORDERS;
use std::collections::BTreeSet;

fn reopen<const JOINT: bool>(rows: &[Triple]) -> Fibers<JOINT> {
    let f = Fibers::<JOINT>::build(rows);
    let mut b = vec![];
    f.write(&mut b).unwrap();
    let s = f.size();
    assert_eq!(
        b.len() as u64,
        s.navigation + s.framing + s.replicas + s.payload
    );
    assert!(Fibers::<JOINT>::open(&b[..b.len() - 1]).is_err());
    b[12] ^= 1;
    assert!(Fibers::<JOINT>::open(&b).is_err());
    b[12] ^= 1;
    Fibers::<JOINT>::open(&b).unwrap()
}

fn exact<const JOINT: bool>(rows: &[Triple], ids: &[u64]) {
    let f = reopen::<JOINT>(rows);
    let base: BTreeSet<_> = rows.iter().copied().collect();
    for &s in ids {
        for p in [0, 1] {
            for q in [0, 1] {
                for r in [0, 1] {
                    let mut expected = 0;
                    for &x in ids {
                        for &y in ids {
                            if base.contains(&[s, p, x])
                                && base.contains(&[x, q, y])
                                && base.contains(&[s, r, y])
                            {
                                expected += 1;
                            }
                        }
                    }
                    let mut w = Work::default();
                    assert_eq!(f.aggregate(s, [p, q, r], &mut w), expected);
                }
            }
        }
    }
}

#[test]
fn equal_incoming_labels_do_not_imply_equal_outgoing_labels() {
    let rows = [[0, 0, 5], [0, 0, 9], [0, 1, 6], [5, 0, 6], [5, 0, 6]];
    for joint in [false, true] {
        let ids = [0, 5, 6, 9];
        if joint {
            exact::<true>(&rows, &ids)
        } else {
            exact::<false>(&rows, &ids)
        }
    }
    let role = reopen::<false>(&rows);
    let mut w = Work::default();
    assert_eq!(role.objects.as_ref().unwrap().representative(9, &mut w), 5);
    assert_eq!(role.subjects.representative(9, &mut w), 9);
    assert_eq!(role.aggregate(0, [0, 0, 1], &mut w), 1);
}

#[test]
fn multiset_aggregate_reconstructs_witnesses_on_all_three_vertex_relations() {
    let ids = [0, 3, u64::MAX];
    for mask in 0..512 {
        let mut rows = vec![];
        for (i, &s) in ids.iter().enumerate() {
            for (j, &o) in ids.iter().enumerate() {
                if mask & (1 << (3 * i + j)) != 0 {
                    rows.extend([[s, 0, o]; 2]);
                }
                if j == 2 || (i == 2 && mask % 2 == 0) {
                    rows.push([s, 1, o]);
                }
            }
        }
        rows.sort_unstable();
        exact::<true>(&rows, &ids);
        exact::<false>(&rows, &ids);
    }
}

#[test]
fn interleaved_classes_keep_global_order_through_word_boundaries_and_early_stop() {
    let rows: Vec<_> = (0..513)
        .flat_map(|s| (0..5).map(move |p| [s, p, 1000 + s % 17 + 100 * p]))
        .collect();
    let f = reopen::<false>(&rows);
    for order in ORDERS {
        let mut all = rows.clone();
        all.sort_unstable_by_key(|r| order.map(|i| r[i]));
        for key in rows.iter().step_by(91) {
            let prefix = order.map(|i| key[i]);
            for len in 0..=2 {
                for (lo, hi) in [
                    (0, None),
                    (3, Some(7)),
                    (177, Some(398)),
                    (512, None),
                    (u64::MAX, None),
                ] {
                    let filtered: Vec<_> = all
                        .iter()
                        .copied()
                        .filter(|row| {
                            let p = order.map(|i| row[i]);
                            prefix[..len] == p[..len]
                                && lo <= p[len]
                                && hi.is_none_or(|h| p[len] < h)
                        })
                        .take(40)
                        .collect();
                    let mut got = Vec::new();
                    f.visit(
                        order,
                        &prefix[..len],
                        lo,
                        hi,
                        &mut Work::default(),
                        &mut |row| {
                            got.push(row);
                            got.len() < 40
                        },
                    );
                    assert_eq!(got, filtered);
                }
            }
        }
    }
}

#[test]
fn isolated_empty_and_fully_dense_endpoints() {
    let f = reopen::<true>(&[]);
    assert_eq!(f.rows, 0);
    let rows: Vec<_> = (0..73)
        .flat_map(|s| (0..73).map(move |o| [s, 0, o]))
        .collect();
    let f = reopen::<true>(&rows);
    let mut w = Work::default();
    assert_eq!(f.aggregate(27, [0, 0, 0], &mut w), 73 * 73);
    assert_eq!(f.core.count([0, 1, 2], &[], &mut w), 1);
    assert_eq!(
        f.intersect_count(([0, 1, 2], [71, 0]), ([2, 1, 0], [0, 0]), &mut w),
        73
    );
    assert!(w.decoded < 10);
}

#[test]
fn leaders_skip_joint_aliases_absent_in_the_requested_role() {
    // 1 and 9 are twins only as objects, 2 and 10 only as subjects.
    let rows = [
        [2, 7, 1],
        [2, 7, 9],
        [10, 7, 1],
        [10, 7, 9],
        [u64::MAX, 7, u64::MAX],
    ];
    let mut graph = reopen::<true>(&rows);
    for recipe in [Walk::Expand, Walk::Step, Walk::Page, Walk::Both] {
        graph.walk = recipe;
        for order in ORDERS {
            for lo in [0, 1, 2, 3, 7, 8, 9, 10, 11, u64::MAX] {
                let mut expected: Vec<_> = rows.into_iter().filter(|t| t[order[0]] >= lo).collect();
                expected.sort_unstable_by_key(|row| order.map(|i| row[i]));
                for prefix in [vec![], vec![lo]] {
                    let first = if prefix.is_empty() {
                        expected.first().copied()
                    } else {
                        expected.iter().find(|t| t[order[0]] == lo).copied()
                    };
                    let start = if prefix.is_empty() { lo } else { 0 };
                    assert_eq!(
                        graph.seek(order, &prefix, start, &mut Work::default()),
                        first
                    );
                }
                let mut got = Vec::new();
                graph.visit(order, &[], lo, None, &mut Work::default(), &mut |r| {
                    got.push(r);
                    true
                });
                assert_eq!(got, expected);
            }
        }
    }
}

#[test]
fn predicate_successor_does_not_sort_the_suffix() {
    let rows: Vec<_> = (0..900).map(|i| [i, i % 17, i % 2]).collect();
    let mut graph = reopen::<false>(&rows);
    let mut total = Work::default();
    graph.walk = Walk::Step;
    for i in 0..17 {
        assert_eq!(
            graph.seek([1, 0, 2], &[], i, &mut total),
            Some(rows[i as usize])
        );
    }
    assert_eq!(total.sorted, 0);
    assert!(total.decoded < rows.len() as u64);
}

#[test]
fn successor_repairs_interleaved_aliases_and_sparse_holes() {
    let mut rows: Vec<_> = (0..211)
        .flat_map(|s| {
            let t = s % 29;
            let first = if t == 1 { u64::MAX } else { 500 + (t * 7) % 19 };
            [
                [s, t % 11, first],
                [s, t % 2, first.wrapping_add(88)],
                [s, t % 3, t + 1],
            ]
        })
        .collect();
    rows.extend([[u64::MAX, 1, 4], [u64::MAX, 1, 8], [u64::MAX, 1, 88]]);
    rows.sort_unstable();
    for joint in [false, true] {
        fn check<const J: bool>(rows: &[Triple]) {
            let mut g = reopen::<J>(rows);
            g.walk = Walk::Both;
            for order in ORDERS {
                let mut sorted = rows.to_vec();
                sorted.sort_unstable_by_key(|r| order.map(|i| r[i]));
                for r in rows.iter().step_by(22) {
                    let key = order.map(|i| r[i]);
                    for len in 1..=2 {
                        let bound = &key[..len];
                        for lo in [0, 1, 13, 16, 27, 48, 99, 183, 490, 501, 509, 585, u64::MAX] {
                            let answer = sorted
                                .iter()
                                .find(|r| {
                                    let k = order.map(|i| r[i]);
                                    k.starts_with(bound) && k[len] >= lo
                                })
                                .copied();
                            for how in [Gap::Aliases, Gap::Owners, Gap::Bounded] {
                                g.gap = how;
                                let mut work = Work::default();
                                assert_eq!(
                                    g.seek(order, bound, lo, &mut work),
                                    answer,
                                    "{how:?} {order:?} {bound:?} {lo}"
                                );
                                // SOP and OSP still transpose disjoint bands
                                // inside D. The combined charge cannot exceed
                                // that one quotient prefix. G adds no sort.
                                if len == 1 && order[2] == 1 {
                                    let mut inner = Work::default();
                                    let owners = g.prefix(order, bound, &mut inner);
                                    let n = g.core.count(order, &owners[..len], &mut inner);
                                    assert!(work.sorted <= n, "{order:?} {bound:?} {how:?} {lo}");
                                } else {
                                    assert_eq!(work.sorted, 0, "{order:?} {bound:?} {how:?} {lo}");
                                }
                            }
                        }
                    }
                }
            }
        }
        if joint {
            check::<true>(&rows);
        } else {
            check::<false>(&rows);
        }
    }
}
