use crate::{
    adaptive::{Policy, Relation, Strategy},
    contract::{Index, Order, Triple, Work, ORDERS},
};
use std::collections::BTreeSet;
const HI: u64 = u64::MAX;

fn checked(rows: &[Triple], mode: Strategy, copies: bool) -> Relation {
    let r = Relation::with_policy(
        rows,
        Policy {
            strategy: mode,
            replicas: copies,
            ..Policy::default()
        },
        |p, rev, v| if (p ^ v) & 1 == u64::from(rev) { 23 } else { 1 },
    );
    let mut bytes = Vec::new();
    r.write(&mut bytes).unwrap();
    let size = r.size();
    assert_eq!(
        size.payload + size.navigation + size.replicas + size.framing,
        bytes.len() as u64
    );
    if !copies && !matches!(mode, Strategy::Cover | Strategy::Dual) {
        assert_eq!(size.replicas, 0);
    }
    let loaded = Relation::open(&bytes).unwrap();
    assert_eq!(loaded.size(), size);
    let mut second = Vec::new();
    loaded.write(&mut second).unwrap();
    assert_eq!(second, bytes);
    loaded
}

fn oracle(rows: &[Triple], order: Order, prefix: &[u64], lo: u64, hi: Option<u64>) -> Vec<Triple> {
    let mut out: Vec<_> = rows
        .iter()
        .copied()
        .filter(|r| {
            let k = order.map(|c| r[c]);
            k.starts_with(prefix)
                && (prefix.len() == 3 || {
                    let value = k[prefix.len()];
                    value >= lo && hi.is_none_or(|h| value < h)
                })
        })
        .collect();
    out.sort_unstable_by_key(|r| order.map(|i| r[i]));
    out.dedup();
    out
}

fn compare(
    relation: &Relation,
    rows: &[Triple],
    order: Order,
    prefix: &[u64],
    lo: u64,
    hi: Option<u64>,
) {
    let expected = oracle(rows, order, prefix, lo, hi);
    let mut actual = Vec::new();
    let mut work = Work::default();
    relation.visit(order, prefix, lo, hi, &mut work, &mut |r| {
        actual.push(r);
        true
    });
    assert_eq!(
        actual, expected,
        "order={order:?}, prefix={prefix:?}, lo={lo}, hi={hi:?}"
    );
    assert!(work.decoded >= actual.len() as u64);
    if hi.is_none() {
        let n = work.read_bytes;
        assert_eq!(
            relation.seek(order, prefix, lo, &mut work),
            expected.first().copied()
        );
        assert!(work.read_bytes >= n);
        if lo == 0 {
            assert_eq!(
                relation.count(order, prefix, &mut work),
                actual.len() as u64
            );
        }
    }
    let mut calls = 0;
    relation.visit(order, prefix, lo, hi, &mut work, &mut |r| {
        calls += 1;
        assert_eq!(Some(&r), expected.first());
        false
    });
    assert_eq!(calls, usize::from(!expected.is_empty()));
}

fn tails(r: &Relation, rows: &[Triple], prefixes: &[(Order, [u64; 2])]) {
    let sets: Vec<BTreeSet<_>> = prefixes
        .iter()
        .map(|&(order, p)| {
            oracle(rows, order, &p, 0, None)
                .iter()
                .map(|triple| triple[order[2]])
                .collect()
        })
        .collect();
    for (i, &a) in prefixes.iter().enumerate() {
        for (j, &b) in prefixes.iter().enumerate() {
            let expected: Vec<_> = sets[i].intersection(&sets[j]).copied().collect();
            let mut work = Work::default();
            assert_eq!(r.intersect_count(a, b, &mut work), expected.len() as u64);
            let mut actual = Vec::new();
            r.intersect(a, b, &mut work, &mut |v| {
                actual.push(v);
                true
            });
            assert_eq!(actual, expected);
            let mut first = None;
            r.intersect(a, b, &mut work, &mut |v| {
                assert!(first.replace(v).is_none());
                false
            });
            assert_eq!(first, expected.first().copied());
            assert_eq!((work.decoded, work.buffered, work.sorted), (0, 0, 0));
        }
    }
}

