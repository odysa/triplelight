//! Embedded range-count ablation. One layout per process, no HTTP or disk.
use std::time::Instant;
use triplelight_exec::{MemoryBudget, Options, query_with, results};
use triplelight_rdf::{Literal, NamedNode, Triple, vocab::xsd};
use triplelight_storage::{IntegerSnapshot, MemorySnapshot, Snapshot};

fn measure(s: &impl Snapshot, start: Instant, mode: &str, n: usize, stride: usize, domain: usize) {
    let build = start.elapsed().as_nanos();
    for round in 0..9 {
        let lo = domain / 4 + round;
        let hi = 3 * domain / 4 + round;
        let query = format!(
            "SELECT (COUNT(*) AS ?n) WHERE {{ ?s <urn:p> ?o FILTER({lo} <= ?o && ?o < {hi}) }}"
        );
        let budget = MemoryBudget::new(1 << 30).with_accounting();
        let opts = Options {
            numeric_range_pushdown: matches!(mode, "split" | "rank"),
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let timer = Instant::now();
        let result = query_with(s, &query, &opts).unwrap();
        let elapsed = timer.elapsed().as_nanos();
        let expected = (hi - lo) * (n / domain);
        let answer = results::serialize_tsv(&result).unwrap().1;
        assert_eq!(answer.trim(), format!("?n\n{expected}"));
        let peak = budget.report().unwrap().peak_reserved_bytes;
        println!(
            "{mode},{n},{stride},{round},{build},{elapsed},{peak},{}",
            expected
        );
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let mode = args.next().expect("arena | inline | split | rank");
    let n: usize = args.next().unwrap().parse().unwrap();
    let stride: usize = args.next().unwrap().parse().unwrap();
    assert!(n >= 40);
    // Optional permuted domains for the paired 100k study. The stride
    // multiplier is coprime to both sizes, giving equal multiplicities.
    let permuted = args.next().map(|s| s.parse::<usize>().unwrap());
    if let Some(k) = permuted {
        assert!(n == 100_000 && matches!(k, 1000 | 100_000));
    }
    let domain = permuted.unwrap_or(n);
    let p = NamedNode::new("urn:p").unwrap();
    let start = Instant::now();
    let rows = (0..n).map(|i| {
        let value = permuted.map_or(i, |k| (i % k * 65_537) % k);
        let text = if stride != 0 && i % stride == 0 {
            format!("+{value}")
        } else {
            value.to_string()
        };
        Triple::new(
            NamedNode::new(format!("urn:s{i}")).unwrap(),
            p.clone(),
            Literal::new_typed_literal(text, xsd::INTEGER),
        )
    });
    match mode.as_str() {
        "rank" => {
            let s = IntegerSnapshot::try_from_triples(rows)
                .unwrap()
                .with_residual_ranks(n * 8 + 128)
                .unwrap();
            eprintln!("rank_bytes {}", s.residual_rank_bytes());
            measure(&s, start, &mode, n, stride, domain);
        }
        "arena" => measure(
            &MemorySnapshot::from_triples(rows),
            start,
            &mode,
            n,
            stride,
            domain,
        ),
        "inline" | "split" => measure(
            &IntegerSnapshot::try_from_triples(rows).unwrap(),
            start,
            &mode,
            n,
            stride,
            domain,
        ),
        _ => panic!("arena | inline | split | rank"),
    }
}
