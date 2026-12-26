//! Independent closed-form fixture with all four funding classifications.
use super::protocol::Race;
use super::*;

fn control(reverse: bool, meeting: bool) -> Config {
    options(Mode::Rolling {
        reverse,
        schedule: Race::Balance { meeting },
    })
}

#[test]
fn repeated_prefix_can_pay_and_a_new_prefix_can_stay_idle() {
    let mut edges: Vec<_> = (1..=4).map(|x| [x, 8, 200]).collect();
    edges.extend((201..=210).map(|y| [200, 8, y]));
    edges.push([200, 8, 900]);
    edges.extend((20..=70).map(|x| [x, 8, 900]));
    for reverse in [false, true] {
        let rows: Vec<_> = [1, 2, 1, 3, 4, 3]
            .into_iter()
            .enumerate()
            .map(|(i, x)| {
                let (s, t) = if reverse { (900, x) } else { (x, 900) };
                vec![TermId(s), TermId(t), TermId(i as u64 + 1)]
            })
            .collect();
        for inverse in [false, true] {
            let oriented: Vec<_> = edges
                .iter()
                .map(|&[s, p, t]| {
                    if reverse == inverse {
                        [s, p, t]
                    } else {
                        [t, p, s]
                    }
                })
                .collect();
            let graph = Triples::new(&oriented);
            for meeting in [false, true] {
                let cfg = control(reverse, meeting);
                let mut batch =
                    Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                let mut got = rows.clone();
                assert_eq!(batch.filter(&mut got, (0, 1)), Some(()));
                assert_eq!(got, rows);
                // U = 4 root edges + 4 ends + 11 hub edges. Four roots
                // pay 13 each. R grows on eight repeats and idles on one
                // fresh key. No useful opposite discovery before R=52.
                assert_eq!(batch.meter.balance_counts(), [4, 2, 52, 19, 26, 1, 8]);
                assert_eq!(batch.meter.work(), (78, 52, 78, 74));
                let (entries, _, hits, misses) = batch.meter.watermark_counts();
                assert_eq!((entries, hits, misses), (5, 33, 19));
                if !reverse && !inverse && !meeting {
                    replay_boundary(&graph, &cfg, inverse, &rows, &rows, batch.space.peak());
                }
            }
        }
    }
}

#[test]
fn census_precedes_skips_and_excludes_only_trivial_pairs() {
    let graph = Triples::new(&[[1, 8, 9], [9, 8, 9]]);
    let cfg = control(false, true);
    let input: Vec<_> = [1, 9, 9, 1].map(|x| vec![TermId(x), TermId(9)]).into();
    for (walk, expected) in [
        (link(false, false), [2, 2, 2, 2, 2, 0, 0]),
        (link(false, true), [1, 1, 1, 1, 1, 0, 0]),
        (
            Walk {
                predicate: None,
                ..link(false, false)
            },
            [0, 1, 0, 0, 0, 0, 0],
        ),
    ] {
        let active = walk.predicate.is_some();
        let mut rows = input.clone();
        let mut batch = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
        assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
        assert_eq!(batch.meter.balance_counts(), expected);
        if active {
            assert_eq!(rows, input)
        } else {
            assert!(rows.is_empty())
        }
    }

    // R exhausts on event one. All four nontrivial demands still count.
    let graph = Triples::new(&[[1, 8, 2], [2, 8, 1]]);
    let mut rows: Vec<_> = (1..=4).map(|x| vec![TermId(x), TermId(9)]).collect();
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    assert_eq!(batch.filter(&mut rows, (0, 1)), Some(()));
    assert!(rows.is_empty());
    assert_eq!(batch.meter.balance_counts(), [4, 2, 1, 1, 1, 0, 0]);
    assert_eq!(batch.meter.union_counts(), (0, 0, 0, 0));
}

#[test]
fn reject_online_or_mixed_goals_without_any_delivery() {
    let graph = Triples::new(&[[1, 8, 9], [2, 8, 10]]);
    let cfg = control(false, false);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    assert_eq!(batch.test(TermId(1), TermId(9)), None);
    let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
    let mut rows = vec![vec![TermId(1), TermId(9)], vec![TermId(2), TermId(10)]];
    let input = rows.clone();
    assert_eq!(batch.filter(&mut rows, (0, 1)), None);
    assert_eq!(rows, input);
    assert_eq!(batch.meter.work(), (0, 0, 0, 0));
}
