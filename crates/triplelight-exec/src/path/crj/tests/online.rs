//! The v14 price counts only roots that receive a selected delivery.
use super::*;
use super::protocol::Race;

fn config_for(reverse: bool, schedule: Race) -> Config {
    options(Mode::Rolling { reverse, schedule })
}

fn pair(reverse: bool, root: u64) -> Pair {
    if reverse { (TermId(100),TermId(root)) } else { (TermId(root),TermId(100)) }
}

fn bag(reverse: bool, roots: &[u64]) -> Vec<Row> {
    roots.iter().enumerate().map(|(i, &x)| {
        let (s,t) = pair(reverse, x);
        vec![s,t,TermId(i as u64 + 1)]
    }).collect()
}

#[test]
fn online_counts_two_paying_roots_from_three_distinct_demands() {
    let mut edges = vec![[1,8,1],[1,8,2],[1,8,60],[2,8,1],[60,8,100]];
    edges.extend((10..=19).map(|x| [x,8,100]));
    for reverse in [false,true] {
        let rows = bag(reverse, &[1,2,10,2]);
        for inverse in [false,true] {
            let physical: Vec<_> = edges.iter().map(|&[x,p,y]| {
                if reverse == inverse { [x,p,y] } else { [y,p,x] }
            }).collect();
            let graph = Triples::new(&physical);
            for (schedule, expected) in [
                (Race::OnlineMeeting, [2,14,7,9,0,2,2]),
                (Race::CeilingMeeting, [3,14,7,10,0,3,0]),
            ] {
                let cfg = config_for(reverse, schedule);
                let mut run = Crj::new(&graph, link(inverse,false), &cfg, None, 0, None).unwrap();
                let mut got = rows.clone();
                assert_eq!(run.filter(&mut got, (0,1)), Some(()));
                assert_eq!(got, rows);
                assert_eq!(run.meter.ceiling_counts(), expected);
                assert_eq!(run.meter.watermark_counts(), (3,96,7,7));
                let events = expected[1]+expected[3];
                assert_eq!(run.meter.work(), (events,14,events,events-4));
                if !inverse && !reverse && schedule == Race::OnlineMeeting {
                    replay_boundary(&graph, &cfg, inverse, &rows, &rows, run.space.peak());
                }
            }
            let mut cfg = config_for(reverse, Race::OnlineMeeting);
            cfg.trace = Some(Default::default());
            let mut run = Crj::new(&graph, link(inverse,false), &cfg, None, 0, None).unwrap();
            let mut got = rows.clone();
            assert_eq!(run.filter(&mut got, (0,1)), Some(()));
            let header = r#"{"v":14,"online_m":2,"skips":[],"#;
            assert_eq!(run.meter.ceiling_header(), header.as_bytes());
        }
    }
}

#[test]
fn online_uses_prospective_count_without_repricing_prior_steps() {
    // Demand 50 pays a single empty posting after the cap has already
    // blocked two bids. A later increase in m creates no catch-up burst.
    let mut edges = vec![[1,8,1],[1,8,2],[1,8,60],[2,8,1],[60,8,100],[51,8,50]];
    edges.extend((10..=19).map(|x| [x,8,100]));
    let graph = Triples::new(&edges);
    for (schedule, expected) in [
        (Race::OnlineMeeting, [3,15,8,10,0,2,2]),
        (Race::CeilingMeeting, [3,15,8,11,0,3,0]),
    ] {
        let cfg = config_for(false, schedule);
        let mut run = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
        let mut rows = bag(false, &[1,2,50]);
        assert_eq!(run.filter(&mut rows, (0,1)), Some(()));
        assert_eq!(rows, bag(false, &[1,2]));
        assert_eq!(run.meter.ceiling_counts(), expected);
    }
}

#[test]
fn online_needs_no_census_and_a_free_skip_or_prior_arrival_cannot_raise_m() {
    let mut edges = vec![[1,8,2],[2,8,1],[3,8,2],[3,8,4],[4,8,100]];
    edges.extend((10..=25).map(|x| [x,8,100]));
    let graph = Triples::new(&edges);
    for reverse in [false,true] {
        let cfg = config_for(reverse, Race::OnlineMeeting);
        let mut run = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
        for (root, answer, paid, f) in [
            (1,false,1,4), (2,false,1,4), (3,true,2,6), (1,false,2,6), (10,true,2,6),
        ] {
            let (s,t) = pair(reverse, root);
            assert_eq!(run.test(s,t), Some(answer));
            assert_eq!(run.meter.ceiling_counts(), [paid,f,f,f,0,0,0]);
        }
        assert_eq!(run.meter.partial_counts()[1], 1);
        assert_eq!(run.test(TermId(101),TermId(101)), None);
        assert_eq!(run.test(TermId(1),TermId(100)), None);
    }
}

#[test]
fn online_trivial_verdicts_and_opposite_exhaustion() {
    let graph = Triples::new(&[[1,8,60],[60,8,1]]);
    let cfg = config_for(false, Race::OnlineMeeting);
    for zero in [false,true] {
        let mut run = Crj::new(&graph, link(false,zero), &cfg, None, 0, None).unwrap();
        assert_eq!(run.test(TermId(1),TermId(1)), Some(true));
        let n = u64::from(!zero);
        assert_eq!(run.meter.ceiling_counts(), [n,n,n,n,0,0,0]);
    }
    let absent = Walk { predicate: None, ..link(false,false) };
    let mut run = Crj::new(&graph, absent, &cfg, None, 0, None).unwrap();
    assert_eq!(run.test(TermId(1),TermId(100)), Some(false));
    assert_eq!(run.meter.ceiling_counts(), [0;7]);
    let mut run = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
    let mut rows = bag(false, &[1,2,3,4]);
    assert_eq!(run.filter(&mut rows, (0,1)), Some(()));
    assert!(rows.is_empty());
    assert_eq!(run.meter.ceiling_counts(), [1,1,1,1,0,0,0]);
}
