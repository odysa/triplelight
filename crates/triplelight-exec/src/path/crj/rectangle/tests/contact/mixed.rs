//! Direct and first-label evidence can each leave a large exceptional
//! product even though their union settles every remaining source.
use super::*;

const PLANS: [Strategy; 5] = [
    Strategy::ContactTrim,
    Strategy::ContactSaturate,
    Strategy::ContactPoints,
    Strategy::ContactLabels,
    Strategy::ContactMixed,
];

fn evaluate(
    name: &str,
    left: &[u64],
    right: &[u64],
    edges: &[[u64; 3]],
    expected: u64,
    sweep: Sweep,
) -> [String; 5] {
    let n = left.len() as u64;
    let graph = crate::bgp::sorted_probe_tests::indexed(edges);
    let weights = |keys: &[u64], period| {
        keys.iter()
            .enumerate()
            .map(|(i, &k)| (TermId(k), i as u64 % period + 1))
            .collect::<Vec<_>>()
    };
    let (a, b) = (weights(left, 3u64), weights(right, 5u64));
    let axes = [a.as_slice(), b.as_slice()];
    let records = PLANS.map(|plan| {
        let line = run(plan, &graph, axes, sweep, 16 << 20, Some(expected));
        println!("contact_mixed {name} {n} {sweep:?} {line}");
        line
    });
    for row in &records[1..] {
        reclaim::same_paid(&records[0], row);
        let events = field(row, "events");
        assert!(field(row, "saturation_hits") <= events);
        assert!(field(row, "saturation_misses") <= field(row, "pairs"));
    }
    for row in &records[2..] {
        assert!(field(row, "saturation_labels") <= field(row, "edges") + n);
        assert!(field(row, "saturation_expired") <= field(row, "saturation_hits"));
        assert!(field(row, "saturation_prepaid") <= field(row, "contact_future_pairs"));
    }
    if n == 127 && matches!(sweep, Sweep::Row) {
        let peak = field(&records[4], "peak_bytes");
        for cap in [peak, peak - 1] {
            for policy in PLANS {
                let (answer, line) = diagnostic(policy, &graph, axes, sweep, cap);
                println!("contact_mixed_pressure {name} {n} {sweep:?} {cap} {line}");
                if let Some(total) = answer {
                    assert_eq!(total, expected);
                    if !line.contains(r#""contact_index_declined":true"#) {
                        reclaim::same_paid(&records[0], &line);
                    }
                } else {
                    assert!(line.contains(r#""fallback":true"#));
                }
                if cap == peak && policy == Strategy::ContactMixed {
                    assert_eq!(answer, Some(expected));
                }
            }
        }
    }
    records
}

fn complete(
    name: &str,
    left: Vec<u64>,
    right: Vec<u64>,
    edges: Vec<[u64; 3]>,
    events: u64,
    calls: [u64; 5],
) {
    let n = left.len() as u64;
    let mass = |period: u64| (0..n).map(|i| 1 + i % period).sum::<u64>();
    for sweep in [Sweep::Row, Sweep::Column] {
        let records = evaluate(name, &left, &right, &edges, mass(3) * mass(5), sweep);
        if matches!(sweep, Sweep::Column) {
            continue;
        }
        for (row, visits) in records.iter().zip(calls) {
            assert_eq!(field(row, "events"), events);
            assert_eq!(field(row, "pairs"), visits);
        }
        assert_eq!(field(&records[4], "saturation_columns"), n);
        assert_eq!(field(&records[4], "saturation_prepaid"), n * (n - 1));
    }
}

#[test]
fn linear_graph_separates_first_and_direct_proofs() {
    for n in [4, 9, 127] {
        let left: Vec<_> = (2..n + 2).collect();
        let right: Vec<_> = (4 * n + 4..5 * n + 4).collect();
        let mut edges: Vec<_> = (n + 3..=4 * n + 3).map(|d| [2, 8, d]).collect();
        edges.extend((3..=n).map(|s| [s, 8, n + 2]));
        for u in [1, n + 1, n + 2, n + 6] {
            edges.extend(right.iter().map(|&t| [u, 8, t]));
        }
        complete(
            "sparse",
            left,
            right,
            edges,
            8 * n,
            [n * n - 1, n * n - n, n * n - n, n * n - n + 1, n],
        );
    }
}

#[test]
fn complement_in_a_delayed_clique_releases_quadratic_arrivals() {
    for n in [5, 17, 127] {
        let a = n / 2;
        let first = n + a + 1;
        let last = first + n - 1;
        let left = (1..=n).collect();
        let right: Vec<_> = (last + 1..=last + n).collect();
        let mut edges = Vec::new();
        for d in first..=last {
            edges.push([1, 8, d]);
            edges.extend((first..=last).map(|v| [d, 8, v]));
        }
        for u in (2..=n).step_by(2).chain(n + 1..first).chain([last]) {
            edges.extend(right.iter().map(|&t| [u, 8, t]));
        }
        edges.extend((3..=n).step_by(2).map(|s| [s, 8, n + 1]));
        let visits = n * n - n - a + 1;
        complete(
            "dense",
            left,
            right,
            edges,
            2 * n * n,
            [visits, visits, visits, n * n - 3 * n + 3, n],
        );
    }
}

#[test]
fn a_whole_row_replaces_a_global_credit() {
    let mut edges = vec![[1, 8, 5], [5, 8, 6], [2, 8, 4], [4, 8, 6], [3, 8, 6]];
    edges.extend((8..=12).map(|k| [k, 8, k - 1]));
    let rows = evaluate("replace", &[1, 2], &[6, 7], &edges, 3, Sweep::Row);
    assert_eq!(field(&rows[4], "saturation_prepaid"), 1);
    assert_eq!(field(&rows[4], "contact_replaced_pairs"), 1);
}

#[test]
fn a_partly_proven_group_can_expire_after_the_next_visit() {
    let edges = [
        [3, 8, 8],
        [4, 8, 8],
        [4, 8, 5],
        [2, 8, 5],
        [1, 8, 6],
        [6, 8, 8],
    ];
    let rows = evaluate("expired", &[1, 2, 4], &[8, 9, 10], &edges, 4, Sweep::Row);
    assert_eq!(field(&rows[4], "saturation_hits"), 1);
    assert_eq!(field(&rows[4], "saturation_expired"), 1);
    assert_eq!(field(&rows[4], "saturation_prepaid"), 1);
}
