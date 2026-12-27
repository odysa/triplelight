//! Compare paid FIFO work in input order. No graph identifier is logged.
use super::*;

const EDGES: [[u64; 3]; 8] = [
    [1, 8, 3], [3, 8, 4], [4, 8, 3], [2, 8, 3],
    [2, 8, 5], [5, 8, 9], [6, 8, 3], [6, 8, 7],
];

#[test]
fn the_second_publisher_covers_an_extra_sink_in_either_direction() {
    for reverse in [false, true] {
        let input: Vec<Row> = [1, 2, 6, 3, 2, 7].into_iter().enumerate().map(|(i, s)| {
            let (x, y) = if reverse { (9, s) } else { (s, 9) };
            vec![TermId(x), TermId(y), TermId(i as u64 + 1)]
        }).collect();
        let expected = vec![input[1].clone(), input[4].clone()];
        for inverse in [false, true] {
            let graph = Triples::new(&EDGES.map(|[s,p,t]| if reverse != inverse { [t,p,s] } else { [s,p,t] }));
            for zero in [false, true] {
                let cfg = options(Mode::Union { reverse });
                let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
                assert_eq!(rows, expected);
                // In this order plain uses 25, the first publisher 15.
                // The composed proof from 6 also covers 7's empty list.
                assert_eq!(batch.meter.work(), (14, 14, 14, 8));
                assert_eq!(batch.meter.partial_counts(), [2, 4, 2, 1, 3]);
                let (len, bytes, composed, redundant) = batch.meter.union_counts();
                assert_eq!((len, composed, redundant), (5, 1, 2));
                assert!(bytes > 0 && bytes <= batch.space.peak());
                assert_eq!(batch.exhausted(input[2][0], input[2][1]), None);
                assert_eq!(batch.arrivals(TermId(6), reverse).next(), None);
                if !zero { replay_boundary(&graph, &cfg, inverse, &input, &expected, batch.space.peak()); }
            }
        }
    }
}

#[test]
fn a_final_skip_can_publish_but_positive_prefixes_and_self_misses_cannot() {
    let graph = Triples::new(&[
        [1,8,3], [3,8,4], [4,8,3], [6,8,3], [7,8,1], [7,8,6],
        [2,8,6], [2,8,7], [2,8,8], [8,8,9],
    ]);
    let mut cfg = options(Mode::Union { reverse: false });
    cfg.trace = Some(Default::default());
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    for (s, hit) in [(9,false), (1,false), (6,false), (7,false), (2,true), (8,true), (6,false), (4,false)] {
        assert_eq!(batch.test(TermId(s), TermId(9)), Some(hit));
    }
    assert_eq!(batch.meter.work(), (18, 18, 18, 11));
    assert_eq!(batch.meter.partial_counts(), [3, 6, 3, 1, 3]);
    let (len, _, composed, redundant) = batch.meter.union_counts();
    assert_eq!((len, composed, redundant), (5, 2, 1));
    // The owner of a vertex remains its first publisher. The skips
    // at round 16 still leave a winning branch at vertex 8.
    assert_eq!(batch.meter.union_skips().unwrap(), &[
        [9,6,9,3,1,0], [12,7,9,1,1,1], [12,7,9,6,6,0],
        [16,2,9,6,6,1], [16,2,9,7,7,1], [18,4,9,4,1,0],
    ]);
    // A fresh goal after pruning cannot consume a false exhaustion.
    assert_eq!(batch.test(TermId(6), TermId(3)), None);
}

#[test]
fn a_late_merge_failure_keeps_the_bag_and_invalidates_all_speculation() {
    late_merge(Mode::Union { reverse: false });
}

pub(super) fn late_merge(mode: Mode) {
    let graph = Triples::new(&EDGES);
    let cfg = options(mode);
    let budget = MemoryBudget::new(1 << 20);
    {
        let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(9)), Some(false));
        assert_eq!(batch.meter.union_counts().0, 3);
        // Room for the mask only. All search directories already have
        // spare slots, but adding the fifth certified vertex needs growth.
        let hold = budget.try_charge(budget.available() - size_of::<u64>() as u64).unwrap();
        let input = vec![vec![TermId(6), TermId(9)], vec![TermId(7), TermId(9)]];
        let mut rows = input.clone();
        assert_eq!(batch.filter(&mut rows, (0, 1)), None);
        assert_eq!(batch.meter.work().0, 10);
        assert_eq!(batch.meter.union_counts().0, 3);
        assert_eq!(rows, input);
        drop(hold);
        assert_eq!(batch.test(TermId(7), TermId(9)), None);
    }
    assert_eq!(budget.used(), 0);
}

#[test]
fn zero_and_missing_steps_cannot_contribute_evidence() {
    let cfg = options(Mode::Union { reverse: false });
    let graph = Triples::new(&[[1, 8, 2]]);
    for goal in [1, 3] {
        let walk = Walk { predicate: None, ..link(false, true) };
        let mut batch = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(goal), TermId(goal)), Some(goal == 1));
        assert_eq!(batch.test(TermId(2), TermId(goal)), Some(false));
        assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
        assert_eq!(batch.meter.work(), (0, 0, 0, 0));
    }
}
