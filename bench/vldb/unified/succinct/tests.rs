use super::Relation;
use crate::contract::{Index, Order, Triple, Work, ORDERS};
use std::collections::BTreeSet;

fn image(rows: &[Triple]) -> Vec<u8> {
    let index = Relation::build(rows);
    let mut bytes = Vec::new();
    index.write(&mut bytes).unwrap();
    let size = index.size();
    assert_eq!(
        bytes.len() as u64,
        size.payload + size.replicas + size.navigation + size.framing
    );
    assert_eq!(size.replicas != 0, index.quotients.is_some());
    bytes
}

fn key(order: Order, t: Triple) -> Triple {
    order.map(|i| t[i])
}

pub(super) fn sorted(rows: &[Triple], order: Order) -> Vec<Triple> {
    let mut all = rows.to_vec();
    all.sort_unstable_by_key(|&t| key(order, t));
    all.dedup();
    all
}

pub(super) fn check_lookups(index: &Relation, rows: &[Triple], order: Order, query: Triple) {
    let mut work = Work::default();
    let target = key(order, query);
    for n in 0..=3 {
        let prefix = &target[..n];
        let expected: Vec<_> = rows
            .iter()
            .copied()
            .filter(|&t| key(order, t).starts_with(prefix))
            .collect();
        let next = target[n % 3];
        let mut ranges = vec![(0, None)];
        if n < 3 {
            ranges.extend([
                (next, None),
                (next, Some(next)),
                (next, next.checked_add(1)),
                (0, Some(next)),
                (u64::MAX, None),
            ]);
        }
        assert_eq!(index.count(order, prefix, &mut work), expected.len() as u64);
        for (lo, hi) in ranges {
            let oracle: Vec<_> = expected
                .iter()
                .copied()
                .filter(|&t| n == 3 || (t[order[n]] >= lo && hi.is_none_or(|v| t[order[n]] < v)))
                .collect();
            let mut scan = Vec::new();
            index.visit(order, prefix, lo, hi, &mut work, &mut |v| {
                scan.push(v);
                true
            });
            assert_eq!(scan, oracle, "{order:?} {prefix:?} {lo} {hi:?}");
            if hi.is_none() {
                assert_eq!(
                    index.seek(order, prefix, lo, &mut work),
                    oracle.first().copied()
                );
            }
        }
    }
}

fn cube() -> Vec<Triple> {
    (0..8)
        .map(|i| [4, 2, 1].map(|mask| if i & mask == 0 { 0 } else { u64::MAX }))
        .collect()
}

#[test]
fn all_binary_relations_and_bands() {
    let universe = cube();
    for mask in 0..256u16 {
        let mut rows = Vec::new();
        for (i, &row) in universe.iter().enumerate() {
            if mask & (1 << i) != 0 {
                rows.extend([row, row]);
            }
        }
        let index = Relation::open(&image(&rows)).unwrap();
        for order in ORDERS {
            let rows = sorted(&rows, order);
            for t in universe
                .iter()
                .copied()
                .chain([[1, 1, 1], [u64::MAX, 0, 1]])
            {
                check_lookups(&index, &rows, order, t);
            }
        }
    }
}

fn intersections(rows: &[Triple], queries: &[Triple]) {
    let index = Relation::open(&image(rows)).unwrap();
    check_intersections(&index, rows, queries);
}

pub(super) fn check_intersections(index: &Relation, rows: &[Triple], queries: &[Triple]) {
    check_intersections_with_budget(index, rows, queries, 0);
}

