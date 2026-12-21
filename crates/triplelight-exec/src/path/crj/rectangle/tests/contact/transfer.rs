//! Distinct losses from discarding early owners, ignoring zero-cost
//! meetings, and renormalizing the support threshold on live columns.
use super::*;

const POLICIES: [Strategy; 7] = [
    Strategy::ContactRetire,
    Strategy::ContactSwitch,
    Strategy::ContactRent,
    Strategy::ContactPaid,
    Strategy::ContactReplay,
    Strategy::ContactFull,
    Strategy::ContactRestore,
];

fn fixture(name: &str, n: u64) -> (Vec<[u64; 3]>, u64) {
    let mut edges = Vec::new();
    let mut link = |u, v| edges.push([u, 8, v]);
    let a = n / 3;
    for i in 0..n {
        let (x, y, s, t) = (3 * n + i, 4 * n + i, 5 * n + i, 6 * n + i);
        if name != "cached" || i > 0 {
            link(s, x)
        }
        match name {
            "decoy" => {
                link(x, if i == 9 { 1 } else { 2 });
                link(x, 3);
                if i < a {
                    link(1, y);
                    link(2, y)
                } else {
                    link(3, y)
                }
                link(y, t);
            }
            "cached" => {
                for v in [1, 2] {
                    link(if i == 0 { s } else { x }, v)
                }
                if i == 0 {
                    link(1, t)
                } else if i <= a {
                    link(1, y);
                    link(y, t)
                } else {
                    link(2, t)
                }
            }
            "threshold" => {
                link(x, 1);
                link(x, if i == 0 { 4 } else { 3 });
                link(y, t);
                if i < a {
                    link(4, y);
                    link(3, y)
                } else if i < n / 2 {
                    link(2, y);
                    link(3, y)
                } else if i < 2 * a {
                    link(1, y)
                }
            }
            "evict" => {
                link(x, if i == 0 { 1 } else { 2 });
                link(1, y);
                if i != 0 {
                    link(2, y)
                }
                link(y, t)
            }
            _ => unreachable!(),
        }
    }
    let count = match name {
        "decoy" => {
            for p in 4..3 * n {
                for v in 1..=3 {
                    link(p, v)
                }
            }
            for p in 7 * n..10 * n {
                link(3 * n, p)
            }
            n * n
        }
        "cached" => {
            for p in 3..3 * n {
                for v in 1..=2 {
                    link(p, v)
                }
            }
            for p in 7 * n..8 * n {
                link(5 * n, p)
            }
            n * n
        }
        "threshold" => {
            link(1, 2);
            for p in 5..3 * n {
                for v in [1, 3, 4] {
                    link(p, v)
                }
            }
            for p in 7 * n..10 * n {
                link(3 * n, p)
            }
            2 * a * n
        }
        "evict" => n * n - n + 1,
        _ => unreachable!(),
    };
    (edges, count)
}

fn known(name: &str, n: u64, lines: &[String; 7]) {
    let [_, switch, rent, paid, replay, full, restore] = lines;
    let visits = |s: &String| field(s, "pairs");
    let a = n / 3;
    match name {
        "decoy" if n >= 147 => {
            assert_eq!(field(switch, "events"), 38 * n / 3 - 6);
            assert_eq!(visits(switch), 3 * n + a - 3);
            assert_eq!(visits(rent), 9 * n + 2 + (n - 10) * (a + 1));
            assert!(visits(restore) < visits(rent));
        }
        "cached" if n >= 48 => {
            assert_eq!(field(full, "events"), 8 * n + 4 * a - 6);
            assert_eq!(visits(full), 2 * n + a - 1);
            assert_eq!(visits(paid), a * n + 2 * n - 2);
            assert_eq!(visits(replay), 6 * n - 1 + (n - 6) * (a + 2));
            assert_eq!(visits(restore), 6 * n - 1 + 2 * (n - 6));
        }
        "threshold" if n >= 132 => {
            let a = n / 6;
            assert_eq!(field(full, "events"), 82 * a - 6);
            assert_eq!(visits(full), 2 * n - 1);
            assert_eq!(visits(restore), 62 * a + n - 15);
        }
        "evict" if n >= 132 => {
            assert_eq!(field(restore, "history_retired"), 1);
            assert_eq!(field(restore, "contact_closed_columns"), 1);
        }
        _ => {}
    }
}

