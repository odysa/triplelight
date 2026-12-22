use super::*;
use crate::contract::ORDERS;
use std::collections::BTreeSet;

const LEAD: Policy = Policy::Leading(Encoding::Frame);
const POLICIES: [Policy; 4] = [Policy::Greedy, Policy::Points, Policy::Pairs, LEAD];

fn round_trip(rows: &[Triple], policy: Policy) -> Relation {
    let (view, report) = Relation::construct(rows, policy);
    let mut bytes = Vec::new();
    view.write(&mut bytes).unwrap();
    assert_eq!(report.bytes(), bytes.len() as u64);
    let (again, stats) = Relation::audited(&bytes).unwrap();
    assert_eq!(report.bytes(), stats.bytes());
    assert_eq!(again.size(), view.size());
    assert_eq!(again.data, bytes);
    again
}

fn all_orders(rows: &[Triple], policy: Policy) -> Relation {
    let index = round_trip(rows, policy);
    let mut expect = rows.to_vec();
    expect.dedup();
    for order in ORDERS {
        expect.sort_unstable_by_key(|v| order.map(|r| v[r]));
        let mut work = Work::default();
        let mut n = 0;
        index.visit(order, &[], 0, None, &mut work, &mut |row| {
            assert_eq!(row, expect[n]);
            n += 1;
            true
        });
        assert_eq!(n, expect.len());
        assert_eq!(work.decoded, n as u64);
        let mut stop = 0;
        index.visit(order, &[], 0, None, &mut work, &mut |row| {
            assert_eq!(row, expect[0]);
            stop += 1;
            false
        });
        assert_eq!(stop, usize::from(!expect.is_empty()));
    }
    index
}

#[test]
fn empty_duplicate_and_stream_errors() {
    for policy in POLICIES {
        let index = all_orders(&[], policy);
        assert_eq!(index.data.len(), 24);
        assert_eq!(index.rows, 0);
        let mut rows = vec![[0; 3]; PAGE + 1];
        rows.extend([[u64::MAX; 3]; PAGE + 1]);
        let index = all_orders(&rows, policy);
        assert_eq!(index.rows, 2);
        assert_eq!(
            index.data,
            all_orders(&[[0; 3], [u64::MAX; 3]], policy).data
        );
        rows.reverse();
        assert!(write_sorted(rows.into_iter().map(Ok), policy, &mut Vec::new()).is_err());
        let source = (0..PAGE as u64).map(|x| Ok([x; 3])).chain([Err(invalid())]);
        let mut partial = Vec::new();
        assert!(write_sorted(source, policy, &mut partial).is_err());
        assert!(Relation::open(&partial).is_err());
    }
}

#[test]
fn width_and_alignment() {
    for bits in 0..=64 {
        let maximum = prefix(bits);
        for policy in POLICIES {
            let rows: Vec<_> = (0..139u64)
                .map(|x| {
                    [
                        x,
                        (x.wrapping_mul(0x76bc_e27a_6659_9de9)) & maximum,
                        if x == 0 { maximum } else { x & maximum },
                    ]
                })
                .collect();
            let index = all_orders(&rows, policy);
            assert_eq!(index.data[2] & 127, bits as u8);
            let mut work = Work::default();
            assert_eq!(
                index.count_box([0, 0, maximum], [u64::MAX; 3], &mut work),
                rows.iter().filter(|row| row[2] == maximum).count() as u64
            );
            assert_eq!(work.decoded, 0);
        }
    }
}

// Independent definition of separability. Test all cross pairs
// under the indicated orders, then every binary split by dynamic programming.
fn optimum(rows: &[Triple], orders: &[Order]) -> Vec<usize> {
    let n = rows.len();
    let mut ok = vec![vec![false; n + 1]; n];
    let mut reach = vec![0; n + 1];
    for r in 1..=n {
        ok[r - 1][r] = true;
        for l in (0..r - 1).rev() {
            ok[l][r] = (l + 1..r).any(|m| {
                if !ok[l][m] || !ok[m][r] {
                    return false;
                }
                orders.iter().all(|axis| {
                    let key = |v: Triple| axis.map(|i| v[i]);
                    let precedes = key(rows[l]) < key(rows[m]);
                    rows[l..m]
                        .iter()
                        .all(|&x| rows[m..r].iter().all(|&y| (key(x) < key(y)) == precedes))
                })
            });
        }
    }
    for l in (0..n).rev() {
        reach[l] = (l + 1..=n)
            .filter(|&r| ok[l][r])
            .map(|r| 1 + reach[r])
            .min()
            .unwrap();
    }
    reach
}

