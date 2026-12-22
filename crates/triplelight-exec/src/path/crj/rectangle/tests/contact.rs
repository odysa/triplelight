mod activation;
mod masks;
mod mixed;
mod park;
mod ranks;
mod reclaim;
mod robin;
mod rent;
mod transfer;
mod twin;
mod window;

use super::*;
use crate::opt::representation::Sweep;

fn run(
    plan: Strategy,
    graph: &impl crate::storage::Snapshot,
    axes: [&[(TermId, u64)]; 2],
    sweep: Sweep,
    limit: u64,
    expected: Option<u64>,
) -> String {
    let (answer, line) = diagnostic(plan, graph, axes, sweep, limit);
    assert_eq!(answer, expected, "{line}");
    line
}

fn diagnostic(
    plan: Strategy,
    graph: &impl crate::storage::Snapshot,
    axes: [&[(TermId, u64)]; 2],
    sweep: Sweep,
    limit: u64,
) -> (Option<u64>, String) {
    let name = format!(
        "tl-contact-{}-{:?}",
        std::process::id(),
        std::thread::current().id()
    );
    let log = std::env::temp_dir().join(name);
    std::fs::File::create_new(&log).unwrap();
    let cfg = Config {
        log: Some(log.clone()),
        ..Config::new(Mode::Meeting)
    };
    let budget = MemoryBudget::new(limit);
    let batch = Crj::new(graph, positive(false), &cfg, Some(&budget), 0, None).unwrap();
    let answer = Weighted::new(axes)
        .unwrap()
        .count(graph, batch, sweep, plan, None, None);
    let line = std::fs::read_to_string(&log).unwrap();
    std::fs::remove_file(log).unwrap();
    assert_eq!(budget.used(), 0);
    assert_eq!(line.lines().count(), 1);
    (answer, line)
}

fn field(line: &str, name: &str) -> u64 {
    let (_, rest) = line.split_once(&format!("\"{name}\":")).unwrap();
    rest.split([',', '}']).next().unwrap().parse().unwrap()
}

