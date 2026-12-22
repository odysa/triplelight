//! Exercise completion inside both cursors with early stops, mixed
//! populations and a deliberately unaffordable scratch allowance.
use super::super::super::super::bands::Terminal;
use super::*;

fn run(
    rel: &Relation,
    cfg: Plan,
    prefix: &[u64],
    expected: &[Triple],
    stop: usize,
    policy: Purchase,
) -> ([u64; 12], Work) {
    let mut trial = Trial {
        policy,
        roles: Roles::default(),
        receipt: [0; 12],
    };
    let mut n = 0;
    let mut send = |x| {
        assert_eq!(x, expected[n]);
        n += 1;
        n < stop
    };
    let mut w = Work::default();
    let trace = if rel.bands.is_detached() {
        rel.frontier_report(cfg, prefix, &mut w, &mut send, &mut trial)
    } else {
        rel.root_report(cfg, prefix, &mut w, &mut send, &mut trial)
    }
    .unwrap();
    assert_eq!(n, stop.min(expected.len()));
    assert_eq!(w.decoded, n as u64);
    let [price, reads, charged, biggest, peak, held, edges, rows, delivered, denied, old, billed] =
        trial.receipt;
    assert!(reads <= price && peak >= held && biggest <= charged);
    assert!(trace[7] <= 4 * cfg.budget as u64);
    assert!(old <= trace[16]);
    assert!(rows <= edges && delivered <= w.decoded);
    if rows != 0 {
        assert!(held > 0 && peak <= trace[7] && denied == 0);
        match policy {
            Purchase::Off => panic!("off purchased a report"),
            Purchase::Eager => assert_eq!(billed, 0),
            Purchase::Match => assert!(charged >= price && charged - price <= biggest),
            Purchase::Quarter => assert!(charged >= price * 4 && charged - price * 4 <= biggest),
        }
    } else {
        assert_eq!((reads, delivered), (0, 0));
    }
    (trial.receipt, w)
}

fn compare(rel: &Relation, cfg: Plan, prefix: &[u64], rows: &[Triple]) -> usize {
    let [a, b, _] = cfg.order;
    let axis = if prefix.is_empty() { a } else { b };
    let expected = sorted(rows, cfg.order)
        .into_iter()
        .filter(|x| {
            prefix.first().is_none_or(|p| *p == x[a])
                && x[axis] >= cfg.bounds.0
                && cfg.bounds.1.is_none_or(|end| x[axis] < end)
        })
        .collect::<Vec<_>>();
    let mut buys = 0;
    for stop in [1, 31, 257, usize::MAX] {
        let (_, base) = run(rel, cfg, prefix, &expected, stop, Purchase::Off);
        for purchase in [Purchase::Eager, Purchase::Match, Purchase::Quarter] {
            let (q, work) = run(rel, cfg, prefix, &expected, stop, purchase);
            assert!(work.read_bytes <= base.read_bytes + q[1]);
            if q[7] == 0 {
                assert_eq!(work, base);
            } else {
                assert!(q[2] <= base.read_bytes);
                if purchase == Purchase::Quarter {
                    assert!(work.read_bytes * 4 <= base.read_bytes * 5);
                }
                if purchase == Purchase::Match {
                    assert!(work.read_bytes <= 2 * base.read_bytes);
                    buys += 1;
                }
            }
        }
    }
    buys
}

fn material(k: u64) -> Vec<Triple> {
    let mut rows = vec![];
    for x in 0..k {
        let s = if x % 65 == 0 { MAX } else { x % 65 };
        let o = if x == k - 1 { MAX } else { x * 3 };
        rows.extend([[s, 0, o]; 2]);
        if x % 3 == 1 {
            rows.push([s, MAX, o]);
        }
        if x % 7 == 0 {
            rows.push([x, 73, o]);
        }
    }
    rows.sort_unstable();
    rows
}

fn unsigned(rows: &[Triple], axis: Orientation) -> Relation {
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
    Relation::open_reader(&mut bytes.as_slice(), bytes.len(), 1 << 23).unwrap()
}

#[test]
fn paid_report_keeps_group_order_across_cuts_ternary_and_shortened_leaves() {
    for k in [5, 129, 587, 1040] {
        let rows = material(k);
        for axis in [
            Orientation::Rows,
            Orientation::BranchDepth(1),
            Orientation::Ternary(None),
            Orientation::Ternary(Some(4)),
            Orientation::Branch,
            Orientation::Terminal(Terminal::Force),
            Orientation::Terminal(Terminal::Project),
        ] {
            let rel = unsigned(&rows, axis);
            let mut buys = 0;
            for (order, prefix, bounds) in [
                (SPO, vec![], (0, None)),
                (PSO, vec![], (0, None)),
                (PSO, vec![73], (1, Some(440))),
                (PSO, vec![MAX], (0, None)),
            ] {
                for window in [WindowMode::Refund, WindowMode::Off] {
                    let cfg = Plan {
                        source: Source::Seeded,
                        bounds,
                        window,
                        ..plan(order, false)
                    };
                    buys += compare(&rel, cfg, &prefix, &rows);
                }
            }
            if k >= 587 {
                assert!(buys > 0)
            }
        }
    }
}