fn check_shape(universe: &[Triple]) {
    for mask in 1..1usize << universe.len() {
        let rows: Vec<_> = universe
            .iter()
            .enumerate()
            .filter(|(i, _)| mask & (1 << i) != 0)
            .map(|(_, &r)| r)
            .collect();
        let leading = [ORDERS[0], ORDERS[2], ORDERS[4]];
        for (policy, orders) in [(Policy::Greedy, &ORDERS[..]), (LEAD, &leading[..])] {
            let index = all_orders(&rows, policy);
            let page = index.directory().page(0, &mut Work::default());
            let best = optimum(&rows, orders);
            let mut blocks = best[0];
            for i in page.starts() {
                assert_eq!(best[i], blocks);
                blocks -= 1;
            }
            assert_eq!(blocks, 0);
            let mut work = Work::default();
            for a in universe {
                for b in universe {
                    let expected = rows
                        .iter()
                        .filter(|r| (0..3).all(|i| a[i] <= r[i] && r[i] <= b[i]))
                        .count();
                    assert_eq!(index.count_box(*a, *b, &mut work), expected as u64);
                }
            }
            assert_eq!(work.decoded + work.sorted + work.buffered, 0);
        }
    }
}

#[test]
fn every_subset_ties() {
    check_shape(
        &(0..8)
            .map(|x| [x / 4, x / 2 % 2, x % 2])
            .collect::<Vec<_>>(),
    );
    for axis in 0..3 {
        let mut plane: Vec<_> = (0..9)
            .map(|x| {
                let mut v = [x / 3, x % 3, u64::MAX];
                v.swap(axis, 2);
                v
            })
            .collect();
        plane.sort_unstable();
        check_shape(&plane);
    }
}

#[test]
fn sparse_dense_and_deep_commands() {
    let deep: Vec<_> = (0..64u64)
        .map(|i| {
            [
                i,
                0,
                if i % 2 == 0 {
                    i / 2
                } else {
                    64 - i.div_ceil(2)
                },
            ]
        })
        .collect();
    let index = all_orders(&deep, Policy::Greedy);
    assert_eq!(index.data[2] & 128, 128);
    assert_eq!(index.data[0] & 128, 0);
    assert_eq!(index.data[1] & 128, 0);
    let mut nearly: Vec<_> = (0..64u64).map(|i| [i, 0, i]).collect();
    let blank = all_orders(&nearly, Policy::Greedy);
    assert_eq!(blank.data[1] & 128, 128);
    nearly[0][2] = 1;
    nearly[1][2] = 0;
    let sparse = all_orders(&nearly, Policy::Greedy);
    assert_eq!(sparse.data[0] & 128, 128);
}

