//! Meeting-only clock. Tests use normalized selected-side edges and
//! materialized input bags, including repeated first occurrences.
use super::*;
use super::protocol::Race;

fn control(reverse: bool) -> Config {
    options(Mode::Rolling { reverse, schedule: Race::CeilingMeeting })
}

fn bag(reverse: bool, roots: &[u64], goal: u64) -> Vec<Row> {
    roots.iter().enumerate().map(|(i, &x)| {
        let (s,t) = if reverse { (goal,x) } else { (x,goal) };
        vec![TermId(s),TermId(t),TermId(i as u64 + 1)]
    }).collect()
}

#[test]
fn ceiling_scc_caps_opposite_at_nine_and_preserves_duplicates() {
    let mut edges = vec![[1,8,1],[1,8,2],[1,8,60],[2,8,1],[60,8,100]];
    edges.extend((10..=19).map(|x| [x,8,100]));
    for reverse in [false,true] {
        let rows = bag(reverse, &[1,2,1], 100);
        for inverse in [false,true] {
            let physical: Vec<_> = edges.iter().map(|&[x,p,y]| {
                if reverse == inverse { [x,p,y] } else { [y,p,x] }
            }).collect();
            let graph = Triples::new(&physical);
            let cfg = control(reverse);
            let mut batch = Crj::new(&graph, link(inverse,false), &cfg, None, 0, None).unwrap();
            let mut got = rows.clone();
            assert_eq!(batch.filter(&mut got, (0,1)), Some(()));
            assert_eq!(got, rows);
            // Seven keys per root, all repeated on the second root. The
            // ninth R event is allowed. The tenth would cost 100 > 2*49.
            assert_eq!(batch.meter.ceiling_counts(), [2,14,7,9,0,2,2]);
            assert_eq!(batch.meter.watermark_counts(), (3,96,7,7));
            assert_eq!(batch.meter.work(), (23,14,23,19));
            assert_eq!(batch.meter.union_counts(), (0,0,0,0));
            assert_eq!(batch.arrivals(TermId(1), reverse).next(), None);
            if !reverse && !inverse {
                replay_boundary(&graph, &cfg, inverse, &rows, &rows, batch.space.peak());
            }

            let mut traced = control(reverse);
            traced.trace = Some(Default::default());
            let mut run = Crj::new(&graph, link(inverse,false), &traced, None, 0, None).unwrap();
            let mut got = rows.clone();
            assert_eq!(run.filter(&mut got, (0,1)), Some(()));
            assert_eq!(got, rows);
            let prefix = r#"{"v":13,"ceiling_m":2,"skips":[],"#;
            assert_eq!(run.meter.ceiling_header(), prefix.as_bytes());
        }
    }
}

#[test]
fn ceiling_requires_real_arrivals_and_counts_before_any_free_skip() {
    for reverse in [false,true] {
        let cfg = control(reverse);
        // The two positive-length arrivals at 60 certify a return to 1.
        let graph = Triples::new(&[[1,8,60],[60,8,1]]);
        for zero in [false,true] {
            let mut batch = Crj::new(&graph, link(reverse,zero), &cfg, None, 0, None).unwrap();
            let mut rows = bag(reverse, &[1,1], 1);
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, bag(reverse, &[1,1], 1));
            let n = u64::from(!zero);
            assert_eq!(batch.meter.ceiling_counts(), [n,n,n,n,0,0,0]);
            assert_eq!(batch.meter.work().0, 2*n);
        }
        let graph = Triples::new(&[[1,8,60]]);
        let mut run = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
        let mut rows = bag(reverse, &[1], 1);
        assert_eq!(run.filter(&mut rows, (0,1)), Some(()));
        assert!(rows.is_empty());
        assert_eq!(run.meter.union_counts(), (0,0,0,0));

        let mut edges = vec![[1,8,2],[2,8,1],[3,8,2],[3,8,4],[4,8,100]];
        edges.extend((10..=25).map(|x| [x,8,100]));
        let graph = Triples::new(&edges);
        let mut run = Crj::new(&graph, link(reverse,false), &cfg, None, 0, None).unwrap();
        let mut rows = bag(reverse, &[1,2,3,1], 100);
        let expected = vec![rows[2].clone()];
        assert_eq!(run.filter(&mut rows, (0,1)), Some(()));
        assert_eq!(rows, expected);
        assert_eq!(run.meter.ceiling_counts(), [3,6,6,6,0,0,0]);
        assert_eq!(run.meter.union_counts().0, 2);
        assert_eq!(run.meter.partial_counts()[1], 1);
    }
}

#[test]
fn ceiling_declines_streaming_and_mixed_goals_without_deliveries() {
    let cfg = control(false);
    let graph = Triples::new(&[[1,8,100],[2,8,101]]);
    let mut run = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
    assert_eq!(run.test(TermId(1),TermId(100)), None);
    assert_eq!(run.meter.work(), (0,0,0,0));
    let mut run = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
    let mut rows = vec![vec![TermId(1),TermId(100)],vec![TermId(2),TermId(101)]];
    let original = rows.clone();
    assert_eq!(run.filter(&mut rows, (0,1)), None);
    assert_eq!(rows, original);
    assert_eq!(run.meter.work(), (0,0,0,0));

    let absent = Walk { predicate: None, ..link(false,false) };
    let mut run = Crj::new(&graph, absent, &cfg, None, 0, None).unwrap();
    let mut rows = bag(false, &[1,2,2], 100);
    assert_eq!(run.filter(&mut rows, (0,1)), Some(()));
    assert!(rows.is_empty());
    assert_eq!(run.meter.ceiling_counts(), [0; 7]);
}
