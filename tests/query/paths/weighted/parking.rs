//! A weighted 8 × 8 SPARQL product where the last row has four
//! prepaid cells and four suspended cells in two distinct groups.
use super::{MemorySnapshot, Path, QUERY, count, receipts};
use std::fmt::Write;

fn product(n: i32, target: i32, add: impl FnOnce(&mut dyn FnMut(i32, i32))) -> MemorySnapshot {
    let mut data = String::new();
    // Pin both lexical and first-occurrence order with unrelated facts.
    for id in 1..target + n {
        writeln!(data, "<urn:v{id:02}> <urn:order> <urn:seen> .").unwrap();
    }
    for i in 0..n {
        let s = 2 + i;
        let t = target + i;
        for kind in ["a", "b", "c"] {
            let tag = kind.to_uppercase();
            writeln!(data, "<urn:v{s:02}> <urn:{kind}> <urn:{tag}> .").unwrap();
        }
        writeln!(data, "<urn:v{t}> <urn:d> <urn:D> .").unwrap();
        for k in 0..=i % 3 {
            writeln!(data, "<urn:v{s:02}> <urn:left> <urn:L{k}> .").unwrap();
        }
        for k in 0..=i % 5 {
            writeln!(data, "<urn:v{t}> <urn:right> <urn:R{k}> .").unwrap();
        }
    }
    let mut edge = |s, t| writeln!(data, "<urn:v{s:02}> <urn:edge> <urn:v{t:02}> .").unwrap();
    add(&mut edge);
    MemorySnapshot::from_ntriples(data.as_bytes()).unwrap()
}

fn example(positive: bool) -> MemorySnapshot {
    product(8, 36, |edge| {
        for d in 12..=28 {
            edge(2, d);
        }
        for s in 3..=8 {
            edge(s, 11);
        }
        edge(9, 10);
        if positive {
            edge(10, 11);
        }
        for (target, first) in (36..44).zip([1, 3, 9, 10].into_iter().cycle()) {
            for p in [first, 11, 14] {
                edge(p, target);
            }
        }
    })
}

pub(super) fn shared_deadline(log: &Path) {
    // The first seven source weights sum to 13. The eighth weighs
    // two and reaches 12 or 21 units of target mass respectively.
    for (positive, mass) in [(false, 12), (true, 21)] {
        count(&example(positive), QUERY, 13 * 21 + 2 * mass);
    }
    let mode = std::env::var("TL_CRJ_FACTOR").unwrap();
    let plan = mode.strip_prefix("contact-").unwrap();
    let parked = plan != "mixed";
    let records = receipts(
        &log.with_extension("dispatch"),
        &format!(r#""contact_policy":"{plan}""#),
    );
    assert_eq!(records.len(), 4);
    for (i, line) in records.iter().enumerate() {
        let (events, pairs, resumed, negative, skipped) = if i < 2 {
            (68, 9, 1, 1, 3)
        } else {
            (56, 12, 4, 0, 0)
        };
        let check = |key: &str, value: i32| {
            assert!(line.contains(&format!(r#""{key}":{value},"#)), "{line}");
        };
        check("events", events);
        check("pairs", if parked { pairs } else { pairs + 22 });
        if parked {
            check("park_count", 4);
            check("park_bytes", if plan == "park" { 128 } else { 0 });
            check("park_skipped", skipped);
            check("park_resumed", resumed);
            check("park_negative", negative);
        }
        assert!(line.contains(r#""fallback":false"#), "{line}");
    }
}

/// Two private paths remain unproved after the opening row.
/// When the first path fails, every unvisited column still owes
/// the last source. Both decoded results and raw IDs must agree.
fn late_rows(cancel: bool) -> MemorySnapshot {
    product(9, 54, |edge| {
        for v in 14..=32 {
            edge(2, v);
        }
        for s in 3..=8 {
            edge(s, 11);
        }
        edge(9, 12);
        edge(10, 13);
        if !cancel {
            edge(12, 11);
        }
        edge(13, 11);
        for t in 54..=62 {
            for p in [1, 11, 16] {
                edge(p, t);
            }
        }
    })
}

fn earlier_proof(direct: bool) -> MemorySnapshot {
    product(4, 24, |edge| {
        let (p, x, d) = if direct { (9, 10, 13) } else { (1, 6, 11) };
        for v in d - 2..=d + 6 {
            edge(2, v);
        }
        edge(3, 7);
        edge(7, x);
        edge(4, x);
        edge(5, 8);
        if direct {
            edge(5, 9);
        } else {
            edge(8, x);
            edge(8, p);
        }
        for t in 24..=27 {
            for v in [p, x, d] {
                edge(v, t);
            }
        }
    })
}

fn negative_correction() -> MemorySnapshot {
    product(4, 36, |edge| {
        for v in 9..=11 {
            edge(2, v);
        }
        edge(3, 7);
        edge(4, 8);
        edge(5, 6);
        for v in 13..=21 {
            edge(7, v);
        }
        for p in [1, 6, 11] {
            edge(p, 36);
        }
    })
}

pub(super) fn paired_deadlines(log: &Path) {
    let input = [
        (earlier_proof(false), 70, 32, 11, 11, 1),
        (earlier_proof(true), 70, 30, 11, 11, 2),
        (negative_correction(), 2, 28, 2, 2, 2),
        (late_rows(false), 450, 62, 81, 27, 2),
        (late_rows(true), 400, 62, 73, 19, 2),
    ];
    let mode = std::env::var("TL_CRJ_FACTOR").unwrap();
    let plan = mode.strip_prefix("contact-").unwrap();
    let record = || {
        receipts(
            &log.with_extension("dispatch"),
            &format!(r#""contact_policy":"{plan}""#),
        )
    };
    for (graph, expected, events, wide, twin, lookups) in input {
        let start = record().len();
        count(&graph, QUERY, expected);
        let all = record();
        assert_eq!(all.len(), start + 2);
        for trace in &all[start..] {
            let check = |name: &str, value: i32| {
                assert!(trace.contains(&format!(r#""{name}":{value},"#)), "{trace}");
            };
            check("events", events);
            check("pairs", if plan == "twin" { twin } else { wide });
            if plan == "twin" {
                check("twin_probes", lookups);
            }
            assert!(trace.contains(r#""fallback":false"#), "{trace}");
        }
    }
}
