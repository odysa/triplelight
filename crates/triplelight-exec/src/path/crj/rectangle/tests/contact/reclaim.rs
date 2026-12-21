//! Disjoint equal-depth chains close one row and one column per pivot.
//! Every retained column must still have its paid prefix after each sweep.
use super::*;

const CONTROLS: [Strategy; 5] = [
    Strategy::ContactCompact,
    Strategy::ContactReclaim,
    Strategy::ContactStream,
    Strategy::ContactTrim,
    Strategy::ContactSaturate,
];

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
            let full = CONTROLS.map(|plan| {
                let trace = run(plan, &graph, axes, sweep, 16 << 20, Some(0));
                println!("contact_reclaim disjoint {n} {d} {sweep:?} {trace}");
                trace
            });
            for trace in &full[1..] {
                window::equivalent(&full[0], trace);
            }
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

pub(super) fn same_paid(control: &str, candidate: &str) {
    fn digest(s: &str) -> Option<&str> {
        s.split_once(r#""paid_sha256":""#)?.1.split('"').next()
    }
    assert_eq!(digest(control), digest(candidate));
    for metric in ["events", "edges", "rounds", "seeks"] {
        assert_eq!(field(control, metric), field(candidate, metric), "{metric}");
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
        let traces = CONTROLS.map(|plan| {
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
        for trace in &traces[1..4] {
            window::equivalent(&traces[0], trace);
        }
        same_paid(&traces[0], &traces[4]);
        assert!(field(&traces[1], "reclaim_scans") > 1);
        assert!(field(&traces[1], "contact_future_pairs") > 0);
        assert!(field(&traces[1], "contact_replaced_pairs") > 0);
    }
}

/// S0 reaches all n members of a clique. Its last member reaches all
/// targets. Other sources have direct edges to every target, so R_t
/// reaches every future source before meeting that last clique member.
#[test]
fn a_proven_suffix_can_preempt_an_entire_clique() {
    for n in [3, 32, 127] {
        let mut edges = Vec::new();
        let mut left = Vec::new();
        let mut right = Vec::new();
        for i in 0..n {
            let s = i + 1;
            let d = n + s;
            let t = 2 * n + s;
            left.push((TermId(s), 1 + i % 3));
            right.push((TermId(t), 1 + i % 5));
            edges.push([1, 8, d]);
            edges.push([2 * n, 8, t]);
            for j in 1..=n {
                edges.push([d, 8, n + j]);
                if s > 1 {
                    edges.push([s, 8, 2 * n + j]);
                }
            }
        }
        let expected =
            left.iter().map(|(_, k)| *k).sum::<u64>() * right.iter().map(|(_, k)| *k).sum::<u64>();
        let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
        for sweep in [Sweep::Row, Sweep::Column] {
            let traces = CONTROLS.map(|plan| {
                let trace = run(
                    plan,
                    &graph,
                    [&left, &right],
                    sweep,
                    16 << 20,
                    Some(expected),
                );
                println!("contact_reclaim saturated {n} 0 {sweep:?} {trace}");
                trace
            });
            for trace in &traces[1..4] {
                window::equivalent(&traces[0], trace);
            }
            let last = &traces[4];
            same_paid(&traces[0], last);
            if !matches!(sweep, Sweep::Row) {
                continue;
            }
            assert_eq!(field(last, "events"), 2 * n * n);
            assert_eq!(field(&traces[0], "pairs"), n + (n - 2) * (n - 1));
            assert_eq!(field(last, "pairs"), n);
            assert_eq!(field(last, "saturation_columns"), n);
            assert_eq!(field(last, "saturation_hits"), n * (n - 1));
            assert_eq!(field(last, "saturation_misses"), 0);
            assert_eq!(field(last, "contact_future_pairs"), n * (n - 1));
            assert_eq!(field(last, "reclaim_marked"), n * n);
            if n > 8 {
                assert!(field(last, "peak_bytes") < field(&traces[3], "peak_bytes"));
            }
        }
    }
}

/// One extra row pays for an empty end. The final row is not opened
/// because every reverse role already discovered it. They must remain
/// distinct when the optional index declines after streamed opening.
#[test]
fn streamed_opening_preserves_both_empty_states_at_the_index_cut() {
    let n = 38;
    let left: Vec<_> = (1..=n + 2).map(|s| (TermId(s), 2)).collect();
    let right: Vec<_> = (n + 4..=2 * n + 3).map(|s| (TermId(s), 3)).collect();
    let mut edges = Vec::new();
    for i in 1..=n {
        // All ordinary rows except the first use the last source
        // as a shared first hit. The first alone reaches a dead end.
        edges.push([i, 8, if i == 1 { n + 3 } else { n + 2 }]);
        edges.push([n + 2, 8, n + 3 + i]);
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let axes = [left.as_slice(), right.as_slice()];
    let expected = 6 * n * n;
    let funded = run(
        Strategy::ContactStream,
        &graph,
        axes,
        Sweep::Row,
        16 << 20,
        Some(expected),
    );
    println!("contact_reclaim opening {n} 0 Row {funded}");
    assert_eq!(field(&funded, "contact_unopened"), 1);
    assert_eq!(field(&funded, "contact_reverse_pairs"), n);
    assert_eq!(field(&funded, "window_bytes"), 8 * (n + 2));
    let mut lo = field(&funded, "factor_bytes");
    let mut hi = field(&funded, "peak_bytes");
    while hi - lo > 1 {
        let cap = lo + (hi - lo) / 2;
        let (answer, trace) = diagnostic(Strategy::ContactStream, &graph, axes, Sweep::Row, cap);
        if answer.is_some() {
            assert_eq!(answer, Some(expected));
            hi = cap;
        } else {
            assert!(trace.contains(r#""fallback":true"#));
            lo = cap;
        }
    }
    let trace = run(
        Strategy::ContactStream,
        &graph,
        axes,
        Sweep::Row,
        hi,
        Some(expected),
    );
    println!("contact_reclaim_pressure opening {n} 0 Row {hi} {trace}");
    assert!(trace.contains(r#""contact_index_declined":true"#));
    assert_eq!(field(&trace, "pairs"), n * (n + 2));
    assert_eq!(field(&trace, "window_resumed"), n + 1);
    assert_eq!(field(&trace, "events"), field(&funded, "events"));
}