fn profile(name: &str, n: u64) {
    let (edges, count) = fixture(name, n);
    let left: Vec<_> = (5 * n..6 * n).map(|s| (TermId(s), 1)).collect();
    let right: Vec<_> = (6 * n..7 * n).map(|t| (TermId(t), 1)).collect();
    let axes = [left.as_slice(), right.as_slice()];
    let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
    for sweep in [Sweep::Row, Sweep::Column] {
        let lines = POLICIES.map(|plan| {
            let line = run(plan, &graph, axes, sweep, 8 << 20, Some(count));
            println!("contact_transfer {name} {n} {sweep:?} {line}");
            line
        });
        for line in &lines[1..] {
            for key in [
                "events",
                "seeks",
                "edges",
                "rounds",
                "contact_reserved",
                "contact_redeemed",
            ] {
                assert_eq!(
                    field(line, key),
                    field(&lines[0], key),
                    "{name} {n} {sweep:?} {key}"
                );
            }
        }
        for pair in [&lines[3..5], &lines[5..7]] {
            let delayed = &pair[1];
            assert_eq!(field(delayed, "history_bytes"), 20 * n);
            assert!(field(delayed, "history_nominations") <= n);
            if delayed.contains(r#""rent_state":"upgrade""#) {
                assert!(
                    field(delayed, "history_promotions") <= field(delayed, "history_nominations")
                );
                assert_eq!(
                    field(&pair[0], "contact_promotions"),
                    field(delayed, "contact_promotions")
                );
            }
        }
        if n == 192 {
            let line = run(
                Strategy::ContactRecover,
                &graph,
                axes,
                sweep,
                8 << 20,
                Some(count),
            );
            println!("contact_recover {name} {n} {sweep:?} {line}");
            super::window::recovered(&lines[6], &line);
        }
        if matches!(sweep, Sweep::Row) {
            known(name, n, &lines)
        }
        #[cfg(target_pointer_width = "64")]
        if n == 132 && name == "threshold" && matches!(sweep, Sweep::Row) {
            let low = field(&lines[0], "peak_bytes");
            let high = field(&lines[6], "peak_bytes");
            // Below the linked peak the request may stop before
            // admission, release the ledger, decline the roster or
            // successfully yield it at a later in-pivot growth.
            for cap in [
                108000,
                111000,
                113000,
                114000,
                118000,
                123000,
                128000,
                132000,
                137000,
                142000,
                147000,
                low - 1,
                low,
                low + 20 * n,
                low + (high - low) / 2,
                high - 1,
                high,
            ] {
                let (answer, line) = diagnostic(Strategy::ContactRestore, &graph, axes, sweep, cap);
                println!("contact_transfer_pressure {name} {n} {cap} {line}");
                if cap >= low - 1 {
                    assert_eq!(answer, Some(count));
                }
                if cap == low {
                    assert!(line.contains(r#""rank_released":true"#));
                    assert_eq!(field(&line, "rank_released_after"), 1422);
                    assert_eq!(field(&line, "rank_released_calls"), 1418);
                    assert!(field(&line, "pairs") < field(&lines[0], "pairs"));
                }
                if let Some(v) = answer {
                    assert_eq!(v, count);
                    assert_eq!(field(&line, "events"), field(&lines[0], "events"));
                    assert!(field(&line, "peak_bytes") <= cap);
                } else {
                    assert!(line.contains(r#""fallback":true"#));
                }
            }
        }
    }
}

#[test]
fn delayed_ownership_preserves_nominations_and_thresholds() {
    for n in [12, 132, 156, 192] {
        for name in ["decoy", "cached", "threshold", "evict"] {
            profile(name, n)
        }
    }
}
