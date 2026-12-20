//! Independent eager BFS profiles and prefix enumeration. The reference
//! sees every demanded cell, regardless of the online retirement order.
use super::*;

struct Profile {
    first: [u64; 6],
    labels: Vec<usize>,
    full: u64,
}

impl Profile {
    fn read(edges: &[[u64; 3]], root: TermId, reverse: bool, last_endpoint: usize) -> Self {
        let mut next = [0u8; 6];
        for &[s, _, t] in edges {
            let (x, y) = if reverse { (t, s) } else { (s, t) };
            next[x as usize] |= 1 << y;
        }
        let mut first = [u64::MAX; 6];
        let mut labels = Vec::new();
        let mut queue = std::collections::VecDeque::from([root.0 as usize]);
        let mut work = 0;
        while let Some(v) = queue.pop_front() {
            let mut neighbors = next[v];
            while neighbors != 0 {
                let w = neighbors.trailing_zeros() as usize;
                neighbors &= neighbors - 1;
                work += 1;
                if first[w] == u64::MAX {
                    first[w] = work;
                    if w != root.0 as usize {
                        queue.push_back(w)
                    }
                    if w > last_endpoint {
                        labels.push(w)
                    }
                }
            }
            work += 1; // Every list end is an event, including an empty root.
        }
        Self {
            first,
            labels,
            full: work,
        }
    }
}

/// Enumerate both source lengths. For every fixed source allocation,
/// the minimum admissible target length is the maximum over the two rows.
fn optimum(
    edges: &[[u64; 3]],
    rows: &Axis,
    cols: &Axis,
    inverse: bool,
    plan: Strategy,
) -> (u64, u64) {
    assert_eq!(rows.keys.len(), 2);
    // These fixtures have endpoint IDs {1,2} or {1,2,3}.
    let read = |v, rev| Profile::read(edges, v, rev, cols.keys.len());
    let fw = rows
        .keys
        .iter()
        .map(|&s| read(s, inverse))
        .collect::<Vec<_>>();
    let rv = cols
        .keys
        .iter()
        .map(|&t| read(t, !inverse))
        .collect::<Vec<_>>();
    let k = match plan {
        Strategy::Retire => 0,
        Strategy::Hub => 1,
        Strategy::Two => 2,
        _ => unreachable!(),
    };
    let mut expected = 0;
    let mut costs = Vec::new();
    for (i, f) in fw.iter().enumerate() {
        let s = rows.keys[i].0 as usize;
        let mut reverse_needed = vec![Vec::new(); (f.full + 1) as usize];
        for (j, r) in rv.iter().enumerate() {
            let t = cols.keys[j].0 as usize;
            if f.first[t] <= f.full {
                expected += rows.mass[i] * cols.mass[j]
            }
            for x in 0..=f.full {
                let direct = x >= f.first[t].min(f.full);
                let mut y = if direct { 0 } else { r.first[s].min(r.full) };
                for &v in f.labels.iter().take(k) {
                    if f.first[v] <= x && r.labels.iter().take(k).any(|&u| u == v) {
                        y = y.min(r.first[v]);
                    }
                }
                reverse_needed[x as usize].push(y);
            }
        }
        costs.push(reverse_needed);
    }
    let mut opt = u64::MAX;
    for (a, x) in costs[0].iter().enumerate() {
        for (b, y) in costs[1].iter().enumerate() {
            let price = (a + b) as u64 + x.iter().zip(y).map(|(&u, &v)| u.max(v)).sum::<u64>();
            opt = opt.min(price);
        }
    }
    (expected, opt)
}