#[test]
fn signed_frontier_never_restages_a_paid_or_untouched_owner() {
    let rows = input(true);
    for signed in [false, true] {
        for local in [false, true] {
            let rel = build(&rows, local, signed);
            let mut buys = 0;
            for (order, prefix) in [
                (SPO, vec![]),
                (PSO, vec![]),
                (PSO, vec![MAX]),
                (PSO, vec![73]),
            ] {
                let cfg = Plan {
                    source: Source::Staged,
                    window: WindowMode::Refund,
                    ..plan(order, true)
                };
                buys += compare(&rel, cfg, &prefix, &rows);
                compare(
                    &rel,
                    Plan {
                        bounds: (99, Some(MAX)),
                        ..cfg
                    },
                    &prefix,
                    &rows,
                );
            }
            assert!(buys > 0);
        }
    }
}

#[test]
fn singleton_marker_elision_and_exact_scratch_refusal() {
    for (n, stride) in [(1025, 1025), (1040, 65), (4160, 65)] {
        let mut rows = (0..n).map(|x| [x % stride, 0, x]).collect::<Vec<_>>();
        rows.sort_unstable();
        let rel = unsigned(&rows, Orientation::Terminal(Terminal::Singleton));
        assert!(rel.bands.is_singleton());
        let cfg = Plan {
            source: Source::Seeded,
            ..plan(SPO, false)
        };
        let (q, _) = run(&rel, cfg, &[], &rows, usize::MAX, Purchase::Match);
        let words = q[4] as usize / 4;
        for budget in [0, words - 1, words, words + 1] {
            let cfg = Plan { budget, ..cfg };
            let (bill, observed) = run(&rel, cfg, &[], &rows, usize::MAX, Purchase::Eager);
            assert_eq!(bill[9], u64::from(budget < words));
            assert_eq!(bill[7] > 0, budget >= words);
            if budget < words {
                assert_eq!(
                    observed,
                    run(&rel, cfg, &[], &rows, usize::MAX, Purchase::Off).1
                );
            }
        }
    }
}

#[test]
fn one_long_group_witnesses_the_boundary_overshoot() {
    let rows = (0..1025).map(|x| [MAX, 0, x]).collect::<Vec<_>>();
    let rel = unsigned(&rows, Orientation::Rows);
    let cfg = Plan {
        source: Source::Seeded,
        ..plan(PSO, false)
    };
    let (q, _) = run(&rel, cfg, &[], &rows, usize::MAX, Purchase::Match);
    assert_eq!(q[2], q[3]);
    assert_eq!(q[7], 0);
    assert!(q[3] > 16 * q[0]);
}

#[test]
fn role_witnesses_preserve_payment_points_and_signed_heads() {
    for signed in [false, true] {
        let mut rows = if signed { input(true) } else { material(2049) };
        // Force irregular role alphabets without changing graph order.
        for x in &mut rows {
            for term in x {
                if *term != MAX {
                    *term = *term * 7 + *term % 3;
                }
            }
        }
        let rel = if signed {
            build(&rows, true, true)
        } else {
            unsigned(&rows, Orientation::Terminal(Terminal::Project))
        };
        for order in [SPO, PSO] {
            let expected = sorted(&rows, order);
            let cfg = Plan {
                window: WindowMode::Refund,
                source: if signed {
                    Source::Staged
                } else {
                    Source::Seeded
                },
                ..plan(order, true)
            };
            let mut previous = u64::MAX;
            let mut initial = None;
            for mode in ["off", "last", "held", "table"] {
                let mut trial = Trial {
                    policy: Purchase::Match,
                    receipt: [0; 12],
                    roles: Roles::named(mode).unwrap(),
                };
                let mut w = Work::default();
                let mut seen = 0;
                let mut emit = |t| {
                    assert_eq!(expected[seen], t);
                    seen += 1;
                    true
                };
                let mut trace = if signed {
                    rel.frontier_report(cfg, &[], &mut w, &mut emit, &mut trial)
                } else {
                    rel.root_report(cfg, &[], &mut w, &mut emit, &mut trial)
                }
                .unwrap();
                assert_eq!(seen, expected.len());
                assert!(w.read_bytes <= previous);
                previous = w.read_bytes;
                trace[7] -= trial.roles.heap();
                assert_eq!(
                    *initial.get_or_insert((trace, trial.receipt)),
                    (trace, trial.receipt)
                );
            }
        }
    }
}
