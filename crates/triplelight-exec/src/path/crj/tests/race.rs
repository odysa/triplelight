//! Algebraic truth, singleton arrival ranks and the paid event bound.
use super::protocol::Race;
use super::*;

fn rolling(schedule: Race, reverse: bool) -> Config {
    options(Mode::Rolling { reverse, schedule })
}

#[test]
fn simultaneous_delivery_and_opposite_only_exhaustion() {
    let graph = Triples::new(&[[1, 8, 2], [1, 8, 3], [3, 8, 4], [5, 8, 4]]);
    let cfg = rolling(Race::Paired, false);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    assert_eq!(batch.test(TermId(1), TermId(2)), Some(true));
    assert_eq!(batch.meter.work(), (2, 1, 2, 2));
    // The second distinct root pays its own empty list end. The
    // opposing cursor resumes at the end of the single incoming list.
    assert_eq!(batch.test(TermId(2), TermId(2)), Some(false));
    assert_eq!(batch.meter.work().0, 4);
    assert_eq!(batch.meter.union_counts().0, 0);

    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    // 1 has an unfinished posting, whereas 9 has no predecessors.
    assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
    assert_eq!(batch.meter.work(), (2, 1, 2, 1));
    assert_eq!(batch.test(TermId(3), TermId(9)), Some(false));
    assert_eq!(batch.meter.work().0, 2);
    assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
    assert_eq!(batch.test(TermId(3), TermId(4)), None);
}

#[test]
fn a_whole_certified_root_costs_neither_side_an_event() {
    let mut edges = vec![[1, 8, 2], [2, 8, 1], [3, 8, 2], [3, 8, 4], [4, 8, 9]];
    edges.extend((10..=24).map(|s| [s, 8, 9]));
    let graph = Triples::new(&edges);
    for race in [Race::Solo, Race::Paired, Race::Meeting] {
        let cfg = rolling(race, false);
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
        let first = batch.meter.work();
        assert_eq!(first.0, if race == Race::Solo { 4 } else { 8 });
        assert_eq!(batch.test(TermId(2), TermId(9)), Some(false));
        assert_eq!(batch.meter.work(), first);
        assert_eq!(batch.meter.union_counts().0, 2);
        assert_eq!(batch.test(TermId(3), TermId(9)), Some(true));
        let after = batch.meter.work();
        // Reverse's earlier discovery of 4 can settle the new root,
        // although 4 has never been a demand or a published vertex.
        assert_eq!(after.0 - first.0, if race == Race::Paired { 8 } else { 4 });
        assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
        assert_eq!(batch.meter.work(), after);
    }
}