#[test]
fn all_binary_relations_orders_prefixes_ranges_and_mixed_tail_pairs() {
    let domain = [0, HI];
    let keys: Vec<_> = (0..8)
        .map(|i| [domain[i >> 2], domain[(i >> 1) & 1], domain[i & 1]])
        .collect();
    let prefixes: Vec<_> = ORDERS
        .into_iter()
        .flat_map(|order| [[0, 0], [0, HI], [HI, 0], [HI, HI]].map(|v| (order, v)))
        .collect();
    for mask in 0..256 {
        let rows: Vec<_> = keys
            .iter()
            .enumerate()
            .filter(|(i, _)| mask >> i & 1 == 1)
            .flat_map(|(_, &r)| [r, r])
            .collect();
        for (mode, replicas) in [
            (Strategy::Auto, false),
            (Strategy::Masked, false),
            (Strategy::Masked, true),
            (Strategy::Adjacent, false),
            (Strategy::Matched, false),
            (Strategy::Matched, true),
            (Strategy::Margins, false),
            (Strategy::Cover, true),
            (Strategy::Dual, true),
            (Strategy::Bands, false),
            (Strategy::Anchors, false),
            (Strategy::Pruned, false),
            (Strategy::Balanced, false),
            (Strategy::Positions, false),
            (Strategy::Products, false),
            (Strategy::Aligned, false),
            (Strategy::Repaired, false),
            (Strategy::Occurrences, false),
        ] {
            let r = checked(&rows, mode, replicas);
            for order in ORDERS {
                for len in 0..=3 {
                    for bits in 0..1 << len {
                        let key: Vec<_> = (0..len).map(|i| domain[bits >> i & 1]).collect();
                        compare(&r, &rows, order, &key, 0, None);
                        if len < 3 {
                            for (lo, hi) in [
                                (0, Some(0)),
                                (HI, None),
                                (0, Some(HI)),
                                (1, None),
                                (HI, Some(0)),
                            ] {
                                compare(&r, &rows, order, &key, lo, hi);
                            }
                        }
                    }
                }
                compare(&r, &rows, order, &[1], 0, None);
                compare(&r, &rows, order, &[HI, 1], 0, None);
            }
            tails(&r, &rows, &prefixes);
        }
    }
}

fn graph() -> Vec<Triple> {
    let mut rows = Vec::new();
    for s in 0..145 {
        for o in 0..137 {
            if s % 13 == 0 || o % 17 == 0 || (s * 503 + o * 107) % 29 == 0 {
                rows.push([s, 0, o]);
                rows.push([s, 1, o]);
                rows.push([HI - s, HI, HI - o * 101]);
            } else if o == s {
                rows.push([s, 97, HI - o]);
            }
        }
    }
    rows.sort_unstable();
    rows
}

#[test]
fn multi_tile_boundaries_and_disjoint_global_coordinates() {
    let rows = graph();
    let mut prefixes = Vec::new();
    for order in ORDERS {
        for row in rows.iter().step_by(1021) {
            prefixes.push((order, [row[order[0]], row[order[1]]]));
        }
    }
    for mode in [
        Strategy::Auto,
        Strategy::Masked,
        Strategy::Sparse,
        Strategy::Tiled,
        Strategy::Adjacent,
        Strategy::Matched,
        Strategy::Margins,
        Strategy::Cover,
        Strategy::Dual,
        Strategy::Bands,
        Strategy::Anchors,
        Strategy::Pruned,
        Strategy::Balanced,
        Strategy::Positions,
        Strategy::Products,
        Strategy::Aligned,
        Strategy::Repaired,
        Strategy::Occurrences,
    ] {
        for copies in [false, true] {
            let r = checked(&rows, mode, copies);
            if copies
                && !matches!(
                    mode,
                    Strategy::Sparse
                        | Strategy::Margins
                        | Strategy::Bands
                        | Strategy::Anchors
                        | Strategy::Pruned
                        | Strategy::Balanced
                        | Strategy::Positions
                        | Strategy::Products
                        | Strategy::Aligned
                        | Strategy::Repaired
                        | Strategy::Occurrences
                )
            {
                assert!(r.size().replicas > 0);
            }
            for order in ORDERS {
                compare(&r, &rows, order, &[], 0, None);
                for row in rows.iter().step_by(1587) {
                    let key = order.map(|c| row[c]);
                    for n in 1..=3 {
                        compare(&r, &rows, order, &key[..n], 0, None);
                        if n < 3 {
                            compare(&r, &rows, order, &key[..n], 63, Some(129));
                        }
                    }
                }
            }
            tails(&r, &rows, &prefixes);
        }
    }
}

