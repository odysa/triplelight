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
