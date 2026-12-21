use super::*;

fn profile(name: &str, k: u64, holes: u64) {
    let n = 127u64;
    let left: Vec<_> = (0..n).map(|i| (TermId(1 + k + 2 * n + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(1 + k + 3 * n + i), 1)).collect();
    let omitted = match name {
        "trap" => Some(0),
        "alternating" => Some(1),
        _ => None,
    };
    let mut edges = Vec::new();
    for i in 0..n {
        let x = 1 + k + i;
        let y = x + n;
        edges.extend([[x + 2 * n, 8, x], [y, 8, y + 2 * n]]);
        if i < holes {
            edges.extend((0..n).map(|j| [x, 8, 1 + k + n + j]));
        } else {
            for h in 0..k {
                let to = if Some(h) == omitted && i > 0 {
                    1 + k + n + h
                } else {
                    h + 1
                };
                edges.push([x, 8, to]);
            }
        }
        let group = match name {
            "trap" if i == 0 => 0,
            "trap" => 1 + (i - 1) * (k - 1) / (n - 1),
            "alternating" if i < 2 => i,
            "alternating" => (2 + (i - 2) % (k - 1)) % k,
            "interleaved" => i % k,
            _ => i * k / n,
        };
        edges.push([group + 1, 8, y]);
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    let optimum = (k + 5) * n + holes * (n - k - 1);
    for sweep in [Sweep::Row, Sweep::Column] {
        let attempt = |plan| run(plan, &graph, [&left, &right], sweep, 8 << 20, Some(n * n));
        let reference = attempt(Strategy::ContactRetire);
        for plan in [
            Strategy::ContactDouble,
            Strategy::ContactPrefix,
            Strategy::ContactUniversal,
            Strategy::ContactDense,
            Strategy::ContactRuns,
            Strategy::ContactBits,
        ] {
            let line = attempt(plan);
            println!("contact_rank {name} {n} {k} {holes} {sweep:?} {line}");
            for key in ["events", "edges", "rounds", "seeks", "contact_events"] {
                assert_eq!(
                    field(&line, key),
                    field(&reference, key),
                    "{name} {plan:?} {key}"
                );
            }
            assert!((optimum..=2 * optimum).contains(&field(&line, "events")));
            let paid = field(&line, "contact_paid");
            let pairs = field(&line, "pairs");
            let basic =
                pairs + field(&line, "contact_direct_skips") + field(&line, "contact_group_skips");
            let checks = field(&line, "contact_ordinal_checks");
            if plan == Strategy::ContactDouble {
                assert_eq!(checks, basic);
                assert!(field(&line, "contact_promotions") <= 2);
                if k == 2 {
                    assert!(pairs < 6 * n)
                }
                continue;
            }
            assert!(line.contains(r#""rank_limited":false"#));
            assert_eq!(
                pairs,
                paid + field(&line, "rank_cached_new")
                    + field(&line, "rank_conflicts")
                    + field(&line, "rank_order")
            );
            assert_eq!(
                checks,
                basic + field(&line, "rank_jumps") + field(&line, "rank_dense_jumps")
            );
            assert!(field(&line, "rank_assignments") <= n);
            assert!(field(&line, "rank_layers") * n.div_ceil(2) <= field(&line, "edges"));
            if k == 33 && matches!(sweep, Sweep::Row) && plan == Strategy::ContactBits {
                assert!(field(&line, "contact_promotions") > 31);
                assert_eq!(field(&line, "rank_order"), 0);
            }
            if matches!(sweep, Sweep::Row) && name == "trap" {
                assert_eq!(
                    pairs,
                    if matches!(plan, Strategy::ContactRuns | Strategy::ContactBits) {
                        749
                    } else {
                        n * n
                    }
                );
            }
            if matches!(sweep, Sweep::Column) && name == "dilute" {
                let near = matches!(
                    plan,
                    Strategy::ContactDense | Strategy::ContactRuns | Strategy::ContactBits
                );
                assert_eq!(pairs < 2000, near);
            }
        }
    }
}

#[test]
fn prefix_holes_dilution_and_alternation_preserve_retained_work() {
    for (name, k, holes) in [
        ("split", 2, 0),
        ("split", 3, 0),
        ("split", 7, 0),
        // A missing d-event suffix before the last hub omits
        // min(d, k) hubs. Each has three or more distinct reverse
        // charges, enough even if all k+2 events are absent.
        ("split", 33, 0),
        ("interleaved", 3, 0),
        ("interleaved", 7, 0),
        ("dilute", 3, 1),
        ("dilute", 3, 7),
        ("trap", 4, 0),
        ("alternating", 4, 0),
    ] {
        profile(name, k, holes)
    }
}