#[test]
fn boundaries_checksum_and_writer_errors() {
    let r = Relation::build(&[[0, 0, 0], [1, 0, 3], [1, HI, HI]]);
    let mut bytes = Vec::new();
    r.write(&mut bytes).unwrap();
    for i in 0..bytes.len() {
        assert!(Relation::open(&bytes[..i]).is_err());
        bytes[i] ^= 1;
        assert!(Relation::open(&bytes).is_err());
        bytes[i] ^= 1;
    }
    assert!(r.write(&mut &mut [0u8; 17][..]).is_err());
}

fn streamed_checked(input: &[Triple], cap: usize, mode: Strategy) -> Relation {
    let mut scratch = std::fs::File::open(std::env::current_exe().unwrap()).unwrap();
    // A read-only, non-empty file is a valid scratch argument here.
    let before = scratch.metadata().unwrap().len();
    let policy = Policy {
        strategy: mode,
        ..Policy::default()
    };
    let built = Relation::streamed(
        input.iter().copied().map(Ok),
        &mut scratch,
        cap,
        policy,
        |_, _, _| 1,
    )
    .unwrap();
    assert_eq!(scratch.metadata().unwrap().len(), before);
    let mut out = Vec::new();
    built.write(&mut out).unwrap();
    let loaded = Relation::open(&out).unwrap();
    assert_eq!(loaded.size(), built.size());
    let mut again = Vec::new();
    loaded.write(&mut again).unwrap();
    assert_eq!(again, out);
    loaded
}

#[test]
fn strict_source_rejects_failures_at_a_window_boundary() {
    use std::io::{Error, ErrorKind};
    let a = [0, 0, 0];
    let b = [1, 0, HI];
    for (rows, n, kind) in [
        (vec![Ok(a)], 0, ErrorKind::InvalidInput),
        (vec![Ok(a), Ok(b), Ok(b)], 2, ErrorKind::InvalidData),
        (vec![Ok(a), Ok(b), Ok(a)], 2, ErrorKind::InvalidData),
        (
            vec![Ok(a), Ok(b), Err(Error::other("source failed"))],
            2,
            ErrorKind::Other,
        ),
    ] {
        let e = Relation::streamed(rows, None, n, Policy::default(), |_, _, _| 1)
            .err()
            .unwrap();
        assert_eq!(e.kind(), kind);
    }
    let empty = streamed_checked(&[], 3, Strategy::Pruned);
    assert_eq!(empty.count(ORDERS[0], &[], &mut Work::default()), 0);
}

#[test]
fn single_row_windows_have_the_same_six_logical_orders() {
    let domain = [0, HI];
    for mask in 0..256 {
        let rows: Vec<_> = (0..8)
            .filter(|i| mask >> i & 1 != 0)
            .map(|i| [domain[i >> 2], domain[(i >> 1) & 1], domain[i & 1]])
            .collect();
        let relation = streamed_checked(&rows, 1, Strategy::Anchors);
        for order in ORDERS {
            compare(&relation, &rows, order, &[], 0, None);
            for row in &rows {
                let key = order.map(|i| row[i]);
                for len in 1..=3 {
                    compare(&relation, &rows, order, &key[..len], 0, None);
                    if len < 3 {
                        compare(&relation, &rows, order, &key[..len], HI, None);
                    }
                }
            }
        }
    }
}