pub(super) fn check_intersections_with_budget(
    index: &Relation,
    rows: &[Triple],
    queries: &[Triple],
    per_emit: u64,
) {
    let mut prefixes = BTreeSet::new();
    for order in ORDERS {
        for &q in queries {
            let [x, y, _] = key(order, q);
            prefixes.insert((order, [x, y]));
        }
    }
    let streams: Vec<_> = prefixes
        .into_iter()
        .map(|(order, prefix)| {
            let ids: BTreeSet<_> = rows
                .iter()
                .filter_map(|&t| {
                    let v = key(order, t);
                    v.starts_with(&prefix).then_some(v[2])
                })
                .collect();
            ((order, prefix), ids)
        })
        .collect();
    for &(a, ref l) in &streams {
        for &(b, ref r) in &streams {
            let expected: Vec<_> = l.intersection(r).copied().collect();
            let mut w = Work::default();
            assert_eq!(index.intersect_count(a, b, &mut w), expected.len() as u64);
            if a.0[2] == 2 && b.0[2] == 2 {
                assert_eq!((w.sorted, w.buffered), (0, 0));
            }
            let mut values = Vec::new();
            index.intersect(a, b, &mut w, &mut |id| {
                values.push(id);
                true
            });
            assert_eq!(values, expected, "{a:?} {b:?}");
            let first = w.buffered;
            if a.0[2] == 2 && b.0[2] == 2 {
                assert!(w.sorted <= first && first <= per_emit);
            }
            values.clear();
            index.intersect(a, b, &mut w, &mut |id| {
                values.push(id);
                false
            });
            assert_eq!(values, expected[..expected.len().min(1)]);
            assert_eq!(w.decoded, 0);
            if a.0[2] == 2 && b.0[2] == 2 {
                assert!(w.sorted <= w.buffered && w.buffered - first <= per_emit);
            }
        }
    }
}

#[test]
fn mixed_intersections_and_sink_stop() {
    let universe = cube();
    for mask in 0..256u16 {
        let rows: Vec<_> = universe
            .iter()
            .copied()
            .enumerate()
            .filter_map(|(i, t)| (mask & (1 << i) != 0).then_some(t))
            .collect();
        intersections(&rows, &universe);
    }
    let mut rows = Vec::new();
    for i in 0..137 {
        rows.push([i, 7, 11]);
        rows.push([7, 11, i + 6]);
        rows.push([11, i * 5, 7]);
    }
    rows.sort();
    intersections(&rows, &[[7, 7, 11], [7, 11, 6], [11, 5, 7]]);
}

#[test]
fn partial_words_sample_boundaries_and_skew() {
    for n in [1, 3, 63, 64, 65, 511, 512, 513, 1023, 1024, 1025, 4093] {
        let mut rows = Vec::new();
        for i in 0..n {
            let s = (37 * i) % 131;
            let p = (71 * i) % 17;
            let o = if i % 3 == 0 { u64::MAX } else { (11 * i) % 127 };
            rows.push([s, p, o]);
            if i % 7 == 0 {
                rows.push([s, p, o]);
            }
        }
        rows.sort_unstable();
        let bytes = image(&rows);
        rows.dedup();
        assert_eq!(image(&rows), bytes);
        let index = Relation::open(&bytes).unwrap();
        for order in ORDERS {
            let oracle = sorted(&rows, order);
            check_lookups(&index, &oracle, order, rows[rows.len() / 2]);
        }
    }
}

