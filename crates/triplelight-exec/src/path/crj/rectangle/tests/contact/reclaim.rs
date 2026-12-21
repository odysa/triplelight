//! Disjoint equal-depth chains close one row and one column per pivot.
//! Every retained column must still have its paid prefix after each sweep.
use super::*;

#[test]
fn closed_columns_release_their_arrivals_without_spending_another_event() {
    for (n, d) in [(3, 2), (64, 8), (192, 31)] {
        let mut edges = Vec::new();
        let mut left = Vec::new();
        let mut right = Vec::new();
        for i in 0..n {
            let s = 1 + i * (d + 1);
            let t = s + n * (d + 1);
            left.push((TermId(s), 1 + i % 3));
            right.push((TermId(t), 1 + i % 5));
            for k in 0..d {
                edges.push([s + k, 8, s + k + 1]);
                edges.push([t + k + 1, 8, t + k]);
            }
        }
        let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
        let axes = [left.as_slice(), right.as_slice()];
        for sweep in [Sweep::Row, Sweep::Column] {
            let full = [Strategy::ContactCompact, Strategy::ContactReclaim].map(|plan| {
                let trace = run(plan, &graph, axes, sweep, 16 << 20, Some(0));
                println!("contact_reclaim disjoint {n} {d} {sweep:?} {trace}");
                trace
            });
            window::equivalent(&full[0], &full[1]);
            let trace = &full[1];
            assert_eq!(field(trace, "events"), 2 * n * (2 * d + 1));
            assert_eq!(field(trace, "pairs"), n);
            assert_eq!(field(trace, "contact_closed_columns"), n);
            assert_eq!(field(trace, "reclaim_marked"), n * d);
            let retired = n * d - field(trace, "reclaim_pending");
            assert!(field(trace, "reclaim_scans") > 0);
            assert!(field(trace, "reclaim_records") <= 4 * retired);
            assert!(3 * field(trace, "reclaim_slots") <= 32 * retired);
            if n > 8 {
                let cap = field(trace, "peak_bytes");
                assert!(cap < field(&full[0], "peak_bytes"));
                for plan in [Strategy::ContactCompact, Strategy::ContactReclaim] {
                    let (answer, line) = diagnostic(plan, &graph, axes, sweep, cap);
                    println!("contact_reclaim_pressure disjoint {n} {d} {sweep:?} {cap} {line}");
                    if let Some(answer) = answer {
                        assert_eq!(answer, 0);
                        window::equivalent(trace, &line);
                    } else {
                        assert!(line.contains(r#""fallback":true"#));
                    }
                    if plan == Strategy::ContactReclaim {
                        assert_eq!(answer, Some(0));
                    }
                }
            }
        }
    }
}

/// Concurrent queues share discovery storage. Interleave seven strongly
/// connected components. Chords create duplicate attempts, merged
/// descendants and returns to a root with earlier ancestors still queued.
#[test]
fn unfinished_queues_and_returns_to_roots_survive_compaction() {
    let mut edges = Vec::new();
    for v in 0..119 {
        for step in [7, 21, 49] {
            edges.push([v + 1, 8, (v + step) % 119 + 1]);
        }
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let left: Vec<_> = (1..=60).map(|s| (TermId(s), s % 3 + 1)).collect();
    let right: Vec<_> = (36..=95).map(|t| (TermId(t), t % 7 + 1)).collect();
    let mut expected = 0;
    for (s, a) in &left {
        for (t, b) in &right {
            if s.0 % 7 == t.0 % 7 {
                expected += a * b;
            }
        }
    }
    for sweep in [Sweep::Row, Sweep::Column] {
        let traces = [Strategy::ContactCompact, Strategy::ContactReclaim].map(|plan| {
            let trace = run(
                plan,
                &graph,
                [&left, &right],
                sweep,
                16 << 20,
                Some(expected),
            );
            println!("contact_reclaim cycles 7 17 {sweep:?} {trace}");
            trace
        });
        window::equivalent(&traces[0], &traces[1]);
        assert!(field(&traces[1], "reclaim_scans") > 1);
        assert!(field(&traces[1], "contact_future_pairs") > 0);
        assert!(field(&traces[1], "contact_replaced_pairs") > 0);
    }
}