#[test]
fn split_subject_fragments_preserve_all_orders_and_mixed_intersections() {
    let mut rows = vec![
        [0, 0, HI],
        [1, 17, HI],
        [1, HI, 0],
        [HI, 0, 0],
        [HI, 17, 0],
        [HI, 17, HI],
        [HI, HI, HI],
    ];
    for s in 2..21u64 {
        for p in [0, 17, HI] {
            for k in 0..9 {
                rows.push([s, p, (3 * k + s) % 29]);
            }
        }
    }
    for o in 100..4201u64 {
        rows.push([10, 17, o]);
    }
    rows.sort_unstable();
    let mut prefixes = Vec::new();
    for order in ORDERS {
        for row in [[10, 17, 100], [HI, 17, 0], [10, 0, 1]] {
            prefixes.push((order, [row[order[0]], row[order[1]]]));
        }
    }
    for (cap, mode) in [
        (31, Strategy::Sparse),
        (64, Strategy::Bands),
        (101, Strategy::Pruned),
        (1024, Strategy::Tiled),
    ] {
        let relation = streamed_checked(&rows, cap, mode);
        for order in ORDERS {
            compare(&relation, &rows, order, &[], 0, None);
            for row in [
                [10, 17, 100],
                [10, 17, 2267],
                [1, 17, HI],
                [HI, 0, 0],
                [HI, HI, HI],
            ] {
                let key = order.map(|i| row[i]);
                for n in 1..=3 {
                    compare(&relation, &rows, order, &key[..n], 0, None);
                    if n < 3 {
                        compare(&relation, &rows, order, &key[..n], 61, Some(3583));
                    }
                }
            }
        }
        tails(&relation, &rows, &prefixes);
        let mut direct = Work::default();
        relation.visit(ORDERS[2], &[17], 0, None, &mut direct, &mut |_| true);
        assert_eq!(direct.sorted, 0);
        let mut merged = Work::default();
        relation.visit(ORDERS[3], &[17], 0, None, &mut merged, &mut |_| true);
        assert!(merged.sorted > 0 && merged.buffered > 0);
    }
}

#[test]
fn routed_predicate_fragments_skip_absent_and_disjoint_object_ranges() {
    let mut input = Vec::new();
    for s in 0..1100 {
        input.push([s, 13, s * 13]);
        input.push([s, 13, HI]);
        if s % 5 == 0 {
            input.push([s, 17, s / 63 * 101 + 1]);
        }
    }
    let mut charges = Vec::new();
    for routed in [false, true] {
        let policy = Policy {
            strategy: Strategy::Anchors,
            route_fragments: routed,
            ..Policy::default()
        };
        let built =
            Relation::streamed(input.iter().copied().map(Ok), None, 4, policy, |_, _, _| 13)
                .unwrap();
        let mut data = Vec::new();
        built.write(&mut data).unwrap();
        if routed {
            assert!(data.starts_with(b"TLTILE03"))
        }
        let relation = Relation::open(&data).unwrap();
        let mut second = Vec::new();
        relation.write(&mut second).unwrap();
        assert_eq!(data, second);
        let mut work = Work::default();
        let mut prefixes = Vec::new();
        for order in ORDERS {
            compare(&relation, &input, order, &[], 0, None);
            for row in [
                [3, 13, 39],
                [10, 17, 1],
                [1099, 13, HI],
                [20, 13, 41],
                [19, 17, HI],
            ] {
                let key = order.map(|i| row[i]);
                for len in 1..=3 {
                    compare(&relation, &input, order, &key[..len], 0, None);
                }
                if order[2] == 0 {
                    prefixes.push((order, [key[0], key[1]]));
                }
            }
        }
        tails(&relation, &input, &prefixes);
        for s in (0..1100).step_by(23) {
            let result = relation.seek(ORDERS[5], &[s * 13, 13], 0, &mut work);
            assert_eq!(result, Some([s, 13, s * 13]));
        }
        charges.push((data.len(), work.read_bytes));
    }
    assert!(charges[1].0 > charges[0].0);
    assert!(charges[1].1 * 10 < charges[0].1);
}

fn triangle_truth(rows: &[Triple], origin: u64, [p, q, r]: Triple) -> u128 {
    let mut n = 0;
    for &[_, _, x] in rows.iter().filter(|&&[s, t, _]| s == origin && t == p) {
        for &[_, _, y] in rows.iter().filter(|&&[s, t, _]| s == x && t == q) {
            n += u128::from(rows.binary_search(&[origin, r, y]).is_ok());
        }
    }
    n
}

#[test]
fn counted_witnesses_match_exhaustive_set_graphs_and_all_predicate_combinations() {
    for set in 0..256 {
        let ids = [0, u64::MAX];
        let mut rows = Vec::new();
        for k in 0..8 {
            if set & (1 << k) != 0 {
                rows.push([ids[k / 4], ids[(k / 2) % 2], ids[k % 2]]);
            }
        }
        for mode in [Strategy::Anchors, Strategy::Dual] {
            let index = checked(&rows, mode, true);
            for k in 0..16 {
                let s = ids[k / 8];
                let rel = [ids[k / 4 % 2], ids[k / 2 % 2], ids[k % 2]];
                let n = triangle_truth(&rows, s, rel);
                let mut work = Work::default();
                assert_eq!(index.aggregate(s, rel, &mut work), n);
                assert_eq!(
                    crate::operations::aggregate(&index, s, rel, &mut Work::default()),
                    n
                );
                assert_eq!(work.decoded, 0);
            }
        }
    }
}

