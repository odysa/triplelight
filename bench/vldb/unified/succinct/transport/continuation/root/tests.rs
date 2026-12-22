use super::super::super::super::{tests::sorted, Orientation, Shape};
use super::super::WindowMode;
use super::*;
use crate::contract::{Index, Order, ORDERS};

const SPO: Order = ORDERS[0];
const PSO: Order = ORDERS[2];

fn data() -> Vec<Triple> {
    let mut rows = vec![];
    for s in 0..777 {
        for p in [0, 111, 124, u64::MAX] {
            if p == 111 && s % 3 == 1 || p == 124 && s % 5 == 2 {
                continue;
            }
            let n = if s == 322 && p == 111 {
                2048
            } else {
                1 + (s * 71 + p % 23) % 7
            };
            for j in 0..n {
                let o = if j == 0 && s % 31 == 0 {
                    u64::MAX
                } else {
                    (s * 31 + j * 511) % 8192
                };
                rows.extend([[if s == 776 { u64::MAX } else { s * 11 }, p, o]; 2]);
            }
        }
    }
    rows.sort_unstable();
    rows
}

fn relation(rows: &[Triple], axis: Orientation) -> Relation {
    let mut bytes = vec![];
    Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest: None },
    )
    .with_source_ranks()
    .write(&mut bytes)
    .unwrap();
    Relation::open_reader(&mut bytes.as_slice(), bytes.len(), 1 << 22).unwrap()
}

fn query(
    relation: &Relation,
    plan: Plan,
    prefix: &[u64],
    reference: &[Triple],
    stop: usize,
) -> ([u64; 28], Work) {
    let mut seen = 0;
    let mut w = Work {
        decoded: 7,
        read_bytes: 17,
        ..Work::default()
    };
    let trace = relation
        .root_scan(plan, prefix, &mut w, &mut |row| {
            assert_eq!(row, reference[seen]);
            seen += 1;
            seen < stop
        })
        .unwrap();
    assert_eq!(seen, reference.len().min(stop));
    assert_eq!(w.decoded, 7 + seen as u64);
    w.decoded -= 7;
    w.read_bytes -= 17;
    assert!(trace[7] <= plan.budget as u64 * 4);
    assert!(trace[17] <= trace[16] && trace[17] <= trace[18]);
    assert!(trace[16] <= 2 * trace[18]);
    assert!(trace[23] <= trace[24]);
    assert!(trace[14] + trace[23] <= trace[21] / 4 + trace[25]);
    assert!(trace[21] >= trace[25]);
    assert_eq!(w.sorted, relation.bands.unsigned_packet_sort(trace[16]));
    if seen <= 64 {
        assert_eq!(trace[7], 0);
        assert_eq!(trace[14], 0);
    }
    (trace, w)
}

fn check(
    relation: &Relation,
    plan: Plan,
    prefix: &[u64],
    reference: &[Triple],
    stop: usize,
) -> u64 {
    let (base, original) = query(relation, plan, prefix, reference, stop);
    let mut accepted = 0;
    for window in [
        WindowMode::Prepaid,
        WindowMode::Refund,
        WindowMode::Observed,
    ] {
        let (trace, w) = query(relation, Plan { window, ..plan }, prefix, reference, stop);
        if plan.source.ranked() {
            let (baseline, scalar) = query(
                relation,
                Plan {
                    source: Source::Scalar,
                    window,
                    ..plan
                },
                prefix,
                reference,
                stop,
            );
            assert!(trace[9] <= baseline[9]);
            assert!(trace[5] <= trace[4] && trace[4] <= 2 * (trace[3] + trace[5]) + trace[6]);
            if trace[10] == 0 {
                assert!(w.read_bytes <= scalar.read_bytes);
                assert_eq!(w.read_bytes - trace[9], scalar.read_bytes - baseline[9]);
            } else {
                assert_eq!(plan.order, PSO);
                assert!(prefix.is_empty());
                assert!(trace[11] <= 1);
                assert!(trace[6] == 0 || plan.source == Source::Seeded);
            }
        }
        assert_eq!(&trace[8..10], &base[8..10]);
        assert!(trace[21] <= original.read_bytes);
        if window == WindowMode::Observed {
            let scalar = trace[21] - trace[25];
            assert!(scalar + trace[9] + trace[14] + trace[23] <= w.read_bytes);
        }
        assert!(w.read_bytes + trace[25] <= original.read_bytes + trace[14] + trace[23]);
        assert!(4 * w.read_bytes <= 5 * original.read_bytes);
        if w.decoded <= 64 || plan.budget == 0 {
            assert_eq!(w, original);
        }
        accepted += trace[15];
    }
    accepted
}

