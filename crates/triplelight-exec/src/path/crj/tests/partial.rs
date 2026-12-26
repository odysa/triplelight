//! A closed hub with both winning and losing private branches. These
//! count delivered postings, including list ends, never elapsed time.
use super::*;

const EDGES: [[u64; 3]; 8] = [
    [1, 8, 3],
    [3, 8, 4],
    [4, 8, 3],
    [2, 8, 3],
    [2, 8, 5],
    [5, 8, 9],
    [6, 8, 3],
    [6, 8, 7],
];

fn inputs(reverse: bool) -> Vec<Row> {
    [1, 2, 6, 3, 2, 7]
        .into_iter()
        .enumerate()
        .map(|(i, s)| {
            let (a, b) = if reverse { (9, s) } else { (s, 9) };
            vec![TermId(a), TermId(b), TermId(i as u64 + 1)]
        })
        .collect()
}

#[test]
fn skip_only_the_closed_posting_even_with_a_later_winning_branch() {
    for reverse in [false, true] {
        for inverse in [false, true] {
            let graph = Triples::new(&EDGES.map(|[s, p, t]| {
                if reverse != inverse {
                    [t, p, s]
                } else {
                    [s, p, t]
                }
            }));
            let input = inputs(reverse);
            let expected = vec![input[1].clone(), input[4].clone()];
            let control = if reverse {
                Mode::Reverse
            } else {
                Mode::Forward
            };
            let mode = Mode::Partial { reverse };
            for zero in [false, true] {
                for strategy in [control, mode] {
                    let cfg = options(strategy);
                    let mut batch =
                        Crj::new(&graph, link(inverse, zero), &cfg, None, 0, None).unwrap();
                    let mut rows = input.clone();
                    assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
                    assert_eq!(rows, expected);
                    if strategy == control {
                        assert_eq!(batch.meter.work(), (25, 25, 25, 13));
                        continue;
                    }
                    assert_eq!(batch.meter.work(), (15, 15, 15, 8));
                    assert_eq!(batch.meter.partial_counts(), [1, 3, 2, 1, 2]);
                    assert_eq!(batch.exhausted(input[2][0], input[2][1]), None);
                    assert_eq!(batch.arrivals(TermId(6), reverse).next(), None);
                    if !zero {
                        replay_boundary(
                            &graph,
                            &cfg,
                            inverse,
                            &input,
                            &expected,
                            batch.space.peak(),
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn identity_cycle_and_missing_predicate_never_seed_a_false_certificate() {
    let graph = Triples::new(&[[1, 8, 2], [2, 8, 1], [4, 8, 5], [6, 8, 4], [7, 9, 7]]);
    let cfg = options(Mode::Partial { reverse: false });
    for zero in [false, true] {
        for (goal, answer) in [(1, true), (4, zero), (7, zero), (99, false)] {
            let mut batch = Crj::new(&graph, link(false, zero), &cfg, None, 0, None).unwrap();
            assert_eq!(batch.test(TermId(goal), TermId(goal)), Some(answer));
            assert_eq!(batch.meter.partial_counts(), [0; 5]);
            if goal == 4 {
                assert_eq!(batch.test(TermId(6), TermId(goal)), Some(true));
            }
        }
        let missing = Walk {
            predicate: None,
            ..link(false, zero)
        };
        let mut batch = Crj::new(&graph, missing, &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(1)), Some(zero));
        assert_eq!(batch.test(TermId(2), TermId(1)), Some(false));
        assert_eq!(batch.meter.partial_counts(), [0; 5]);
    }
}

#[test]
fn no_reuse_after_a_goal_predicate_or_snapshot_change() {
    let graph = Triples::new(&[[1, 8, 3], [3, 8, 4], [3, 9, 9]]);
    let later = Triples::new(&[[1, 8, 3], [3, 8, 4], [3, 8, 9]]);
    let cfg = options(Mode::Partial { reverse: false });
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
    assert_eq!(batch.test(TermId(3), TermId(9)), Some(false));
    assert_eq!(batch.test(TermId(3), TermId(4)), None);
    for (snapshot, predicate) in [(&graph, 9), (&later, 8)] {
        let walk = Walk {
            predicate: Some(TermId(predicate)),
            ..link(false, false)
        };
        let mut other = Crj::new(snapshot, walk, &cfg, None, 0, None).unwrap();
        assert_eq!(other.test(TermId(3), TermId(9)), Some(true));
        assert_eq!(other.meter.partial_counts(), [0; 5]);
    }
    for reverse in [false, true] {
        let mut rows = inputs(reverse);
        assert!(rows::common_goal(&rows, (0, 1), reverse, || {}));
        rows.last_mut().unwrap()[usize::from(!reverse)] = TermId(4);
        assert!(!rows::common_goal(&rows, (0, 1), reverse, || {}));
    }
}

#[test]
fn rollback_an_unfinished_search_or_an_interrupted_skip() {
    rollback(Mode::Partial { reverse: false });
}

pub(super) fn rollback(mode: Mode) {
    let cfg = options(mode);
    let wide = Triples::new(&(10..200).map(|x| [1, 8, x]).collect::<Vec<_>>());
    let budget = MemoryBudget::new(4096);
    {
        let mut batch = Crj::new(&wide, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
        let mut rows = inputs(false);
        assert_eq!(batch.filter(&mut rows, (0, 1)), None);
        assert!(batch.meter.work().0 > 2);
        assert_eq!(batch.meter.partial_counts(), [0; 5]);
        assert_eq!(rows, inputs(false));
    }
    assert_eq!(budget.used(), 0);
    let graph = Triples::new(&EDGES);
    let interrupt = Interrupt::new();
    let mut batch = Crj::new(
        &graph,
        link(false, false),
        &cfg,
        Some(&budget),
        0,
        Some(&interrupt),
    )
    .unwrap();
    assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
    interrupt.cancel();
    let mut rows = vec![vec![TermId(3), TermId(9)]];
    let stopped = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        batch.filter(&mut rows, (0, 1))
    }));
    assert!(stopped.unwrap_err().is::<crate::limits::Interrupted>());
    assert_eq!(rows, [vec![TermId(3), TermId(9)]]);
    drop(batch);
    assert_eq!(budget.used(), 0);
}

#[test]
fn the_private_skip_receipt_requires_a_full_charged_buffer() {
    let mut cfg = options(Mode::Partial { reverse: false });
    cfg.trace = Some(Default::default());
    let first = 4 * size_of::<[u64; 6]>() as u64;
    for bytes in [first - 1, first] {
        let budget = MemoryBudget::new(bytes);
        {
            let mut space = Space::new(Some(&budget), 0, None).unwrap();
            let mut meter = Meter::new(&cfg);
            let ok = meter.skip_vertex(
                (TermId(2), TermId(9)),
                TermId(3),
                TermId(1),
                true,
                &mut space,
            );
            assert_eq!(ok.is_some(), bytes == first);
            assert!(space.peak() <= bytes);
        }
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn live_rows_reduce_probe_headroom_before_both_openings_and_are_charged_once() {
    use std::sync::atomic::{AtomicUsize, Ordering};

    // Observe probe admission without changing the process-wide frame policy.
    // The default frame_probe also calls probe on this snapshot.
    const EXTRA: u64 = 256;
    struct Observer<'a> {
        graph: Triples,
        budget: &'a MemoryBudget,
        input: u64,
        fits: bool,
        opened: AtomicUsize,
    }
    impl Dictionary for Observer<'_> {
        fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> { unreachable!() }
        fn resolve(&self, _: TermId) -> Result<Term, StorageError> { unreachable!() }
        fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { unreachable!() }
    }
    impl Snapshot for Observer<'_> {
        fn count(&self, _: Perm, _: &[TermId]) -> Result<u64, StorageError> { unreachable!() }
        fn seek(&self, _: Perm, _: &[TermId], _: TermId) -> Result<Option<TermId>, StorageError> { unreachable!() }
        fn scan<'a>(&'a self, _: Perm, _: &[TermId]) -> Box<dyn Iterator<Item = Result<crate::model::TripleBatch, StorageError>> + 'a> {
            unreachable!()
        }
        fn probe(&self, perm: Perm) -> Box<dyn crate::storage::Probe + '_> {
            self.opened.fetch_add(1, Ordering::Relaxed);
            assert_eq!(self.budget.used(), self.input);
            assert_eq!(self.budget.try_charge(EXTRA).is_ok(), self.fits);
            self.graph.probe(perm)
        }
    }

    let cfg = options(Mode::Partial { reverse: false });
    // An empty bag with spare capacity isolates the input charge from
    // allocations for verdicts, queue entries and the acceptance mask.
    let mut rows = Vec::<Row>::with_capacity(8);
    let input = (rows.capacity() * size_of::<Row>()) as u64;
    for limit in [input - 1, input, input + EXTRA - 1, input + EXTRA] {
        let budget = MemoryBudget::new(limit);
        let graph = Observer {
            graph: Triples::new(&[]), budget: &budget, input,
            fits: limit >= input + EXTRA, opened: AtomicUsize::new(0),
        };
        let batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), input, None);
        assert_eq!(graph.opened.load(Ordering::Relaxed), if limit < input { 0 } else { 2 });
        assert_eq!(batch.is_some_and(|b| b.replay(&mut rows, (0, 1))), limit >= input);
        assert_eq!(budget.used(), 0);
    }
}