#[test]
fn mixed_predicates_all_band_widths_and_fragmented_subjects() {
    let rows = graph();
    for bits in 0..=10 {
        for cap in [96, usize::MAX] {
            let policy = Policy {
                strategy: Strategy::Anchors,
                band_bits: Some(bits),
                ..Policy::default()
            };
            let index =
                Relation::streamed(rows.iter().copied().map(Ok), None, cap, policy, |_, _, _| 1)
                    .unwrap();
            for s in [0, 7, 13, 135, HI, HI - 13] {
                for rel in [
                    [0, 0, 0],
                    [1, 0, 0],
                    [0, 1, 0],
                    [97, HI, HI],
                    [HI, HI, HI],
                    [0, 17, 17],
                ] {
                    let n = crate::operations::aggregate(&index, s, rel, &mut Work::default());
                    let mut work = Work::default();
                    assert_eq!(
                        index.aggregate(s, rel, &mut work),
                        n,
                        "{bits} {cap} {s} {rel:?}"
                    );
                    assert_eq!(work.decoded, 0);
                }
            }
        }
    }
}

#[test]
fn endpoint_weights_cover_mixed_axes_fragment_boundaries_and_u128_results() {
    let mut rows = Vec::new();
    for x in 0..145u64 {
        if x % 3 != 0 {
            rows.push([HI, 2, x]);
        }
        for y in 0..137u64 {
            if (x * 127 + y * 19) % 17 < 5 || y < 3 {
                rows.push([x, 1, y * 2]);
            }
        }
    }
    for y in 0..137u64 {
        if y % 7 != 2 {
            rows.push([HI, 3, y * 2]);
        }
        for z in 0..(y % 11) {
            rows.push([y * 2, 4, z]);
        }
    }
    rows.sort_unstable();
    let formula = |y: u64| match y % 4 {
        0 => HI,
        1 => 0,
        _ => (1 << 63) + y,
    };
    let mut weighted = 0;
    let mut degree = 0;
    let mut count = 0;
    for &[x, p, y] in &rows {
        if p == 1 && x % 3 != 0 && (y / 2) % 7 != 2 {
            weighted += u128::from(formula(y));
            degree += u128::from(y / 2 % 11);
            count += 1;
        }
    }
    assert!(weighted > u128::from(HI));
    for strategy in [
        Strategy::Sparse,
        Strategy::Dual,
        Strategy::Bands,
        Strategy::Anchors,
    ] {
        for bits in [0, 2, 5, 8, 10] {
            for cap in [61, usize::MAX] {
                let policy = Policy {
                    strategy,
                    replicas: strategy == Strategy::Dual,
                    band_bits: Some(bits),
                    ..Policy::default()
                };
                let index = Relation::streamed(
                    rows.iter().copied().map(Ok),
                    None,
                    cap,
                    policy,
                    |_, _, _| 0,
                )
                .unwrap();
                let mut work = Work::default();
                let mut visits = BTreeSet::new();
                let n = index.weighted_aggregate(HI, [2, 1, 3], &mut work, |y, _| {
                    assert!(visits.insert(y));
                    formula(y)
                });
                assert_eq!(n, weighted);
                assert_eq!(
                    index.weighted_aggregate(HI, [2, 1, 3], &mut work, |y, w| index.count(
                        ORDERS[0],
                        &[y, 4],
                        w
                    )),
                    degree
                );
                assert_eq!(
                    index.weighted_aggregate(HI, [2, 1, 3], &mut work, |_, _| 1),
                    count
                );
                assert_eq!(
                    index.weighted_aggregate(HI, [2, 1, 3], &mut work, |_, _| 0),
                    0
                );
                assert_eq!(work.decoded + work.sorted, 0);
            }
        }
    }
}

