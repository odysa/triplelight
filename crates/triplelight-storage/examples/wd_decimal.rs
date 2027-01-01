//! One process per layout, HDT decimal projections prepared by wd-values-01.
use std::{io::BufRead, time::Instant};
use triplelight_core::model::{Perm, id_tag};
use triplelight_exec::{Options, query_with, results};
use triplelight_rdf::{Literal, NamedNode, Triple, vocab::xsd};
use triplelight_storage::{IntegerSnapshot, MemorySnapshot, Snapshot};

fn run(s: &impl Snapshot, mode: &str, t: Instant) {
    let build = t.elapsed().as_micros();
    let opts = Options {
        numeric_range_pushdown: matches!(mode, "split" | "residual"),
        ..Default::default()
    };
    if std::env::args().nth(2).as_deref() == Some("--stars") {
        let requests = std::fs::read_to_string(std::env::args().nth(3).unwrap()).unwrap();
        for line in requests.lines() {
            let (case, q) = line.split_once('\t').unwrap();
            let budget = triplelight_exec::MemoryBudget::new(1 << 30).with_accounting();
            let profiled = Options {
                numeric_range_pushdown: opts.numeric_range_pushdown,
                memory_budget: Some(&budget),
                ..Default::default()
            };
            let (warm, trace) =
                triplelight_exec::plan_trace::capture(|| query_with(s, q, &profiled).unwrap());
            let route = trace
                .iter()
                .flat_map(|l| l.split_whitespace())
                .filter_map(|k| k.strip_prefix("strategy="))
                .find(|k| k.starts_with("numeric-star-"))
                .unwrap_or("ordinary");
            let peak = budget.report().unwrap().peak_reserved_bytes;
            let expected = results::serialize(&warm).1;
            for round in 0..4 {
                let start = Instant::now();
                let result = query_with(s, q, &opts).unwrap();
                let elapsed = start.elapsed().as_nanos();
                let answer = results::serialize(&result).1;
                assert_eq!(answer, expected);
                println!("{mode}\t{case}\t{round}\t{route}\t{peak}\t{build}\t{elapsed}\t{answer}");
            }
        }
        return;
    }
    for (p, lo, hi) in [
        (200, 10, 15),
        (1128, -15, 5),
        (5130, 125, 275),
        (948, 121, 584),
        (90, 0, 1),
        (1138, -1, 0),
    ] {
        let name = NamedNode::new(format!("urn:p{p}")).unwrap();
        let id = s.lookup(&name.clone().into()).unwrap().unwrap();
        let rows = s.matching_tail(Perm::Pos, &[id]).unwrap();
        assert_eq!(rows.len(), 100000);
        let inline = rows
            .iter()
            .filter(|r| id_tag::of(r[0]) == id_tag::SIGNED_DECIMAL)
            .count();
        if std::env::args().nth(2).as_deref() == Some("--aggregates") {
            for (case, filter) in [String::new(), format!("FILTER({lo} <= ?v && ?v < {hi})")]
                .iter()
                .enumerate()
            {
                for op in ["SUM", "AVG", "MIN", "MAX"] {
                    let q = format!("SELECT ({op}(?v) AS ?n) WHERE {{ ?s {name} ?v {filter} }}");
                    let (warm, trace) =
                        triplelight_exec::plan_trace::capture(|| query_with(s, &q, &opts).unwrap());
                    let fast = trace
                        .iter()
                        .any(|s| s.contains("strategy=numeric-interval-fold"));
                    let expected = results::serialize(&warm).1;
                    for round in 0..4 {
                        let start = Instant::now();
                        let result = query_with(s, &q, &opts).unwrap();
                        let elapsed = start.elapsed().as_nanos();
                        let answer = results::serialize(&result).1;
                        assert_eq!(answer, expected);
                        println!(
                            "{mode}\t{p}\t{case}\t{op}\t{round}\t{fast}\t{build}\t{elapsed}\t{answer}"
                        );
                    }
                }
            }
            continue;
        }
        for (case, expr) in [
            format!("{lo} <= ?v && ?v < {hi}"),
            format!("?v > {lo} && ?v < {hi}"),
            format!("?v = {lo}"),
            format!("?v > {hi} && ?v < {lo}"),
        ]
        .iter()
        .enumerate()
        {
            let q = format!("SELECT (COUNT(*) AS ?n) WHERE {{ ?s {name} ?v FILTER({expr}) }}");
            for round in 0..5 {
                let start = Instant::now();
                let result = query_with(s, &q, &opts).unwrap();
                let elapsed = start.elapsed().as_nanos();
                let answer = results::serialize_tsv(&result).unwrap().1;
                let count = answer
                    .trim()
                    .strip_prefix("?n\n")
                    .unwrap()
                    .parse::<usize>()
                    .unwrap();
                println!("{mode},{p},{inline},{case},{round},{build},{elapsed},{count}");
            }
        }
    }
}
fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let input: Vec<_> = std::io::stdin()
        .lock()
        .lines()
        .map(Result::unwrap)
        .collect();
    assert_eq!(input.len(), 600000);
    let start = Instant::now();
    let triples = input.iter().map(|line| {
        let mut fields = line.split('\t');
        let p = fields.next().unwrap();
        let s = fields.next().unwrap();
        let _o = fields.next().unwrap();
        let value = fields.next().unwrap();
        assert!(fields.next().is_none());
        Triple::new(
            NamedNode::new(format!("urn:s{s}")).unwrap(),
            NamedNode::new(format!("urn:p{p}")).unwrap(),
            Literal::new_typed_literal(value, xsd::DECIMAL),
        )
    });
    match mode.as_str() {
        "arena" => run(&MemorySnapshot::from_triples(triples), &mode, start),
        "residual" => run(
            &IntegerSnapshot::try_from_triples(triples).unwrap(),
            &mode,
            start,
        ),
        "inline" | "split" => run(
            &IntegerSnapshot::with_signed_decimals(triples).unwrap(),
            &mode,
            start,
        ),
        _ => panic!("unknown layout"),
    }
}