#[test]
fn independent_ordered_prefixes_cover_both_sources_limits_and_mixed_projections() {
    let rows = data();
    for axis in [
        Orientation::Rows,
        Orientation::BranchDepth(3),
        Orientation::Ternary(Some(5)),
        Orientation::Binary,
    ] {
        let full_projection = matches!(axis, Orientation::Binary);
        let index = relation(&rows, axis);
        let mut windows = 0;
        for order in [SPO, PSO] {
            let sorted = sorted(&rows, order);
            let mut prefixes = vec![vec![]];
            if order == PSO {
                prefixes.extend([0, 111, 123, u64::MAX].map(|v| vec![v]));
            }
            for prefix in prefixes {
                let key = order[prefix.len()];
                for bounds in [
                    (0, None),
                    (15, Some(6541)),
                    (u64::MAX, None),
                    (29, Some(29)),
                ] {
                    let reference = sorted
                        .iter()
                        .filter(|r| {
                            (prefix.is_empty() || r[1] == prefix[0])
                                && bounds.0 <= r[key]
                                && bounds.1.is_none_or(|hi| r[key] < hi)
                        })
                        .copied()
                        .collect::<Vec<_>>();
                    for source in [
                        Source::Scalar,
                        Source::Stream,
                        Source::Rank,
                        Source::Ordinal,
                        Source::Probe,
                        Source::Combined,
                        Source::Seeded,
                    ] {
                        let plan = Plan {
                            order,
                            bounds,
                            source,
                            window: WindowMode::Off,
                            delay: 0,
                            budget: 1 << 20,
                        };
                        for stop in [1, 63, 64, 65, 257, 2049, usize::MAX] {
                            windows += check(&index, plan, &prefix, &reference, stop);
                        }
                    }
                }
            }
        }
        if !full_projection {
            assert!(windows > 0);
        }
    }
}

#[test]
fn oversubscribed_pages_refuse_before_spending_and_skip_untouched_predicates() {
    let mut rows = data();
    let end = rows.len();
    for p in 200..1860 {
        rows.push([10_000, p, 0]);
    }
    rows.sort_unstable();
    let reference = sorted(&rows, SPO);
    let index = relation(&rows, Orientation::Rows);
    for budget in [0, 1, 64, 128, 512, 1024, 2048, 8192, 65536] {
        let plan = Plan {
            order: SPO,
            bounds: (0, None),
            source: Source::Stream,
            window: WindowMode::Off,
            delay: 0,
            budget,
        };
        for stop in [64, 4096, end] {
            check(&index, plan, &[], &reference, stop);
        }
        let (trace, _) = query(
            &index,
            Plan {
                window: WindowMode::Refund,
                ..plan
            },
            &[],
            &reference,
            4096,
        );
        assert!(trace[2] <= 2);
        if budget == 65536 {
            assert_eq!(trace[2], 2);
        }
    }
}

#[test]
fn unsupported_orders_and_encodings_do_not_change_work_or_reach_the_sink() {
    let rows = data();
    let base = Plan {
        order: SPO,
        bounds: (0, None),
        source: Source::Stream,
        window: WindowMode::Refund,
        delay: 0,
        budget: 1024,
    };
    let plain = relation(&rows, Orientation::Rows);
    let transposed = Relation::residual::<u32>(
        &rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape {
            axis: Orientation::Objects,
            forest: None,
        },
    );
    let cases: [(&Relation, Plan, &[u64]); 5] = [
        (&plain, base, &[0]),
        (
            &plain,
            Plan {
                order: ORDERS[3],
                ..base
            },
            &[],
        ),
        (
            &plain,
            Plan {
                source: Source::Staged,
                ..base
            },
            &[],
        ),
        (
            &plain,
            Plan {
                window: WindowMode::Fixed,
                ..base
            },
            &[],
        ),
        (&transposed, base, &[]),
    ];
    for (index, policy, prefix) in cases {
        let mut w = Work::default();
        assert!(index
            .root_scan(policy, prefix, &mut w, &mut |_| unreachable!())
            .is_none());
        assert_eq!(w, Work::default());
    }
}

#[test]
fn a_continuous_ps_cursor_redeems_credit_across_short_predicates() {
    let rows: Vec<_> = (0..8192)
        .map(|s| [s, 31 * s % 128, 317 * s % 65537])
        .collect();
    let expected = sorted(&rows, PSO);
    let index = relation(&rows, Orientation::Rows);
    let plan = Plan {
        order: PSO,
        bounds: (0, None),
        source: Source::Rank,
        window: WindowMode::Refund,
        delay: 0,
        budget: 1 << 20,
    };
    let (old, _) = query(&index, plan, &[], &expected, usize::MAX);
    assert_eq!(old[15], 0);
    for source in [Source::Ordinal, Source::Combined, Source::Seeded] {
        let (t, _) = query(&index, Plan { source, ..plan }, &[], &expected, usize::MAX);
        assert_eq!((t[10], t[11], t[0]), (1, 1, 127));
        assert_eq!(t[6], if source == Source::Seeded { 6 } else { 0 });
        assert!(t[15] > 0 && t[16] == t[17]);
        assert!(t[9] < old[9]);
        for budget in [0, 1, 64, 8192] {
            let candidate = Plan {
                source,
                budget,
                window: WindowMode::Off,
                ..plan
            };
            for stop in [1, 31, 64, 65, 1025] {
                check(&index, candidate, &[], &expected, stop);
            }
        }
    }
}
