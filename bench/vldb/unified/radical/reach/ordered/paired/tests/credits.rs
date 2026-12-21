//! Paid prefix optimum by independent exhaustive enumeration of left
//! coordinates, then the least feasible right prefix on each column.
use super::*;
use crate::radical::reach::ordered::steps::Stream;

struct Prefix {
    depth: Option<usize>,
    seen: BTreeMap<usize, usize>,
    cost: u64,
}
impl Prefix {
    fn decisive(&self, other: &Self) -> bool {
        let (Some(f), Some(r)) = (self.depth, other.depth) else {
            return true;
        };
        self.seen
            .iter()
            .any(|(head, d)| other.seen.get(head).is_some_and(|t| d + t <= f + r + 1))
    }
}

fn replay(graph: &Graph, seeds: &[usize], reverse: bool, plan: Policy) -> Vec<Prefix> {
    let mut seen = seeds.iter().map(|&h| (h, 0)).collect::<BTreeMap<_, _>>();
    let mut heads = VecDeque::from(seeds.to_vec());
    let mut paid = Work::default();
    let mut scan = Stream::default();
    let mut reader = graph.reader(reverse, &mut Budget::new(LIMIT)).unwrap();
    let mut out: Vec<Prefix> = Vec::new();
    let mut work = Exploration::default();
    loop {
        // Discard a costlier repeat of an identical certificate state.
        let depth = heads.front().map(|h| seen[h]);
        if out
            .last()
            .is_none_or(|p| p.depth != depth || p.seen != seen)
        {
            out.push(Prefix {
                depth,
                seen: seen.clone(),
                cost: paid.read_bytes,
            });
        }
        let Some(&head) = heads.front() else {
            return out;
        };
        let depth = seen[&head];
        let mut emit = |h, _| {
            if let std::collections::btree_map::Entry::Vacant(e) = seen.entry(h) {
                e.insert(depth + 1);
                heads.push_back(h);
            }
            true
        };
        if plan == Policy::Funded {
            if let Some((id, via)) = reader.poll(head, reader.price(), &mut work, &mut paid) {
                emit(id, via);
            }
        } else if plan == Policy::Sliced {
            if let Some((id, via)) = graph.step(&mut scan, head, reverse, &mut work, &mut paid) {
                emit(id, via);
            }
        } else {
            graph.expand(head, reverse, &mut emit, &mut work, &mut paid);
        }
        if scan.idle() && reader.idle() {
            heads.pop_front();
        }
    }
}

