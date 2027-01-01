//! Embedded range-count ablation. One layout per process, no HTTP or disk.
use std::time::Instant;
use triplelight_exec::{MemoryBudget, Options, query_with, results};
use triplelight_rdf::{Literal, NamedNode, Triple, vocab::xsd};
use triplelight_storage::{IntegerSnapshot, MemorySnapshot, Snapshot};

fn measure(s: &impl Snapshot, start: Instant, mode: &str, n: usize, stride: usize) {
    let build = start.elapsed().as_nanos();
    for round in 0..9 {
        let lo = n / 4 + round;
        let hi = 3 * n / 4 + round;
        let query = format!(
            "SELECT (COUNT(*) AS ?n) WHERE {{ ?s <urn:p> ?o FILTER({lo} <= ?o && ?o < {hi}) }}"
        );
        let budget = MemoryBudget::new(1 << 30).with_accounting();
        let opts = Options {
            numeric_range_pushdown: mode == "split",
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let timer = Instant::now();
        let result = query_with(s, &query, &opts).unwrap();
        let elapsed = timer.elapsed().as_nanos();
        let answer = results::serialize_tsv(&result).unwrap().1;
        assert_eq!(answer.trim(), format!("?n\n{}", hi - lo));
        let peak = budget.report().unwrap().peak_reserved_bytes;
        println!(
            "{mode},{n},{stride},{round},{build},{elapsed},{peak},{}",
            hi - lo
        );
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mode = args.next().expect("arena | inline | split");
    let n: usize = args.next().unwrap().parse().unwrap();
    let stride: usize = args.next().unwrap().parse().unwrap();
    assert!(n >= 40);
    let p = NamedNode::new("urn:p").unwrap();
    let start = Instant::now();
    let rows = (0..n).map(|i| {
        let text = if stride != 0 && i % stride == 0 {
            format!("+{i}")
        } else {
            i.to_string()
        };
        Triple::new(
            NamedNode::new(format!("urn:s{i}")).unwrap(),
            p.clone(),
            Literal::new_typed_literal(text, xsd::INTEGER),
        )
    });
    match mode.as_str() {
        "arena" => measure(&MemorySnapshot::from_triples(rows), start, &mode, n, stride),
        "inline" | "split" => measure(
            &IntegerSnapshot::try_from_triples(rows).unwrap(),
            start,
            &mode,
            n,
            stride,
        ),
        _ => panic!("arena | inline | split"),
    }
}
