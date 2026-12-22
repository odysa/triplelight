use super::*;
use crate::contract::ORDERS;

fn reopen(index: &Staircase) -> Staircase {
    let mut bytes = Vec::new();
    index.write(&mut bytes).unwrap();
    let size = index.size();
    let [routing, directory] = index.residual_size();
    assert_eq!(size.replicas, routing.replicas);
    assert_eq!(directory.replicas, 0);
    assert_eq!(
        bytes.len() as u64,
        size.payload + size.navigation + size.framing + size.replicas
    );
    let reference = Staircase::open(&bytes).unwrap();
    let (copy, _) = Staircase::direct(&bytes, &mut Work::default()).unwrap();
    assert_eq!(copy.size(), reference.size());
    let mut restored = Vec::new();
    copy.write(&mut restored).unwrap();
    assert_eq!(restored, bytes);
    copy
}

fn bounds(rows: &[Triple], index: &Staircase, dense: bool) {
    let mut w = Work::default();
    let mut tails = Vec::new();
    for order in ORDERS {
        let mut sorted = rows.to_vec();
        sorted.sort_by_key(|row| order.map(|i| row[i]));
        sorted.dedup();
        let mut full = Vec::new();
        index.visit(order, &[], 0, None, &mut w, &mut |t| {
            full.push(t);
            true
        });
        assert_eq!(full, sorted);
        let step = if dense { 1 } else { (sorted.len() / 7).max(1) };
        for probe in sorted
            .iter()
            .copied()
            .step_by(step)
            .chain([[u64::MAX; 3], [1; 3], [0; 3]])
        {
            let key = order.map(|i| probe[i]);
            for n in 1..=3 {
                let prefix = &key[..n];
                let valid = sorted
                    .iter()
                    .copied()
                    .filter(|t| order.map(|i| t[i]).starts_with(prefix))
                    .collect::<Vec<_>>();
                assert_eq!(index.count(order, prefix, &mut w), valid.len() as u64);
                if n == 2 {
                    tails.push((
                        (order, [key[0], key[1]]),
                        valid.iter().map(|t| t[order[2]]).collect::<Vec<_>>(),
                    ));
                }
                for (a, b) in [
                    (0, None),
                    (0, Some(0)),
                    (1, None),
                    (0, Some(u64::MAX)),
                    (7, Some(1)),
                    (u64::MAX, None),
                ] {
                    if n == 3 && (a, b) != (0, None) {
                        continue;
                    }
                    let want: Vec<_> = valid
                        .iter()
                        .copied()
                        .filter(|t| {
                            n == 3 || t[order[n]] >= a && b.is_none_or(|stop| t[order[n]] < stop)
                        })
                        .collect();
                    let mut got = Vec::new();
                    let prior = w.decoded;
                    index.visit(order, prefix, a, b, &mut w, &mut |t| {
                        got.push(t);
                        true
                    });
                    assert_eq!(got, want);
                    assert_eq!(w.decoded - prior, want.len() as u64);
                    let mut early = None;
                    index.visit(order, prefix, a, b, &mut w, &mut |t| {
                        assert!(early.replace(t).is_none());
                        false
                    });
                    assert_eq!(early, want.first().copied());
                }
            }
        }
    }
    for (i, (a, l)) in tails.iter().enumerate() {
        for (j, (b, r)) in tails.iter().enumerate() {
            if i != j && (i * 13 + j) % 37 != 0 {
                continue;
            }
            let want: Vec<_> = l
                .iter()
                .copied()
                .filter(|x| r.binary_search(x).is_ok())
                .collect();
            let before = w.decoded;
            let mut got = Vec::new();
            index.intersect(*a, *b, &mut w, &mut |x| {
                got.push(x);
                true
            });
            assert_eq!(got, want);
            assert_eq!(index.intersect_count(*a, *b, &mut w), want.len() as u64);
            let mut first = None;
            index.intersect(*a, *b, &mut w, &mut |x| {
                assert!(first.replace(x).is_none());
                false
            });
            assert_eq!(first, want.first().copied());
            assert_eq!(before, w.decoded);
        }
    }
}
#[test]
fn six_orders_both_navigation_methods_and_all_small_graphs() {
    for mask in 0..1 << 9 {
        let mut rows = Vec::new();
        for (i, s) in [0, 1, u64::MAX].into_iter().enumerate() {
            for (j, [p, o]) in [[0, 0], [0, u64::MAX], [u64::MAX, 1]]
                .into_iter()
                .enumerate()
            {
                if mask & (1 << (3 * i + j)) != 0 {
                    rows.extend([[s, p, o]; 2]);
                }
            }
        }
        for nav in [Navigation::Scan, Navigation::Sweep] {
            for method in [Method::Pair, Method::Exact] {
                let (db, bill) = Staircase::assemble(&rows, method, nav);
                assert_eq!(db.chains(), bill.chains);
                bounds(&rows, &reopen(&db), true);
            }
            bounds(&rows, &reopen(&Staircase::points(&rows, nav)), true);
            for h in [1, 2, 3, 4, 5, 9] {
                let (db, plan) = Staircase::priced(&rows, h, nav);
                assert_eq!(db.chains(), plan.chains);
                assert_eq!(plan.points == 0, db.residual_size() == [Size::default(); 2]);
                bounds(&rows, &reopen(&db), true);
            }
        }
    }
}

