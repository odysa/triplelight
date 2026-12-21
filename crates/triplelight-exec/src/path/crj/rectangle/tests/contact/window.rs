//! A weighted two-by-two ablation. Hash indexing and retention of
//! completed row searches are independent choices.
use super::*;

const CONTROLS: [Strategy; 4] = [
    Strategy::ContactRetire,
    Strategy::ContactSorted,
    Strategy::ContactWindow,
    Strategy::ContactCompact,
];

pub(super) fn equivalent(control: &str, candidate: &str) {
    for metric in [
        "events",
        "edges",
        "rounds",
        "seeks",
        "sources",
        "targets",
        "pairs",
        "contact_reserved",
        "contact_redeemed",
        "contact_bulk",
        "contact_unopened",
        "contact_reverse_pairs",
        "contact_closed_rows",
        "contact_closed_columns",
        "contact_future_pairs",
        "contact_replaced_pairs",
        "contact_forward_pairs",
        "contact_negative_pairs",
    ] {
        assert_eq!(field(control, metric), field(candidate, metric), "{metric}");
    }
    fn digest(s: &str) -> Option<&str> {
        s.split_once(r#""demand_sha256":""#)?.1.split('"').next()
    }
    assert_eq!(digest(control), digest(candidate));
}

pub(super) fn recovered(control: &str, candidate: &str) {
    equivalent(control, candidate);
    for key in [
        "history_nominations",
        "history_promotions",
        "history_assignments",
        "history_retired",
        "rent_rows",
        "rent_calls",
        "rent_events",
        "rent_request",
        "rent_refund",
        "contact_promotions",
        "rank_assignments",
    ] {
        assert_eq!(field(control, key), field(candidate, key), "{key}");
    }
    assert!(field(candidate, "window_resumed") > 0);
    assert!(field(candidate, "factor_bytes") < field(control, "factor_bytes"));
}

#[test]
fn private_chains_restore_one_arrival_without_a_second_purchase() {
    for (n, depth) in [(12, 2), (208, 9), (208, 21)] {
        let mut edges = vec![];
        let side = (depth + 1) * n;
        let mut left = vec![];
        let mut right = vec![];
        for i in 0..n {
            let s = 2 + i * (depth + 1);
            let t = s + side;
            left.push((TermId(s), i % 3 + 1));
            right.push((TermId(t), i % 5 + 1));
            for d in 0..depth {
                edges.push([s + d, 8, s + d + 1]);
                edges.push([t + d + 1, 8, t + d]);
            }
            edges.push([s + depth, 8, 1]);
            edges.push([1, 8, t + depth]);
        }
        let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
        let total =
            left.iter().map(|(_, w)| w).sum::<u64>() * right.iter().map(|(_, w)| w).sum::<u64>();
        let axes = [left.as_slice(), right.as_slice()];
        for sweep in [Sweep::Row, Sweep::Column] {
            let lines = CONTROLS.map(|plan| {
                let line = run(plan, &graph, axes, sweep, 16 << 20, Some(total));
                println!("contact_window chains {n} {depth} {sweep:?} {line}");
                line
            });
            for (i, line) in lines.iter().enumerate() {
                equivalent(&lines[0], line);
                assert_eq!(
                    field(line, "factor_bytes"),
                    2560 + if i & 1 == 0 { 512 * n } else { 192 * n }
                );
                if i >= 2 {
                    assert_eq!(field(line, "window_bytes"), 8 * n);
                    assert_eq!(field(line, "window_resumed"), n);
                    assert_eq!(field(line, "window_released") > 0, n > 192);
                }
            }
            if n > 192 {
                let linked = field(&lines[0], "peak_bytes");
                let compact = field(&lines[3], "peak_bytes");
                assert!(compact < linked);
                for plan in CONTROLS {
                    let (answer, line) = diagnostic(plan, &graph, axes, sweep, compact);
                    println!(
                        "contact_window_pressure chains {n} {depth} {sweep:?} {compact} {line}"
                    );
                    if let Some(value) = answer {
                        assert_eq!(value, total);
                        assert!(field(&line, "peak_bytes") <= compact);
                        equivalent(&lines[0], &line)
                    } else {
                        assert!(line.contains(r#""fallback":true"#));
                    }
                    if plan == Strategy::ContactCompact {
                        assert_eq!(answer, Some(total))
                    }
                }
            }
        }
    }
}

#[test]
fn ordered_controls_require_strict_positive_factor_bags() {
    let graph = Triples::new(&[[1, 8, 2], [2, 8, 1]]);
    let cfg = Config {
        mode: Mode::Meeting,
        trace: None,
        log: None,
    };
    let one = [(TermId(1), 1)];
    for plan in [Strategy::ContactSorted, Strategy::ContactCompact] {
        for invalid in [
            vec![(TermId(0), 1)],
            vec![(TermId(1), 0)],
            vec![(TermId(2), 1), (TermId(1), 2)],
            vec![(TermId(1), 1), (TermId(1), 2)],
        ] {
            for sweep in [Sweep::Row, Sweep::Column] {
                let batch = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
                let demand = Weighted::new([one.as_slice(), invalid.as_slice()]).unwrap();
                assert_eq!(demand.count(&graph, batch, sweep, plan, None, None), None);
            }
        }
        let batch = Crj::new(&graph, positive(false), &cfg, None, 0, None).unwrap();
        assert_eq!(
            count_product(batch, [2, 1], plan, None, || panic!(
                "unchecked flat occurrence bag admitted"
            )),
            None
        );
    }
}