#[test]
fn endpoint_frequencies_survive_unaligned_bands_and_split_subjects() {
    use std::collections::BTreeMap;
    let rows = graph();
    for mode in [
        Strategy::Sparse,
        Strategy::Bands,
        Strategy::Anchors,
        Strategy::Dual,
    ] {
        for cap in [37, usize::MAX] {
            let policy = Policy {
                strategy: mode,
                replicas: mode == Strategy::Dual,
                band_bits: Some(5),
                ..Policy::default()
            };
            let index =
                Relation::streamed(rows.iter().copied().map(Ok), None, cap, policy, |_, _, _| 1)
                    .unwrap();
            for s in [0, 1, 13, HI - 13, HI] {
                for rel in [
                    [0, 1, 0],
                    [1, 0, 0],
                    [0, 0, 0],
                    [HI, HI, HI],
                    [99, 0, 0],
                    [0, 1, 99],
                    [0, 99, 1],
                ] {
                    let mut expected = BTreeMap::new();
                    crate::operations::triangles(
                        &index,
                        s,
                        rel,
                        &mut Work::default(),
                        &mut |_, y| {
                            *expected.entry(y).or_insert(0u64) += 1;
                            true
                        },
                    );
                    for limit in [1, 3, usize::MAX] {
                        let mut got = Vec::new();
                        let mut w = Work::default();
                        index.endpoint_counts(s, rel, &mut w, |y, n, _| {
                            got.push((y, n));
                            got.len() < limit
                        });
                        assert_eq!(
                            got,
                            expected
                                .iter()
                                .take(limit)
                                .map(|(&y, &n)| (y, n))
                                .collect::<Vec<_>>()
                        );
                        assert_eq!(w.decoded + w.sorted, 0);
                    }
                }
            }
        }
    }
}

#[test]
fn direct_ids_derive_exactly_one_axis_in_both_directions() {
    for n in [127usize, 128, 129, 255, 256] {
        for minor in [0, 1] {
            let mut rows = Vec::new();
            for i in 0..n {
                let x = if i + 1 == n {
                    u64::MAX
                } else {
                    i as u64 * 9967
                };
                let y = ((17 * i + 3) % 19) as u64;
                rows.push(if minor == 0 { [x, 0, y] } else { [y, 0, x] });
            }
            rows.sort_unstable();
            let old = checked(&rows, Strategy::Repaired, false);
            let new = checked(&rows, Strategy::Occurrences, false);
            assert!(new.size().payload < old.size().payload);
            let mut bytes = Vec::new();
            new.write(&mut bytes).unwrap();
            let mut stats = crate::adaptive::Synthesis::default();
            let mut work = Work::default();
            let opened = Relation::restore(&bytes, &mut work, &mut stats).unwrap();
            assert_eq!(stats.parts, 1);
            assert_eq!(stats.rows, n as u64);
            assert_eq!(stats.representatives, n as u64);
            let w = usize::BITS as usize - (n - 1).leading_zeros() as usize;
            assert_eq!(stats.planes, (n.div_ceil(8) * w) as u64);
            assert_eq!(stats.peak, stats.planes + 3 * n as u64);
            assert_eq!(work.decoded, 0);
            assert_eq!(work.sorted, n as u64);
            assert_eq!(work.buffered, 4 * n as u64);
            assert_eq!(work.read_bytes, stats.reads);
            assert!(stats.reads >= n as u64 * 9);
            for order in ORDERS {
                compare(&opened, &rows, order, &[], 0, None);
                for rank in [0, n / 2, n - 1] {
                    let key = order.map(|j| rows[rank][j]);
                    compare(&opened, &rows, order, &key[..1], 0, None);
                    compare(&opened, &rows, order, &key[..2], 0, None);
                }
            }
        }
    }
}

