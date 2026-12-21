use super::*;

fn overflow(name: &str, n: u64) {
    let k = 33;
    let left: Vec<_> = (0..n).map(|i| (TermId(1 + k + 2 * n + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(1 + k + 3 * n + i), 1)).collect();
    let mut edges = Vec::new();
    for i in 0..n {
        let x = 1 + k + i;
        let y = x + n;
        let owner = match name {
            "skew" if i < 31 => i,
            "skew" => 31 + i % 2,
            "striped" => i % k,
            "split" => i * k / n,
            _ => unreachable!(),
        };
        edges.extend([[x + 2 * n, 8, x], [1 + owner, 8, y], [y, 8, y + 2 * n]]);
        edges.extend((1..=k).map(|h| [x, 8, h]));
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let attempt = |plan| run(plan, &graph, [&left, &right], sweep, 16 << 20, Some(n * n));
        let control = attempt(Strategy::ContactFold);
        println!("contact_slots {name} {n} {sweep:?} {control}");
        let row = matches!(sweep, Sweep::Row);
        if row && name == "skew" && n == 128 {
            assert_eq!(field(&control, "pairs"), 4383);
            assert_eq!(field(&control, "events"), 9404);
            assert_eq!(field(&control, "contact_ordinal_checks"), n * n);
        }
        for plan in [Strategy::ContactReset, Strategy::ContactFill] {
            let line = attempt(plan);
            println!("contact_slots {name} {n} {sweep:?} {line}");
            for key in [
                "pairs",
                "events",
                "edges",
                "rounds",
                "seeks",
                "contact_paid",
                "contact_promotions",
                "rank_assignments",
                "contact_groups",
            ] {
                assert_eq!(
                    field(&line, key),
                    field(&control, key),
                    "{name} {plan:?} {key}"
                );
            }
            assert!(((k + 5) * n..=2 * (k + 5) * n).contains(&field(&line, "events")));
            if field(&line, "contact_promotions") <= 31 {
                assert!(!line.contains("slot_"));
                for key in [
                    "contact_ordinal_checks",
                    "rank_jumps",
                    "mask_nodes",
                    "peak_bytes",
                ] {
                    assert_eq!(field(&line, key), field(&control, key));
                }
                continue;
            }
            assert!(line.contains(r#""slot_denied":false"#));
            assert_eq!(field(&line, "slot_bytes"), 8 * n);
            assert!(field(&line, "slot_used") <= 31);
            assert!(field(&line, "slot_builds") <= 32);
            let jumps = field(&line, "rank_jumps");
            let checks = field(&line, "contact_ordinal_checks");
            assert_eq!(
                checks,
                field(&line, "pairs")
                    + jumps
                    + field(&line, "rank_dense_jumps")
                    + field(&line, "contact_group_skips")
                    + field(&line, "contact_direct_skips")
            );
            if row && name == "skew" {
                assert!(checks < field(&control, "contact_ordinal_checks"));
            }
            if plan == Strategy::ContactReset {
                assert_eq!(field(&line, "slot_slack"), 0);
            }
            if row && name == "split" && n == 128 && plan == Strategy::ContactReset {
                // No support passes floor(n/32) on this balanced product.
                assert_eq!(field(&line, "slot_used"), 0);
                assert!(checks > field(&control, "contact_ordinal_checks"));
            }
        }
    }
}

#[test]
fn crowded_and_skewed_alphabets_keep_identical_paid_work() {
    for n in [127, 128, 256] {
        for shape in ["skew", "split", "striped"] {
            overflow(shape, n);
        }
    }
}
