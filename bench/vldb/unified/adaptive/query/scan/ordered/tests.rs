use super::*;
use crate::adaptive::query::fixture::leaf;
use crate::adaptive::RunOrder;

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
    let mut baseline = None;
    let mut greedy = None;
    for order in [RunOrder::Stored, RunOrder::Rotated, RunOrder::Minimum] {
        let mut work = Work::default();
        let mut usage = Traversal {
            order,
            ..Default::default()
        };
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
                + usage.steps
                + usage.jump_reads
                + usage.table_reads
                + 4 * usage.updates
                + 16 * usage.comparisons
        );
        assert!(work.read_bytes >= usage.cache_reads + usage.packed_reads);
        assert!(usage.peak_control_bytes >= usage.peak_cursor_bytes);
        assert!(usage.followed <= usage.jumps);
        assert!(usage.steps >= usage.refills);
        assert!(usage.span <= 2 * usage.slots);
        assert!(usage.setup_reads <= usage.packed_reads);
        if drained {
            assert_eq!(usage.followed, usage.jumps);
        }
        match order {
            RunOrder::Stored => baseline = Some(usage),
            RunOrder::Rotated => {
                assert!(usage.intervals <= baseline.as_ref().unwrap().intervals);
                greedy = Some((usage.intervals, usage.jumps));
            }
            RunOrder::Minimum => {
                let (intervals, jumps) = greedy.unwrap();
                assert_eq!(usage.intervals, intervals);
                assert!(usage.jumps <= jumps);
            }
        }
    }
    baseline.unwrap()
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

/// Enumerate every within-peer order, including permutations that
/// have several descents inside one list or cross a physical slot
/// backwards. No assumption about cyclic cuts or profitable chains.
fn optimum(rows: &[[u64; 2]]) -> (u64, u64) {
    fn search(physical: &[[u64; 2]], slots: &mut [usize], start: usize, best: &mut (u64, u64)) {
        if start == slots.len() {
            let (mut runs, mut jumps) = (1, 0);
            for w in slots.windows(2) {
                if physical[w[0]][1] > physical[w[1]][1] {
                    runs += 1;
                } else if w[0] + 1 != w[1] {
                    jumps += 1;
                }
            }
            *best = (*best).min((runs, jumps));
            return;
        }
        let owner = physical[slots[start]][0];
        for next in start..slots.len() {
            if physical[slots[next]][0] != owner {
                break;
            }
            slots.swap(next, start);
            search(physical, slots, start + 1, best);
            slots.swap(next, start);
        }
    }
    let mut best = (u64::MAX, u64::MAX);
    search(rows, &mut (0..rows.len()).collect::<Vec<_>>(), 0, &mut best);
    best
}

fn route(edges: &[[u64; 2]], plan: RunOrder, lo: u64, hi: Option<u64>) -> Traversal {
    let image = leaf(&[(17, edges, Some((0, true)))]);
    let mut t = Traversal {
        order: plan,
        ..Default::default()
    };
    let mut w = Work::default();
    let mut actual = Vec::new();
    let q = OrderedRequest::new([2, 0, 1], &[], lo, hi, None).unwrap();
    assert!(q
        .visit(&image, &mut w, &mut t, &mut |r| {
            actual.push(r);
            true
        })
        .unwrap());
    let mut expected: Vec<_> = edges
        .iter()
        .filter(|e| e[1] >= lo && hi.is_none_or(|x| e[1] < x))
        .map(|&[s, o]| [s, 17, o])
        .collect();
    expected.sort_unstable_by_key(|r| (r[2], r[0]));
    assert_eq!(actual, expected);
    assert_eq!(t.followed, t.jumps);
    assert!(t.steps <= 2 * t.slots);
    if plan != RunOrder::Stored {
        assert_eq!(t.steps + t.intervals, t.span);
    }
    t
}

#[test]
fn minimum_runs_then_jumps_even_over_noncyclic_orders() {
    let mut measured = 0;
    for m in 1..=4 {
        for mut code in 0..7usize.pow(m) {
            let mut edges = Vec::new();
            for i in 0..m {
                let mask = 1 + code % 7;
                code /= 7;
                for j in 0..3 {
                    if mask & (1 << j) != 0 {
                        edges.push([u64::from(i), j]);
                    }
                }
            }
            if edges.iter().all(|e| e[1] == edges[0][1]) {
                continue;
            }
            let (runs, jumps) = optimum(&edges);
            let minimum = route(&edges, RunOrder::Minimum, 0, None);
            let rotated = route(&edges, RunOrder::Rotated, 0, None);
            assert_eq!(
                (minimum.intervals, minimum.jumps),
                (runs, jumps),
                "{edges:?}"
            );
            assert_eq!(rotated.intervals, runs);
            assert!(jumps <= rotated.jumps);
            measured += 1;
        }
    }
    // The 12 omitted constant columns are not encodable as occurrences.
    assert_eq!(measured, 2788);
}

#[test]
fn one_repair_can_require_an_entire_chain_and_filtering_can_remove_it() {
    let edges = [[0, 4], [1, 2], [1, 5], [2, 0], [2, 3], [3, 1]];
    for (lo, hi) in [(0, None), (1, None), (0, Some(5)), (2, Some(4))] {
        let selected: Vec<_> = edges
            .iter()
            .copied()
            .filter(|e| e[1] >= lo && hi.is_none_or(|x| e[1] < x))
            .collect();
        let expected = optimum(&selected);
        let minimum = route(&edges, RunOrder::Minimum, lo, hi);
        assert_eq!((minimum.intervals, minimum.jumps), expected);
        if lo == 0 && hi.is_none() {
            assert_eq!(
                (
                    minimum.natural,
                    minimum.intervals,
                    minimum.splits,
                    minimum.jumps
                ),
                (4, 3, 2, 3)
            );
        }
    }
    let idle = [[0, 1], [1, 0], [1, 2], [2, 3]];
    assert_eq!(route(&idle, RunOrder::Rotated, 0, None).jumps, 2);
    assert_eq!(route(&idle, RunOrder::Minimum, 0, None).jumps, 0);
}
