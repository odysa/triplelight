//! Fixed observations independently replayed by the weighted prefix oracle.
use super::*;
use super::protocol::{Race, Ratio};

fn check(
    price: Ratio, meeting: bool, arcs: &[[u64;2]], roots: &[u64], answers: &[bool],
    counts: [u64;7], postings: [u64;3],
) {
    for reverse in [false,true] {
        for inverse in [false,true] {
            let edges: Vec<_> = arcs.iter().map(|&[a,b]| {
                if reverse == inverse { [a,8,b] } else { [b,8,a] }
            }).collect();
            let graph = Triples::new(&edges);
            let schedule = Race::Composite { price, meeting };
            let mut cfg = options(Mode::Rolling { reverse, schedule });
            cfg.trace = Some(Default::default());
            let mut batch = Crj::new(&graph, link(inverse,false), &cfg, None, 0, None).unwrap();
            let mut rows = Vec::new();
            let mut expected = Vec::new();
            for (j,i) in (0..roots.len()).chain([0,roots.len()-1]).enumerate() {
                let x = roots[i];
                let (a,b) = if reverse { (999,x) } else { (x,999) };
                let row = vec![TermId(a),TermId(b),TermId(j as u64+1)];
                if answers[i] { expected.push(row.clone()); }
                rows.push(row);
            }
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, expected);
            assert_eq!(batch.meter.composite_counts(), counts);
            assert_eq!(batch.meter.posting_counts(), postings);
            let [h,f,_,r,_,waive,_] = counts;
            let (events,rounds,_,_) = batch.meter.work();
            assert_eq!((events,rounds), (f+r,f+waive));
            let prefix = format!(r#"{{"v":76,"composite_h":{h},"skips":["#);
            assert!(batch.meter.ceiling_header().starts_with(prefix.as_bytes()));
        }
    }
}

#[test]
fn composite_floor() {
    check(
        Ratio::Double, false, &[
            [1,20],[2,20],[10,20],[11,20],[20,21],[21,999],
        ],
        &[10, 11], &[true, true],
        [2, 8, 7, 8, 1, 1, 0], [5, 5, 4],
    );
}

#[test]
fn composite_ceil() {
    check(
        Ratio::Equal, false, &[
            [1,20],[2,20],[3,20],[4,20],[5,20],[6,20],[7,20],
            [8,20],[9,20],[10,20],[11,20],[20,21],[21,999],
        ],
        &[10, 11], &[true, true],
        [2, 10, 7, 8, 0, 0, 0], [6, 6, 4],
    );
}

#[test]
fn composite_meet() {
    check(
        Ratio::Double, true, &[
            [1,999],[2,999],[3,999],[4,999],[5,999],[6,999],[7,999],
            [10,20],[11,20],[20,21],[21,999],
        ],
        &[10, 11], &[true, true],
        [2, 8, 7, 8, 1, 1, 0], [5, 5, 4],
    );
}

#[test]
fn composite_root() {
    check(
        Ratio::Quarter, true, &[
            [1,999],[2,999],[3,999],[4,999],[5,999],[6,999],[7,999],
            [10,20],[11,20],[12,999],[20,21],[21,999],
        ],
        &[10, 11, 12], &[true, true, true],
        [2, 10, 7, 8, 1, 1, 2], [6, 6, 4],
    );
}

#[test]
fn composite_start() {
    check(
        Ratio::Quarter, true, &[
            [1,999],[2,999],[3,999],[4,999],[10,20],[10,50],[11,20],
            [11,40],[11,60],[12,20],[12,40],[20,200],[50,999],[51,999],
            [52,999],[53,999],[54,999],[60,999],[100,999],[101,999],[102,999],
            [103,999],[104,999],[105,999],[106,999],[107,999],[108,999],[109,999],
            [110,999],[111,999],[112,999],[113,999],[114,999],[115,999],[116,999],
            [117,999],[118,999],[119,999],[120,999],[121,999],[122,999],[123,999],
            [124,999],[125,999],[126,999],[127,999],[128,999],[129,999],[130,999],
            [200,999],
        ],
        &[10, 11, 12], &[true, true, true],
        [3, 18, 14, 14, 5, 1, 4], [8, 8, 6],
    );
}

#[test]
fn composite_interior() {
    check(
        Ratio::Quarter, true, &[
            [1,999],[2,999],[3,999],[10,20],[10,50],[11,20],[11,60],
            [12,20],[20,200],[20,210],[50,999],[51,999],[52,999],[53,999],
            [60,999],[100,999],[101,999],[102,999],[103,999],[104,999],[105,999],
            [106,999],[107,999],[108,999],[109,999],[110,999],[111,999],[112,999],
            [113,999],[114,999],[115,999],[116,999],[117,999],[118,999],[119,999],
            [120,999],[121,999],[122,999],[123,999],[124,999],[125,999],[126,999],
            [127,999],[128,999],[129,999],[130,999],[200,999],
        ],
        &[10, 11, 12], &[true, true, true],
        [3, 14, 12, 12, 5, 1, 2], [7, 7, 6],
    );
}

#[test]
fn composite_skip() {
    check(
        Ratio::Equal, true, &[
            [1,2],[3,2],[3,50],[10,999],[11,999],[12,999],[13,999],
            [14,999],[15,999],[16,999],[17,999],[18,999],[19,999],[20,999],
            [21,999],[22,999],[23,999],[24,999],[25,999],[26,999],[27,999],
            [28,999],[29,999],[30,999],[31,999],[32,999],[33,999],[34,999],
            [35,999],[36,999],[37,999],[38,999],[39,999],[40,999],[50,999],
        ],
        &[1, 2, 3, 10], &[false, false, true, true],
        [2, 7, 7, 7, 0, 0, 0], [4, 4, 4],
    );
}

#[test]
fn composite_max() {
    check(
        Ratio::Equal, true, &[
            [1,200],[2,200],[3,999],[4,999],[5,999],[6,999],[7,999],
            [8,999],[9,999],[10,999],[11,999],[12,999],[13,999],[14,999],
            [15,999],[200,18446744073709551615],[18446744073709551615,999],
        ],
        &[1, 2], &[true, true],
        [2, 10, 7, 8, 0, 0, 0], [6, 6, 4],
    );
}

#[test]
fn composite_drain() {
    check(
        Ratio::Quarter, false, &[
            [1,999],[2,999],[10,20],[10,21],[11,20],[11,22],[21,999],
        ],
        &[10, 11, 21], &[true, false, true],
        [2, 9, 8, 9, 1, 1, 1], [5, 5, 4],
    );
}

#[test]
fn composite_resume() {
    check(
        Ratio::Quarter, true, &[
            [1,999],[2,999],[3,999],[4,999],[5,999],[6,999],[7,999],
            [10,20],[11,20],[12,999],[13,200],[20,21],[21,999],[200,999],
        ],
        &[10, 11, 12, 13], &[true, true, true, true],
        [3, 12, 9, 10, 3, 2, 3], [7, 7, 5],
    );
}

#[test]
fn composite_cycle() {
    check(
        Ratio::Equal, true, &[
            [10,20],[11,12],[20,999],[30,999],[999,30],
        ],
        &[999, 10, 11, 12], &[true, true, false, false],
        [3, 6, 6, 6, 0, 0, 0], [4, 4, 4],
    );
}
