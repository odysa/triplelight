//! A missing row can recur in multiple reverse buckets. The suspended
//! visits must resume in first-appearance group order, not target order.
use super::*;

struct Case {
    name: &'static str,
    left: Vec<u64>,
    right: Vec<u64>,
    edges: Vec<[u64; 3]>,
    visits: [u64; 2],
    parked: u64,
    negative: bool,
    events: u64,
}

fn hole(n: u64, shared: bool, positive: bool) -> Case {
    let (name, first, x, y, d, offset) = match (shared, positive) {
        (false, false) => ("missing", 2, n + 3, n + 2, n + 6, 0),
        (false, true) => ("deep", 2, n + 3, n + 2, n + 6, 0),
        (true, false) => ("alias", 1, n - 1, n + 1, n + 4, n),
        (true, true) => ("alias-deep", 1, n - 1, n + 1, n + 4, n),
    };
    let left: Vec<_> = (first..first + n).collect();
    let right: Vec<_> = (4 * n + 4..5 * n + 4).collect();
    let mut edges: Vec<_> = (d - 2..=d - 2 + 2 * n).map(|v| [first, 8, v]).collect();
    edges.extend(left[1..left.len() - 1].iter().map(|&s| [s, 8, x]));
    edges.push([first + n - 1, 8, y]);
    if positive {
        edges.push([y, 8, x]);
    }
    for (j, &t) in right.iter().enumerate() {
        let p = if shared { 2 + j as u64 % 3 } else { 1 };
        edges.extend([p, x, d].map(|v| [v, 8, t]));
    }
    Case {
        name,
        left,
        right,
        edges,
        visits: if positive {
            [n * n - offset, 2 * n]
        } else {
            [n * (n - 1) + 1 - offset, n + 1]
        },
        parked: n,
        negative: !positive,
        events: 6 * n + 4,
    }
}

/// The deadline row is the first reverse hit in one bucket. Its
/// first edge is the first reverse hit in another. The same row is
/// the only unresolved key in each of the other two buckets.
fn cross(n: u64, positive: bool) -> Case {
    assert!(n >= 8 && n.is_multiple_of(4));
    let mut case = hole(n, false, positive);
    case.name = if positive { "cross-deep" } else { "cross" };
    case.edges.retain(|t| t[0] != 1);
    for (j, &t) in case.right.iter().enumerate() {
        case.edges.push([[1, 3, n + 1, n + 2][j % 4], 8, t]);
    }
    let a = n / 4;
    case.parked = 2 * a;
    let after = n + if positive { 2 * a } else { 1 };
    case.visits = [after + 2 * a * (n - 2) - a, after];
    case.events = if positive {
        6 * n + 2 * a + 4
    } else {
        8 * n + 4
    };
    case
}

/// Three groups with alternating parked, unresolved and closed columns.
/// Reaching X on the last two rows requires a deferred job to be merged
/// both before and after live visits in every group.
fn braid(n: u64, weave: bool) -> Case {
    let left: Vec<_> = (4..n + 4).collect();
    let right: Vec<_> = (10 * n..11 * n).collect();
    let (x, y, z, q, r, d) = (n + 4, n + 5, n + 6, n + 7, n + 8, n + 13);
    let mut edges: Vec<_> = (n + 9..5 * n + 10).map(|v| [4, 8, v]).collect();
    let y_source = if weave { 5 } else { n + 2 };
    edges.extend((5..=n + 2).filter(|&s| s != y_source).map(|s| [s, 8, x]));
    edges.extend([[y_source, 8, y], [n + 3, 8, z], [y, 8, x], [z, 8, x]]);
    for (j, &t) in right.iter().enumerate() {
        let (a, b) = [(y, q), (q, r), (if weave { z } else { y }, q), (y, z)][(j / 3) % 4];
        edges.extend([1 + j as u64 % 3, x, a, b, d].map(|v| [v, 8, t]));
    }
    Case {
        name: if weave { "weave" } else { "braid" },
        left,
        right,
        edges,
        visits: if weave {
            [n + 3 * n / 4 + (n - 2) * n / 2, 2 * n]
        } else {
            [n + (n - 1) * 3 * n / 4, n + (n - 1) * n / 4 + n / 2]
        },
        parked: if weave { 3 * n / 4 } else { n / 2 },
        negative: false,
        events: 10 * n + 8,
    }
}

