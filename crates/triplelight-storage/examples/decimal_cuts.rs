use std::{io::BufRead, time::Instant};
use triplelight_exec::{Options, query_with, results};
use triplelight_rdf::{BlankNode, Literal, NamedNode, Term, Triple, vocab::xsd};
use triplelight_storage::IntegerSnapshot;
fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let sums = std::env::args().nth(2).as_deref() == Some("--sums");
    let input = std::io::stdin()
        .lock()
        .lines()
        .map(Result::unwrap)
        .collect::<Vec<_>>();
    assert_eq!(input.len(), 678125);
    let start = Instant::now();
    let rows = input.iter().map(|row| {
        let mut it = row.split('\t');
        let p = it.next().unwrap();
        let s = it.next().unwrap();
        let o = it.next().unwrap();
        let token = it.next().unwrap();
        let term: Term = if token == "?" {
            BlankNode::new(format!("b{o}")).unwrap().into()
        } else {
            Literal::new_typed_literal(token, xsd::DECIMAL).into()
        };
        Triple::new(
            NamedNode::new(format!("urn:s{s}")).unwrap(),
            NamedNode::new(format!("urn:p{p}")).unwrap(),
            term,
        )
    });
    let snapshot = IntegerSnapshot::with_signed_decimals(rows).unwrap();
    let snapshot = match mode.as_str() {
        "totals" if sums => snapshot.with_decimal_totals(2_000_000).unwrap(),
        "rank" => snapshot.with_residual_ranks(100000).unwrap(),
        "split" | "general" => snapshot,
        _ => panic!(),
    };
    eprintln!(
        "build_ns {} bytes {}",
        start.elapsed().as_nanos(),
        snapshot.residual_rank_bytes() + snapshot.decimal_totals_bytes()
    );
    let opts = Options {
        numeric_range_pushdown: mode != "general",
        ..Default::default()
    };
    for p in [950, 1452, 93] {
        for (case, expr) in [
            "?v < 0",
            "0 <= ?v && ?v < 1",
            "?v = 1",
            "?v > 1 && ?v <= 100",
            "?v > 100",
            "?v > 5 && ?v < 5",
            "?v > -1 && ?v < 0",
            "?v >= 0",
            "?v < 1000000000",
        ]
        .into_iter()
        .enumerate()
        {
            if sums {
                for op in ["SUM", "AVG"] {
                    let q = format!(
                        "SELECT ({op}(?v) AS ?n) WHERE {{ ?s <urn:p{p}> ?v FILTER({expr}) }}"
                    );
                    for i in 0..if mode == "general" { 1 } else { 5 } {
                        let t = Instant::now();
                        let result = query_with(&snapshot, &q, &opts).unwrap();
                        let ns = t.elapsed().as_nanos();
                        let answer = results::serialize_tsv(&result).unwrap().1;
                        let value = answer.strip_prefix("?n\n").unwrap().trim();
                        println!("{mode},{p},{case},{op},{i},{ns},{value}");
                    }
                    if mode == "totals" {
                        let (_, trace) = triplelight_exec::plan_trace::capture(|| {
                            query_with(&snapshot, &q, &opts).unwrap()
                        });
                        eprintln!(
                            "trace {p} {case} {op} {}",
                            trace
                                .iter()
                                .any(|s| s.contains("strategy=decimal-cut-subtotals"))
                        );
                    }
                }
                continue;
            }
            let q = format!("SELECT (COUNT(*) AS ?n) WHERE {{ ?s <urn:p{p}> ?v FILTER({expr}) }}");
            for i in 0..if mode == "general" { 1 } else { 9 } {
                let t = Instant::now();
                let r = query_with(&snapshot, &q, &opts).unwrap();
                let ns = t.elapsed().as_nanos();
                let answer = results::serialize_tsv(&r).unwrap().1;
                let value = answer
                    .trim()
                    .strip_prefix("?n\n")
                    .unwrap()
                    .parse::<usize>()
                    .unwrap();
                println!("{mode},{p},{case},{i},{ns},{value}");
            }
        }
    }
}