fn optimum(db: &Relation, plan: Policy) -> u64 {
    let mut payment = Work::default();
    let terms = db.predicate_terms(P, &mut payment);
    let graph = Graph::new(db, terms.clone());
    let axes = [false, true].map(|reverse| {
        let mut groups = Vec::new();
        for id in 0..3 {
            let mut seeds = Vec::new();
            let mut emit = |g| {
                seeds.push(g);
                true
            };
            if reverse {
                db.object_signature(P, id, &mut emit, &mut payment);
            } else {
                db.source_signature(&terms, id, &mut emit, &mut payment);
            }
            seeds.sort_unstable();
            groups.push(seeds);
        }
        groups.dedup();
        groups
            .into_iter()
            .map(|g| replay(&graph, &g, reverse, plan))
            .collect::<Vec<_>>()
    });
    let [rows, columns] = axes;
    let mut best = rows.iter().map(|r| r.last().unwrap().cost).sum();
    let need = rows
        .iter()
        .map(|states| {
            states
                .iter()
                .map(|state| {
                    let costs = columns
                        .iter()
                        .map(|opposite| {
                            let i = opposite.partition_point(|p| !state.decisive(p));
                            opposite[i].cost
                        })
                        .collect::<Vec<_>>();
                    (state.cost, costs)
                })
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();
    fn choose(slots: &[Vec<(u64, Vec<u64>)>], price: u64, target: &[u64], best: &mut u64) {
        if price + target.iter().sum::<u64>() >= *best {
            return;
        }
        if let Some((next, tail)) = slots.split_first() {
            for (extra, minima) in next {
                let required = target
                    .iter()
                    .zip(minima)
                    .map(|(&a, &b)| a.max(b))
                    .collect::<Vec<_>>();
                choose(tail, price + extra, &required, best);
            }
        } else {
            *best = price + target.iter().sum::<u64>();
        }
    }
    choose(&need, 0, &vec![0; columns.len()], &mut best);
    best
}

fn paid(s: &Stats) -> u64 {
    let sum = s.expansion_bytes.iter().sum::<u64>();
    let residual = s.residual.iter().sum::<u64>();
    assert_eq!(
        sum + s.pending.iter().sum::<u64>(),
        2 * s.service + residual
    );
    for dir in [0, 1] {
        assert_eq!(
            s.expansion_bytes[dir] + s.pending[dir],
            s.service + s.residual[dir]
        );
        if s.funded {
            assert_eq!(residual, 0);
            assert!(s.maximum[dir] <= 24);
            assert!(s.pending[dir] <= 24 * s.classes[dir] as u64);
        } else {
            assert_eq!(s.pending[dir], 0);
        }
        assert!(s.residual[dir] <= s.allowance[dir]);
        assert!(s.maximum[dir] <= s.allowance[dir]);
        assert!(s.allowance[dir] <= s.classes[dir] as u64 * s.maximum[dir]);
        assert!(s.allowance[dir] <= s.expansion_bytes[dir]);
        assert!(s.completed[dir] <= s.expanded[dir]);
        assert!(s.expanded[dir] - s.completed[dir] <= s.classes[dir] as u64);
        if s.sliced {
            assert!(s.maximum[dir] <= 3168);
        }
    }
    sum
}

#[test]
fn credit_inequality_and_packed_prefix_minima_on_all_small_graphs() {
    let bag = [(0, 5), (1, 3), (0, 11), (2, 7)];
    let mut aggregate = [[0u64; 7]; 3];
    let mut excess = [0; 3];
    let mut largest = [0; 3];
    for mask in 0..512 {
        let mut rows = vec![[0, 1, 2], [1, 3, 1], [2, 2, 0]];
        rows.extend(
            (0..9)
                .filter(|i| mask & (1 << i) != 0)
                .map(|i| [i / 3, P, i % 3]),
        );
        rows.sort_unstable();
        let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        let mut previous = u64::MAX;
        for (i, plan) in [Policy::Credit, Policy::Sliced, Policy::Funded]
            .into_iter()
            .enumerate()
        {
            let optimum = optimum(&db, plan);
            assert!(optimum <= previous);
            if plan == Policy::Funded {
                assert_eq!(optimum, previous);
            }
            previous = optimum;
            let request = plan
                .product(&db, P, &bag, &bag, LIMIT, &mut Work::default())
                .unwrap();
            let s = request.stats();
            let actual = paid(s);
            assert!(actual >= optimum && s.service <= optimum);
            assert_eq!(s.sliced, i == 1);
            assert_eq!(s.funded, i == 2);
            if s.funded {
                assert!(actual <= 2 * optimum);
            }
            let rest = s.residual.iter().sum();
            let last = s.allowance.iter().sum();
            let extra = actual.saturating_sub(2 * optimum);
            excess[i] += u64::from(extra > 0);
            largest[i] = largest[i].max(extra);
            for (counter, value) in aggregate[i].iter_mut().zip([
                optimum,
                actual,
                s.service,
                rest,
                last,
                extra,
                s.pending.iter().sum(),
            ]) {
                *counter += value;
            }
        }
    }
    println!(
        "sums(OPT,W,D,E,A,excess,pending)={aggregate:?} over={excess:?} max_excess={largest:?}"
    );
}

fn stress(n: u64, heavy_forward: bool) -> (Vec<Triple>, u64) {
    let x = 4 * n + 4;
    let target = x + 1;
    let mut rows = vec![[x, P, target]];
    if heavy_forward {
        // One owner interval into x. Nested non-predicate spans
        // grow the number of subject rules covering the bridge.
        rows.extend((0..=n).map(|s| [s, P, x]));
        for d in 1..=n {
            rows.extend((x - d..=x).map(|s| [s, P + 1, d]));
        }
    } else {
        // Same p and endpoint degrees. Every other relevant subject
        // forms a separate posting with a non-predicate separator.
        for i in 0..=n {
            rows.push([2 * i, P, x]);
            rows.push([2 * i + 1, P + 1, i]);
        }
    }
    rows.sort_unstable();
    (rows, target)
}

fn first_charge(graph: &Graph, head: usize, target: usize, rev: bool) -> u64 {
    let mut st = Stream::default();
    let mut w = Work::default();
    loop {
        let offered = graph.step(&mut st, head, rev, &mut Exploration::default(), &mut w);
        if offered.is_some_and(|(next, _)| next == target) {
            return w.read_bytes;
        }
        assert!(!st.idle(), "missing length-two proof");
    }
}

#[test]
fn skewed_two_edge_requests_certify_the_atomic_penalty() {
    for n in [1, 16, 64, 256] {
        for forward in [true, false] {
            let (rows, t) = stress(n, forward);
            let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
            let mut w = Work::default();
            let terms = db.predicate_terms(P, &mut w);
            let mut l = vec![];
            let mut r = vec![];
            db.source_signature(
                &terms,
                0,
                &mut |g| {
                    l.push(g);
                    true
                },
                &mut w,
            );
            db.object_signature(
                P,
                t,
                &mut |h| {
                    r.push(h);
                    true
                },
                &mut w,
            );
            assert_eq!((l.len(), r.len()), (1, 1));
            let (g, h) = (l[0], r[0]);
            assert_ne!(g, h);
            let graph = Graph::new(&db, terms);
            let side = [
                first_charge(&graph, g, h, false),
                first_charge(&graph, h, g, true),
            ];
            let run = |plan: Policy| {
                let (answer, s) = plan
                    .total(&db, P, &[(0, 7)], &[(t, 11)], LIMIT, &mut Work::default())
                    .unwrap();
                assert_eq!(answer, 77);
                s
            };
            let full = [
                run(Policy::Forward).expansion_bytes[0],
                run(Policy::Reverse).expansion_bytes[1],
            ];
            let mut metrics = vec![];
            for (plan, opt) in [
                (Policy::Credit, full),
                (Policy::Sliced, side),
                (Policy::Funded, side),
            ] {
                let opt = opt[0].min(opt[1]);
                let s = run(plan);
                let charge = paid(&s);
                assert!(charge >= opt && s.service <= opt);
                if plan == Policy::Funded {
                    assert!(charge <= 2 * opt);
                }
                metrics.push([
                    opt,
                    charge,
                    s.service,
                    s.residual.iter().sum(),
                    s.allowance.iter().sum(),
                    s.pending.iter().sum(),
                ]);
                if forward && n == 256 && plan == Policy::Credit {
                    assert!(charge > 20 * opt);
                }
                if forward && n == 256 && plan == Policy::Sliced {
                    assert!(charge < full[0]);
                }
            }
            println!("n={n} heavy_f={forward} setup={} full={full:?} first={side:?} [opt,paid,service,residual,allowance,pending]={metrics:?}",w.read_bytes);
        }
    }
}

#[test]
fn opposite_seed_funded_last_at_an_exact_tie_attains_twice_optimum() {
    let (rows, t) = stress(1, true);
    assert_eq!(
        rows,
        vec![
            [0, P, 8],
            [1, P, 8],
            [7, P + 1, 1],
            [8, P, 9],
            [8, P + 1, 1]
        ]
    );
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let graph = Graph::new(&db, db.predicate_terms(P, &mut Work::default()));
    let f = replay(&graph, &[0], false, Policy::Funded);
    let r = replay(&graph, &[2], true, Policy::Funded);
    let opt = f
        .iter()
        .flat_map(|x| {
            r.iter()
                .filter_map(move |y| x.decisive(y).then_some(x.cost + y.cost))
        })
        .min()
        .unwrap();
    let (total, s) = Policy::Funded
        .total(&db, P, &[(0, 7)], &[(t, 11)], LIMIT, &mut Work::default())
        .unwrap();
    assert_eq!(total, 77);
    assert_eq!(opt, 96);
    assert_eq!(s.service, opt);
    assert_eq!(s.expansion_bytes, [opt, opt]);
    assert_eq!(paid(&s), 2 * opt);
}

fn check_units(db: &Relation) {
    let graph = Graph::new(db, db.predicate_terms(P, &mut Work::default()));
    assert!(graph.resumable());
    for h in 0..graph.len() {
        for reverse in [false, true] {
            let mut expected = Vec::new();
            let mut whole = Work::default();
            let mut a = Exploration::default();
            graph.expand(
                h,
                reverse,
                &mut |g, x| {
                    expected.push((g, x));
                    true
                },
                &mut a,
                &mut whole,
            );
            let mut reader = graph.reader(reverse, &mut Budget::new(LIMIT)).unwrap();
            let mut exact = Work::default();
            let mut sequence = vec![];
            let mut c = Exploration::default();
            loop {
                let fee = reader.price();
                let before = exact.read_bytes;
                if let Some(link) = reader.poll(h, fee, &mut c, &mut exact) {
                    sequence.push((link, exact.read_bytes));
                }
                assert_eq!(exact.read_bytes - before, fee);
                assert!(matches!(fee, 0 | 8 | 16 | 24));
                if reader.idle() {
                    break;
                }
            }
            assert_eq!(whole, exact);
            assert_eq!(
                (a.probes, a.jumps, a.transitions),
                (c.probes, c.jumps, c.transitions)
            );
            let mut seq = sequence.into_iter();
            let mut observed = Vec::new();
            let mut split = Work::default();
            let mut b = Exploration::default();
            let mut stream = Stream::default();
            loop {
                let start = split.read_bytes;
                if let Some(link) = graph.step(&mut stream, h, reverse, &mut b, &mut split) {
                    assert_eq!(seq.next(), Some((link, split.read_bytes)));
                    observed.push(link);
                }
                assert!(split.read_bytes - start <= 3168);
                if stream.idle() {
                    break;
                }
            }
            assert_eq!(seq.next(), None);
            assert_eq!(observed, expected);
            assert_eq!(whole, split);
            assert_eq!(
                (a.probes, a.jumps, a.transitions),
                (b.probes, b.jumps, b.transitions)
            );
        }
    }
}

#[test]
fn every_complete_slice_sequence_reproduces_all_packed_read_charges() {
    for forward in [true, false] {
        let (rows, _) = stress(50, forward);
        check_units(&Relation::routed(&rows, Shape::Runs, Routing::Reverse));
    }
    let mut rows = Vec::new();
    for s in 0..48 {
        for p in P - 1..=P + 1 {
            for o in 0..60 {
                if (s * 13 + o * 11 + p * 2) % 7 < 3 || o <= s && s < o + 6 || o >= 30 && s < 8 {
                    rows.push([s, p, o]);
                }
            }
        }
    }
    for shape in [Shape::Runs, Shape::Flat, Shape::Balanced] {
        let db = Relation::routed(&rows, shape, Routing::Reverse);
        check_units(&db);
    }
    let other = Relation::routed(&rows, Shape::Runs, Routing::Mirrored);
    let query = |plan: Policy| {
        let mut w = Work::default();
        let (n, s) = plan
            .total(
                &other,
                P,
                &[(1, 5), (11, 2)],
                &[(50, 1), (22, 7)],
                LIMIT,
                &mut w,
            )
            .unwrap();
        assert!(!s.sliced && !s.funded);
        (w, n, s.expansion_bytes, s.service, s.residual)
    };
    assert_eq!(query(Policy::Credit), query(Policy::Sliced));
    assert_eq!(query(Policy::Credit), query(Policy::Funded));
}