#[test]
fn all_three_vertex_graphs_fit_the_ordered_direct_prefix_bound() {
    let labels = [1, 2, 3];
    for bits in 0..512 {
        let mut edges = Vec::new();
        let mut reach = [0u8; 3];
        let mut active = 0u8;
        for (i, &x) in labels.iter().enumerate() {
            for (j, &y) in labels.iter().enumerate() {
                if bits & (1 << (3 * i + j)) != 0 {
                    edges.push([x, 8, y]);
                    reach[i] |= 1 << j;
                    active |= (1 << i) | (1 << j);
                }
            }
        }
        for k in 0..3 {
            let next = reach[k];
            for r in &mut reach {
                if *r & (1 << k) != 0 {
                    *r |= next
                }
            }
        }
        let graph = Triples::new(&edges);
        for reverse in [false, true] {
            for zero in [false, true] {
                for goal in 0..3 {
                    for start in 0..3 {
                        let plain = options(Mode::Union { reverse });
                        let opposite = options(if reverse {
                            Mode::Forward
                        } else {
                            Mode::Reverse
                        });
                        let mut solo =
                            Crj::new(&graph, link(false, zero), &plain, None, 0, None).unwrap();
                        let mut demands = Vec::new();
                        let mut expected = Vec::new();
                        let mut costs = [(0, 0); 3];
                        for i in 0..4 {
                            let root = (start + i) % 3;
                            let (x, y) = if reverse { (goal, root) } else { (root, goal) };
                            let pair = (TermId(labels[x]), TermId(labels[y]));
                            let row = vec![pair.0, pair.1, TermId(9 + i as u64)];
                            if reach[x] & (1 << y) != 0 || zero && x == y && active & (1 << x) != 0
                            {
                                expected.push(row.clone());
                            }
                            demands.push(row);
                            if i == 3 {
                                break;
                            }
                            let before = solo.meter.work().0;
                            let mut once =
                                Crj::new(&graph, link(false, zero), &opposite, None, 0, None)
                                    .unwrap();
                            assert_eq!(solo.test(pair.0, pair.1), once.test(pair.0, pair.1));
                            costs[root] = (solo.meter.work().0 - before, once.meter.work().0);
                        }
                        let optimum = std::iter::once(0)
                            .chain(costs.iter().map(|c| c.1))
                            .map(|r| r + costs.iter().filter(|c| c.1 > r).map(|c| c.0).sum::<u64>())
                            .min()
                            .unwrap();
                        for schedule in [Race::Solo, Race::Paired, Race::Meeting] {
                            let cfg = rolling(schedule, reverse);
                            let mut batch =
                                Crj::new(&graph, link(false, zero), &cfg, None, 0, None).unwrap();
                            let mut rows = demands.clone();
                            assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
                            assert_eq!(
                                rows, expected,
                                "{bits} {reverse} {zero} {goal} {start} {schedule:?}"
                            );
                            let (events, rounds, ..) = batch.meter.work();
                            if schedule == Race::Solo {
                                assert_eq!(batch.meter.work(), solo.meter.work());
                            } else {
                                assert_eq!(events, 2 * rounds);
                                assert!(rounds <= optimum, "{bits} {costs:?} {schedule:?}");
                            }
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn rolling_membership_and_memory_are_private_to_one_root() {
    // Every winning root has 48 leaves before a direct match. There
    // is no negative publisher, only copies of the same first layer.
    let edges: Vec<_> = (1..=64)
        .flat_map(|x| (100..=148).map(move |y| [x, 8, y]))
        .collect();
    let graph = Triples::new(&edges);
    let rows: Vec<Row> = (1..=64)
        .chain([31, 1])
        .map(|x| vec![TermId(x), TermId(148)])
        .collect();
    let high_water = |cfg: Config| {
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        let mut observed = rows.clone();
        assert_eq!(batch.filter(&mut observed, (0, 1)), Some(()));
        assert_eq!(observed, rows);
        let peak = batch.space.peak();
        replay_boundary(&graph, &cfg, false, &rows, &rows, peak);
        (peak, batch.meter.work())
    };
    let baseline = high_water(options(Mode::Union { reverse: false }));
    let compact = high_water(rolling(Race::Solo, false));
    assert!(compact.0 < baseline.0);
    assert_eq!(baseline.1, compact.1);
    for race in [Race::Paired, Race::Meeting] {
        high_water(rolling(race, false));
    }
}

#[test]
fn failed_search_never_leaks_a_verdict_or_a_charge() {
    let mut edges = vec![[1, 8, 3], [3, 8, 1]];
    edges.extend((10..=300).map(|n| [n, 8, 9]));
    edges.extend((500..=800).map(|n| [2, 8, n]));
    let graph = Triples::new(&edges);
    let input = vec![vec![TermId(1), TermId(9)], vec![TermId(2), TermId(9)]];
    for race in [Race::Solo, Race::Paired, Race::Meeting] {
        let cfg = rolling(race, false);
        let budget = MemoryBudget::new(8192);
        {
            let mut batch =
                Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
            let mut rows = input.clone();
            assert_eq!(batch.filter(&mut rows, (0, 1)), None);
            assert_eq!(rows, input);
            assert_eq!(batch.meter.union_counts().0, 2);
            assert_eq!(batch.test(TermId(1), TermId(9)), None);
        }
        assert_eq!(budget.used(), 0);
        let stop = Interrupt::new();
        let mut batch = Crj::new(
            &graph,
            link(false, false),
            &cfg,
            Some(&budget),
            0,
            Some(&stop),
        )
        .unwrap();
        assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
        stop.cancel();
        let mut rows = vec![vec![TermId(3), TermId(9)]];
        let interrupted = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            batch.filter(&mut rows, (0, 1))
        }));
        assert!(interrupted.unwrap_err().is::<crate::limits::Interrupted>());
        assert_eq!(rows, [vec![TermId(3), TermId(9)]]);
        drop(batch);
        assert_eq!(budget.used(), 0);
    }
}