#[test]
fn joint_order_maps_round_trip() {
    let mut w = Work::default();
    for sigma in [1, 2, 3, 5, 15, 16, 17, 499, 771] {
        let codes: Vec<usize> = (0..2549).map(|i| (991 * i + 29) % sigma).collect();
        for lsd in [true, false] {
            let mat = super::bits::Matrix::new(codes.clone(), sigma, lsd);
            let mut target: Vec<_> = (0..codes.len()).collect();
            target.sort_by_key(|&i| {
                if lsd {
                    codes[i]
                } else {
                    codes[i].reverse_bits()
                }
            });
            for (rank, i) in target.into_iter().enumerate() {
                assert_eq!(mat.route(i, &mut w), (codes[i], rank));
                assert_eq!(mat.back(rank, &mut w), (codes[i], i));
            }
            for lo in [0, 1, 64, 512, 513, 2000] {
                let slice = lo..(lo + 271);
                for code in [0, sigma / 2, sigma - 1] {
                    let actual: Vec<_> = mat
                        .map(slice.clone(), code, &mut w)
                        .map(|rank| mat.back(rank, &mut w).1)
                        .collect();
                    let indices: Vec<_> = slice.clone().filter(|&i| codes[i] == code).collect();
                    assert_eq!(actual, indices);
                    if !lsd {
                        assert_eq!(
                            mat.less(slice.clone(), code, &mut w),
                            slice.clone().filter(|&i| codes[i] < code).count()
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn full_support_certificate_and_disjoint_intervals() {
    let mut rows = Vec::new();
    for i in 0..4096 {
        rows.push([0, 7, i]);
    }
    for i in 0..1024 {
        rows.push([1, 7, i]);
    }
    for i in 3072..4096 {
        rows.push([2, 7, i]);
    }
    let index = Relation::open(&image(&rows)).unwrap();
    let q = |s| (ORDERS[0], [s, 7]);
    let mut w = Work::default();
    assert_eq!(index.intersect_count(q(0), q(1), &mut w), 1024);
    assert!(w.read_bytes < 1024);
    assert_eq!(index.intersect_count(q(1), q(2), &mut w), 0);
    assert_eq!((w.decoded, w.sorted, w.buffered), (0, 0, 0));
}

#[test]
fn corruption_and_truncation_rejected() {
    let mut bytes = image(&cube());
    for i in 0..bytes.len() {
        assert!(Relation::open(&bytes[..i]).is_err());
        bytes[i] ^= 37;
        assert!(Relation::open(&bytes).is_err());
        bytes[i] ^= 37;
    }
    bytes.extend([0; 8]);
    assert!(Relation::open(&bytes).is_err());
}

#[test]
fn overflow_and_constant_alphabets() {
    let mut rows: Vec<_> = (0..1053)
        .map(|i| [u64::MAX - i, u64::MAX, u64::MAX])
        .collect();
    rows.sort();
    let index = Relation::open(&image(&rows)).unwrap();
    for order in ORDERS {
        check_lookups(&index, &rows, order, rows[101]);
    }
}

#[test]
fn weighted_boundaries_uneven_groups_and_reverse_joins() {
    let mut rows = Vec::new();
    for i in 0..1031u64 {
        let s = i * 3;
        rows.push([s, 7, 0]);
        if i % 3 != 1 {
            rows.push([s, 13, 2]);
        }
        if (50..1010).contains(&i) {
            rows.push([s, 7, 2]);
        }
        if i % 23 == 0 {
            rows.push([s, 19, 2]);
        }
        if i % 193 == 0 {
            rows.push([s, 19, 1]);
        }
        for j in 0..(i % 9) {
            rows.push([s, 13, 3 + j]);
        }
    }
    rows.sort_unstable();
    let index = Relation::open(&image(&rows)).unwrap();
    let order = ORDERS[3];
    let occ = |p, u| {
        rows.iter()
            .filter_map(|&[s, a, b]| (a == p && b == u).then_some(s))
            .collect::<BTreeSet<_>>()
    };
    for a in [[7, 0], [7, 2], [13, 2], [19, 1], [19, 2], [19, 3]] {
        let left = occ(a[0], a[1]);
        for b in [[7, 0], [7, 2], [13, 2], [19, 1], [19, 2], [19, 3]] {
            let right = occ(b[0], b[1]);
            let mut work = Work::default();
            let expected: Vec<_> = left.intersection(&right).copied().collect();
            assert_eq!(
                index.intersect_count((order, a), (order, b), &mut work),
                expected.len() as u64
            );
            let mut actual = Vec::new();
            index.intersect((order, a), (order, b), &mut work, &mut |v| {
                actual.push(v);
                true
            });
            assert_eq!(actual, expected);
            let lifted = a != b && index.want_lift(left.len(), right.len());
            assert_eq!(work.buffered > 0, lifted);
            assert_eq!((work.sorted, work.decoded), (0, 0));
        }
        for start in [0, 1, 31, 92, 1000, 3090, u64::MAX] {
            for end in [31, 3090, 3091, u64::MAX] {
                let mut actual = Vec::new();
                let expected: Vec<_> = left
                    .iter()
                    .copied()
                    .filter(|&v| start <= v && v < end)
                    .collect();
                index.visit(
                    order,
                    &a,
                    start,
                    Some(end),
                    &mut Work::default(),
                    &mut |t| {
                        actual.push(t[0]);
                        true
                    },
                );
                assert_eq!(actual, expected);
            }
        }
    }
    let mut work = Work::default();
    assert_eq!(
        index.seek(order, &[7, 0], 3089, &mut work),
        Some([3090, 7, 0])
    );
    assert!(work.read_bytes < 16_384);
}

#[test]
fn local_alphabet_ranks_cross_word_boundaries() {
    let mut w = Work::default();
    for bits in 0..=51 {
        let mut ids: Vec<_> = (0..4096u64)
            .map(|i| {
                let spread = i * 2 + (i % 13 == 1) as u64;
                spread << bits
            })
            .collect();
        if bits == 51 {
            ids.push(u64::MAX);
        }
        let map = super::alphabet::Alphabet::sorted(ids.clone()).compact();
        for (i, &id) in ids.iter().enumerate() {
            assert_eq!(map.get(i, &mut w), id);
            for x in [0, id.saturating_sub(1), id, id.saturating_add(1), u64::MAX] {
                assert_eq!(map.lower(x, &mut w), ids.partition_point(|&v| v < x));
                assert_eq!(map.lookup(x, &mut w), ids.binary_search(&x).ok());
            }
        }
    }
}

#[test]
fn compact_opaque_id_maps_keep_order_and_invert() {
    let rows: Vec<_> = (0..8192u64)
        .map(|i| {
            [
                100 + i + if i >= 100 { 3 } else { 0 } + if i >= 200 { 1 } else { 0 },
                u64::MAX - (i % 128) * 23,
                (i << 50) + (i % 83),
            ]
        })
        .collect();
    let index = Relation::open(&image(&rows)).unwrap();
    assert!(matches!(
        index.domain[0],
        super::alphabet::Alphabet::Holes { .. }
    ));
    assert!(matches!(
        index.domain[1],
        super::alphabet::Alphabet::Progression { .. }
    ));
    assert!(matches!(
        index.domain[2],
        super::alphabet::Alphabet::EliasFano { .. }
    ));
    for col in 0..3 {
        let ids: BTreeSet<_> = rows.iter().map(|t| t[col]).collect();
        for (i, id) in ids.iter().copied().enumerate() {
            let mut w = Work::default();
            assert_eq!(index.domain[col].get(i, &mut w), id);
            assert_eq!(index.domain[col].lower(id, &mut w), i);
        }
    }
    for order in ORDERS {
        let mut n = 0;
        let expected = sorted(&rows, order);
        index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
            assert_eq!(row, expected[n]);
            n += 1;
            true
        });
        assert_eq!(n, rows.len());
    }
}

#[test]
fn directory_select_matches_expanded_bits_under_severe_skew() {
    let mut w = Work::default();
    for n in [
        0, 1, 63, 64, 65, 127, 128, 129, 255, 256, 257, 383, 384, 385, 511, 512, 513, 32770, 131089,
    ] {
        for pattern in 0..7 {
            let pred = |&i: &usize| match pattern {
                0 => true,
                1 => false,
                2 => i >= n / 2,
                3 => i % 8191 == 0,
                4 => i % 8191 != 1,
                5 => i % 3 == 1,
                _ => i.wrapping_mul(0x9e37_79b9) % 127 < 17,
            };
            let bits = super::bits::Bits::starts(n, (0..n).filter(pred));
            let mut count = [0usize; 2];
            for i in 0..n {
                let one = pred(&i);
                assert_eq!(bits.rank(i, &mut w), count[1]);
                assert_eq!(bits.select(one, count[one as usize], &mut w), i);
                count[one as usize] += 1;
            }
            assert_eq!(bits.rank(n, &mut w), count[1]);
        }
    }
}

// Exercise internal kernels only on their declared representation. Also
// test configured public dispatch on the exact same data before narrowing.
fn matrix_fixture(rows: &[Triple]) -> Relation {
    let full = Relation::open(&image(rows)).unwrap();
    for order in ORDERS {
        let expected = sorted(rows, order);
        let mut got = Vec::new();
        full.visit(order, &[], 0, None, &mut Work::default(), &mut |t| {
            got.push(t);
            true
        });
        assert_eq!(got, expected);
    }
    let flat = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        super::Shape::default(),
    );
    let mut bytes = vec![];
    flat.write(&mut bytes).unwrap();
    let index = Relation::open(&bytes).unwrap();
    assert!(index.bands.flat().is_some() && index.forest.is_none());
    index
}

#[test]
fn column_sweeps_are_ordered_and_charged_under_early_stop() {
    for n in [255, 256, 257, 6171] {
        let mut rows: Vec<_> = (0..n)
            .map(|i| [u64::MAX - (i % 127) * 71, 11 + (i % 19), i * 3])
            .collect();
        rows.sort_unstable();
        let index = matrix_fixture(&rows);
        assert_eq!(index.use_columns(), n >= 256);
        for order in ORDERS {
            let expected = sorted(&rows, order);
            for limit in [1, 2, 31, n as usize] {
                let mut got = Vec::new();
                let mut w = Work::default();
                index.columns(order, &mut w, &mut |t| {
                    got.push(t);
                    got.len() < limit
                });
                assert_eq!(got, expected[..limit]);
                assert_eq!(w.decoded, limit as u64);
                assert!(w.buffered >= n);
            }
            let mut w = Work::default();
            assert_eq!(index.seek(order, &[], 0, &mut w), Some(expected[0]));
            assert_eq!(w.decoded, 1);
            assert!(w.buffered < n);
        }
    }
}

#[test]
fn arbitrary_window_cuts_and_oversized_leading_keys() {
    let mut rows = Vec::new();
    for i in 0..179u64 {
        let s = 3 * i;
        rows.push([s, 71, 0]);
        rows.push([s, 41, 2 * i]);
        rows.push([0, i % 13, i * 5]);
        rows.push([i, i % 3, i % 7]);
    }
    rows.sort();
    rows.dedup();
    let index = matrix_fixture(&rows);
    for order in ORDERS {
        let expected = sorted(&rows, order);
        for cap in [1, 3, 13, 31, 64, 128, 193, 512, 1024] {
            for stop in [1, 79, rows.len()] {
                let mut got = Vec::new();
                let mut w = Work::default();
                index.windowed(order, cap, &mut w, &mut |row| {
                    got.push(row);
                    got.len() < stop
                });
                assert_eq!(got, expected[..stop], "{order:?} cap {cap}");
                assert!(w.decoded >= stop as u64);
                if stop == rows.len() {
                    assert_eq!(w.decoded, rows.len() as u64);
                }
            }
        }
    }
}

#[test]
fn wordwise_lifts_preserve_weighted_membership_and_cross_predicate_joins() {
    let mut rows = Vec::new();
    for s in 0..394u64 {
        for p in 0..7 {
            if (s + p) % 5 == 0 {
                continue;
            }
            for i in 0..=s % 11 {
                rows.push([s, p, (7 * s + 13 * p + 17 * i) % 41]);
            }
        }
    }
    rows.sort();
    let index = matrix_fixture(&rows);
    let mut w = Work::default();
    for i in 0..211 {
        let a = (i % 7, i % 41);
        let b = ((3 * i + 1) % 7, (2 * i + 3) % 41);
        let lookup = |(p, o): (usize, usize)| {
            rows.iter()
                .filter_map(|&[s, x, y]| (x == p as u64 && y == o as u64).then_some(s))
                .collect::<BTreeSet<_>>()
        };
        assert_eq!(
            index.lifted_count(a, b, &mut w),
            lookup(a).intersection(&lookup(b)).count() as u64
        );
    }
    assert!(w.buffered > 0 && w.read_bytes > 0);
    assert_eq!((w.decoded, w.sorted), (0, 0));
}

#[test]
fn terminal_factorization_removes_every_occurrence_and_merges_all_orders() {
    let mut rows = Vec::new();
    for i in 0..159u64 {
        let s = if i == 158 { u64::MAX } else { i };
        rows.push([s, 0, 100]);
        if i % 3 == 0 {
            rows.push([s, 1, 100]);
        }
        rows.push([s, 2, u64::MAX]);
        rows.push([s, 7, 2 * i + 1]);
        if i % 7 == 1 {
            rows.push([s, 1, 0]);
        }
        if i % 13 == 2 {
            rows.push([s, 7, 2 * i + 1]);
        }
    }
    rows.sort();
    let queries = [
        [0, 0, 100],
        [0, 1, 100],
        [0, 2, u64::MAX],
        [17, 7, 35],
        [u64::MAX, 2, u64::MAX],
        [3, 7, 99],
        [1, 1, 0],
    ];
    for budget in [1, 2, 4, 64] {
        let index = Relation::construct(&rows, budget);
        assert_eq!(index.terminals.is_some(), budget >= 2);
        if budget >= 2 {
            assert!(index.domain[2].lookup(100, &mut Work::default()).is_none());
            assert!(index.domain[2].lookup(35, &mut Work::default()).is_some());
        }
        let mut bytes = Vec::new();
        index.write(&mut bytes).unwrap();
        let size = index.size();
        assert_eq!(
            size.payload + size.navigation + size.framing,
            bytes.len() as u64
        );
        assert_eq!(size.replicas, 0);
        let restored = Relation::open(&bytes).unwrap();
        let mut copy = Vec::new();
        restored.write(&mut copy).unwrap();
        assert_eq!(bytes, copy);
        let mut bindings = BTreeSet::new();
        for order in ORDERS {
            let oracle = sorted(&rows, order);
            for q in queries {
                check_lookups(&restored, &oracle, order, q);
                bindings.insert((order, [q[order[0]], q[order[1]]]));
            }
            let mut seen = Vec::new();
            restored.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
                seen.push(row);
                seen.len() < 67
            });
            assert_eq!(seen, oracle[..67]);
        }
        let lists: Vec<_> = bindings
            .into_iter()
            .map(|(order, prefix)| {
                let values = rows
                    .iter()
                    .filter_map(|&t| key(order, t).starts_with(&prefix).then_some(t[order[2]]))
                    .collect::<BTreeSet<_>>();
                ((order, prefix), values)
            })
            .collect();
        for &(a, ref left) in &lists {
            for &(b, ref right) in &lists {
                let want: Vec<_> = left.intersection(right).copied().collect();
                let mut w = Work::default();
                assert_eq!(restored.intersect_count(a, b, &mut w), want.len() as u64);
                if a.0[2] == b.0[2] && a.0[2] != 1 {
                    assert_eq!((w.sorted, w.buffered, w.decoded), (0, 0, 0));
                }
                for limit in [1, usize::MAX] {
                    let mut got = Vec::new();
                    restored.intersect(a, b, &mut w, &mut |x| {
                        got.push(x);
                        got.len() < limit
                    });
                    assert_eq!(got, want[..want.len().min(limit)]);
                }
            }
        }
    }
}

#[test]
fn promoted_alphabet_can_leave_an_empty_matrix() {
    let rows: Vec<_> = (0..257)
        .flat_map(|i| [[i, u64::MAX, 0], [i, u64::MAX, 0]])
        .collect();
    let index = Relation::construct(&rows, 1);
    assert!(index.terminals.is_some());
    assert_eq!(index.bands.edges(), 0);
    let mut bytes = Vec::new();
    index.write(&mut bytes).unwrap();
    let restored = Relation::open(&bytes).unwrap();
    for order in ORDERS {
        let oracle = sorted(&rows, order);
        check_lookups(&restored, &oracle, order, [255, u64::MAX, 0]);
    }
    for i in 0..bytes.len() {
        assert!(Relation::open(&bytes[..i]).is_err());
    }
}

#[test]
fn pair_seek_certifies_hits_and_resolves_nonmember_successors() {
    let mut rows = Vec::new();
    for s in [0, 2, 7, 9, 20, 43, u64::MAX] {
        for p in [0, 1, 3, 8, u64::MAX] {
            if (s ^ p) % 4 == 2 {
                continue;
            }
            for o in [0, 2, 3, 5, 17, u64::MAX] {
                if (o ^ p ^ s) % 3 != 0 {
                    rows.extend([[s, p, o]; 2]);
                }
            }
        }
    }
    let index = Relation::construct(&rows, 0);
    let values = [0, 1, 2, 3, 5, 7, 8, 9, 17, 19, 20, 43, 44, u64::MAX];
    for order in ORDERS.into_iter().filter(|o| o[2] != 1) {
        let expected = sorted(&rows, order);
        for a in values {
            for b in values {
                for lo in values {
                    let mut w = Work::default();
                    let answer = index.pair_seek(order, &[a, b], lo, &mut w);
                    let reference = expected.iter().copied().find(|&t| {
                        let [x, y, v] = key(order, t);
                        x == a && y == b && v >= lo
                    });
                    assert_eq!(answer, reference, "{order:?} {a} {b} {lo}");
                    assert_eq!(
                        (w.decoded, w.sorted, w.buffered),
                        (answer.is_some() as u64, 0, 0)
                    );
                }
            }
        }
    }
}

#[test]
fn weighted_hit_uses_less_work_than_enumeration() {
    let rows: Vec<_> = (0..8192).map(|i| [i / 8, i % 3, i]).collect();
    let rows = sorted(&rows, [0, 1, 2]);
    let index = Relation::construct(&rows, 0);
    for order in [[1, 2, 0], [0, 1, 2]] {
        let mut direct = Work::default();
        let mut generic = Work::default();
        for &t in rows.iter().step_by(7) {
            let [a, b, lo] = key(order, t);
            assert_eq!(index.pair_seek(order, &[a, b], lo, &mut direct), Some(t));
            index.scalar(order, &[a, b], lo, None, &mut generic, &mut |row| {
                assert_eq!(row, t);
                false
            });
        }
        assert!(direct.read_bytes < generic.read_bytes);
        assert_eq!(direct.decoded, generic.decoded);
    }
}

#[test]
fn ranked_alphabet_assembly_matches_every_byte_of_streaming_selection() {
    let check = |rows: &[Triple], budget: usize| {
        let compile = |relation: Relation| {
            let mut bytes = Vec::new();
            relation.write(&mut bytes).unwrap();
            (relation.decomposition()[..3].to_vec(), bytes)
        };
        let control = compile(Relation::compile::<usize>(rows, budget, false, "off", None));
        assert_eq!(
            control,
            compile(Relation::compile::<usize>(rows, budget, true, "off", None))
        );
        assert_eq!(
            control,
            compile(Relation::compile::<u32>(rows, budget, false, "off", None))
        );
        assert_eq!(
            control,
            compile(Relation::compile::<u32>(rows, budget, true, "off", None))
        );
        control.0
    };
    assert_eq!(check(&[], 1), [0; 3]);
    let mut rows = Vec::new();
    for s in 0..127 {
        rows.extend([[s, 0, 0], [s, 0, 0], [s, 1, u64::MAX]]);
        if s % 2 == 0 {
            rows.extend([[s, 2, u64::MAX]; 3]);
        }
        rows.push([s, 3, s + 7]);
    }
    for budget in [0, 1, 2, 4, 16, 64, 256, 4096] {
        check(&rows, budget);
    }
    let all: Vec<_> = (0..125).map(|s| [s, 0, 0]).collect();
    assert_eq!(check(&all, 1), [1, 125, 125]);
    let mut border: Vec<_> = (0..64)
        .flat_map(|s| (0..4097).map(move |o| [s, 0, o]))
        .collect();
    assert_eq!(check(&border, 4), [0; 3]);
    border.pop();
    border.push([64, 0, 0]);
    assert_eq!(check(&border, 4), [1, 65, 65]);
}

#[test]
fn irregular_subject_maps_decline_unproved_coverage() {
    let alphabet = |x: &[u64]| super::Alphabet::sorted(x.to_vec());
    let even = alphabet(&[0, 2, 4, 6, 8, 10]);
    assert!(even.covers(&alphabet(&[0, 4, 8])));
    assert!(even.covers(&alphabet(&[10])));
    assert!(even.covers(&alphabet(&[])));
    assert!(!even.covers(&alphabet(&[1, 3])));
    assert!(!even.covers(&alphabet(&[2, 3])));
    assert!(!even.covers(&alphabet(&[2, 4, 12])));
    assert!(!alphabet(&[0, 2, 3]).covers(&alphabet(&[2])));
    assert!(alphabet(&[0, u64::MAX]).covers(&alphabet(&[u64::MAX])));
    assert!(!alphabet(&[0, u64::MAX]).covers(&alphabet(&[u64::MAX - 1])));
}

#[test]
fn complete_regions_mixed_memberships_and_absent_boundaries() {
    for stray in [false, true] {
        let mut input = Vec::new();
        for i in 0..513 {
            for object in [1, 7, u64::MAX] {
                if i < 510 || object != 7 {
                    input.push([2 * i, 5, object]);
                }
            }
            if i % 16 == 0 {
                input.push([2 * i, 5, 6]);
            }
        }
        if stray {
            input.push([101, 5, 6]);
        }
        input.sort_unstable();
        let relation = Relation::construct(&input, 3);
        assert_eq!(relation.decomposition()[0], 3);
        let mut bytes = Vec::new();
        relation.write(&mut bytes).unwrap();
        let relation = Relation::open(&bytes).unwrap();
        for order in ORDERS {
            let all = sorted(&input, order);
            for s in [0, 101, 102, 1022, 1024, u64::MAX] {
                for p in [5, 6] {
                    for o in [1, 2, 6, 7, 8, u64::MAX] {
                        check_lookups(&relation, &all, order, [s, p, o]);
                    }
                }
            }
        }
        let po = |object| ([1, 2, 0], [5, object]);
        let sp = |s, p| ([0, 1, 2], [s, p]);
        let count = |a, b| relation.intersect_count(a, b, &mut Work::default());
        assert_eq!(count(po(1), po(6)), 33);
        assert_eq!(count(po(6), po(7)), 32);
        assert_eq!(count(sp(0, 5), sp(32, 5)), 4);
        assert_eq!(count(sp(32, 5), sp(1024, 5)), 3);
        assert_eq!(count(sp(32, 5), sp(1024, 6)), 0);
    }
}

#[cfg(feature = "fiber")]
#[test]
fn leader_cursor_declines_weighted_forward_but_inverts_every_reverse_occurrence() {
    use super::{Orientation, Shape};
    let rows: Vec<_> = (0..169)
        .flat_map(|s| (0..7).flat_map(move |p| (0..3).map(move |i| [s, p, i * 13 + (s + p) % 13])))
        .collect();
    for axis in [
        Orientation::Rows,
        Orientation::BranchDepth(2),
        Orientation::Branch,
        Orientation::Objects,
    ] {
        let db = Relation::residual::<u32>(
            &rows,
            None,
            vec![],
            None,
            "off",
            None,
            Shape { axis, forest: None },
        );
        assert_eq!(db.has_positions(2), matches!(axis, Orientation::Rows));
        assert!(db.has_positions(0));
        assert!(!db.has_positions(1));
        for order in [[1, 0, 2], [1, 2, 0]] {
            let mut w = Work::default();
            let col = order[2];
            for row in rows.iter().step_by(37) {
                let [a, b, _] = order.map(|j| row[j]);
                let expected: Vec<_> = rows
                    .iter()
                    .filter(|r| r[1] == a && r[order[1]] == b)
                    .map(|r| r[col])
                    .collect();
                let mut got = vec![];
                if db.has_positions(col) {
                    let ids = db.fixed(order, &[a, b], &mut w).unwrap();
                    let mut cursor = db.tail(col, ids, &mut w).unwrap();
                    while let Some(code) = db.next_position(&mut cursor, &mut w) {
                        got.push(db.domain[col].get(code, &mut w));
                    }
                } else {
                    let mut next = Some(0);
                    while let Some(r) = next.and_then(|lo| db.seek(order, &[a, b], lo, &mut w)) {
                        got.push(r[col]);
                        next = r[col].checked_add(1);
                    }
                }
                assert_eq!(got, expected);
            }
        }
    }
}

#[test]
fn terminal_grid_covers_every_heavy_reverse_run_even_across_digit_cuts() {
    use std::{collections::BTreeMap, num::NonZeroUsize};
    let mut input = Vec::new();
    let mut counts = BTreeMap::new();
    for s in 0..217 {
        for x in 0..7 {
            let p = (s * x + x) % 11;
            let o = if x < 2 { x } else { (s * 157 + 13 * x) % 133 };
            input.push([s, p, o]);
            if x % 3 == 0 {
                input.push([s, p, o]);
            }
        }
    }
    input.sort_unstable();
    for [_, p, o] in input.iter().copied().collect::<BTreeSet<_>>() {
        *counts.entry([p, o]).or_insert(0) += 1;
    }
    for policy in ["off", "1", "3,5", "1,2,3,4,5,6,7"] {
        let r = Relation::assemble(&input, 0, policy, None);
        if policy != "off" {
            assert_ne!(r.bands.cuts(), 0);
        }
        for stride in [1, 2, 3, 7, 13, 16, 31, 128, 217, 218, 5000] {
            let keys = r
                .reverse_candidates(NonZeroUsize::new(stride).unwrap(), &mut Work::default())
                .unwrap();
            assert!(keys.windows(2).all(|pair| pair[0] < pair[1]));
            assert!(keys.iter().all(|k| counts.contains_key(k)));
            for (key, &n) in &counts {
                if n >= stride {
                    assert!(
                        keys.binary_search(key).is_ok(),
                        "{policy}: {key:?} x {n} >= {stride}"
                    );
                }
            }
        }
    }
}
