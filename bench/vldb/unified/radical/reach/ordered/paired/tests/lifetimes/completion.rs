//! These are three hand-picked profiles. See the fixed examples in
//! study/fixtures/head_pairs/completion.md before interpreting the peaks.
use super::*;

const STRIPS: &str = "RRCCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRC";

fn witnesses(result: &Replay, rows: &[Triple], trace: bool, mass: u128) {
    let product = result.product();
    assert_eq!(product.count(), mass);
    assert_eq!(product.stats().rectangles, rows.len());
    assert!(product.stats().funded);
    if !trace {
        assert_eq!(result.path_ids(), 0);
        assert_eq!(product.pairs().count(), 0);
        return;
    }
    // The two ID intervals are disjoint. No target has a successor.
    // Each path is one original triple and the requested edge is unique.
    let mut path = Vec::with_capacity(result.path_ids());
    let mut iter = product.pairs();
    let mut total = 0u128;
    for &[s, p, t] in rows {
        let (i, j, proof) = iter.next().unwrap();
        path.clear();
        assert_eq!(p, P);
        assert_eq!(proof.rectangle(), (i..i + 1, j..j + 1));
        assert_eq!(proof.edges(), 1);
        assert!(proof.path(i, j, &mut path));
        assert_eq!(path, [s, t]);
        let (a, u) = product.sources()[i];
        let (b, v) = product.targets()[j];
        assert_eq!((a, b), (s, t));
        total += u128::from(u) * u128::from(v);
    }
    assert!(iter.next().is_none());
    assert_eq!(total, mass);
}

fn example(missing: &[usize], supplied: &str, weight: u128, trace: bool, caps: &[usize]) {
    let n = missing.len();
    let left: Vec<Endpoint> = (0..n as u64).map(|i| (i, 1 + i % 3)).collect();
    let right: Vec<Endpoint> = (0..n as u64).map(|j| (n as u64 + j, 1 + j % 5)).collect();
    let mut rows = Vec::new();
    let mut omitted = 0u128;
    for (i, &(s, u)) in left.iter().enumerate() {
        for (j, &(t, v)) in right.iter().enumerate() {
            if missing[i] == j {
                omitted += u128::from(u) * u128::from(v);
            } else {
                rows.push([s, P, t]);
            }
        }
    }
    let sum = |axis: &[Endpoint]| axis.iter().map(|x| u128::from(x.1)).sum::<u128>();
    assert_eq!(sum(&left) * sum(&right) - omitted, weight);
    let direct: u128 = rows
        .iter()
        .map(|&[s, _, t]| u128::from(1 + s % 3) * u128::from(1 + (t - n as u64) % 5))
        .sum();
    assert_eq!(direct, weight);
    assert_eq!(rows.len(), n * (n - 1));
    let db = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    let strip = Policy::Funded.strip(P, &left, &right, trace);
    let run = |order: Order, limit, w: &mut Work| strip.replay(&db, order, limit, w);
    let mut input = Work::default();
    let profile = run(Order::Rows, LIMIT, &mut input).unwrap().unwrap();
    witnesses(&profile, &rows, trace, weight);
    assert_eq!(profile.product().stats().classes, [n, n]);
    let mut planning = Work::default();
    let best = profile.optimize(LIMIT, &mut planning).unwrap();
    let (fixed, retained, _) = profile.charges();
    let prior_peak = profile.product().stats().reserved;
    let plan_peak = prior_peak.max(retained + best.workspace);
    drop(profile);
    println!("control n={n} proof={trace} fixed={fixed} profile={prior_peak} retained={retained} read={} workspace={} planner_reads={} planner_buffered={} prior={plan_peak} optimum={} word={} supplied={supplied}",
        input.read_bytes,best.workspace,planning.read_bytes,planning.buffered,best.peak,best.word);
    for (policy, order) in [
        ("rows", Order::Rows),
        ("columns", Order::Columns),
        ("online", Order::Online),
        ("external", Order::External),
        ("supplied", Order::Strips(supplied)),
        ("oracle", Order::Strips(&best.word)),
    ] {
        let mut baseline = Work::default();
        let reference = run(order, LIMIT, &mut baseline).unwrap().unwrap();
        witnesses(&reference, &rows, trace, weight);
        assert_eq!(input, baseline);
        let peak = reference.product().stats().reserved;
        if policy == "oracle" {
            assert_eq!(peak, best.peak);
        }
        assert!(peak >= best.peak);
        drop(reference);
        for &limit in caps {
            let mut measured = Work::default();
            match run(order, limit, &mut measured) {
                Ok(Some(replay)) => {
                    assert!(peak <= limit);
                    assert_eq!(replay.product().stats().reserved, peak);
                    assert_eq!(measured, baseline);
                    witnesses(&replay, &rows, trace, weight);
                    println!("cut n={n} proof={trace} cap={limit} policy={policy} peak={peak} read={} bound=0 mass={weight} edges={} paths={} status=ok", measured.read_bytes,rows.len(),replay.product().pairs().count());
                }
                Err(Failure::Budget {
                    bound,
                    limit: reported,
                }) => {
                    assert_eq!(limit, reported);
                    assert!(limit < peak && bound > limit as u128 && bound <= peak as u128);
                    assert!(measured.read_bytes <= baseline.read_bytes);
                    println!("cut n={n} proof={trace} cap={limit} policy={policy} peak={peak} read={} bound={bound} mass=- edges=- paths=- status=refused", measured.read_bytes);
                }
                _ => panic!("unexpected output for {policy} n={n} proof={trace} cap={limit}"),
            }
        }
    }
}

#[test]
fn funded_completion_at_profile_derived_cutoffs() {
    let identity: Vec<_> = (0..32).collect();
    example(&identity, STRIPS, 5674, false, &[384 * 1024, 338317]);
    example(&identity, STRIPS, 5674, true, &[640 * 1024]);
    example(&[2, 3, 1, 0], "CCCRRR", 52, false, &[110 * 1024]);
    example(
        &[0, 1, 2, 5, 7, 6, 4, 3],
        "RRCCRCRCCCRRRC",
        275,
        false,
        &[128 * 1024],
    );
}