#[test]
fn projection_credit_matches_all_three_independent_builds() {
    use crate::adaptive::Projection;
    let mut changed = [false; 2];
    let mut check = |rows: &[Triple]| {
        let value = |rows: &[Triple]| {
            let mut bytes = Vec::new();
            let policy = Policy {
                strategy: Strategy::Occurrences,
                ..Policy::default()
            };
            Relation::with_policy(rows, policy, |_, _, _| 1)
                .write(&mut bytes)
                .unwrap();
            bytes
        };
        let local = value(rows);
        for side in [None, Some(0), Some(1)] {
            let plan = Projection::prepare(rows, Strategy::Occurrences).unwrap();
            let mut expected = rows.to_vec();
            let mut credit = 0;
            if let Some(j) = side {
                let (ids, saving) = plan.offer(j);
                let span = ids.last().unwrap() - ids[0] - (ids.len() as u64 - 1);
                let old = 8 * (ids.len() * (64 - span.leading_zeros() as usize)).div_ceil(64);
                changed[j] |= old != saving;
                credit = saving;
                for r in &mut expected {
                    r[2 * j] = ids.binary_search(&r[2 * j]).unwrap() as u64;
                }
            }
            let mut data = Vec::new();
            plan.finish(side).write(&mut data).unwrap();
            assert_eq!(data.len() + credit, local.len());
            assert_eq!(data, value(&expected));
            let reopened = Relation::open(&data).unwrap();
            for order in ORDERS {
                compare(&reopened, &expected, order, &[], 0, None)
            }
        }
    };
    let ids = [0, 3, u64::MAX];
    for m in 1..512 {
        let rows: Vec<_> = (0..9)
            .filter(|i| m & (1 << i) != 0)
            .map(|i| [ids[i / 3], 11, ids[i % 3]])
            .collect();
        check(&rows);
    }
    for n in [65, 127, 128, 129, 159, 255, 256] {
        for rev in [false, true] {
            let mut rows: Vec<_> = (0..n)
                .map(|i| {
                    let a = i * 65537;
                    let b = i * 17 % 19;
                    if rev {
                        [b, 11, a]
                    } else {
                        [a, 11, b]
                    }
                })
                .collect();
            rows.sort_unstable();
            check(&rows);
        }
    }
    assert_eq!(changed, [true, true]);
    assert!(Projection::prepare(&[], Strategy::Occurrences).is_none());
    assert!(Projection::prepare(&[[0, 1, 2], [1, 2, 3]], Strategy::Occurrences).is_none());
    assert!(Projection::prepare(
        &(0..257).map(|i| [i, 0, i]).collect::<Vec<_>>(),
        Strategy::Occurrences
    )
    .is_none());
}

#[test]
fn projection_recomputes_both_owner_prices_at_the_packed_floor() {
    use crate::adaptive::{Coalescing, Compression, Projection};

    let mut high = vec![];
    for j in 0..53u64 {
        let rank = 19 * j % 33;
        for _ in 0..4 + usize::from(j < 37) {
            high.push([
                high.len() as u64,
                13,
                if rank == 32 { 1 << 62 } else { rank },
            ]);
        }
    }
    let low: Vec<_> = (0..256u64)
        .map(|i| {
            let rank = (2 * i + (i >> 7) + 1) % 256;
            [i, 13, if rank == 255 { (1 << 63) + 255 } else { rank }]
        })
        .collect();
    for strategy in [
        Strategy::Minimum {
            prices: [1; 4],
            policy: Compression::KeepOwner,
        },
        Strategy::Coalesced {
            prices: [1; 4],
            fee: 4,
            mode: Coalescing::Joint,
        },
    ] {
        assert!(Projection::prepare(&high, strategy).is_none());
    }
    for (mut rows, expected, before) in [(high, 377, 448), (low, 1792, 2048)] {
        for side in [1, 0] {
            if side == 0 {
                for row in &mut rows {
                    row.swap(0, 2);
                }
                rows.sort_unstable();
            }
            for policy in [Compression::MinBytes, Compression::MaxRepeats] {
                let strategy = Strategy::Minimum {
                    prices: [65535; 4],
                    policy,
                };
                let encode = |projection: bool| {
                    let plan = Projection::prepare(&rows, strategy).unwrap();
                    let (labels, credit) = plan.offer(side);
                    assert_eq!(credit, expected);
                    let mut projected = rows.clone();
                    if projection {
                        for row in &mut projected {
                            let x = &mut row[2 * side];
                            *x = labels.binary_search(x).unwrap() as u64;
                        }
                    }
                    let mut image = vec![];
                    plan.finish(projection.then_some(side))
                        .write(&mut image)
                        .unwrap();
                    let mut local = vec![];
                    let policy = Policy {
                        strategy,
                        ..Policy::default()
                    };
                    Relation::with_policy(&projected, policy, |_, _, _| 1)
                        .write(&mut local)
                        .unwrap();
                    assert_eq!(image, local);
                    let restored = Relation::open(&image).unwrap();
                    for order in ORDERS {
                        compare(&restored, &projected, order, &[], 0, None);
                    }
                    image.len()
                };
                // Leaf header, part, both axis headers, matrix tag and checksum.
                let framing = 20 + 12 + 2 * 13 + 1 + 8;
                assert_eq!(encode(false), before + framing);
                assert_eq!(encode(true), before + framing - expected);
            }
        }
    }
}
