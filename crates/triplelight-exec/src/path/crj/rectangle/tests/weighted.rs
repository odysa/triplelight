use super::*;
use crate::opt::representation::Sweep;

impl crate::path::EndpointFactor for &[(TermId, u64)] {
    fn axis(&self) -> (u128, impl ExactSizeIterator<Item = (TermId, u64)>) {
        (
            self.iter().map(|&(_, w)| u128::from(w)).sum(),
            self.iter().copied(),
        )
    }
}

#[test]
fn every_directed_three_node_graph_matches_the_bag_join_in_both_orders() {
    let cfg = paired();
    let x = [(TermId(1), 2), (TermId(3), 7)];
    let y = [(TermId(1), 5), (TermId(2), 3), (TermId(3), 11)];
    for bits in 0..512 {
        let mut reach = [[false; 3]; 3];
        let mut edges = Vec::new();
        for (i, row) in reach.iter_mut().enumerate() {
            for (j, value) in row.iter_mut().enumerate() {
                if bits & (1 << (3 * i + j)) != 0 {
                    *value = true;
                    edges.push([i as u64 + 1, 8, j as u64 + 1]);
                }
            }
        }
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    reach[i][j] |= reach[i][k] && reach[k][j];
                }
            }
        }
        let graph = Triples::new(&edges);
        for inverse in [false, true] {
            let mut expected = 0;
            for (s, left) in x {
                for (t, right) in y {
                    let (a, b) = if inverse { (t, s) } else { (s, t) };
                    if reach[a.0 as usize - 1][b.0 as usize - 1] {
                        expected += left * right;
                    }
                }
            }
            for sweep in [Sweep::Row, Sweep::Column] {
                for plan in [
                    Strategy::Contact,
                    Strategy::ContactLive,
                    Strategy::ContactGroups,
                    Strategy::ContactRetire,
                    Strategy::ContactForecast,
                    Strategy::ContactRent,
                    Strategy::ContactPaid,
                    Strategy::ContactReplay,
                    Strategy::ContactFull,
                    Strategy::ContactRestore,
                    Strategy::ContactSorted,
                    Strategy::ContactWindow,
                    Strategy::ContactCompact,
                    Strategy::ContactReclaim,
                    Strategy::ContactStream,
                    Strategy::ContactTrim,
                    Strategy::ContactRobin,
                    Strategy::ContactSaturate,
                    Strategy::ContactPoints,
                    Strategy::ContactLabels,
                    Strategy::ContactMixed,
                    Strategy::ContactPark,
                    Strategy::ContactThread,
                    Strategy::ContactWide,
                    Strategy::ContactTwin,
                    Strategy::ContactRecover,
                    Strategy::ContactFrontier,
                    Strategy::ContactPivot,
                    Strategy::ContactDouble,
                    Strategy::ContactPrefix,
                    Strategy::ContactUniversal,
                    Strategy::ContactDense,
                    Strategy::ContactRuns,
                    Strategy::ContactBits,
                    Strategy::ContactCache,
                    Strategy::ContactBranch,
                    Strategy::ContactFold,
                    Strategy::ContactSwitch,
                ] {
                    let mut contact = paired();
                    contact.mode = Mode::Meeting;
                    let batch =
                        Crj::new(&graph, positive(inverse), &contact, None, 0, None).unwrap();
                    let w = Weighted::new([&x[..], &y[..]]).unwrap();
                    assert_eq!(
                        w.count(&graph, batch, sweep, plan, None, None),
                        Some(expected),
                        "{plan:?} bits={bits} inverse={inverse} {sweep:?}"
                    );
                }
                for reverse in [false, true] {
                    let mut cfg = paired();
                    cfg.mode = Mode::Cover { reverse };
                    let batch = Crj::new(&graph, positive(inverse), &cfg, None, 0, None).unwrap();
                    let w = Weighted::new([&x[..], &y[..]]).unwrap();
                    assert_eq!(
                        w.count(&graph, batch, sweep, Strategy::Cells, None, None),
                        Some(expected)
                    );
                }
                for (plan, cap) in [
                    (Strategy::Cells, None),
                    (Strategy::Retire, None),
                    (Strategy::Hub, None),
                    (Strategy::Matching, None),
                    (Strategy::Two, None),
                    (Strategy::TwoMatched, None),
                    (Strategy::Retire, Some(2)),
                    (Strategy::Hub, Some(3)),
                    (Strategy::Two, Some(2)),
                ] {
                    let batch = Crj::new(&graph, positive(inverse), &cfg, None, 0, None).unwrap();
                    let w = Weighted::new([&x[..], &y[..]]).unwrap();
                    assert_eq!(
                        w.count(&graph, batch, sweep, plan, cap, None),
                        Some(expected),
                        "bits={bits} inverse={inverse} {sweep:?} {plan:?} {cap:?}"
                    );
                }
            }
        }
    }
}