#[test]
fn multiword_transitions_and_cross_predicate_windows() {
    let max = u64::MAX;
    let mut rows: Vec<_> = (0..300u64)
        .flat_map(|i| [[i, 0, i], [i, 0, i + 1], [i, max - 1, 1], [i, max, i]])
        .collect();
    rows.extend((0..640u64).map(|i| [300, 0, i]));
    rows.extend((0..300u64).map(|i| [300 + i, 0, 640 + (i / 3)]));
    rows.sort_unstable();
    rows.push([max; 3]);
    for nav in [Navigation::Scan, Navigation::Sweep] {
        let db = Staircase::assemble(&rows, Method::Exact, nav).0;
        bounds(&rows, &reopen(&db), false);
    }
}

#[test]
fn rejects_duplicates_missing_ranks_holes_and_inconsistent_events() {
    let rows = [[0, 10, 0], [0, 10, 1], [1, 10, 1], [2, 10, 2]];
    let malformed = [
        vec![vec![[0, 0], [0, 0], [1, 1], [2, 2]]],
        vec![vec![[0, 1]], vec![[0, 0], [1, 1], [2, 2]]],
        vec![vec![[0, 0], [0, 1]], vec![[1, 1], [2, 2]]],
        vec![vec![[0, 0], [1, 1]], vec![[3, 0], [3, 1]]],
        vec![vec![[0, 0], [0, 1]], vec![[2, 0], [2, 2]]],
    ];
    for paths in malformed {
        let mut builder = chains::Builder::default();
        for p in paths {
            builder.path(&p);
        }
        let mut db = Staircase::build(&rows);
        db.paths = builder.finish(Navigation::Scan);
        let mut out = Vec::new();
        db.write(&mut out).unwrap();
        assert!(Staircase::open(&out).is_err());
    }
    let db = Staircase::build(&rows);
    let mut out = Vec::new();
    db.write(&mut out).unwrap();
    for i in 0..out.len() {
        assert!(Staircase::open(&out[..i]).is_err());
    }
    let n = out.len();
    out[n - 1] ^= 1;
    assert!(Staircase::open(&out).is_err());
    out[n - 1] ^= 1;
    out.push(0);
    assert!(Staircase::open(&out).is_err());
}

#[test]
fn intersection_only_buffers_runs() {
    let rows: Vec<_> = (0..4096u64).flat_map(|s| [[s, 1, 5], [s, 1, 6]]).collect();
    let db = Staircase::build(&rows);
    let mut w = Work::default();
    let n = db.intersect_count((ORDERS[3], [1, 5]), (ORDERS[5], [6, 1]), &mut w);
    assert_eq!(n, 4096);
    assert_eq!(w.decoded, 0);
    assert!(w.buffered <= db.chains() as u64);
    let mut w = Work::default();
    let transposed: Vec<_> = [0, 1]
        .into_iter()
        .flat_map(|s| (0..4096).map(move |o| [s, 1, o]))
        .collect();
    let db = Staircase::build(&transposed);
    let n = db.intersect_count((ORDERS[0], [0, 1]), (ORDERS[2], [1, 1]), &mut w);
    assert_eq!(n, 4096);
    assert_eq!(w.decoded, 0);
    assert!(w.buffered <= db.chains() as u64);
}

#[test]
fn sampled_inverse_and_interleaved_singletons() {
    let mut rows: Vec<_> = (0..521)
        .flat_map(|x| [[x, 0, x], [x, 0, (199 * x + 13) % 521], [x, 1, 6 * x % 17]])
        .collect();
    rows.sort_unstable();
    for nav in [Navigation::Scan, Navigation::Sweep] {
        let (db, plan) = Staircase::priced(&rows, 8, nav);
        assert!(plan.points > 521 && plan.chains > 0, "{plan:?}");
        assert!(db.size().replicas > 0);
        let copy = reopen(&db);
        bounds(&rows, &copy, false);
        let mut bytes = Vec::new();
        db.write(&mut bytes).unwrap();
        let [routing, dir] = copy.residual_size();
        let wire = |s: Size| s.payload + s.navigation + s.replicas + s.framing;
        let fixed = bytes.len() - (wire(routing) + wire(dir)) as usize;
        let before_dir = fixed + wire(routing) as usize;
        for i in [
            fixed,
            fixed + 16,
            before_dir - 1,
            before_dir,
            before_dir + 16,
            bytes.len() - 1,
        ] {
            bytes[i] ^= 0x40;
            assert!(Staircase::open(&bytes).is_err());
            assert!(Staircase::direct(&bytes, &mut Work::default()).is_err());
            bytes[i] ^= 0x40;
        }
        for mask in [2u8, 4, 8, 16, 32, 64, 128] {
            bytes[7] ^= mask;
            assert!(Staircase::open(&bytes).is_err());
            assert!(Staircase::direct(&bytes, &mut Work::default()).is_err());
            bytes[7] ^= mask;
        }
    }
}

#[test]
fn a_single_outlier_charges_the_full_rank_domain() {
    let mut rows: Vec<_> = (0..4096).map(|x| [x, 7, x]).collect();
    rows.insert(1, [0, 7, 4095]);
    let exact = Staircase::build(&rows);
    let (mixed, bill) = Staircase::priced(&rows, 4, Navigation::Sweep);
    assert_eq!((exact.chains(), bill.chains, bill.points), (2, 1, 1));
    let mut a = Vec::new();
    let mut b = Vec::new();
    exact.write(&mut a).unwrap();
    mixed.write(&mut b).unwrap();
    println!(
        "outlier exact={} mixed={} detail={:?}",
        a.len(),
        b.len(),
        mixed.residual_size()
    );
    assert!(a.len() < b.len());
    bounds(&rows, &reopen(&mixed), false);
}
