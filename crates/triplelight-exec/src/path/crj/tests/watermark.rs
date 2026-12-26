//! Analytical counts use the selected orientation. A fresh predecessor
//! pays a second event even if physical forward already proves the pivot.
use super::protocol::{Proof, Race};
use super::*;

fn control(reverse: bool, meeting: bool) -> Config {
    options(Mode::Rolling {
        reverse,
        schedule: Race::Watermark { meeting },
    })
}

fn pair(reverse: bool, root: u64, goal: u64) -> Pair {
    if reverse {
        (TermId(goal), TermId(root))
    } else {
        (TermId(root), TermId(goal))
    }
}

fn all_winners(reverse: bool, roots: &[u64], goal: u64) -> Vec<Row> {
    roots
        .iter()
        .enumerate()
        .map(|(i, &root)| {
            let (s, t) = pair(reverse, root, goal);
            vec![s, t, TermId(i as u64 + 1)]
        })
        .collect()
}

#[test]
fn repeated_prefixes_still_pay_selected_steps_in_both_physical_orders() {
    let mut edges: Vec<_> = (1..=32).map(|x| [x, 8, 5000]).collect();
    edges.extend((5001..=5016).map(|y| [5000, 8, y]));
    edges.push([5000, 8, 9000]);
    // Keep the opposite search away from the common hub long enough.
    edges.extend((100..=1023).map(|x| [x, 8, 9000]));
    for reverse in [false, true] {
        let roots: Vec<_> = (1..=32).chain([1, 27]).collect();
        let input = all_winners(reverse, &roots, 9000);
        for inverse in [false, true] {
            let oriented: Vec<_> = edges
                .iter()
                .map(|&[x, p, y]| {
                    if reverse == inverse {
                        [x, p, y]
                    } else {
                        [y, p, x]
                    }
                })
                .collect();
            let graph = Triples::new(&oriented);
            for meeting in [false, true] {
                let cfg = control(reverse, meeting);
                let mut batch =
                    Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
                assert_eq!(rows, input);
                // Every root pays its edge, an end and the 17 hub edges.
                // Only the first root funds opposite work for those 17.
                assert_eq!(batch.meter.work(), (689, 608, 689, 657));
                assert_eq!(batch.meter.watermark_counts(), (33, 1280, 527, 81));
                assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
                assert_eq!(batch.arrivals(TermId(1), reverse).next(), None);
                assert_eq!(batch.exhausted(input[0][0], input[0][1]), None);
                if reverse == inverse && !meeting {
                    replay_boundary(&graph, &cfg, inverse, &input, &input, batch.space.peak());
                }
            }
        }
    }
}

#[test]
fn shorter_first_visit_then_extension_never_regresses_the_watermark() {
    let mut edges = vec![
        [1, 8, 200],
        [100, 8, 200],
        [101, 8, 200],
        [200, 8, 900],
        [400, 8, 900],
        [401, 8, 900],
    ];
    edges.extend((300..305).map(|v| [200, 8, v]));
    edges.extend((10..=40).map(|v| [v, 8, 200]));
    let graph = Triples::new(&edges);
    for reverse in [false, true] {
        let cfg = control(reverse, false);
        let mut batch = Crj::new(&graph, link(reverse, false), &cfg, None, 0, None).unwrap();
        // The opposite traversal reaches 1 after three paid hub edges.
        for (root, hits, misses) in [(1, 0, 5), (100, 3, 10), (101, 9, 12)] {
            let (s, t) = pair(reverse, root, 900);
            assert_eq!(batch.test(s, t), Some(true));
            let (_, _, h, m) = batch.meter.watermark_counts();
            assert_eq!((h, m), (hits, misses));
        }
        assert_eq!(batch.meter.work(), (33, 21, 33, 29));
    }
}

#[test]
fn repeated_arrival_can_meet_a_stationary_opposite_search() {
    let mut edges = vec![[1, 8, 200], [2, 8, 200], [200, 8, 300], [300, 8, 900]];
    edges.extend((10..15).map(|x| [x, 8, 900]));
    let graph = Triples::new(&edges);
    for reverse in [false, true] {
        for meeting in [false, true] {
            let cfg = control(reverse, meeting);
            let mut batch = Crj::new(&graph, link(reverse, false), &cfg, None, 0, None).unwrap();
            let mut rows = all_winners(reverse, &[1, 2], 900);
            assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
            assert_eq!(rows, all_winners(reverse, &[1, 2], 900));
            // After two fresh cells of root 2, the opposite has seen
            // 300. The next selected delivery has no paired event.
            let cost = if meeting {
                (15, 8, 15, 11)
            } else {
                (17, 10, 17, 12)
            };
            assert_eq!(batch.meter.work(), cost);
            assert_eq!(
                batch.meter.watermark_counts(),
                (4, 96, if meeting { 1 } else { 3 }, 7)
            );
        }
    }
}