fn check(case: Case) {
    let n = case.left.len() as u64;
    let name = case.name;
    let graph = crate::bgp::sorted_probe_tests::indexed(&case.edges);
    let weights = |keys: &[u64], p: u64| {
        keys.iter()
            .enumerate()
            .map(|(i, &x)| (TermId(x), 1 + i as u64 % p))
            .collect::<Vec<_>>()
    };
    let (a, b) = (weights(&case.left, 3), weights(&case.right, 5));
    let limit = a.len() - usize::from(case.negative);
    let mut expected =
        a[..limit].iter().map(|(_, w)| *w).sum::<u64>() * b.iter().map(|(_, w)| *w).sum::<u64>();
    if name == "cross" {
        let final_mass: u64 = b
            .iter()
            .enumerate()
            .filter(|(j, _)| j % 4 >= 2)
            .map(|(_, (_, w))| *w)
            .sum();
        expected += a[limit].1 * final_mass;
    }
    let axes = [a.as_slice(), b.as_slice()];
    let plans = [
        Strategy::ContactMixed,
        Strategy::ContactPark,
        Strategy::ContactThread,
        Strategy::ContactWide,
        Strategy::ContactTwin,
    ];
    for sweep in [Sweep::Row, Sweep::Column] {
        let lines = plans.map(|plan| {
            let line = run(plan, &graph, axes, sweep, 16 << 20, Some(expected));
            println!("contact_park {name} {n} {sweep:?} {line}");
            line
        });
        reclaim::same_paid(&lines[0], &lines[1]);
        let parked = &lines[1];
        let thread = &lines[2];
        let wide = &lines[3];
        let twin = &lines[4];
        reclaim::same_paid(wide, twin);
        assert!(field(twin, "pairs") <= field(wide, "pairs"));
        assert_eq!(field(twin, "thread_bits"), 16);
        if name == "braid" && matches!(sweep, Sweep::Row) {
            assert_eq!(field(twin, "twin_second"), n / 4);
            assert_eq!(field(twin, "pairs"), 2 * n);
        }
        reclaim::same_paid(parked, thread);
        reclaim::same_paid(thread, wide);
        assert_eq!(field(wide, "thread_bits"), 16);
        assert_eq!(field(wide, "peak_bytes"), field(thread, "peak_bytes"));
        for key in [
            "park_count",
            "park_peak",
            "park_resumed",
            "park_negative",
            "park_skipped",
            "pairs",
            "park_tentative",
            "park_released",
            "park_expired",
        ] {
            assert_eq!(field(parked, key), field(thread, key), "{name} {sweep:?}");
        }
        assert_eq!(field(thread, "park_bytes"), 0);
        assert!(thread.contains(r#""thread_active":true"#));
        assert!(field(thread, "thread_moved") <= 16 * field(thread, "park_count"));
        assert_eq!(
            field(parked, "park_count"),
            field(parked, "park_skipped") + field(parked, "park_resumed")
        );
        assert!(field(parked, "pairs") <= field(&lines[0], "pairs"));
        if matches!(sweep, Sweep::Column) {
            continue;
        }
        for (line, calls) in lines.iter().zip(case.visits) {
            assert_eq!(field(line, "events"), case.events);
            assert_eq!(field(line, "pairs"), calls);
        }
        let skipped = if case.negative { case.parked - 1 } else { 0 };
        assert_eq!(field(parked, "park_count"), case.parked);
        if name == "weave" {
            // On the second row an existing deadline interleaves with
            // new jobs for a later row. Their creation order requires
            // sorting even after reversing each prepended chain.
            assert_eq!(field(parked, "park_peak"), n / 2 + 1);
            assert_eq!(field(thread, "thread_drains"), 2);
            assert!(field(thread, "thread_passes") > 0);
        } else {
            assert_eq!(field(parked, "park_peak"), case.parked);
        }
        assert_eq!(field(parked, "park_skipped"), skipped);
        assert_eq!(field(parked, "park_negative"), u64::from(case.negative));
        assert_eq!(field(parked, "park_bytes"), 16 * n);
        if n >= 120 {
            let peak = field(parked, "peak_bytes");
            let mixed = field(&lines[0], "peak_bytes");
            let low = field(thread, "peak_bytes");
            let mut cuts = vec![peak, peak - 1, mixed, mixed - 1, low, low - 1];
            cuts.sort_unstable();
            cuts.dedup();
            for cap in cuts {
                for plan in plans {
                    let (answer, line) = diagnostic(plan, &graph, axes, sweep, cap);
                    println!("contact_park_pressure {name} {n} {sweep:?} {cap} {line}");
                    if let Some(count) = answer {
                        assert_eq!(count, expected);
                        if !line.contains(r#""contact_index_declined":true"#) {
                            reclaim::same_paid(&lines[0], &line);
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
fn an_exception_may_be_owed_to_every_group() {
    for n in [7, 127] {
        for shared in [false, true] {
            for positive in [false, true] {
                check(hole(n, shared, positive))
            }
        }
    }
}

#[test]
fn due_exceptions_merge_between_surviving_peers() {
    for n in [12, 120] {
        check(braid(n, false));
        check(braid(n, true));
    }
}

#[test]
fn one_row_can_have_two_prepaid_and_two_unserved_buckets() {
    for n in [8, 120] {
        check(cross(n, false));
        check(cross(n, true));
    }
}

#[test]
fn tentative_deadlines_can_expire_or_gain_a_new_witness() {
    let cases = [
        (
            "expire",
            1,
            vec![(1, 5), (5, 8), (2, 6), (6, 8), (3, 7), (4, 6), (4, 8)],
            4,
        ),
        (
            "release",
            2,
            vec![
                (2, 6),
                (6, 9),
                (3, 8),
                (4, 8),
                (5, 7),
                (1, 9),
                (7, 9),
                (8, 9),
            ],
            7,
        ),
    ];
    for (name, first, arcs, answer) in cases {
        let a: Vec<_> = (0..4).map(|k| (TermId(first + k), 1 + k % 3)).collect();
        let b: Vec<_> = (0..4).map(|k| (TermId(first + 7 + k), 1 + k)).collect();
        let edges: Vec<_> = arcs.into_iter().map(|(x, y)| [x, 8, y]).collect();
        let graph = crate::bgp::sorted_probe_tests::indexed(&edges);
        for sweep in [Sweep::Row, Sweep::Column] {
            let [mixed, park, thread, wide, twin] = [
                Strategy::ContactMixed,
                Strategy::ContactPark,
                Strategy::ContactThread,
                Strategy::ContactWide,
                Strategy::ContactTwin,
            ]
            .map(|plan| {
                let line = run(plan, &graph, [&a, &b], sweep, 16 << 20, Some(answer));
                println!("contact_park {name} 4 {sweep:?} {line}");
                line
            });
            reclaim::same_paid(&mixed, &park);
            reclaim::same_paid(&park, &thread);
            reclaim::same_paid(&thread, &wide);
            reclaim::same_paid(&wide, &twin);
            assert!(field(&twin, "pairs") <= field(&wide, "pairs"));
            if matches!(sweep, Sweep::Row) {
                let expires = name == "expire";
                assert_eq!(field(&park, "park_released"), u64::from(!expires));
                assert_eq!(field(&park, "park_expired"), u64::from(expires));
                assert_eq!(field(&park, "park_count"), u64::from(expires));
            }
        }
    }
}

/// At 2^16 distinct rows the largest admissible column mass is
/// 2^48−1. Every suspended column is due at the same last row.
/// Its ordinal is also the index of the final column. The bag and
/// the link overlay must coexist at their maximum permitted ranges.
#[cfg(target_pointer_width = "64")]
fn large_bag(n: u64, positive: bool, pressures: bool) {
    let mut c = hole(n, false, positive);
    // Distinct private predecessors force every group digit to
    // be used. All other IDs shift by n to preserve list order.
    for [s, _, t] in &mut c.edges {
        *s = if *s == 1 {
            *t - (4 * n + 4) + 1
        } else {
            *s + n
        };
        *t += n;
    }
    for x in c.left.iter_mut().chain(&mut c.right) {
        *x += n;
    }
    let graph = crate::bgp::sorted_probe_tests::indexed(&c.edges);
    let left: Vec<_> = c.left.iter().map(|&x| (TermId(x), 1)).collect();
    let mut right: Vec<_> = c.right.iter().map(|&y| (TermId(y), 1)).collect();
    let mass = u64::MAX / n;
    right.last_mut().unwrap().1 = mass - (n - 1);
    let axes = [left.as_slice(), right.as_slice()];
    let count = mass * (n - u64::from(!positive));
    let plans = [Strategy::ContactThread, Strategy::ContactWide];
    let [prior, wide] = plans.map(|plan| {
        let line = run(plan, &graph, axes, Sweep::Row, 256 << 20, Some(count));
        println!("contact_wide {} {n} {count} full {line}", c.name);
        assert_eq!(field(&line, "events"), 6 * n + 4);
        assert_eq!(field(&line, "pairs"), c.visits[1]);
        assert_eq!(field(&line, "contact_groups"), n);
        assert_eq!(field(&line, "park_count"), n);
        assert_eq!(field(&line, "park_resumed"), if positive { n } else { 1 });
        assert_eq!(
            field(&line, "park_skipped"),
            if positive { 0 } else { n - 1 }
        );
        line
    });
    reclaim::same_paid(&prior, &wide);
    assert_eq!(
        field(&prior, "park_bytes"),
        if n >= 65536 { 16 * n } else { 0 }
    );
    assert_eq!(field(&wide, "park_bytes"), 0);
    assert_eq!(
        field(&wide, "thread_bits"),
        u64::from(64 - n.leading_zeros()).max(16)
    );
    assert_eq!(field(&wide, "thread_drains"), 1);
    if pressures {
        let mut limits = Vec::new();
        for line in [&prior, &wide] {
            let peak = field(line, "peak_bytes");
            limits.extend([peak - 1, peak]);
        }
        limits.sort_unstable();
        limits.dedup();
        for cap in limits {
            for plan in plans {
                let (value, line) = diagnostic(plan, &graph, axes, Sweep::Row, cap);
                println!("contact_wide {} {n} {count} {cap} {line}", c.name);
                if let Some(answer) = value {
                    assert_eq!(answer, count);
                    reclaim::same_paid(&wide, &line);
                } else {
                    assert!(line.contains(r#""fallback":true"#));
                }
            }
        }
    }
}

#[cfg(target_pointer_width = "64")]
#[test]
fn wide_deadline_matches_the_heap_at_the_first_overflow() {
    large_bag(65536, false, false);
}

/// A reproducible pressure matrix with both held and canceled jobs.
/// The ordinary test above always exercises the high-bit path.
#[cfg(target_pointer_width = "64")]
#[test]
#[ignore = "explicit development matrix around 4.29 billion implicit pairs"]
fn wide_boundary_matrix() {
    for n in [65535, 65536, 65537] {
        for positive in [false, true] {
            large_bag(n, positive, n == 65536);
        }
    }
}
