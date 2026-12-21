use super::*;

fn alternating(n: u64, period: u64) {
    // Forward roles share first A and then H. Each reverse role
    // reaches exactly one of these two after its private label.
    // A long distractor list delays any reverse step from H to A.
    let a = 2 * n + 3;
    let y = a + 1;
    let s = y + n;
    let t = s + n;
    let left: Vec<_> = (0..n).map(|i| (TermId(s + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(t + i), 1)).collect();
    let mut edges: Vec<_> = (2..=a).map(|v| [v, 8, 1]).collect();
    for i in 0..n {
        let local = if period == 0 {
            i.is_power_of_two()
        } else {
            i % period == period - 1
        };
        let root = if local { a } else { 1 };
        edges.extend([[s + i, 8, a], [root, 8, y + i], [y + i, 8, t + i]]);
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let attempt = |plan| run(plan, &graph, [&left, &right], sweep, 8 << 20, Some(n * n));
        let control = attempt(Strategy::ContactBits);
        println!("contact_masks {n} {period} {sweep:?} {control}");
        if period == 2 && n.is_multiple_of(2) && matches!(sweep, Sweep::Row) {
            assert_eq!(field(&control, "events"), 10 * n - 4);
            assert_eq!(field(&control, "pairs"), 5 * n / 2 - 1);
            assert_eq!(
                field(&control, "contact_ordinal_checks"),
                (n * n + 3 * n - 2) / 2
            );
        }
        for plan in [
            Strategy::ContactCache,
            Strategy::ContactBranch,
            Strategy::ContactFold,
            Strategy::ContactSwitch,
        ] {
            let line = attempt(plan);
            println!("contact_masks {n} {period} {sweep:?} {line}");
            for key in [
                "events",
                "edges",
                "rounds",
                "seeks",
                "pairs",
                "contact_paid",
                "contact_groups",
                "rank_assignments",
                "contact_promotions",
            ] {
                assert_eq!(field(&line, key), field(&control, key), "{plan:?} {key}");
            }
            if n == 128 && period == 2 && matches!(sweep, Sweep::Row) {
                for delta in [0, 1, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384] {
                    let cap = field(&line, "peak_bytes") - delta;
                    let (answer, stats) = diagnostic(plan, &graph, [&left, &right], sweep, cap);
                    let count =
                        answer.map_or_else(|| "none".to_string(), |value| value.to_string());
                    println!("contact_mask_limit {n} {period} {cap} {count} {stats}");
                    assert!(field(&stats, "peak_bytes") <= cap);
                    match answer {
                        Some(value) => {
                            assert_eq!(value, n * n);
                            assert_eq!(field(&stats, "events"), field(&control, "events"));
                        }
                        None => {
                            assert_ne!(delta, 0);
                            assert!(stats.contains(r#""fallback":true"#));
                            assert!(stats.contains(r#""contact":"refused""#));
                        }
                    }
                }
            }
            if plan == Strategy::ContactSwitch {
                if field(&control, "rank_alternations") == 0 {
                    assert!(!line.contains("mask_queries"));
                    assert_eq!(
                        field(&line, "contact_ordinal_checks"),
                        field(&control, "contact_ordinal_checks")
                    );
                } else {
                    assert!(line.contains(r#""mask_limited":false"#));
                }
                continue;
            }
            assert!(line.contains(r#""mask_limited":false"#));
            assert_eq!(field(&line, "contact_local_hops"), 0);
            assert_eq!(
                field(&line, "mask_probes") - field(&line, "mask_local"),
                field(&line, "contact_ordinal_checks")
            );
            if plan == Strategy::ContactFold {
                assert!(field(&line, "mask_high") <= 2 * field(&line, "edges"));
            }
            if n == 128 && period == 2 && matches!(sweep, Sweep::Row) {
                assert!(field(&line, "mask_queries") <= 4 * n);
                assert!(field(&line, "mask_reuses") > 0);
            }
        }
    }
}

#[test]
fn alternating_local_and_rank_proofs_skip_whole_subtrees() {
    for n in [16, 127, 128] {
        if n != 127 {
            alternating(n, 0);
        }
        for period in [2, 8] {
            alternating(n, period);
        }
    }
}

#[test]
fn a_partial_table_can_finish_after_its_budget_refuses_new_proofs() {
    let n = 80u64;
    let s = 3;
    let t = s + n;
    let left: Vec<_> = (0..n).map(|i| (TermId(s + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(t + i), 1)).collect();
    // All but the last column have a local first-label proof.
    // The last one exhausts after two steps and forces retirement.
    let mut edges: Vec<_> = (0..n).map(|i| [s + i, 8, 1]).collect();
    edges.extend((0..n).map(|i| [if i + 1 == n { 2 } else { 1 }, 8, t + i]));
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let expected = n * (n - 1);
    let mut partial = false;
    for plan in [
        Strategy::ContactCache,
        Strategy::ContactBranch,
        Strategy::ContactFold,
        Strategy::ContactSwitch,
    ] {
        let base = reservation([n, n], plan, None, Order::Directed).unwrap();
        let attempt = |cap| diagnostic(plan, &graph, [&left, &right], Sweep::Row, cap);
        let (answer, stats) = attempt(1 << 20);
        assert_eq!(answer, Some(expected));
        let peak = field(&stats, "peak_bytes");
        for cap in [
            peak,
            peak - 1,
            peak - 128,
            peak - 256,
            peak - 512,
            peak - 1024,
            peak - 2048,
            peak - 4096,
            base + 2048,
            base - 1,
        ] {
            let (answer, line) = attempt(cap);
            let count = answer.map_or_else(|| "none".to_string(), |value| value.to_string());
            println!("contact_mask_sparse {n} {cap} {count} {line}");
            assert!(field(&line, "peak_bytes") <= cap);
            if let Some(value) = answer {
                assert_eq!(value, expected);
                assert_eq!(field(&line, "events"), 2 * n + 4);
                if line.contains(r#""mask_limited":true"#) && field(&line, "mask_fills") > 0 {
                    partial = true;
                    assert!(field(&line, "mask_limited_at") <= field(&line, "mask_queries"));
                }
            } else {
                assert!(line.contains(r#""fallback":true"#));
                assert!(line.contains(r#""contact":"refused""#));
            }
            if cap < base {
                assert_eq!(answer, None)
            }
        }
    }
    assert!(partial);
}