#[test]
fn unrepresentable_or_noncanonical_weights_are_never_truncated() {
    let one = [(TermId(1), 1)];
    let cfg = paired();
    let graph = Triples::new(&[[1, 8, 2]]);
    let count = |x: &[(TermId, u64)], y: &[(TermId, u64)]| {
        let batch = Crj::new(&graph, positive(false), &cfg, None, 0, None)?;
        Weighted::new([x, y])?.count(
            &graph,
            batch,
            Sweep::Column,
            Strategy::TwoMatched,
            None,
            None,
        )
    };
    for list in [
        vec![(TermId(0), 1)],
        vec![(TermId(2), 0)],
        vec![(TermId(1), 1), (TermId(1), 1)],
        vec![(TermId(2), 1), (TermId(1), 1)],
        vec![(TermId(1), u64::MAX), (TermId(2), 1)],
    ] {
        assert!(count(&list, &one).is_none());
        assert!(count(&one, &list).is_none());
    }
    let huge = [(TermId(2), u64::MAX)];
    assert!(count(&huge, &[(TermId(1), 2)]).is_none());
    assert_eq!(count(&one, &[]), Some(0));
    if usize::BITS == 64 {
        assert_eq!(count(&one, &huge), Some(u64::MAX));
    }
}

#[test]
fn refusal_releases_every_reservation_and_no_partial_sum_escapes() {
    let x = [(TermId(1), 9)];
    let y = [(TermId(2), 3), (TermId(3), 4)];
    let graph = Triples::new(&[[1, 8, 2], [2, 8, 3]]);
    let cfg = paired();
    for limit in [128, 2048, 1 << 20] {
        let budget = MemoryBudget::new(limit);
        for plan in [Strategy::Retire, Strategy::TwoMatched] {
            let batch = Crj::new(&graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
            let w = Weighted::new([&x[..], &y[..]]).unwrap();
            let count = w.count(
                &graph,
                batch,
                Sweep::Auto,
                plan,
                None,
                Some(budget.available()),
            );
            assert_eq!(budget.available(), limit);
            if limit == 128 {
                assert_eq!(count, None)
            }
            if limit == 1 << 20 || count.is_some() {
                assert_eq!(count, Some(63))
            }
        }
    }
}

#[test]
fn weighted_cover_never_keeps_a_cartesian_verdict_table() {
    let graph = Triples::new(&[[1, 8, 2]]);
    for reverse in [false, true] {
        let mut cfg = paired();
        cfg.mode = Mode::Cover { reverse };
        let a: Vec<_> = (1..=128).map(|i| (TermId(i), 2)).collect();
        let b: Vec<_> = (1..=128).map(|i| (TermId(i), 5)).collect();
        let reserve = reservation([128, 128], Strategy::Cells, None, Order::Directed).unwrap();
        for sweep in [Sweep::Row, Sweep::Column] {
            for (limit, answer) in [(reserve, None), (reserve + 32768, Some(10))] {
                let budget = MemoryBudget::new(limit);
                let batch =
                    Crj::new(&graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
                let w = Weighted::new([&a[..], &b[..]]).unwrap();
                assert_eq!(
                    w.count(&graph, batch, sweep, Strategy::Cells, None, None),
                    answer
                );
                assert_eq!(budget.available(), limit);
            }
        }
    }
}
