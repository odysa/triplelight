//! Separate an unchanged deadline, a newly certified positive,
//! a superseded first obligation, and a negative correction.
//! Controls include counts at the 16-bit packed-width boundary.
use super::*;

struct Case {
    name: &'static str,
    left: Vec<u64>,
    right: Vec<u64>,
    edges: Vec<[u64; 3]>,
}

const POLICIES: [Strategy; 2] = [Strategy::ContactWide, Strategy::ContactTwin];

/// The first row opens X in every reverse role. Only the last
/// two first edges lack a certificate. Optionally leave the
/// penultimate row isolated, forcing its remaining jobs to cancel.
fn deep(n: u64, cancel: bool, k: u64) -> Case {
    let left: Vec<_> = (2..n + 2).collect();
    let right: Vec<_> = (6 * n..7 * n).collect();
    let x = n + 2;
    let d = x + k + 3;
    let mut edges: Vec<_> = (d - 2..d + 2 * n - 1).map(|v| [2, 8, v]).collect();
    edges.extend((3..n + 2 - k).map(|s| [s, 8, x]));
    for i in 0..k {
        edges.push([n + 2 - k + i, 8, x + i + 1]);
        if !cancel || i != 0 {
            edges.push([x + i + 1, 8, x]);
        }
    }
    for &t in &right {
        edges.extend([1, x, d].map(|v| [v, 8, t]));
    }
    Case {
        name: if k == 3 {
            "blocked"
        } else if cancel {
            "cancel"
        } else {
            "deep"
        },
        left,
        right,
        edges,
    }
}

/// The first scheduled obligation advances every reverse role to
/// the shared first label B. Refresh makes the second row free.
fn refresh(n: u64) -> Case {
    let left: Vec<_> = (6 * n..7 * n).collect();
    let right: Vec<_> = (8 * n..9 * n).collect();
    let (x, b, d) = (3 * n + 1, 3 * n + 2, 3 * n + 5);
    let mut edges: Vec<_> = (d - 2..d + 2 * n - 1).map(|v| [left[0], 8, v]).collect();
    edges.extend([[left[1], 8, b], [left[2], 8, b]]);
    edges.extend(left[3..].iter().map(|&s| [s, 8, x]));
    edges.extend((1..=3 * n).map(|v| [b, 8, v]));
    for (j, &t) in right.iter().enumerate() {
        edges.extend([2 * n + 1 + j as u64, x, d].map(|v| [v, 8, t]));
    }
    Case {
        name: "refresh",
        left,
        right,
        edges,
    }
}

fn last() -> Case {
    let mut edges: Vec<_> = (9..=17).map(|v| [2, 8, v]).collect();
    edges.extend([(3, 7), (7, 6), (4, 6), (5, 8), (8, 6), (8, 1)].map(|(u, v)| [u, 8, v]));
    for t in 24..=27 {
        edges.extend([1, 6, 11].map(|v| [v, 8, t]));
    }
    Case {
        name: "last",
        left: (2..=5).collect(),
        right: (24..=27).collect(),
        edges,
    }
}

// The first arrival at 8 never meets a reverse tape. The
// second edge 5->9 gives a new reverse direct hit instead.
fn direct() -> Case {
    let mut edges: Vec<_> = (11..=19).map(|v| [2, 8, v]).collect();
    edges.extend([(3, 7), (7, 10), (4, 10), (5, 8), (5, 9)].map(|(u, v)| [u, 8, v]));
    for t in 24..=27 {
        edges.extend([9, 10, 13].map(|v| [v, 8, t]));
    }
    Case {
        name: "direct",
        left: (2..=5).collect(),
        right: (24..=27).collect(),
        edges,
    }
}

fn withdraw() -> Case {
    let mut edges: Vec<_> = (9..=11).map(|v| [2, 8, v]).collect();
    edges.extend([[3, 8, 7], [4, 8, 8], [5, 8, 6]]);
    edges.extend((13..22).map(|v| [7, 8, v]));
    edges.extend([1, 6, 11].map(|v| [v, 8, 36]));
    Case {
        name: "withdraw",
        left: (2..=5).collect(),
        right: (36..=39).collect(),
        edges,
    }
}

/// The first column exhausts early, giving a single deferred
/// contribution to the last row. That entry must also hold a
/// paired column's second ordinal and later the row's list head.
fn packet(replace: bool, extreme: bool) -> Case {
    let mut edges: Vec<_> = (10..21).map(|v| [2, 8, v]).collect();
    edges.extend([(3, 8), (8, 7), (4, 7), (5, 7), (6, 9), (6, 30)].map(|(u, v)| [u, 8, v]));
    if !replace {
        edges.push([9, 8, 7]);
    }
    for t in 31..=34 {
        edges.extend([1, 7, 12].map(|v| [v, 8, t]));
    }
    let name = match (replace, extreme) {
        (true, true) => "replace-max",
        (true, false) => "replace",
        (false, true) => "packet-max",
        (false, false) => "packet",
    };
    Case {
        name,
        left: (2..=6).collect(),
        right: (30..=34).collect(),
        edges,
    }
}