fn hub(n: u64, m: u64, expected: u64) {
    let left: Vec<_> = (0..n).map(|i| (TermId(i + 2), 1 + i % 3)).collect();
    let right: Vec<_> = (0..m).map(|j| (TermId(n + j + 2), 1 + j % 5)).collect();
    let edges: Vec<_> = left
        .iter()
        .map(|(s, _)| [s.0, 8, 1])
        .chain(right.iter().map(|(t, _)| [1, 8, t.0]))
        .collect();
    let graph = Triples::new(&edges);
    let line = run(
        Strategy::Contact,
        &graph,
        [&left, &right],
        Sweep::Row,
        64 << 20,
        Some(expected),
    );
    println!("contact_hub {n} {m} {expected} {line}");
    assert!(line.contains(r#""contact":"certified""#));
    for key in ["events", "edges", "seeks", "contact_events"] {
        assert_eq!(field(&line, key), n + m);
    }
    assert_eq!(field(&line, "pairs"), 0);
    assert_eq!(field(&line, "contact_bulk"), n * m);
    assert_eq!(field(&line, "contact_meet"), n * m);
    assert_eq!(field(&line, "contact_reserved"), n.abs_diff(m));
}

#[test]
fn weighted_hubs_open_each_role_only_once() {
    hub(31, 4, 610);
    hub(4, 31, 637);
}

#[cfg(target_pointer_width = "64")]
#[test]
fn billion_cell_product_stays_within_a_64_mib_query_budget() {
    hub(32768, 32768, 6_442_156_035);
    hub(32768, 4, 655_350);
}

#[test]
fn failed_contact_consumes_prepaid_arrivals_only_once() {
    for m in [2u64, 5, 17, 101] {
        let x = m + 3;
        let left: Vec<_> = (3..=x).map(|i| (TermId(i), 2)).collect();
        let right = [(TermId(2), 5)];
        let mut edges: Vec<_> = (3..x).map(|i| [i, 8, 1]).collect();
        edges.push([1, 8, 2]);
        edges.extend((x..x + m + 2).map(|i| [i, 8, i + 1]));
        let graph = Triples::new(&edges);
        for sweep in [Sweep::Row, Sweep::Column] {
            let line = run(
                Strategy::Contact,
                &graph,
                [&left, &right],
                sweep,
                1 << 20,
                Some(10 * m),
            );
            println!("contact_trap {m} {sweep:?} {line}");
            assert!(line.contains(r#""contact":"meeting""#));
            assert_eq!(field(&line, "events"), 2 * (2 * m + 3));
            assert_eq!(field(&line, "contact_events"), m + 3);
            assert_eq!(field(&line, "contact_reserved"), m - 1);
            assert_eq!(field(&line, "contact_redeemed"), m - 1);
            assert_eq!(field(&line, "pairs"), m + 1);
            assert_eq!(field(&line, "contact_bulk"), 0);
        }
    }
}

#[test]
fn the_only_ineligible_group_proves_every_unopened_positive() {
    let graph = Triples::new(&[[1, 8, 4], [2, 8, 4]]);
    let left = [(TermId(2), 9), (TermId(1), 3)];
    let right = [(TermId(4), 2)];
    let cfg = Config {
        mode: Mode::Meeting,
        ..paired()
    };
    let batch = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
    let counts = count_product(batch, [2, 1], Strategy::Contact, None, || {
        Some([left.iter().map(|&(x, _)| x).collect(), vec![right[0].0]])
    });
    assert_eq!(counts, Some(2));
}

#[test]
fn refused_contact_drops_every_prefix_and_never_publishes_a_partial_answer() {
    let edges: Vec<_> = (1..=64).map(|i| [i, 8, i + 1]).collect();
    let graph = Triples::new(&edges);
    let axis: Vec<_> = (1..=64).map(|i| (TermId(i), 1)).collect();
    let base = reservation([64; 2], Strategy::Contact, None, Order::Directed).unwrap();
    for limit in [base - 1, base + 2048, base + 65536] {
        let line = run(
            Strategy::Contact,
            &graph,
            [&axis, &axis],
            Sweep::Column,
            limit,
            None,
        );
        assert!(line.contains(r#""contact":"refused""#));
        assert!(line.contains(r#""fallback":true"#));
        assert!(field(&line, "peak_bytes") <= limit);
        assert!(field(&line, "contact_events") <= field(&line, "events"));
        if limit > base {
            assert!(field(&line, "events") > 0)
        }
    }
}

#[test]
fn live_anchor_discharges_unopened_rows_from_distinct_reverse_arrivals() {
    // Only 6 reaches 2. Failed probes expose that positive indirectly,
    // then exhaust the reverse role before row 9 is ever opened.
    let graph = Triples::new(&[[6, 8, 1], [1, 8, 2]]);
    let left: Vec<_> = (3..=9).map(|i| (TermId(i), i)).collect();
    let right = [(TermId(2), 5)];
    for sweep in [Sweep::Row, Sweep::Column] {
        for plan in [Strategy::Contact, Strategy::ContactLive] {
            let line = run(plan, &graph, [&left, &right], sweep, 1 << 20, Some(30));
            println!("contact_mixed {plan:?} {sweep:?} {line}");
            assert_eq!(field(&line, "events"), 10);
            if plan == Strategy::Contact {
                assert_eq!(field(&line, "pairs"), 7);
                assert!(line.contains(r#""contact":"meeting""#));
            } else {
                assert_eq!(field(&line, "pairs"), 0);
                assert_eq!(field(&line, "contact_unopened"), 2);
                assert_eq!(field(&line, "contact_retired"), 1);
                assert_eq!(field(&line, "contact_reverse_pairs"), 1);
                assert!(line.contains(r#""contact":"certified""#));
            }
        }
    }
}

fn almost_hub(n: u64, at_streaming_peak: Option<bool>) {
    // The last source alone points to a dead end. Every other source
    // shares a middle vertex with every column. There are n exceptions.
    let left: Vec<_> = (0..n).map(|i| (TermId(i + 2), 2)).collect();
    let right: Vec<_> = (0..n).map(|j| (TermId(n + j + 2), 3)).collect();
    let edges: Vec<_> = left
        .iter()
        .enumerate()
        .map(|(i, (s, _))| [s.0, 8, if i + 1 == n as usize { 2 * n + 2 } else { 1 }])
        .chain(right.iter().map(|(t, _)| [1, 8, t.0]))
        .collect();
    let graph = Triples::new(&edges);
    let attempt = |plan, limit| {
        run(
            plan,
            &graph,
            [&left, &right],
            Sweep::Row,
            limit,
            Some(6 * (n - 1) * n),
        )
    };
    let line = attempt(Strategy::ContactGroups, 64 << 20);
    println!("contact_gap {n} {line}");
    assert_eq!(field(&line, "pairs"), n);
    assert_eq!(field(&line, "contact_bulk"), (n - 1) * n);
    assert_eq!(field(&line, "events"), 2 * n + 4);
    assert_eq!(field(&line, "contact_index_bytes"), 512 + 24 + 12);
    for sweep in [Sweep::Row, Sweep::Column] {
        let retired = run(
            Strategy::ContactRetire,
            &graph,
            [&left, &right],
            sweep,
            64 << 20,
            Some(6 * (n - 1) * n),
        );
        println!("contact_gap_retired {n} {sweep:?} {retired}");
        assert_eq!(field(&retired, "events"), 2 * n + 4);
        assert_eq!(field(&retired, "pairs"), 1);
        assert_eq!(field(&retired, "contact_negative_pairs"), 1);
    }
    // The common reverse first label reaches half support during
    // priming. Force the optional directory to return memory before
    // the next arrival page. The 63 prior credits must survive.
    if n == 64 {
        for plan in [
            Strategy::ContactDense,
            Strategy::ContactRuns,
            Strategy::ContactBits,
        ] {
            let admitted = attempt(plan, 1 << 20);
            println!("contact_directory {n} {admitted}");
            let cap = field(&admitted, "peak_bytes") - 1;
            let denied = attempt(plan, cap);
            println!("contact_directory {n} {denied}");
            assert!(denied.contains(r#""rank_limited":true"#));
            assert!(denied.contains(r#""rank_released":true"#));
            assert_eq!(field(&denied, "rank_full"), n - 1);
            assert_eq!(field(&denied, "contact_paid"), 1);
            assert!(field(&denied, "peak_bytes") <= cap);
            assert_eq!(field(&admitted, "events"), field(&denied, "events"));
        }
    }
    if let Some(admitted) = at_streaming_peak {
        let full = attempt(Strategy::ContactLive, 1 << 20);
        let upper = field(&full, "peak_bytes");
        let limited = attempt(Strategy::ContactGroups, upper);
        println!("contact_pressure {n} {upper} {limited}");
        assert_eq!(
            limited.contains(r#""contact_index_declined":false"#),
            admitted,
            "{limited}"
        );
        assert_eq!(field(&limited, "pairs"), if admitted { n } else { n * n });
        assert_eq!(
            field(&limited, "contact_bulk"),
            if admitted { n * (n - 1) } else { 0 }
        );
        assert!(field(&limited, "peak_bytes") <= upper);
        assert_eq!(field(&limited, "events"), field(&full, "events"));
        if !admitted {
            for plan in [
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
                let cap = if plan.ordered() {
                    let admitted = attempt(plan, upper);
                    assert!(admitted.contains(r#""contact_index_declined":false"#));
                    assert_eq!(field(&admitted, "pairs"), 1);
                    // Compare refusal at equal room left after the
                    // factor arrays, preserving the original caps.
                    upper - (field(&full, "factor_bytes") - field(&admitted, "factor_bytes"))
                } else {
                    upper
                };
                let denied = attempt(plan, cap);
                assert!(denied.contains(r#""contact_index_declined":true"#));
                assert_eq!(field(&denied, "pairs"), n * n);
                assert_eq!(field(&denied, "contact_negative_pairs"), 0);
            }
        }
    }
}

#[test]
fn an_unaffordable_exception_index_resumes_the_same_stream() {
    almost_hub(8, Some(false));
}

#[test]
fn exchanging_a_histogram_keeps_room_for_the_next_arrival_page() {
    almost_hub(64, Some(true));
}

#[cfg(target_pointer_width = "64")]
#[test]
fn one_exception_row_keeps_billion_cell_join_linear() {
    almost_hub(32768, None);
}

#[test]
fn sparse_exception_fallthrough_keeps_the_entire_reservation_ledger() {
    let m = 101u64;
    let x = m + 3;
    let left: Vec<_> = (3..=x).map(|i| (TermId(i), 2)).collect();
    let right = [(TermId(2), 5)];
    let mut edges: Vec<_> = (3..x).map(|i| [i, 8, 1]).collect();
    edges.push([1, 8, 2]);
    edges.extend((x..x + m + 2).map(|i| [i, 8, i + 1]));
    let graph = Triples::new(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let line = run(
            Strategy::ContactGroups,
            &graph,
            [&left, &right],
            sweep,
            1 << 20,
            Some(10 * m),
        );
        assert_eq!(field(&line, "pairs"), 1);
        assert_eq!(field(&line, "contact_bulk"), m);
        assert_eq!(field(&line, "contact_reserved"), m - 1);
        assert_eq!(field(&line, "contact_redeemed"), m - 1);
        assert_eq!(field(&line, "events"), 2 * (2 * m + 3));
    }
}

#[cfg(target_pointer_width = "64")]
#[test]
fn one_unresolved_cycle_among_a_billion_contacts() {
    // Every peripheral source reaches the common vertex and every
    // peripheral target is one step from it. The common vertex is on
    // both shores. Its own positive-length diagonal is the sole miss.
    let n = 32_768u64;
    let left: Vec<_> = (1..=n).map(|i| (TermId(i), 2)).collect();
    let right: Vec<_> = std::iter::once(1)
        .chain(n + 1..2 * n)
        .map(|j| (TermId(j), 3))
        .collect();
    let edges: Vec<_> = (2..=n)
        .map(|i| [i, 8, 1])
        .chain((n + 1..2 * n).map(|j| [1, 8, j]))
        .collect();
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let line = run(
        Strategy::ContactGroups,
        &graph,
        [&left, &right],
        Sweep::Column,
        64 << 20,
        Some(6 * (n * n - 1)),
    );
    println!("contact_diagonal {n} {line}");
    assert_eq!(field(&line, "pairs"), 1);
    assert_eq!(field(&line, "contact_bulk"), n * n - 1);
    assert_eq!(field(&line, "contact_groups"), 2);
    assert_eq!(field(&line, "contact_index_bytes"), 512 + 2 * (24 + 12));
    assert_eq!(field(&line, "events"), 6 * n - 4);
}

#[test]
fn disconnected_runs_remain_ordered_across_empty_columns() {
    // Every source reaches exactly one hub. The same column group
    // resumes after both a different hub and a run of empty lists.
    let left: Vec<_> = (0u64..48).map(|i| (TermId(i + 10), i % 5 + 1)).collect();
    let right: Vec<_> = (0u64..48).map(|j| (TermId(j + 100), j % 7 + 1)).collect();
    let block = [2, 1, 2, 0, 2, 3, 1, 3];
    let mut edges = Vec::new();
    let mut expected = 0;
    for (i, (s, a)) in left.iter().enumerate() {
        let hub = 1 + i as u64 % 3;
        edges.push([s.0, 8, hub]);
        for (j, (_, b)) in right.iter().enumerate() {
            if block[j / 6] == hub {
                expected += a * b;
            }
        }
    }
    for (j, (t, _)) in right.iter().enumerate() {
        let hub = block[j / 6];
        if hub != 0 {
            edges.push([hub, 8, t.0]);
        }
    }
    let graph = Triples::new(&edges);
    for (sweep, links) in [(Sweep::Row, 7 * 12), (Sweep::Column, 48 * 4)] {
        let attempt = |plan| {
            run(
                plan,
                &graph,
                [&left, &right],
                sweep,
                1 << 20,
                Some(expected),
            )
        };
        let line = attempt(Strategy::ContactGroups);
        println!("contact_runs {sweep:?} {line}");
        assert_eq!(field(&line, "contact_groups"), 3);
        assert_eq!(field(&line, "contact_index_bytes"), 512 + 3 * 24 + links);
        assert_eq!(field(&line, "pairs"), 42 * 32);
        assert_eq!(field(&line, "contact_bulk"), 48 * 48 - 42 * 32);
        let full = attempt(Strategy::ContactLive);
        assert_eq!(field(&full, "pairs"), 48 * 48);
        let (events, visits, forward, future, replaced) = match sweep {
            Sweep::Row => (2744, 80, 612, 317, 293),
            _ => (2544, 74, 576, 282, 240),
        };
        assert_eq!(expected, 7753);
        let retired = attempt(Strategy::ContactRetire);
        println!("contact_blocks {sweep:?} {retired}");
        assert_eq!(field(&retired, "events"), field(&line, "events"));
        for (key, want) in [
            ("events", events),
            ("pairs", visits),
            ("contact_negative_pairs", visits),
            ("contact_forward_pairs", forward),
            ("contact_future_pairs", future),
            ("contact_replaced_pairs", replaced),
        ] {
            assert_eq!(field(&retired, key), want, "{key}");
        }
    }
}

#[test]
fn every_negative_retires_a_distinct_role_and_the_forest_bound_is_tight() {
    for n in [2u64, 7, 64] {
        let left: Vec<_> = (1..=n).map(|i| (TermId(i), 2)).collect();
        let right: Vec<_> = (n + 1..=2 * n).map(|i| (TermId(i), 3)).collect();
        let mut edges = Vec::new();
        let mut next = 2 * n + 1;
        for id in 1..=2 * n {
            let mut vertex = id;
            for _ in 0..if id == 1 || id == 2 * n { n } else { 1 } {
                edges.push(if id <= n {
                    [vertex, 8, next]
                } else {
                    [next, 8, vertex]
                });
                vertex = next;
                next += 1;
            }
        }
        let graph = Triples::new(&edges);
        for sweep in [Sweep::Row, Sweep::Column] {
            let attempt =
                |strategy| run(strategy, &graph, [&left, &right], sweep, 1 << 20, Some(0));
            let initial = attempt(Strategy::ContactGroups);
            let line = attempt(Strategy::ContactRetire);
            println!("contact_forest {n} {sweep:?} {line}");
            assert_eq!(field(&initial, "pairs"), n * n);
            assert_eq!(field(&line, "pairs"), 2 * n - 1);
            assert_eq!(field(&line, "contact_negative_pairs"), 2 * n - 1);
            assert_eq!(field(&line, "contact_closed_columns"), n);
            assert_eq!(field(&line, "contact_closed_rows"), n);
            assert_eq!(field(&line, "events"), 10 * n - 4);
            assert_eq!(field(&initial, "events"), field(&line, "events"));
        }
    }
}

#[test]
fn overlapping_roles_never_pay_the_same_positive_twice() {
    let n = 127u64;
    let left: Vec<_> = (1..=n).map(|i| (TermId(i), 2)).collect();
    let right: Vec<_> = std::iter::once(1)
        .chain(n + 1..2 * n)
        .map(|j| (TermId(j), 3))
        .collect();
    let edges: Vec<_> = (2..=n)
        .map(|i| [i, 8, 1])
        .chain((n + 1..2 * n).map(|j| [1, 8, j]))
        .collect();
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let line = run(
            Strategy::ContactRetire,
            &graph,
            [&left, &right],
            sweep,
            1 << 20,
            Some(6 * (n * n - 1)),
        );
        println!("contact_overlap {sweep:?} {line}");
        for key in [
            "pairs",
            "contact_negative_pairs",
            "contact_closed_columns",
            "contact_closed_rows",
        ] {
            assert_eq!(field(&line, key), 1);
        }
        for key in ["contact_forward_pairs", "contact_future_pairs"] {
            assert_eq!(field(&line, key), n - 1);
        }
        assert_eq!(field(&line, "events"), 6 * n - 4);
    }
}
#[test]
fn already_settled_unopened_rows_never_receive_a_second_credit() {
    let graph = Triples::new(&[[1, 8, 4], [4, 8, 5], [2, 8, 3]]);
    let left = [(TermId(1), 2), (TermId(2), 3)];
    let right = [(TermId(3), 5)];
    for sweep in [Sweep::Row, Sweep::Column] {
        let line = run(
            Strategy::ContactRetire,
            &graph,
            [&left, &right],
            sweep,
            1 << 20,
            Some(15),
        );
        println!("contact_unstarted {sweep:?} {line}");
        for key in [
            "pairs",
            "contact_negative_pairs",
            "contact_closed_columns",
            "contact_reverse_pairs",
            "contact_unopened",
        ] {
            assert_eq!(field(&line, key), 1);
        }
        assert_eq!(field(&line, "contact_future_pairs"), 0);
        assert_eq!(field(&line, "events"), 6);
    }
}

#[test]
fn an_exhausted_row_replaces_a_prepaid_direct_singleton() {
    let graph = Triples::new(&[[2, 8, 6], [6, 8, 7], [1, 8, 4], [3, 8, 4], [1, 8, 5]]);
    let left = [(TermId(2), 2), (TermId(3), 3)];
    let right = [(TermId(4), 5), (TermId(5), 7)];
    let line = run(
        Strategy::ContactRetire,
        &graph,
        [&left, &right],
        Sweep::Row,
        1 << 20,
        Some(15),
    );
    println!("contact_singleton {line}");
    for key in [
        "pairs",
        "contact_negative_pairs",
        "contact_closed_columns",
        "contact_closed_rows",
    ] {
        assert_eq!(field(&line, key), 2);
    }
    for key in [
        "contact_forward_pairs",
        "contact_future_pairs",
        "contact_replaced_pairs",
    ] {
        assert_eq!(field(&line, key), 1);
    }
    assert_eq!(field(&line, "events"), 16);
}
