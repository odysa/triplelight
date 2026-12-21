use super::*;
use crate::adaptive::query::fixture::leaf;

const MAX: u64 = u64::MAX;

fn oracle(image: &[u8], rows: &[Triple], q: &OrderedRequest, limit: usize) -> Traversal {
    let mut expected: Vec<_> = rows
        .iter()
        .copied()
        .filter(|r| {
            q.bounds
                .iter()
                .zip(*r)
                .all(|(b, x)| b.lo <= x && b.hi.is_none_or(|y| x < y))
                && q.after.is_none_or(|last| q.order.map(|i| r[i]) > last)
        })
        .collect();
    expected.sort_unstable_by_key(|r| q.order.map(|i| r[i]));
    let mut work = Work::default();
    let mut usage = Traversal::default();
    let mut got = Vec::new();
    let drained = q
        .visit(image, &mut work, &mut usage, &mut |r| {
            got.push(r);
            got.len() < limit
        })
        .unwrap();
    assert_eq!(drained, expected.len() < limit);
    assert_eq!(
        got,
        expected[..expected.len().min(limit)],
        "{:?} after {:?}",
        q.order,
        q.after
    );
    let consumed = usage.native + usage.reverse;
    assert!(work.decoded >= consumed && consumed <= usage.chosen);
    assert!(work.decoded >= got.len() as u64);
    if drained {
        assert_eq!(consumed, usage.chosen);
        assert_eq!(work.decoded, got.len() as u64);
        assert_eq!(usage.intervals + usage.refills, consumed);
    }
    assert_eq!(
        usage.cache_reads,
        9 * consumed
            + 2 * usage.reverse
            + usage.refills
            + 4 * usage.updates
            + 16 * usage.comparisons
    );
    assert!(work.read_bytes >= usage.cache_reads + usage.packed_reads);
    assert!(usage.peak_control_bytes >= usage.peak_cursor_bytes);
    usage
}

#[test]
fn ordinary_and_direct_three_by_three_all_orders() {
    let ids = [0, 5, MAX];
    for mask in 1..512 {
        let edges: Vec<_> = (0..9)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| [ids[i / 3], ids[i % 3]])
            .collect();
        let rows: Vec<_> = edges.iter().map(|&[s, o]| [s, 17, o]).collect();
        for encoded in [None, Some((0, true)), Some((1, true))] {
            if encoded
                .is_some_and(|(major, _)| edges.iter().all(|e| e[1 - major] == edges[0][1 - major]))
            {
                continue;
            }
            let image = leaf(&[(17, &edges, encoded)]);
            for order in ORDERS {
                let mid = order.map(|i| rows[rows.len() / 2][i]);
                for (depth, lo, hi, after) in [
                    (0, 0, None, None),
                    (0, 0, None, Some(mid)),
                    (1, 0, None, None),
                    (1, 1, Some(MAX), Some([0, 4, MAX])),
                    (2, 0, None, None),
                    (2, MAX, None, Some(mid)),
                    (3, 0, None, None),
                    (3, 0, None, Some(mid)),
                    (0, 1, Some(1), None),
                    (0, 5, Some(4), Some(mid)),
                ] {
                    let q = OrderedRequest::new(order, &mid[..depth], lo, hi, after).unwrap();
                    let t = oracle(&image, &rows, &q, usize::MAX);
                    assert_eq!(
                        t.slots,
                        if encoded.is_some() {
                            rows.len() as u64
                        } else {
                            0
                        }
                    );
                }
            }
        }
    }
}

#[test]
fn strict_continuations_mixed_predicates_absent_cuts_and_early_stop() {
    let edges = [
        [0, 0],
        [0, 7],
        [2, 0],
        [2, 7],
        [7, 7],
        [7, MAX],
        [MAX, 0],
        [MAX, MAX],
    ];
    let image = leaf(&[
        (0, &edges, Some((0, false))),
        (7, &edges, None),
        (MAX, &edges, Some((1, true))),
    ]);
    let rows: Vec<_> = [0, 7, MAX]
        .into_iter()
        .flat_map(|p| edges.map(|[s, o]| [s, p, o]))
        .collect();
    for order in ORDERS {
        for x in [0, 1, 2, 7, 8, MAX] {
            for y in [0, 1, 2, 7, 8, MAX] {
                for z in [0, 1, 2, 7, 8, MAX] {
                    let after = [x, y, z];
                    for depth in 0..4 {
                        let prefix = &[0, 7, 7][..depth];
                        let q = OrderedRequest::new(order, prefix, 0, None, Some(after)).unwrap();
                        oracle(&image, &rows, &q, usize::MAX);
                        oracle(&image, &rows, &q, 1);
                    }
                }
            }
        }
    }
}

#[test]
fn last_of_256_slots_non_power_of_two_and_packed_crossings() {
    for width in [3, 17, 63, 255, 256] {
        let edges: Vec<_> = (0..256)
            .map(|i| [i * 37, MAX - (i % width) * 65537])
            .collect();
        let rows: Vec<_> = edges.iter().map(|&[s, o]| [s, 17, o]).collect();
        let image = leaf(&[(17, &edges, Some((0, false)))]);
        for order in ORDERS {
            let q = OrderedRequest::new(order, &[], 0, None, None).unwrap();
            let t = oracle(&image, &rows, &q, usize::MAX);
            assert_eq!(t.slots, 256);
            let first = oracle(&image, &rows, &q, 1);
            assert_eq!(first.native + first.reverse, 1);
            assert_eq!(first.chosen, 256);
            for i in [0, 1, 127, 254, 255] {
                let after = order.map(|k| rows[i][k]);
                let q = OrderedRequest::new(order, &[], 0, None, Some(after)).unwrap();
                oracle(&image, &rows, &q, usize::MAX);
            }
        }
    }
}

#[test]
fn late_corruption_never_exposes_earlier_rows_from_same_leaf() {
    let edges = [[0, 0], [0, 7], [7, 0]];
    let repeated = [[0, 0], [0, 0], [7, 7]];
    for image in [
        leaf(&[(0, &edges, None), (7, &repeated, Some((0, true)))]),
        leaf(&[(0, &edges, Some((0, true))), (7, &edges, Some((1, false)))]),
        leaf(&[(0, &edges, Some((0, true))), (0, &edges, None)]),
    ] {
        let q = OrderedRequest::new([1, 0, 2], &[0], 0, None, None).unwrap();
        assert!(q
            .visit(
                &image,
                &mut Work::default(),
                &mut Traversal::default(),
                &mut |_| panic!("partial output")
            )
            .is_err());
    }
    assert!(OrderedRequest::new([0, 0, 1], &[], 0, None, None).is_err());
    assert!(OrderedRequest::new(ORDERS[0], &[0; 4], 0, None, None).is_err());
}
