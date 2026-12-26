//! Compare the local posting policy to the exact v14 clock on the
//! same paid cells, including the input's duplicate positions.
use super::*;
use super::protocol::Race;

fn bag(reverse: bool, roots: &[u64], goal: u64) -> Vec<Row> {
    roots.iter().enumerate().map(|(i, &x)| {
        let (s,t) = if reverse { (goal,x) } else { (x,goal) };
        vec![TermId(s),TermId(t),TermId(i as u64 + 1)]
    }).collect()
}

#[test]
fn posting_extension_after_an_early_meeting_uses_the_old_predecessor() {
    let mut edges = vec![[1,8,5],[1,8,50],[2,8,5],[2,8,80]];
    edges.extend((30..=33).map(|y| [5,8,y]));
    edges.extend((10..=13).chain([50]).chain(51..=70).chain([80]).map(|x| [x,8,100]));
    // The fifth opposite delivery reaches an earlier arrival, 50,
    // while F is paying 5 -> 31. Its last paid predecessor is 30.
    // The second root repeats two cells then extends 5's prefix.
    for reverse in [false,true] {
        let input = bag(reverse, &[1,2,1], 100);
        for inverse in [false,true] {
            let physical: Vec<_> = edges.iter().map(|&[x,p,y]| {
                if reverse == inverse { [x,p,y] } else { [y,p,x] }
            }).collect();
            let graph = Triples::new(&physical);
            for schedule in [Race::OnlineMeeting, Race::PostingMeeting] {
                let local = schedule == Race::PostingMeeting;
                let cfg = options(Mode::Rolling { reverse, schedule });
                let mut batch = Crj::new(&graph, link(inverse,false), &cfg, None, 0, None).unwrap();
                let mut rows = input.clone();
                assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
                assert_eq!(rows, input);
                assert_eq!(batch.meter.work(), (27,14,27,24));
                assert_eq!(batch.meter.ceiling_counts(), [2,14,12,13,0,1,0]);
                assert_eq!(batch.meter.watermark_counts(), (4,96,2,12));
                assert_eq!(batch.meter.posting_counts(), if local { [5,5,5] } else { [0;3] });
                if local && !reverse && !inverse {
                    replay_boundary(&graph, &cfg, inverse, &input, &input, batch.space.peak());
                }
            }
        }
    }
}

#[test]
fn posting_direct_stop_and_synthetic_end_are_each_committed_once() {
    for (mut edges, goal, seeks, visits) in [
        (vec![[1,8,20],[2,8,20],[20,8,30],[20,8,31],[20,8,100],[20,8,150]], 100,18,[4,4,3]),
        (vec![[1,8,200],[2,8,200],[200,8,u64::MAX],[u64::MAX,8,900]], 900,16,[6,6,4]),
    ] {
        edges.extend((3..=15).map(|x| [x,8,goal]));
        let graph = Triples::new(&edges);
        for reverse in [false,true] {
            let mut cfg = options(Mode::Rolling { reverse, schedule: Race::PostingMeeting });
            cfg.trace = Some(Default::default());
            let mut batch = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
            let mut rows = bag(reverse, &[1,2], goal);
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, bag(reverse, &[1,2], goal));
            assert_eq!(batch.meter.ceiling_counts(), [2,10,7,8,0,1,0]);
            assert_eq!(batch.meter.posting_counts(), visits);
            assert_eq!(batch.meter.work().2, seeks);
            let prefix = r#"{"v":15,"online_m":2,"skips":[],"#;
            assert_eq!(batch.meter.ceiling_header(), prefix.as_bytes());
        }
    }
}

#[test]
fn posting_free_skips_open_nothing_and_opposite_exhaustion_closes_early() {
    for reverse in [false,true] {
        let cfg = options(Mode::Rolling { reverse, schedule: Race::PostingMeeting });
        let mut edges = vec![[1,8,2],[3,8,2],[3,8,50],[50,8,100]];
        edges.extend((10..=40).map(|x| [x,8,100]));
        let graph = Triples::new(&edges);
        let mut batch = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
        let mut rows = bag(reverse, &[1,2,3,10,1], 100);
        let expected = [rows[2].clone(),rows[3].clone()];
        assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
        assert_eq!(rows, expected);
        assert_eq!(batch.meter.ceiling_counts(), [2,7,7,7,0,0,0]);
        assert_eq!(batch.meter.partial_counts(), [1,2,1,1,1]);
        assert_eq!(batch.meter.posting_counts(), [4,4,4]);

        let graph = Triples::new(&[[1,8,20],[20,8,30],[20,8,31],[20,8,32],[20,8,33],[3,8,100],[4,8,100]]);
        let mut batch = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
        let mut rows = bag(reverse, &[1,2], 100);
        assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
        assert!(rows.is_empty());
        assert_eq!(batch.meter.ceiling_counts(), [1,5,5,5,0,0,0]);
        assert_eq!(batch.meter.posting_counts(), [2,2,2]);
        assert_eq!(batch.meter.union_counts(), (0,0,0,0));
    }
}