#[test]
fn an_empty_posting_and_the_end_after_maximum_are_cells() {
    for (mut edges, seeks, hits, misses, events, paid_edges) in [
        (
            vec![
                [1, 8, 200],
                [2, 8, 200],
                [1, 8, 201],
                [2, 8, 201],
                [201, 8, 900],
            ],
            18,
            2,
            8,
            18,
            14,
        ),
        (
            vec![
                [1, 8, 200],
                [2, 8, 200],
                [200, 8, u64::MAX],
                [u64::MAX, 8, 900],
            ],
            15,
            3,
            7,
            17,
            13,
        ),
    ] {
        edges.extend((10..=40).map(|x| [x, 8, 900]));
        let graph = Triples::new(&edges);
        for reverse in [false, true] {
            for meeting in [false, true] {
                let cfg = control(reverse, meeting);
                let mut batch =
                    Crj::new(&graph, link(reverse, false), &cfg, None, 0, None).unwrap();
                for root in [1, 2] {
                    let (s, t) = pair(reverse, root, 900);
                    assert_eq!(batch.test(s, t), Some(true));
                }
                assert_eq!(batch.meter.work(), (events, 10, seeks, paid_edges));
                assert_eq!(batch.meter.watermark_counts(), (4, 96, hits, misses));
            }
        }
    }
}

#[test]
fn physical_forward_wins_a_simultaneous_direct_tie_for_either_selection() {
    let graph = Triples::new(&[[1, 8, u64::MAX]]);
    for reverse in [false, true] {
        for meeting in [false, true] {
            let cfg = control(reverse, meeting);
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            let proof = batch.searches.resolve(
                (TermId(1), TermId(u64::MAX)),
                cfg.mode,
                None,
                None,
                &mut batch.meter,
                &mut batch.space,
            );
            assert_eq!(proof, Some(Proof::Forward));
            assert_eq!(batch.meter.work(), (2, 1, 2, 2));
            assert_eq!(batch.meter.watermark_counts(), (1, 96, 0, 1));
        }
    }
}

#[test]
fn free_skips_and_refused_growth_start_no_round_and_leak_no_charges() {
    let mut edges = vec![[1, 8, 2], [2, 8, 3], [3, 8, 4]];
    edges.extend((10..=100).map(|x| [x, 8, 900]));
    let graph = Triples::new(&edges);
    for reverse in [false, true] {
        let cfg = control(reverse, true);
        let budget = MemoryBudget::new(1 << 20);
        {
            let mut batch =
                Crj::new(&graph, link(reverse, false), &cfg, Some(&budget), 0, None).unwrap();
            let (s, t) = pair(reverse, 1, 900);
            assert_eq!(batch.test(s, t), Some(false));
            let work = batch.meter.work();
            assert_eq!(work, (14, 7, 14, 10));
            assert_eq!(batch.meter.watermark_counts(), (4, 96, 0, 7));
            let (u, v) = pair(reverse, 2, 900);
            assert_eq!(batch.test(u, v), Some(false));
            assert_eq!(batch.meter.work(), work);
            assert_eq!(batch.meter.union_counts().3, 1);
            // The selection mask fits. Existing directories have room
            // for the third root but the fifth watermark needs growth.
            let hold = budget
                .try_charge(budget.available() - size_of::<u64>() as u64)
                .unwrap();
            let (x, y) = pair(reverse, 5, 900);
            let input = vec![vec![x, y], vec![s, t]];
            let mut rows = input.clone();
            assert_eq!(batch.filter(&mut rows, (0, 1)), None);
            assert_eq!(rows, input);
            assert_eq!(batch.meter.work(), work);
            assert_eq!(batch.meter.watermark_counts(), (4, 96, 0, 7));
            drop(hold);
            assert_eq!(batch.test(s, t), None);
        }
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn an_exhausted_opposite_or_a_trivial_pair_cannot_seed_the_table() {
    let graph = Triples::new(&[[1, 8, 2], [3, 8, 2]]);
    for reverse in [false, true] {
        let cfg = control(reverse, true);
        let mut batch = Crj::new(&graph, link(reverse, false), &cfg, None, 0, None).unwrap();
        for root in [1, 3] {
            let (s, t) = pair(reverse, root, 9);
            assert_eq!(batch.test(s, t), Some(false));
            // The shared search was exhausted at the very first pair.
            // Its proof has no permission to publish an unfinished root.
            assert_eq!(batch.meter.work(), (2, 1, 2, 1));
            assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
            assert_eq!(batch.meter.watermark_counts(), (1, 96, 0, 1));
        }
        let (s, t) = pair(reverse, 3, 2);
        assert_eq!(batch.test(s, t), None);

        let mut batch = Crj::new(&graph, link(reverse, true), &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(1)), Some(true));
        assert_eq!(batch.meter.watermark_counts(), (0, 0, 0, 0));
        let absent = Walk {
            predicate: None,
            ..link(reverse, false)
        };
        let mut batch = Crj::new(&graph, absent, &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(s, t), Some(false));
        assert_eq!(batch.meter.watermark_counts(), (0, 0, 0, 0));
    }
}

#[test]
fn interrupted_free_skip_discards_the_batch_and_all_reservations() {
    let mut edges = vec![[1, 8, 2], [2, 8, 1]];
    edges.extend((10..20).map(|x| [x, 8, 900]));
    let graph = Triples::new(&edges);
    let cfg = control(false, false);
    let budget = MemoryBudget::new(1 << 20);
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
    assert_eq!(batch.test(TermId(1), TermId(900)), Some(false));
    stop.cancel();
    let mut rows = vec![vec![TermId(2), TermId(900)]];
    let interrupted = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        batch.filter(&mut rows, (0, 1))
    }));
    assert!(interrupted.unwrap_err().is::<crate::limits::Interrupted>());
    assert_eq!(rows, [vec![TermId(2), TermId(900)]]);
    drop(batch);
    assert_eq!(budget.used(), 0);
}
