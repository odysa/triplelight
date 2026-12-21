use super::*;

/// Each ordinary target has one hub on its incoming path. On the
/// front and surplus controls, 32 targets are already proved from A,
/// the first neighbor shared by every row. Those columns never need
/// a rank, even if their support would otherwise delay other grants.
fn fixture(name: &str, n: u64, k: u64) -> (Vec<[u64; 3]>, u64, u64) {
    let mut edges = Vec::new();
    let a = 1 + k + 2 * n;
    let mut left = a;
    let mut direct = 0;
    if matches!(name, "front" | "surplus") {
        direct = 32;
        left = a + 1 + n;
        for x in k + 1..=a {
            edges.extend((1..=k).map(|h| [x, 8, h]));
        }
        for i in 0..n {
            let y = a + 1 + i;
            let t = left + n + i;
            edges.push([left + i, 8, a]);
            if (name == "front" && i < direct) || (name == "surplus" && i >= n - direct) {
                edges.push([a, 8, t]);
            } else {
                let rank = if name == "front" { i - direct } else { i };
                edges.extend([[1 + rank % k, 8, y], [y, 8, t]]);
            }
        }
    } else {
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
    }
    (edges, left, direct)
}

fn overflow(name: &str, n: u64) {
    let k = 33;
    let (edges, base, direct) = fixture(name, n, k);
    let left: Vec<_> = (0..n).map(|i| (TermId(base + i), 1)).collect();
    let right: Vec<_> = (0..n).map(|i| (TermId(base + n + i), 1)).collect();
    let optimum = (k + 5) * n - 2 * direct;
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
        for plan in [
            Strategy::ContactReset,
            Strategy::ContactFill,
            Strategy::ContactDeficit,
            Strategy::ContactDiscount,
        ] {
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
            assert!((optimum..=2 * optimum).contains(&field(&line, "events")));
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
            let exact = matches!(plan, Strategy::ContactDeficit | Strategy::ContactDiscount);
            assert_eq!(field(&line, "slot_bytes"), 8 * n + u64::from(exact) * 128);
            if row && name == "front" {
                assert!(field(&line, "slot_discarded") > 0);
            }
            if row && plan == Strategy::ContactDiscount {
                assert_eq!(field(&line, "slot_passive"), direct);
                assert_eq!(field(&line, "slot_size"), n - direct);
            }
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
            if row && n == 128 && direct > 0 {
                let expected = match plan {
                    Strategy::ContactDeficit => 8240,
                    Strategy::ContactDiscount => 4571,
                    _ => 12288,
                };
                assert_eq!(checks, expected);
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
        for shape in ["skew", "split", "striped", "front", "surplus"] {
            overflow(shape, n);
        }
    }
}
