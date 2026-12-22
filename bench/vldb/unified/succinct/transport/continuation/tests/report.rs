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
        events: [0; 4],
        range: [0; 9],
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
    assert!(rows + billed <= trace[8]);
    if matches!(
        policy,
        Purchase::Callback
            | Purchase::Cautious
            | Purchase::Remaining
            | Purchase::Reserved
            | Purchase::Fit
            | Purchase::FitQuarter
    ) {
        let [calls, accepted, skip, group] = trial.events;
        assert!(accepted <= calls && calls <= accepted + 1);
        assert!(accepted + delivered <= w.decoded && skip <= accepted);
        assert!(biggest <= group && group <= charged);
        if skip != 0 {
            assert!(rows > 0 && denied == 0);
        }
    } else {
        assert_eq!(trial.events, [0; 4]);
    }
    if rows != 0 {
        assert!(held > 0 && denied == 0);
        if trial.range[0] == 1 {
            assert!(
                trial.range[7] <= trace[7]
                    && reads <= trial.range[5]
                    && trial.range[5] <= trial.range[6]
            );
        } else {
            assert!(peak <= trace[7]);
        }
        match policy {
            Purchase::Off => panic!("off purchased a report"),
            Purchase::Eager => assert_eq!(billed, 0),
            Purchase::Match | Purchase::Callback | Purchase::Remaining | Purchase::Fit => {
                assert!(charged >= price && charged - price <= biggest)
            }
            Purchase::Quarter | Purchase::Cautious | Purchase::Reserved | Purchase::FitQuarter => {
                assert!(charged >= price * 4 && charged - price * 4 <= biggest)
            }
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
        for purchase in [
            Purchase::Eager,
            Purchase::Match,
            Purchase::Quarter,
            Purchase::Callback,
            Purchase::Cautious,
        ] {
            let (q, work) = run(rel, cfg, prefix, &expected, stop, purchase);
            assert!(work.read_bytes <= base.read_bytes + q[1]);
            if q[7] == 0 {
                assert_eq!(work, base);
            } else {
                assert!(q[2] <= base.read_bytes);
                if matches!(purchase, Purchase::Quarter | Purchase::Cautious) {
                    assert!(work.read_bytes * 4 <= base.read_bytes * 5);
                }
                if matches!(purchase, Purchase::Match | Purchase::Callback) {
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
fn callback_crosses_a_long_group_once_and_honors_stops_and_refusal() {
    let rows = (0..1025).map(|x| [MAX, 0, x]).collect::<Vec<_>>();
    let rel = unsigned(&rows, Orientation::Rows);
    let cfg = Plan {
        source: Source::Seeded,
        ..plan(PSO, false)
    };
    let (group, old) = run(&rel, cfg, &[], &rows, usize::MAX, Purchase::Match);
    for purchase in [Purchase::Callback, Purchase::Cautious] {
        let (invoice, w) = run(&rel, cfg, &[], &rows, usize::MAX, purchase);
        assert_eq!(invoice[7], 1);
        assert_eq!(invoice[11], 0);
        assert!(invoice[3] < invoice[0] && invoice[3] < group[3]);
        assert!(w.read_bytes < old.read_bytes);
        let cross = rows.len() - invoice[8] as usize;
        assert!(cross > 1 && cross + 1 < rows.len());
        eprintln!(
            "{purchase:?} old={group:?} new={invoice:?} crossing={cross} reads={} -> {}",
            old.read_bytes, w.read_bytes
        );
        for stop in [1, cross - 1, cross, cross + 1, rows.len()] {
            let (actual, work) = run(&rel, cfg, &[], &rows, stop, purchase);
            let base = run(&rel, cfg, &[], &rows, stop, Purchase::Off).1;
            assert_eq!(actual[7] > 0, stop > cross);
            assert_eq!(actual[8] as usize, stop.saturating_sub(cross));
            if stop <= cross {
                assert_eq!(work, base);
            } else {
                assert!(work.read_bytes <= base.read_bytes + actual[1]);
            }
        }
        let words = invoice[4] as usize / 4;
        for budget in [0, words - 1, words] {
            let cfg = Plan { budget, ..cfg };
            let (bill, work) = run(&rel, cfg, &[], &rows, usize::MAX, purchase);
            assert_eq!(bill[9], u64::from(budget < words));
            if budget < words {
                assert_eq!(work, old);
            } else {
                assert_eq!(work, w);
            }
        }
    }
}

#[test]
fn signed_callback_keeps_external_stops_on_both_sides_of_the_first_purchase() {
    let rows = input(true);
    let rel = build(&rows, true, true);
    for order in [SPO, PSO] {
        let expected = sorted(&rows, order);
        let cfg = Plan {
            source: Source::Staged,
            window: WindowMode::Refund,
            ..plan(order, true)
        };
        let result = |stop| run(&rel, cfg, &[], &expected, stop, Purchase::Callback);
        let (mut a, mut b) = (1, expected.len());
        assert!(result(b).0[7] > 0);
        while b - a > 1 {
            let mid = a + (b - a) / 2;
            if result(mid).0[7] != 0 {
                b = mid;
            } else {
                a = mid;
            }
        }
        for stop in b.saturating_sub(22).max(1)..=(b + 22).min(expected.len()) {
            let (bill, w) = result(stop);
            let base = run(&rel, cfg, &[], &expected, stop, Purchase::Off).1;
            assert_eq!(bill[7] > 0, stop >= b);
            if stop < b {
                assert_eq!(w, base);
            } else {
                assert!(w.read_bytes <= base.read_bytes + bill[1]);
            }
        }
    }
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
                    events: [0; 4],
                    range: [0; 9],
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

#[test]
fn complete_small_predicate_can_pay_after_its_final_output() {
    // Unqueried objects raise Q until the first threshold is reached
    // exactly as the last requested label is sent.
    for d in 1..128 {
        let mut all = (0..d).map(|i| [0, 0, i]).collect::<Vec<_>>();
        let wanted = all.clone();
        all.extend((0..1025).map(|i| [0, MAX, i]));
        let rel = unsigned(&all, Orientation::Rows);
        let cfg = Plan {
            source: Source::Seeded,
            ..plan(PSO, false)
        };
        let (q, measured) = run(&rel, cfg, &[0], &wanted, usize::MAX, Purchase::Callback);
        if q[7] > 0 && q[8] == 0 {
            let (paid, prior) = run(&rel, cfg, &[0], &wanted, usize::MAX, Purchase::Match);
            let (scoped, charged) = run(&rel, cfg, &[0], &wanted, usize::MAX, Purchase::Remaining);
            assert_eq!(scoped[7], 0);
            assert_eq!(charged, prior);
            assert_eq!(paid[7], 0);
            assert_eq!(prior.read_bytes + q[1], measured.read_bytes);
            assert!(measured.read_bytes > prior.read_bytes);
            assert_eq!(
                run(&rel, cfg, &[0], &wanted, d as usize, Purchase::Callback).1,
                prior
            );
            eprintln!(
                "last label d={d} old={paid:?} new={q:?} reads={} -> {}",
                prior.read_bytes, measured.read_bytes
            );
            return;
        }
    }
    panic!("expected an unconsumed callback purchase");
}

#[test]
fn contiguous_span_avoids_loading_unrelated_predicates_without_more_immutable_reads() {
    let mut wins = 0;
    for n in [8193usize, 16387] {
        let mut input = Vec::new();
        for s in 0u64..n as u64 {
            if s < 321 {
                input.push([s, 0, s % 79]);
                if s % 17 == 0 {
                    input.push([s, 0, MAX]);
                }
            }
            input.push([s, MAX, s * 71]);
        }
        let expected = input
            .iter()
            .filter(|t| t[1] == 0)
            .copied()
            .collect::<Vec<_>>();
        for axis in [
            Orientation::Rows,
            Orientation::Ternary(Some(3)),
            Orientation::Terminal(Terminal::First),
        ] {
            let rel = unsigned(&input, axis);
            for window in [WindowMode::Off, WindowMode::Refund] {
                let cfg = Plan {
                    source: Source::Seeded,
                    window,
                    ..plan(PSO, false)
                };
                let mut best = 0;
                for stop in [1, 31, 64, 129, 211, 320, expected.len(), usize::MAX] {
                    let (a, x) = run(&rel, cfg, &[0], &expected, stop, Purchase::Callback);
                    let (b, y) = run(&rel, cfg, &[0], &expected, stop, Purchase::Remaining);
                    assert!(y.read_bytes <= x.read_bytes);
                    assert!(b[1] <= a[1]);
                    if x.read_bytes != y.read_bytes {
                        wins += 1;
                        best = best.max(x.read_bytes - y.read_bytes);
                    }
                }
                if matches!(axis, Orientation::Rows) && window == WindowMode::Off {
                    assert!(best > 0);
                    eprintln!("sparse predicate control rows={n} scoped discount={best}");
                }
            }
        }
    }
    assert!(wins > 0);
}

#[test]
fn suffix_admission_uses_the_first_reservation_that_fits() {
    // One small predicate and many unrelated rows. The scalar prefix
    // is identical at every allowance because it has no packet credit.
    let mut input = Vec::new();
    for s in 0..8193u64 {
        if s < 321 {
            input.push([s, 0, s % 79]);
            if s % 17 == 0 {
                input.push([s, 0, MAX]);
            }
        }
        input.push([s, MAX, s * 71]);
    }
    let expected: Vec<_> = input.iter().filter(|t| t[1] == 0).copied().collect();
    let rel = unsigned(&input, Orientation::Rows);
    let cfg = Plan {
        source: Source::Seeded,
        ..plan(PSO, false)
    };
    let test =
        |budget, stop, policy| run(&rel, Plan { budget, ..cfg }, &[0], &expected, stop, policy);
    let (paid, reference) = test(cfg.budget, usize::MAX, Purchase::Remaining);
    assert!(paid[7] > 0);
    let (mut low, mut high) = (0, cfg.budget);
    while high - low > 1 {
        let q = low + (high - low) / 2;
        let (bill, _) = test(q, usize::MAX, Purchase::Fit);
        if bill[7] > 0 {
            high = q;
        } else {
            low = q;
        }
    }
    assert!(high > 1 && 4 * (high as u64) < paid[4]);
    let (rejected, old) = test(high, usize::MAX, Purchase::Remaining);
    assert_eq!(rejected[9], 1);
    assert_eq!(test(low, usize::MAX, Purchase::Fit), (rejected, old));
    assert_eq!(test(high, usize::MAX, Purchase::Fit), (paid, reference));
    assert!(reference.read_bytes < old.read_bytes);
    eprintln!(
        "suffix grant={} vs full={} reads {} -> {}",
        4 * high,
        paid[4],
        old.read_bytes,
        reference.read_bytes
    );
    for stop in 1..=expected.len() {
        let (_, base) = test(high, stop, Purchase::Off);
        for (prior, active, beta) in [
            (Purchase::Remaining, Purchase::Fit, 1),
            (Purchase::Reserved, Purchase::FitQuarter, 4),
        ] {
            let (old, _) = test(high, stop, prior);
            let candidate = test(high, stop, active);
            let (bill, work) = candidate;
            assert_eq!(candidate, test(cfg.budget, stop, prior));
            assert!(work.read_bytes <= base.read_bytes + bill[1]);
            assert!(beta * work.read_bytes <= (beta + 1) * base.read_bytes);
            if bill[7] != 0 {
                assert_eq!(old[9], 1);
            }
        }
    }
}
