//! Private tapes can reuse a retired root's arrival storage without
//! changing the visit order. Shared chains make all reverse keys highly
//! correlated across roots. Self-loops add duplicate enrollments.
use super::*;

const ARMS: [Strategy; 2] = [Strategy::ContactTrim, Strategy::ContactRobin];

fn audit(line: &str) {
    let metric = |k: &str| field(line, k);
    let active = matches!(
        crate::path::crj::frames::layout(),
        crate::path::crj::index::Layout::Hash
    );
    assert!(line.contains(&format!(r#""robin_active":{active}"#)));
    if !active {
        assert!(!line.contains(r#""robin_insert""#));
        return;
    }
    for key in [
        "reclaim_pending",
        "reclaim_scans",
        "reclaim_records",
        "reclaim_slots",
    ] {
        assert_eq!(metric(key), 0);
    }
    let inserted = metric("robin_insert");
    let erased = metric("robin_erased");
    let reused = metric("robin_reused");
    let steps = metric("robin_insert_steps") + metric("robin_rebuild_steps");
    let shifts = metric("robin_shifted");
    let locates = metric("robin_located");
    assert_eq!(erased, metric("reclaim_marked"));
    assert!(reused <= erased && erased <= inserted);
    assert_eq!(
        steps,
        metric("robin_remaining") + metric("robin_reset") + shifts + locates
    );
    assert!(metric("robin_insert_swaps") <= metric("robin_insert_steps"));
    assert!(metric("robin_rebuild_swaps") <= metric("robin_rebuild_steps"));
    assert!(metric("robin_duplicates") <= metric("robin_duplicate_reads"));
}

fn run_case(
    name: &str,
    n: u64,
    d: u64,
    arcs: &[[u64; 3]],
    a: &[(TermId, u64)],
    b: &[(TermId, u64)],
    expected: u64,
) {
    let graph = crate::bgp::sorted_probe_tests::indexed(arcs);
    let axes = [a, b];
    for sweep in [Sweep::Row, Sweep::Column] {
        let [trim, robin] = ARMS.map(|plan| {
            let line = run(plan, &graph, axes, sweep, 128 << 20, Some(expected));
            println!("contact_robin {name} {n} {d} {sweep:?} {expected} full {line}");
            line
        });
        reclaim::same_paid(&trim, &robin);
        audit(&robin);
        for key in [
            "pairs",
            "contact_closed_rows",
            "contact_closed_columns",
            "reclaim_marked",
            "contact_future_pairs",
            "contact_forward_pairs",
        ] {
            assert_eq!(field(&robin, key), field(&trim, key), "{key}");
        }
        if name == "delay" {
            let arrivals = n + 2 * d + 1;
            assert_eq!(field(&robin, "events"), 2 * (n + 2 * arrivals));
            assert_eq!(field(&robin, "pairs"), n);
            assert_eq!(field(&robin, "reclaim_marked"), arrivals);
            if robin.contains(r#""robin_active":true"#) {
                assert_eq!(field(&robin, "robin_insert"), arrivals);
                assert_eq!(field(&robin, "robin_reused"), d);
            }
        } else if name != "cycles" {
            let duplicates = if name == "loop" { n * d } else { 0 };
            assert_eq!(field(&robin, "pairs"), n);
            assert_eq!(field(&robin, "events"), 2 * (n * (2 * d + 1) + duplicates));
            assert_eq!(field(&robin, "contact_closed_columns"), n);
            assert_eq!(field(&robin, "contact_closed_rows"), n);
            assert_eq!(field(&robin, "reclaim_marked"), n * d);
            if robin.contains(r#""robin_active":true"#) {
                let width = n + d - 1;
                assert_eq!(field(&robin, "robin_insert"), n * d);
                assert_eq!(field(&robin, "robin_reused"), n * d - width);
                assert_eq!(field(&robin, "robin_duplicates"), duplicates);
                assert_eq!(field(&robin, "robin_remaining"), 0);
                assert_eq!(field(&robin, "robin_initializations"), 4 * width - 8);
                assert_eq!(field(&robin, "robin_sample_reads"), 4 * width - 8);
            }
        }
        if n > 128 || matches!(sweep, Sweep::Column) {
            continue;
        }
        let mut caps = Vec::new();
        for line in [&trim, &robin] {
            let peak = field(line, "peak_bytes");
            caps.extend([peak - 1, peak]);
        }
        caps.sort_unstable();
        caps.dedup();
        for cap in caps {
            for plan in ARMS {
                let (value, line) = diagnostic(plan, &graph, axes, sweep, cap);
                println!("contact_robin {name} {n} {d} {sweep:?} {expected} {cap} {line}");
                if let Some(count) = value {
                    assert_eq!(count, expected);
                    if !line.contains(r#""contact_index_declined":true"#) {
                        reclaim::same_paid(&trim, &line);
                    }
                } else {
                    assert!(line.contains(r#""fallback":true"#));
                }
                if line.contains(r#""contact_policy":"robin""#) {
                    audit(&line)
                }
            }
        }
    }
}

fn shared(width: u64, repeated: bool) {
    let d = width / 8;
    let n = width + 1 - d;
    let mut arcs = Vec::new();
    let mut a = Vec::new();
    let mut b = Vec::new();
    let x = 2 * n + 1;
    let y = x + d;
    for i in 0..n {
        a.push((TermId(i + 1), i % 3 + 1));
        b.push((TermId(n + i + 1), i % 5 + 1));
        arcs.extend([[i + 1, 8, x], [y, 8, n + i + 1]]);
    }
    for k in 1..d {
        arcs.extend([[x + k - 1, 8, x + k], [y + k, 8, y + k - 1]]);
    }
    if repeated {
        arcs.extend((x..y + d).map(|v| [v, 8, v]));
    }
    run_case(
        if repeated { "loop" } else { "shared" },
        n,
        d,
        &arcs,
        &a,
        &b,
        0,
    );
}

#[test]
fn disjoint_chains_reuse_all_but_the_peak_simultaneous_prefixes() {
    for width in [16, 32, 128] {
        for duplicate in [false, true] {
            shared(width, duplicate)
        }
    }
}

/// Recycling entries can delay column growth until after a larger
/// row has opened. Isolated peak bounds need not hold under overlap.
#[test]
fn delay_the_second_resize_until_the_row_has_already_grown() {
    for width in [64u64, 128] {
        let d = width / 8;
        let n = width - d;
        let mut arcs = Vec::new();
        let mut a = Vec::new();
        let mut b = Vec::new();
        let mut next = 2 * n;
        for i in 0..n {
            let mut x = i + 1;
            let mut y = n + i + 1;
            a.push((TermId(x), 1));
            b.push((TermId(y), 1));
            let depth = match i {
                0 => d,
                1 => d + 3,
                _ => 1,
            };
            for _ in 0..depth {
                arcs.extend([[x, 8, next + 1], [next + 2, 8, y]]);
                x = next + 1;
                y = next + 2;
                next += 2;
            }
        }
        run_case("delay", n, d, &arcs, &a, &b, 0);
    }
}

#[test]
fn equal_roots_need_positive_returns_and_crossing_chains_keep_their_prefixes() {
    let mut arcs = Vec::new();
    let n = 85;
    for i in 0..n {
        for offset in [5, 15, 35] {
            arcs.push([i + 1, 8, (i + offset) % n + 1]);
        }
    }
    let a = (1..=41).map(|s| (TermId(s), 1 + s % 3)).collect::<Vec<_>>();
    let b = (22..=69)
        .map(|t| (TermId(t), 1 + t % 7))
        .collect::<Vec<_>>();
    let mut expected = 0;
    for (s, w) in &a {
        for (t, v) in &b {
            if s.0 % 5 == t.0 % 5 {
                expected += w * v;
            }
        }
    }
    run_case("cycles", n, 5, &arcs, &a, &b, expected);
}

#[test]
#[ignore = "explicit growth study on repeated private tapes"]
fn shared_chain_matrix() {
    for size in [256, 512, 1024] {
        for duplicate in [false, true] {
            shared(size, duplicate)
        }
    }
}