#[test]
fn global_cut_bound_and_weighted_result_hold_for_all_three_node_graphs() {
    let cfg = paired();
    let rows = Axis::new(&[2, 1, 2, 2, 1].map(TermId), || {});
    for bits in 0..512u32 {
        let mut edges = Vec::new();
        for i in 0..9 {
            if bits & (1 << i) != 0 {
                edges.push([1 + i / 3, 8, 1 + i % 3]);
            }
        }
        for decorate in [false, true] {
            if decorate {
                // 4 and 5 are two exterior witnesses. ID 3 can be an
                // endpoint in another strip, so it cannot be relabelled.
                edges.extend([
                    [1, 8, 4],
                    [4, 8, 1],
                    [4, 8, 3],
                    [2, 8, 5],
                    [5, 8, 3],
                    [5, 8, 1],
                    [1, 8, 5],
                ]);
            }
            let graph = Triples::new(&edges);
            for values in [vec![1, 2, 2], vec![3, 1, 2, 3]] {
                let keys: Vec<_> = values.into_iter().map(TermId).collect();
                let cols = Axis::new(&keys, || {});
                for inverse in [false, true] {
                    for plan in [Strategy::Retire, Strategy::Hub, Strategy::Two] {
                        let (expected, opt) = optimum(&edges, &rows, &cols, inverse, plan);
                        for slots in [2, 3] {
                            let budget = MemoryBudget::new(1 << 16);
                            let mut b =
                                Crj::new(&graph, positive(inverse), &cfg, Some(&budget), 0, None)
                                    .unwrap();
                            b.meter
                                .reserve_factors(&mut b.space, 0, Some(slots))
                                .unwrap();
                            let got =
                                super::super::strips(&mut b, &rows, &cols, plan, slots).unwrap();
                            let (work, rounds, _, _) = b.meter.work();
                            let (q, peak, admissions, kept) = b.meter.strip_work();
                            assert_eq!(got.answers, expected, "{bits} {plan:?} {inverse} {slots}");
                            assert_eq!(work, rounds * 2);
                            assert_eq!(q, 2usize.div_ceil(slots - 1));
                            assert!(
                                (opt..=2 * q as u64 * opt).contains(&work),
                                "{bits} {plan:?} {inverse} {slots} paid {work}, optimum {opt}"
                            );
                            assert!(
                                peak <= slots && admissions <= q * cols.keys.len() && kept <= 2
                            );
                            assert_eq!(b.searches.counts(), (0, 0));
                            assert_eq!(b.verdicts.len(), 0);
                            drop(b);
                            assert_eq!(budget.used(), 0);
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn repeated_empty_rows_attain_the_full_replay_penalty() {
    // A row proves its own negatives in one event. No reverse cursor can
    // finish within 13 events, so the first column costs 13 too.
    let edges: Vec<_> = (20..32)
        .flat_map(|t| (40..53).map(move |v| [v, 8, t]))
        .collect();
    let g = Triples::new(&edges);
    let ids = |r: std::ops::Range<u64>| Axis::new(&r.map(TermId).collect::<Vec<_>>(), || {});
    let (rows, cols) = (ids(1..14), ids(20..32));
    let cfg = paired();
    for slots in [2, 4, 7, 13, usize::MAX] {
        let mut b = Crj::new(&g, positive(false), &cfg, None, 0, None).unwrap();
        b.meter
            .reserve_factors(&mut b.space, 0, Some(slots))
            .unwrap();
        let tally = super::super::strips(&mut b, &rows, &cols, Strategy::Retire, slots).unwrap();
        let q = 12usize.div_ceil(slots - 1);
        let n = q as u64 * 13;
        assert_eq!(tally.answers, 0);
        assert_eq!(b.meter.work(), (2 * n, n, 2 * n, n));
        assert_eq!(b.meter.strip_work(), (q, 2, 13 * q, q));
        let c = b.meter.strip_counts().unwrap();
        assert_eq!((c.sources, c.targets, c.pairs), (13, q, 13 * q));
    }
}

#[test]
fn cap_refusals_and_early_exit_leave_every_byte_reusable() {
    let cfg = paired();
    let graph = Triples::new(&[[1, 8, 2], [2, 8, 3]]);
    let budget = MemoryBudget::new(8 << 10);
    let make = || Crj::new(&graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
    let never = || panic!("staging a rejected product");
    for (slots, plan) in [
        (0, Strategy::Retire),
        (1, Strategy::Two),
        (2, Strategy::Matching),
        (4, Strategy::TwoMatched),
    ] {
        assert_eq!(
            count_product(make(), [1, 1], plan, Some(slots), never),
            None
        );
    }
    assert_eq!(
        count_product(make(), [100, 100], Strategy::Retire, Some(2), never),
        None
    );
    assert_eq!(
        count_product(make(), [1, 1], Strategy::Retire, Some(2), || None),
        None
    );
    assert_eq!(
        count_product(make(), [2, 1], Strategy::Retire, Some(2), || Some([
            vec![TermId(1)],
            vec![TermId(3)]
        ])),
        None
    );
    assert_eq!(budget.used(), 0);
    for (left, right, expected) in [
        (vec![], vec![1, 2], 0),
        (vec![1, 2], vec![], 0),
        (vec![1, 2, 1], vec![3, 1, 2, 3], 8),
    ] {
        let lens = [left.len() as u64, right.len() as u64];
        let load = || {
            Some([
                left.into_iter().map(TermId).collect(),
                right.into_iter().map(TermId).collect(),
            ])
        };
        assert_eq!(
            count_product(make(), lens, Strategy::Retire, Some(2), load),
            Some(expected)
        );
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn strips_can_complete_where_unbounded_retention_exhausts_the_budget() {
    let n = 32;
    let edges: Vec<_> = (1..=n)
        .flat_map(|s| (1..=n).map(move |t| [s, 8, t + n]))
        .collect();
    let graph = Triples::new(&edges);
    let cfg = paired();
    let items = || {
        Some([
            (1..=n).map(TermId).collect(),
            (1..=n).map(|t| TermId(n + t)).collect(),
        ])
    };
    let run = |limit, slots| {
        let budget = MemoryBudget::new(limit);
        let b = Crj::new(&graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
        let count = count_product(b, [n, n], Strategy::Retire, slots, items);
        assert_eq!(budget.used(), 0);
        count
    };
    // Both factor reservations fit. The small budget fails later on
    // actual search growth. No partial count may escape.
    assert!(factor_reservation(n, n, Strategy::Retire, None).unwrap() < 32 << 10);
    assert_eq!(run(32 << 10, None), None);
    assert_eq!(run(32 << 10, Some(4)), Some(n * n));
    assert_eq!(run(1 << 20, None), Some(n * n));
    let bytes = factor_reservation(n, n, Strategy::Retire, Some(4)).unwrap();
    assert_eq!(run(bytes + 1200, Some(4)), None);
}

#[test]
fn nullable_and_missing_links_decline_before_reserving_or_reading() {
    let cfg = paired();
    let g = Triples::new(&[[1, 8, 1]]);
    let budget = MemoryBudget::new(0);
    for mut walk in [positive(false), positive(true)] {
        if walk.reverse {
            walk.zero = true;
        } else {
            walk.predicate = None;
        }
        let b = Crj::new(&g, walk, &cfg, Some(&budget), 0, None).unwrap();
        assert_eq!(
            count_product(b, [1, 1], Strategy::Retire, Some(2), || panic!(
                "read invalid axes"
            )),
            None
        );
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn interrupted_factor_staging_releases_the_whole_reservation() {
    let cfg = paired();
    let g = Triples::new(&[[1, 8, 2]]);
    let budget = MemoryBudget::new(1 << 16);
    let stop = crate::Interrupt::new();
    let result = std::panic::catch_unwind(|| {
        let b = Crj::new(&g, positive(false), &cfg, Some(&budget), 0, Some(&stop)).unwrap();
        count_product(b, [1, 1], Strategy::Retire, Some(2), || {
            assert_eq!(
                budget.used(),
                factor_reservation(1, 1, Strategy::Retire, Some(2)).unwrap()
            );
            stop.cancel();
            Some([vec![TermId(1)], vec![TermId(2)]])
        })
    });
    assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
    assert_eq!(budget.used(), 0);
}