#[test]
fn every_intersection_and_endpoint() {
    let ids = (0..=130).chain([u64::MAX]);
    let rows: Vec<_> = ids
        .flat_map(|x| [[3, 1, x], [x, 3, 1], [3, x, 1], [x, 2, x]])
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    for policy in POLICIES {
        let index = all_orders(&rows, policy);
        let mut tails = Vec::new();
        for order in ORDERS {
            let key = |row: &Triple| [row[order[0]], row[order[1]]];
            for head in [[1, 3], [3, 1], [3, 3], [u64::MAX, 2]] {
                let expected: BTreeSet<_> = rows
                    .iter()
                    .filter(|r| key(r) == head)
                    .map(|r| r[order[2]])
                    .collect();
                let mut work = Work::default();
                assert_eq!(index.count(order, &head, &mut work), expected.len() as u64);
                assert_eq!(work.decoded, 0);
                for low in [0, 60, 61, 129, 130, u64::MAX] {
                    for high in [Some(0), Some(61), Some(130), Some(u64::MAX), None] {
                        let mut received = Vec::new();
                        index.visit(order, &head, low, high, &mut work, &mut |row| {
                            assert_eq!(key(&row), head);
                            received.push(row[order[2]]);
                            true
                        });
                        let ans = expected
                            .iter()
                            .copied()
                            .filter(|&id| id >= low && high.is_none_or(|stop| id < stop));
                        assert!(received.into_iter().eq(ans));
                    }
                }
                assert_eq!(work.sorted + work.buffered, 0);
                tails.push(((order, head), expected));
            }
        }
        let mut w = Work::default();
        for (a, x) in &tails {
            for (b, y) in &tails {
                let expected: Vec<_> = x.intersection(y).copied().collect();
                assert_eq!(index.intersect_count(*a, *b, &mut w), expected.len() as u64);
                for stop in [1, usize::MAX] {
                    let mut seen = Vec::new();
                    index.intersect(*a, *b, &mut w, &mut |v| {
                        seen.push(v);
                        seen.len() < stop
                    });
                    assert_eq!(seen, expected[..stop.min(expected.len())]);
                }
            }
        }
        assert_eq!(w.decoded + w.sorted + w.buffered, 0);
    }
}

#[test]
fn hostile_lengths_masks_and_commands() {
    for sample in [
        (0..79).map(|x| [x, 0, 79 - x]).collect::<Vec<_>>(),
        (0..64)
            .map(|x| [x, x, if x < 2 { 1 - x } else { x }])
            .collect(),
        (0..50).map(|x| [x, x % 5, x % 3]).collect(),
    ] {
        let bytes = Relation::build(&sample).data;
        for n in 0..bytes.len() {
            assert!(Relation::open(&bytes[..n]).is_err());
        }
        for i in 0..bytes.len() {
            let mut bad = bytes.clone();
            for bit in 0..8 {
                bad[i] = bytes[i] ^ (1 << bit);
                // A changed payload can be another valid relation.
                // If accepted, strict SPO and all derived orders must hold.
                if let Ok(view) = Relation::open(&bad) {
                    let mut rows = Vec::new();
                    view.visit(ORDERS[0], &[], 0, None, &mut Work::default(), &mut |r| {
                        rows.push(r);
                        true
                    });
                    assert!(rows.windows(2).all(|r| r[0] < r[1]));
                    for order in ORDERS {
                        rows.sort_unstable_by_key(|v| order.map(|r| v[r]));
                        let mut i = 0;
                        view.visit(order, &[], 0, None, &mut Work::default(), &mut |r| {
                            assert_eq!(r, rows[i]);
                            i += 1;
                            true
                        });
                        assert_eq!(i, rows.len());
                    }
                }
            }
        }
        let mut excessive = bytes.clone();
        let n = excessive.len() - 16;
        excessive[n..n + 8].fill(255);
        assert!(Relation::open(&excessive).is_err());
    }
}

#[test]
fn strictly_better_than_both_anchors() {
    let rows = [[1u64 << 63, 0, 0], [u64::MAX, 0, 0]];
    let plain = all_orders(&rows, Policy::Greedy);
    let anchors = all_orders(&rows, Policy::Projected(Encoding::Anchors));
    let paid = all_orders(&rows, Policy::Projected(Encoding::Optimal));
    assert_eq!(plain.size(), anchors.size());
    assert_eq!(plain.size().payload, paid.size().payload + 7);
    assert_eq!(paid.data[0] & 127, 66);
    let mut w = Work::default();
    for t in [0, 1u64 << 63, (1u64 << 63) + 1, u64::MAX - 1, u64::MAX] {
        let expected = rows.iter().copied().find(|r| r[0] >= t);
        assert_eq!(paid.seek(ORDERS[0], &[], t, &mut w), expected);
    }
    let bytes = paid.data;
    let mut tag = bytes.clone();
    *tag.last_mut().unwrap() = b'1';
    assert!(Relation::open(&tag).is_err());
    for (offset, word) in [(51, 0u64), (51, u64::MAX), (3, u64::MAX)] {
        let mut broken = bytes.clone();
        broken[offset..offset + 8].copy_from_slice(&word.to_le_bytes());
        assert!(Relation::open(&broken).is_err());
    }
}

