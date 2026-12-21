//! A weighted 8 × 8 SPARQL product where the last row has four
//! prepaid cells and four suspended cells in two distinct groups.
use super::{MemorySnapshot, Path, QUERY, count, receipts};
use std::fmt::Write;

fn example(positive: bool) -> MemorySnapshot {
    let mut data = String::new();
    // Pin both lexical and first-occurrence order with unrelated facts.
    for id in 1..=43 {
        writeln!(data, "<urn:v{id:02}> <urn:order> <urn:seen> .").unwrap();
    }
    for i in 0..8 {
        let s = 2 + i;
        let t = 36 + i;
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
    for j in 0..8 {
        for p in [[1, 3, 9, 10][j % 4], 11, 14] {
            edge(p, 36 + j);
        }
    }
    MemorySnapshot::from_ntriples(data.as_bytes()).unwrap()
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
            check("park_bytes", if plan == "thread" { 0 } else { 128 });
            check("park_skipped", skipped);
            check("park_resumed", resumed);
            check("park_negative", negative);
        }
        assert!(line.contains(r#""fallback":false"#), "{line}");
    }
}
