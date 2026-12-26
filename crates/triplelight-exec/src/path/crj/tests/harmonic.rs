//! Counts are logical selected vs opposite, independent of physical direction.
use super::*;
use super::protocol::Race;

fn config_for(reverse: bool, meeting: bool) -> Config {
    options(Mode::Rolling { reverse, schedule: Race::Harmonic { meeting } })
}

fn demand(reverse: bool, root: u64) -> Pair {
    if reverse { (TermId(200), TermId(root)) } else { (TermId(root), TermId(200)) }
}

#[test]
fn a_tied_repeat_is_single_and_the_next_repeat_is_paired() {
    let mut edges = vec![[1, 8, 100], [2, 8, 100], [3, 8, 100], [100, 8, 200]];
    edges.extend((10..30).map(|v| [v, 8, 200]));
    for reverse in [false, true] {
        for inverse in [false, true] {
            let oriented: Vec<_> = edges.iter().map(|&[x, p, y]| {
                if reverse == inverse { [x, p, y] } else { [y, p, x] }
            }).collect();
            let graph = Triples::new(&oriented);
            for meeting in [false, true] {
                let cfg = config_for(reverse, meeting);
                let mut batch = Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                for (root, counts) in [
                    (1, [3, 3, 3, 0, 0]),
                    (2, [6, 5, 5, 0, 0]),
                    (3, [9, 7, 8, 0, 1]),
                    (2, [9, 7, 8, 0, 1]),
                ] {
                    let (x, y) = demand(reverse, root);
                    assert_eq!(batch.test(x, y), Some(true));
                    assert_eq!(batch.meter.harmonic_counts(), counts);
                    let [f, u, r, idle, paid] = counts;
                    let (events, rounds, _, _) = batch.meter.work();
                    assert_eq!((events, rounds), (f + r, f));
                    assert_eq!(r, u - idle + paid);
                }
                assert_eq!(batch.meter.work(), (17, 9, 17, 14));
                let (vertices, bytes, hits, misses) = batch.meter.watermark_counts();
                assert_eq!((vertices, hits, misses), (4, 2, 7));
                assert!(bytes > 0 && bytes <= batch.space.peak());
            }
        }
    }
}

#[test]
fn meeting_can_end_the_same_prefix_before_the_unfunded_repeat() {
    let mut edges = vec![[1, 8, 100], [2, 8, 100], [100, 8, 200]];
    edges.extend((10..14).map(|v| [v, 8, 200]));
    let graph = Triples::new(&edges);
    for reverse in [false, true] {
        for meeting in [false, true] {
            let cfg = config_for(reverse, meeting);
            let mut batch = Crj::new(&graph, link(reverse, false), &cfg, None, 0, None).unwrap();
            for root in [1, 2] {
                let (x, y) = demand(reverse, root);
                assert_eq!(batch.test(x, y), Some(true));
            }
            let f = if meeting { 5 } else { 6 };
            assert_eq!(batch.meter.harmonic_counts(), [f, 5, 5, 0, 0]);
            assert_eq!(batch.meter.work().0, f + 5);
        }
    }
}

#[test]
fn free_skips_and_duplicate_rows_never_drive_the_clock() {
    let mut edges = vec![[1, 8, 2], [3, 8, 2], [50, 8, 9]];
    edges.extend((10..30).map(|v| [v, 8, 9]));
    let graph = Triples::new(&edges);
    let input: Vec<Row> = [1, 3, 2, 50, 1, 50].into_iter().enumerate()
        .map(|(i, s)| vec![TermId(s), TermId(9), TermId(i as u64 + 1)]).collect();
    let expected = vec![input[3].clone(), input[5].clone()];
    let cfg = config_for(false, true);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    let mut rows = input.clone();
    assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
    assert_eq!(rows, expected);
    assert_eq!(batch.meter.harmonic_counts(), [6, 6, 6, 0, 0]);
    assert_eq!(batch.meter.partial_counts(), [2, 2, 0, 0, 2]);
    assert_eq!(batch.meter.work(), (12, 6, 12, 9));
    replay_boundary(&graph, &cfg, false, &input, &expected, batch.space.peak());
}

#[test]
fn opposite_only_exhaustion_stops_without_a_publication_or_correction() {
    let graph = Triples::new(&[[1, 8, 2]]);
    let cfg = config_for(false, false);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    for root in [1, 2] {
        assert_eq!(batch.test(TermId(root), TermId(9)), Some(false));
        assert_eq!(batch.meter.harmonic_counts(), [1, 1, 1, 0, 0]);
        assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
    }
    assert_eq!(batch.test(TermId(1), TermId(2)), None);
}
