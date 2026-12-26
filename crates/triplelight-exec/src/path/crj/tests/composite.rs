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
            let mut rebated = rows.clone();
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, expected);
            assert_eq!(batch.meter.composite_counts(), counts);
            assert_eq!(batch.meter.posting_counts(), postings);
            let [h,f,_,r,_,waive,_] = counts;
            let (events,rounds,_,_) = batch.meter.work();
            assert_eq!((events,rounds), (f+r,f+waive));
            let prefix = format!(r#"{{"v":76,"composite_h":{h},"skips":["#);
            assert!(batch.meter.ceiling_header().starts_with(prefix.as_bytes()));
            let schedule = Race::Rebate { meeting, price };
            let mut config = options(Mode::Rolling { reverse, schedule });
            config.trace = Some(Default::default());
            let mut other = Crj::new(&graph, link(inverse,false), &config, None, 0, None).unwrap();
            assert_eq!(other.filter(&mut rebated, (0,1)), Some(()));
            assert_eq!(rebated, expected);
            let [_,actual,distinct,opposite,_,_,quotes] = other.meter.composite_counts();
            assert_eq!((actual+other.meter.omitted(),distinct,opposite), (f,counts[2],r));
            assert!(quotes <= counts[6]);
            assert!(other.meter.ceiling_header().starts_with(br#"{"v":83,"#));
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

// A rebate can skip a repeated selected delivery on an opposite proof,
// but its purchased opposite prefix and every distinct key must agree.
fn compare_rebate(
    edges: &[[u64;3]], roots: &[u64], goal: u64, price: Ratio, meeting: bool, firsts: bool,
) -> (Vec<u64>,u64,u64) {
    let graph = Triples::new(edges);
    let run = |schedule| {
        let cfg = options(Mode::Rolling { reverse: false, schedule });
        let mut batch = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
        let mut pairs: Vec<_> = roots.iter().map(|&v| vec![TermId(v),TermId(goal)]).collect();
        assert_eq!(batch.filter(&mut pairs, (0,1)), Some(()));
        let selected: Vec<_> = pairs.into_iter().map(|row| row[0].0).collect();
        (selected, batch.meter.composite_counts(), batch.meter.omitted(), batch.meter.posting_counts(), batch.meter.pending())
    };
    let (original,[_,old_f,old_u,old_r,_,_,old_q],none,old_post,empty) =
        run(Race::Composite { meeting, price });
    let schedule = if firsts {
        Race::OppositeTie { meeting, price }
    } else { Race::Rebate { meeting, price } };
    let (actual,[_,f,u,r,_,_,q],omitted,post,(issued,pending)) = run(schedule);
    assert_eq!(empty, (0,0));
    if !firsts { assert_eq!((issued, pending), empty); }
    assert_eq!(none, 0);
    assert_eq!(original, actual);
    assert_eq!((f+omitted+issued,u+pending,r), (old_f,old_u,old_r));
    assert!(q <= old_q && post[0] <= old_post[0]);
    let (delivery, lookup) = price.parts();
    let savings = delivery as u64 * (issued + omitted) + lookup as u64 * pending;
    (actual, savings, old_q-q)
}

#[test]
fn rebate_holds_the_control_order_after_a_waived_repeat() {
    // Simply changing a tie to R-first without retaining the virtual
    // debit delivers a new key later and raises the bill from 55 to 56.
    let edges = [[1,8,4],[1,8,5],[3,8,5],[3,8,8],[4,8,1],[4,8,3],
        [5,8,3],[5,8,4],[5,8,8],[6,8,4],[7,8,8]];
    assert_eq!(compare_rebate(&edges, &[3,4,1,6], 8, Ratio::Equal, false, false),
               (vec![3,4,1,6],1,1));
    // This second loss persists if the blind rule only reorders START.
    let edges = [[1,8,4],[1,8,6],[3,8,6],[3,8,8],[4,8,5],[4,8,6],
        [5,8,4],[6,8,3],[7,8,3],[7,8,8],[8,8,3],[8,8,8]];
    assert_eq!(compare_rebate(&edges, &[1,4,5], 8, Ratio::Equal, false, false),
               (vec![1,4,5],1,1));
}

/// A permutation of every vertex handles every ordered root list of full length.
/// Fix the goal to the last vertex. The edge order is still the numeric order.
fn check_all<const N: usize>(orders: &[[u64; N]], firsts: bool) -> (u64, u64, u64, u64) {
    let (mut jobs, mut wins, mut savings, mut quotes) = (0, 0, 0, 0);
    for mask in 0..(1u32 << (N * N)) {
        let mut edges = Vec::new();
        let mut reachable = [[false; N]; N];
        for (i, row) in reachable.iter_mut().enumerate() {
            for (j, edge) in row.iter_mut().enumerate() {
                *edge = mask & (1 << (N * i + j)) != 0;
                if *edge { edges.push([i as u64 + 1, 8, j as u64 + 1]); }
            }
        }
        for k in 0..N {
            for i in 0..N {
                for j in 0..N {
                    reachable[i][j] |= reachable[i][k] && reachable[k][j];
                }
            }
        }
        for roots in orders {
            let expected: Vec<_> = roots.iter().copied()
                .filter(|&v| reachable[v as usize - 1][N - 1]).collect();
            for price in [Ratio::Quarter, Ratio::Equal, Ratio::Double] {
                for meeting in [false, true] {
                    let (actual, saved, fewer_quotes) =
                        compare_rebate(&edges, roots, N as u64, price, meeting, firsts);
                    assert_eq!(actual, expected, "mask={mask} roots={roots:?} meeting={meeting}");
                    jobs += 1;
                    wins += u64::from(saved > 0);
                    savings += saved;
                    quotes += fewer_quotes;
                }
            }
        }
    }
    eprintln!("native proposals firsts={firsts} jobs={jobs} wins={wins} savings={savings} fewer_quotes={quotes}");
    (jobs, wins, savings, quotes)
}

fn permutations<const N: usize>(mut args: [u64; N], at: usize, output: &mut Vec<[u64; N]>) {
    if at == N {
        output.push(args);
        return;
    }
    for i in at..N {
        args.swap(i, at);
        permutations(args, at + 1, output);
        args.swap(i, at);
    }
}

#[test]
#[ignore = "exhaust all ordered three-node demands and both native schedules"]
fn rebate_all_graphs_and_root_orders() {
    let mut orders = Vec::new();
    permutations([1, 2, 3], 0, &mut orders);
    let (jobs, wins, savings, _) = check_all(&orders, false);
    assert_eq!((jobs, wins, savings), (18_432, 39, 53));
}

#[test]
#[ignore = "slow, 9,437,184 pairs of native schedules, run in release mode"]
fn rebate_all_four_vertex_graphs() {
    let mut orders = Vec::new();
    permutations([1, 2, 3, 4], 0, &mut orders);
    let (jobs, wins, savings, _) = check_all(&orders, false);
    assert_eq!((jobs, wins, savings), (9_437_184, 80_405, 100_163));
}

#[test]
fn opposite_ties_cover_terminal_and_recovered_claims() {
    // The final edge is not known to be final until END is delivered.
    // An incoming goal proof alone can skip that selected END.
    let edges = [[1,8,3],[2,8,2],[3,8,2],[4,8,1]];
    for meet in [false, true] {
        compare_rebate(&edges, &[3,2], 3, Ratio::Equal, meet, true);
    }
    // Direct evidence can leave a classified cell pending. Another
    // pivot pays it for real, then receives a repeat waiver. R > F.
    let edges = [[1,8,1],[1,8,2],[2,8,3],[3,8,1]];
    assert_eq!(compare_rebate(&edges, &[1,3,2], 2, Ratio::Equal, false, true).1, 2);
    // Exercise both bitmap growth and a witness for the one-half limit.
    let roots: Vec<u64> = (1..=261).collect();
    let edges: Vec<_> = roots.iter().map(|&v| [v,8,300]).collect();
    for meeting in [false, true] {
        let (selected, savings, _) = compare_rebate(&edges, &roots, 300, Ratio::Quarter, meeting, true);
        assert_eq!(selected, roots);
        assert_eq!(savings, 261*5);
    }
}

#[test]
#[ignore = "all three-vertex graphs and opposite-first ties"]
fn opposite_all_graphs_and_root_orders() {
    let mut orders = Vec::new();
    permutations([1, 2, 3], 0, &mut orders);
    let (jobs, wins, savings, _) = check_all(&orders, true);
    assert_eq!((jobs, wins, savings), (18_432, 15_012, 67_940));
}

#[test]
#[ignore = "slow, 9,437,184 pairs of schedules, run in release mode"]
fn opposite_all_four_vertex_graphs() {
    let mut orders = Vec::new();
    permutations([1, 2, 3, 4], 0, &mut orders);
    let (jobs, wins, savings, _) = check_all(&orders, true);
    assert_eq!((jobs, wins, savings), (9_437_184, 7_696_776, 38_086_697));
}
