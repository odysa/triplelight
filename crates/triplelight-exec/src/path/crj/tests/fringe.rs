//! A successful negative can publish a non-closed prefix. Every retained
//! posting still excludes the same goal, across cycles and later merges.
use super::*;

#[test]
fn budget_counts_the_origin_and_consecutive_skips_but_not_a_self_return() {
    let mut edges = vec![[1, 8, 1]];
    for v in 10..=18 {
        edges.extend([[1, 8, v], [2, 8, v]]);
    }
    let graph = Triples::new(&edges);
    let cfg = options(Mode::Fringe { reverse: false });
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    let goal = TermId(99);

    // Ten postings. The nonempty return to 1 is never a second posting.
    assert_eq!(batch.test(TermId(1), goal), Some(false));
    assert_eq!(batch.meter.work(), (20, 20, 20, 10));
    assert_eq!(batch.meter.fringe_counts(), (9, 9));
    assert_eq!(batch.meter.union_counts().0, 9);

    // 18 was omitted by 1, so testing it directly pays a list end.
    assert_eq!(batch.test(TermId(18), goal), Some(false));
    assert_eq!(batch.meter.work().0, 21);
    assert_eq!(batch.meter.fringe_counts(), (10, 10));

    // Even after it has been published, 18 is the tenth posting from 2.
    // Eight consecutive skips leave it pending and it must be paid again.
    assert_eq!(batch.test(TermId(2), goal), Some(false));
    assert_eq!(batch.meter.work(), (32, 32, 32, 19));
    assert_eq!(batch.meter.fringe_counts(), (19, 19));
    assert_eq!(batch.meter.partial_counts(), [3, 8, 8, 0, 1]);
    assert_eq!(batch.meter.union_counts().0, 11);

    assert_eq!(batch.test(TermId(10), goal), Some(false));
    assert_eq!(batch.test(TermId(18), goal), Some(false)); // memoized
    assert_eq!(batch.meter.work().0, 32);
    assert_eq!(batch.meter.fringe_counts(), (20, 20));
    assert_eq!(batch.meter.union_counts().3, 1);
}

#[test]
fn nonclosed_samples_compose_preserve_first_owners_and_leave_live_branches() {
    // 17 -> 18 exits the first sample. 4 must open 18 before skipping 10.
    let mut edges = vec![
        [1, 8, 10],
        [18, 8, 10],
        [2, 8, 10],
        [2, 8, 20],
        [3, 8, 20],
        [3, 8, 30],
        [30, 8, 99],
        [4, 8, 18],
    ];
    edges.extend((10..18).map(|v| [v, 8, v + 1]));
    let graph = Triples::new(&edges);
    for reverse in [false, true] {
        let input: Vec<Row> = [1, 2, 3, 4, 10, 3, 2]
            .into_iter()
            .enumerate()
            .map(|(i, s)| {
                let (x, y) = if reverse { (99, s) } else { (s, 99) };
                vec![TermId(x), TermId(y), TermId(i as u64 + 1)]
            })
            .collect();
        let expected = vec![input[2].clone(), input[5].clone()];
        for zero in [false, true] {
            let mut cfg = options(Mode::Fringe { reverse });
            if zero {
                cfg.trace = Some(Default::default());
            }
            let mut batch = Crj::new(&graph, link(reverse, zero), &cfg, None, 0, None).unwrap();
            let mut rows = input.clone();
            assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
            assert_eq!(rows, expected);
            assert_eq!(batch.meter.work(), (32, 32, 32, 17));
            assert_eq!(batch.meter.fringe_counts(), (19, 16));
            assert_eq!(batch.meter.partial_counts(), [3, 4, 2, 1, 3]);
            let (len, bytes, composed, redundant) = batch.meter.union_counts();
            assert_eq!((len, composed, redundant), (13, 2, 1));
            assert!(bytes > 0 && bytes <= batch.space.peak());
            assert_eq!(batch.exhausted(input[1][0], input[1][1]), None);
            assert_eq!(batch.arrivals(TermId(2), reverse).next(), None);
            if !zero {
                replay_boundary(&graph, &cfg, reverse, &input, &expected, batch.space.peak());
            } else {
                let mut skips = [
                    [23, 2, 99, 10, 1, 1],
                    [27, 3, 99, 20, 2, 1],
                    [32, 4, 99, 10, 1, 0],
                    [32, 10, 99, 10, 1, 0],
                ];
                if reverse {
                    for event in &mut skips {
                        event.swap(1, 2);
                    }
                }
                assert_eq!(batch.meter.union_skips().unwrap(), &skips);
            }
            let (x, y) = if reverse { (10, 2) } else { (2, 10) };
            assert_eq!(batch.test(TermId(x), TermId(y)), None);
        }
    }
}

#[test]
fn diagonal_and_missing_step_decisions_cannot_publish() {
    let cfg = options(Mode::Fringe { reverse: false });
    let graph = Triples::new(&[[1, 8, 2]]);
    for zero in [true, false] {
        let mut batch = Crj::new(&graph, link(false, zero), &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(1)), Some(zero));
        assert_eq!(batch.meter.fringe_counts().1, 0);
        assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
    }
    let walk = Walk {
        predicate: None,
        ..link(false, true)
    };
    let mut batch = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
    assert_eq!(batch.test(TermId(1), TermId(2)), Some(false));
    assert_eq!(batch.meter.fringe_counts(), (0, 0));
}

#[test]
fn refused_merge_or_interrupted_skip_leaves_input_and_releases_memory() {
    let mode = Mode::Fringe { reverse: false };
    super::union::late_merge(mode);
    super::partial::rollback(mode);
}