fn inspect(plan: &str, name: &str, n: u64) {
    let calls = field(plan, "pairs");
    let events = field(plan, "events");
    let exact = match name {
        "deep" => (3 * n, 6 * n + 8, n, 1, 0, 0, 0),
        "blocked" => (n * n, 6 * n + 12, 0, 0, 0, 0, 0),
        "cancel" => (2 * n + 1, 6 * n + 8, n, 1, 0, 0, n - 1),
        "refresh" if n <= 65535 => (2 * n, 10 * n, n, n, n, 0, 0),
        "refresh" => (2 * n, 10 * n, 0, 0, 0, 0, 0),
        "last" => (11, 32, 4, 1, 1, 0, 0),
        "direct" => (11, 30, 4, 1, 1, 0, 0),
        "withdraw" => (2, 28, 1, 1, 0, 1, 0),
        "packet" | "packet-max" => (13, 40, 4, 1, 0, 0, 0),
        "replace" | "replace-max" => (10, 42, 4, 1, 0, 0, 3),
        _ => unreachable!(),
    };
    let measured = (
        calls,
        events,
        field(plan, "twin_second"),
        field(plan, "twin_refreshed"),
        field(plan, "twin_ratified"),
        field(plan, "twin_corrected"),
        field(plan, "park_skipped"),
    );
    assert_eq!(measured, exact, "{name} {n}");
    let lookups = match name {
        "last" => 1,
        "refresh" if n <= 65535 => n,
        "refresh" | "blocked" => 0,
        _ => 2,
    };
    assert_eq!(field(plan, "twin_probes"), lookups);
    if name == "blocked" {
        assert!(field(plan, "twin_cached") >= 2 * n * (n - 4));
    }
    if n == 5 {
        assert_eq!(field(plan, "twin_encoded"), 1);
        assert_eq!(field(plan, "twin_decoded"), 1);
        assert_eq!(
            field(plan, "twin_divisions"),
            u64::from(name.ends_with("-max"))
        );
        assert_eq!(
            field(plan, "contact_replaced_pairs"),
            u64::from(name.starts_with("replace"))
        );
    }
}

fn check(case: Case, extreme: bool) {
    let name = case.name;
    let n = case.left.len() as u64;
    let graph = crate::bgp::sorted_probe_tests::indexed(&case.edges);
    let weights = |keys: &[u64], period: u64| {
        keys.iter()
            .enumerate()
            .map(|(i, &s)| (TermId(s), 1 + i as u64 % period))
            .collect::<Vec<_>>()
    };
    let a = weights(&case.left, if extreme { 1 } else { 3 });
    let mut b = weights(&case.right, if extreme { 1 } else { 5 });
    if extreme {
        let high = if name.ends_with("-max") {
            0
        } else {
            b.len() - 1
        };
        b[high].1 = u64::MAX / n - (n - 1);
    }
    let left = a.iter().map(|(_, w)| *w).sum::<u64>();
    let right = b.iter().map(|(_, w)| *w).sum::<u64>();
    let expected = match name {
        "withdraw" => (a[0].1 + a[3].1) * b[0].1,
        "cancel" => (left - a[a.len() - 2].1) * right,
        "packet" | "packet-max" => left * (right - b[0].1) + a[4].1 * b[0].1,
        "replace" | "replace-max" => (left - a[4].1) * (right - b[0].1) + a[4].1 * b[0].1,
        _ => left * right,
    };
    let axes = [a.as_slice(), b.as_slice()];
    for sweep in [Sweep::Row, Sweep::Column] {
        if extreme && matches!(sweep, Sweep::Column) {
            continue;
        }
        let [wide, twin] = POLICIES.map(|p| {
            let line = run(p, &graph, axes, sweep, 128 << 20, Some(expected));
            println!("contact_twin {name} {n} {sweep:?} {expected} full {line}");
            line
        });
        reclaim::same_paid(&wide, &twin);
        assert!(field(&twin, "pairs") <= field(&wide, "pairs"));
        if matches!(sweep, Sweep::Column) {
            continue;
        }
        inspect(&twin, name, n);
        assert_eq!(
            field(&twin, "thread_bits"),
            u64::from(64 - n.leading_zeros()).max(16)
        );
        if n == 127 || n <= 5 {
            let mut caps = Vec::new();
            for line in [&wide, &twin] {
                let peak = field(line, "peak_bytes");
                caps.extend([peak - 1, peak]);
            }
            caps.sort_unstable();
            caps.dedup();
            for cap in caps {
                for p in POLICIES {
                    let (value, line) = diagnostic(p, &graph, axes, sweep, cap);
                    println!("contact_twin {name} {n} {sweep:?} {expected} {cap} {line}");
                    if let Some(answer) = value {
                        assert_eq!(answer, expected);
                        if !line.contains(r#""contact_index_declined":true"#) {
                            reclaim::same_paid(&wide, &line);
                        }
                    } else {
                        assert!(line.contains(r#""fallback":true"#));
                    }
                }
            }
        }
    }
}

#[test]
fn reverse_updates_settle_a_second_obligation_only_after_their_first_purchase() {
    for n in [9, 127] {
        check(deep(n, false, 2), false);
        check(deep(n, true, 2), false);
        check(refresh(n), false);
    }
    for n in [12, 127] {
        check(deep(n, false, 3), false);
    }
    check(last(), false);
    check(direct(), false);
    check(withdraw(), false);
    for extreme in [false, true] {
        for replace in [false, true] {
            check(packet(replace, extreme), extreme);
        }
    }
}

#[cfg(target_pointer_width = "64")]
#[test]
#[ignore = "explicit development matrix at the last paired and first single widths"]
fn paired_width_boundary() {
    for n in [
        1023, 1024, 2047, 2048, 4095, 4096, 8191, 8192, 16383, 16384, 32767, 32768, 65535, 65536,
    ] {
        check(refresh(n), true);
    }
}
