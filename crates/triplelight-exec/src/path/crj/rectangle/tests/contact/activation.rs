use super::*;

fn exercise(name: &str, n: u64) {
    // Two first labels may be shared by the whole product, or private
    // at both ends. In the split case a row meets one of two deep hubs.
    let hubs = if name == "split" { 2 } else { 1 };
    let base = match name {
        "shared" => 4,
        "barrier" => 2 * n + 4,
        _ => hubs + 2 * n + 1,
    };
    let left: Vec<_> = (0..n).map(|i| (TermId(base + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(base + n + i), 1)).collect();
    let mut edges = Vec::new();
    if name == "shared" {
        edges.extend([[1, 8, 3], [3, 8, 2]]);
    }
    if name == "barrier" {
        // Private predecessors keep the first column from revealing
        // A. Its unresolved position blocks a single shared prefix.
        edges.extend([[base - 1, 8, 1], [1, 8, base + n]]);
        edges.extend((3..base - 1).map(|i| [i, 8, 1]));
    }
    for i in 0..n {
        let (s, t) = (base + i, base + n + i);
        match name {
            "shared" => edges.extend([[s, 8, 1], [2, 8, t]]),
            "barrier" => {
                edges.push([s, 8, base - 1]);
                if i > 0 {
                    edges.extend([[2, 8, t], [base - 1, 8, t]])
                }
            }
            "private" | "delayed" | "split" => {
                let x = hubs + 1 + i;
                let y = x + n;
                let g = i * hubs / n + 1;
                edges.push([s, 8, x]);
                edges.extend((1..=hubs).map(|h| [x, 8, h]));
                if name == "delayed" {
                    edges.push([g, 8, t])
                } else {
                    edges.extend([[g, 8, y], [y, 8, t]])
                }
            }
            _ => unreachable!(),
        }
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let attempt = |plan| run(plan, &graph, [&left, &right], sweep, 1 << 20, Some(n * n));
        let mut prior = attempt(Strategy::ContactRetire);
        for plan in [Strategy::ContactFrontier, Strategy::ContactPivot] {
            let line = attempt(plan);
            println!("contact_activation {name} {n} {sweep:?} {line}");
            for key in ["events", "edges", "rounds", "seeks", "contact_events"] {
                assert_eq!(
                    field(&prior, key),
                    field(&line, key),
                    "{name} {plan:?} {sweep:?} {key}"
                );
            }
            let pairs = field(&line, "pairs");
            let checks = field(&line, "contact_ordinal_checks");
            let jumps = field(&line, "contact_local_hops");
            let promotions = field(&line, "contact_promotions");
            assert!(pairs <= field(&prior, "pairs") && field(&line, "contact_paid") <= pairs);
            assert_eq!(
                checks,
                pairs + field(&line, "contact_group_skips") + field(&line, "contact_direct_skips")
            );
            assert!(line.contains(r#""contact_jump_limited":false"#));
            assert!(promotions <= u64::from(plan == Strategy::ContactPivot));
            if name == "barrier" && matches!(sweep, Sweep::Row) {
                assert_eq!(checks, 2 * n - 1);
                assert_eq!(jumps, 2 * n - 3);
                assert_eq!(field(&line, "events"), 8 * n - 2);
            }
            if name == "private" {
                if plan == Strategy::ContactFrontier {
                    assert!(pairs > n * n / 2);
                } else {
                    assert_eq!(promotions, 1);
                    assert!(pairs <= 4 * n);
                }
            }
            prior = line;
        }
    }
}

#[test]
fn cached_witnesses_skip_cells_without_changing_purchases() {
    for n in [17, 127] {
        for name in ["shared", "delayed", "barrier", "private", "split"] {
            exercise(name, n);
        }
    }
}