#[test]
fn arbitrary_gaps_and_projection_edges() {
    for modes in [
        [3, 5, 9, 15, 48, 61],
        [0, 1, 2, 3, 4, 63],
        [7, 9, 16, 23, 24, 25],
    ] {
        let bitpattern = |value: u64| {
            modes
                .iter()
                .enumerate()
                .map(|(j, b)| ((value >> j) & 1) << b)
                .sum::<u64>()
        };
        let rows: Vec<_> = (0u64..273)
            .map(|i| [i, bitpattern(i * 13 % 64), bitpattern(i * 5 % 64) + 13])
            .collect();
        let plain = round_trip(&rows, Policy::Greedy);
        for coding in [Encoding::Anchors, Encoding::Optimal] {
            let index = all_orders(&rows, Policy::Projected(coding));
            assert!(index.size().payload < plain.size().payload);
            let mut w = Work::default();
            for k in 0..64 {
                let z = bitpattern(k);
                for target in [z, z.saturating_sub(1), z + 1, z + 13, z + 14, u64::MAX] {
                    for (axis, pair) in [(1, [1, 0, 2]), (2, [2, 1, 0])] {
                        let mut lo = [0; 3];
                        lo[axis] = target;
                        let count = rows.iter().filter(|row| row[axis] >= target).count();
                        assert_eq!(index.count_box(lo, [u64::MAX; 3], &mut w), count as u64);
                        let point = rows
                            .iter()
                            .copied()
                            .filter(|row| row[axis] >= target)
                            .min_by_key(|row| pair.map(|i| row[i]));
                        assert_eq!(index.seek(pair, &[], target, &mut w), point);
                    }
                }
            }
        }
    }
}

fn slice_cases(rows: &[Triple], mode: Policy) {
    let index = all_orders(rows, mode);
    let mut w = Work::default();
    let mut sorted = rows.to_vec();
    for order in ORDERS {
        let key = |v: &Triple| order.map(|k| v[k]);
        sorted.sort_by_key(key);
        for line in &sorted {
            let keys = key(line);
            for len in 0..=2 {
                let head = &keys[..len];
                let lo = keys[len];
                for hi in [lo.checked_add(1), None] {
                    let expected = sorted.iter().filter(|t| {
                        let other = key(t);
                        other[..len] == *head
                            && other[len] >= lo
                            && hi.is_none_or(|r| other[len] < r)
                    });
                    let mut got = Vec::new();
                    index.visit(order, head, lo, hi, &mut w, &mut |r| {
                        got.push(r);
                        true
                    });
                    assert!(got.iter().eq(expected));
                }
            }
            assert_eq!(index.count(order, &keys, &mut w), 1);
        }
    }
}

#[test]
fn partial_primary_ties() {
    for source in [
        vec![[0, 0, 2], [1, 0, 0], [2, 1, 1]],
        vec![[0, 0, 2], [0, 1, 0], [1, 2, 1]],
        vec![[0, 2, 0], [1, 0, 0], [2, 1, 1]],
    ] {
        for mode in [LEAD, Policy::Leading(Encoding::Optimal)] {
            slice_cases(&source, mode);
        }
    }
    for k in 1..=21 {
        let repeated: Vec<_> = (0..k)
            .flat_map(|i| {
                [
                    [3 * i, 2 * i, 3 * i + 2],
                    [3 * i + 1, 2 * i, 3 * i],
                    [3 * i + 2, 2 * i + 1, 3 * i + 1],
                ]
            })
            .collect();
        let original = all_orders(&repeated, Policy::Greedy);
        let relaxed = all_orders(&repeated, LEAD);
        let blocks = |v: &Relation| v.directory().page(0, &mut Work::default()).starts().count();
        assert_eq!(blocks(&original), k as usize + 1);
        assert_eq!(blocks(&relaxed), 1);
        let mut illegal = relaxed.data;
        *illegal.last_mut().unwrap() = b'2';
        assert!(Relation::open(&illegal).is_err());
    }
    for m in 2u64..=32 {
        let n = 2 * m;
        let inside: Vec<_> = (0..n)
            .map(|s| {
                [
                    s,
                    u64::from(s >= m),
                    if s < m { 2 * s } else { 2 * (n - 1 - s) + 1 },
                ]
            })
            .collect();
        slice_cases(&inside, LEAD);
        let index = Relation::construct(&inside, LEAD).0;
        assert_eq!(
            index
                .directory()
                .page(0, &mut Work::default())
                .starts()
                .count(),
            1
        );
    }
}

