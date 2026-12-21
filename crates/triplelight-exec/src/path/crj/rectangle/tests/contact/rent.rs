use super::*;

fn profile(name: &str, n: u64) {
    // The private bridge has all positive cells but no first hits.
    // In credit, the first target is reachable only by the last row,
    // so a closed column must transfer that credit across an upgrade.
    let mut left: Vec<_> = (0..n).map(|i| (TermId(3 * n + 1 + i), i % 3 + 1)).collect();
    let right: Vec<_> = (0..n).map(|j| (TermId(4 * n + 1 + j), j % 5 + 1)).collect();
    let mut edges = Vec::new();
    let mut row_weights = 0;
    let mut column_weights = 0;
    let mut isolated = 0;
    for i in 0..n {
        let (s, weight) = left[i as usize];
        let (t, mass) = right[i as usize];
        let x = 2 + i;
        let y = x + n;
        let leaf = 2 * n + 2;
        if name == "credit" && i + 1 == n {
            edges.push([s.0, 8, leaf]);
            isolated = weight * right[0].1;
        } else {
            edges.push([s.0, 8, x]);
            if name != "negative" && (name != "shift" || i < n / 4) {
                edges.push([x, 8, 1]);
                row_weights += weight;
            }
        }
        if name == "credit" && i == 0 {
            edges.push([leaf, 8, t.0]);
        } else {
            edges.extend([[1, 8, y], [y, 8, t.0]]);
            column_weights += mass;
        }
    }
    if name == "anchor" {
        // The unmatched last row meets the first column at y0 and
        // reserves a reverse hit. Delay the hit past the upgrade.
        let key = 5 * n + 1;
        left.push((TermId(key), 3));
        edges.push([key, 8, n + 2]);
        edges.extend((2 * n + 2..2 * n + 2 + n / 2).map(|d| [d, 8, n + 2]));
        isolated = 3 * right[0].1;
    }
    let m = left.len() as u64;
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let expected = Some(isolated + row_weights * column_weights);
    for sweep in [Sweep::Row, Sweep::Column] {
        let trial = |plan| run(plan, &graph, [&left, &right], sweep, 8 << 20, expected);
        let retired = trial(Strategy::ContactRetire);
        let ranked = trial(Strategy::ContactSwitch);
        let forecast = trial(Strategy::ContactForecast);
        let rent = trial(Strategy::ContactRent);
        if n == 127 && matches!(name, "anchor" | "credit") {
            let control = trial(Strategy::ContactRestore);
            let recovered = trial(Strategy::ContactRecover);
            for line in [&control, &recovered] {
                println!("contact_recover {name} {n} {sweep:?} {line}");
            }
            super::window::recovered(&control, &recovered);
        }
        for record in [&retired, &ranked, &forecast, &rent] {
            println!("contact_rent {name} {n} {sweep:?} {record}");
            for field_name in [
                "events",
                "edges",
                "seeks",
                "rounds",
                "contact_events",
                "contact_reserved",
                "contact_redeemed",
            ] {
                assert_eq!(
                    field(record, field_name),
                    field(&retired, field_name),
                    "{name} {n} {sweep:?} {field_name}"
                );
            }
        }
        assert_eq!(
            field(&forecast, "rent_upper"),
            m * n - u64::from(matches!(name, "credit" | "anchor"))
        );
        assert_eq!(field(&forecast, "rent_axes"), m + n);
        let switched = rent.contains(r#""rent_state":"upgrade""#);
        if switched {
            let calls = field(&rent, "rent_calls");
            let threshold = field(&rent, "rent_events") + m + n;
            assert!(calls > threshold && calls <= threshold + n);
            assert!(field(&rent, "rent_remaining") > threshold);
            assert!(field(&rent, "rent_refund") > 0);
            assert!(field(&rent, "pairs") <= field(&retired, "pairs"));
        } else {
            assert_eq!(field(&rent, "pairs"), field(&retired, "pairs"));
            assert_eq!(field(&rent, "peak_bytes"), field(&retired, "peak_bytes"));
        }
        if name == "negative" {
            assert!(!switched);
        }
        if n >= 127 && matches!(name, "bridge" | "credit" | "anchor") {
            assert!(switched);
            assert!(field(&rent, "pairs") < n * n / 2);
            if name == "anchor" {
                assert_eq!(field(&rent, "contact_reserved"), 1);
                assert_eq!(field(&rent, "contact_redeemed"), 1);
                assert!(2 * field(&rent, "rent_rows") < n / 2);
            }
            if name == "credit" && matches!(sweep, Sweep::Row) {
                assert_eq!(field(&rent, "contact_future_pairs"), 1);
                assert_eq!(field(&rent, "contact_replaced_pairs"), 1);
            }
        }
        if name == "bridge" && n == 127 && matches!(sweep, Sweep::Row) {
            let peak = field(&retired, "peak_bytes");
            for cap in [peak - 1, peak, peak + 2048, peak + 8192] {
                let (answer, line) =
                    diagnostic(Strategy::ContactRent, &graph, [&left, &right], sweep, cap);
                println!("contact_rent_pressure {name} {n} {cap} {line}");
                if cap == peak {
                    assert!(line.contains(r#""rent_state":"denied""#));
                    assert_eq!(answer, expected);
                    for key in ["events", "pairs", "peak_bytes"] {
                        assert_eq!(field(&line, key), field(&retired, key));
                    }
                }
                if let Some(count) = answer {
                    assert_eq!(Some(count), expected);
                    assert!(field(&line, "peak_bytes") <= cap);
                } else {
                    assert!(line.contains(r#""fallback":true"#));
                }
            }
        }
    }
}

#[test]
fn online_transition_preserves_prepaid_cells_and_paid_work() {
    for n in [8, 16, 127, 256] {
        for name in ["bridge", "credit", "negative", "shift", "anchor"] {
            profile(name, n)
        }
    }
}