#[test]
fn crossing_multiple_groups() {
    let mut state = 0x4524bd661012ea4du64;
    let mut draw = || {
        state = state.wrapping_mul(0x4f60bf39dbadd7c7).wrapping_add(711);
        state >> 48
    };
    for _ in 0..8 {
        let rows: Vec<_> = (0..287)
            .map(|_| {
                [
                    draw() % 13,
                    (draw() % 8) << 59,
                    ((draw() % 6) << 60) + (draw() % 3),
                ]
            })
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        slice_cases(&rows, Policy::Leading(Encoding::Optimal));
    }
}

fn limited(
    index: &Relation,
    order: Order,
    head: &[u64],
    lo: u64,
    hi: Option<u64>,
    cap: usize,
) -> (Vec<Triple>, Work) {
    let mut work = Work::default();
    let mut result = Vec::new();
    index.visit(order, head, lo, hi, &mut work, &mut |r| {
        result.push(r);
        result.len() < cap
    });
    (result, work)
}

#[test]
fn stable_heap_exact_accounting() {
    let rows: Vec<_> = (0..=141u64)
        .flat_map(|s| {
            [
                [s, 5, 9],
                [s, 7, u64::MAX],
                [s, 5, (s % 11) << 57],
                [s * 9, s % 7, s % 5],
            ]
        })
        .chain([[u64::MAX; 3]])
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect();
    let [eager, pair, single, _] = Relation::cursor_sizes();
    assert!(single < pair && pair < eager);
    for policy in [
        Policy::Points,
        Policy::Pairs,
        Policy::Greedy,
        LEAD,
        Policy::Leading(Encoding::Optimal),
        Policy::Projected(Encoding::Anchors),
    ] {
        let plain = Relation::construct(&rows, policy).0;
        let stable = Relation::open(&plain.data).unwrap().stable_heads();
        for order in ORDERS {
            for r in [rows[0], rows[rows.len() / 2], *rows.last().unwrap()] {
                let keys = order.map(|k| r[k]);
                for len in 0..3 {
                    let prefix = &keys[..len];
                    for (lo, hi) in [(0, None), (keys[len], None), (0, keys[len].checked_add(1))] {
                        for cap in [1, 2, 21, usize::MAX] {
                            let (expected, a) = limited(&plain, order, prefix, lo, hi, cap);
                            let (received, b) = limited(&stable, order, prefix, lo, hi, cap);
                            assert_eq!(expected, received);
                            assert_eq!(b.decoded, received.len() as u64);
                            assert_eq!((a.sorted, a.buffered), (b.sorted, b.buffered));
                            assert!(b.read_bytes <= a.read_bytes);
                            if cap == usize::MAX {
                                assert_eq!(a, b);
                            }
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn inversion_requires_priority() {
    for order in ORDERS {
        let Some(j) = (0..2).rev().find(|&k| order[k] > order[k + 1]) else {
            continue;
        };
        let mut a = [0; 3];
        let mut b = [0; 3];
        a[order[j]] = 1;
        b[order[j + 1]] = 1;
        assert!(a < b);
        let index = Relation::construct(&[a, b], Policy::Points)
            .0
            .stable_heads();
        let (rows, work) = limited(&index, order, &[], 0, None, 1);
        assert_eq!(rows, [b]);
        assert_eq!(work.decoded, 1);
        assert_eq!(work.sorted, 2);
    }
}
