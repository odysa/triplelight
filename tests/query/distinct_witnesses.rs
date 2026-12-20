//! Repeated links are existential only inside a duplicate-insensitive query.
use std::fmt::Write as _;
use triplelight::exec::{MemoryBudget, Options, QueryResult, plan_trace, query_with};
use triplelight::storage::MemorySnapshot;

const BODY: &str = "
    <urn:seed> <urn:min> ?lo .
    <urn:seed> <urn:via> ?f .
    ?s <urn:via> ?f .
    ?s <urn:n> ?n .
    ?s <urn:label> ?label .
    FILTER (?s != <urn:seed> && ?n >= ?lo)";

fn fixture() -> MemorySnapshot {
    let mut data = r#"
<urn:seed> <urn:min> "4"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:seed> <urn:via> <urn:a> .
<urn:seed> <urn:via> <urn:b> .
"#.to_owned();
    for i in 0..96 {
        let subject = format!("<urn:s{i:02}>");
        writeln!(data, "{subject} <urn:via> <urn:a> .").unwrap();
        if i < 64 { writeln!(data, "{subject} <urn:via> <urn:b> .").unwrap() }
        writeln!(data, "{subject} <urn:n> \"{i}\"^^<http://www.w3.org/2001/XMLSchema#integer> .").unwrap();
        for label in ["A", "B"] {
            writeln!(data, "{subject} <urn:label> \"{label}\" .").unwrap();
        }
    }
    MemorySnapshot::from_ntriples(data.as_bytes()).unwrap()
}

fn select(snap: &MemorySnapshot, query: &str, budget: Option<&MemoryBudget>) -> (Vec<String>, String) {
    let options = Options { memory_budget: budget, range_pushdown: false, ..Options::default() };
    let (result, trace) = plan_trace::capture(|| query_with(snap, query, &options).unwrap());
    let QueryResult::Solutions { rows, .. } = result else { panic!("expected solutions") };
    let rows = rows.into_iter().map(|row| {
        row.into_iter().map(|v| v.unwrap().to_string()).collect::<Vec<_>>().join(" ")
    }).collect();
    (rows, trace.join("\n"))
}

#[test]
fn last_link_use_reduces_later_probes_without_losing_distinct_labels() {
    let snap = fixture();
    let query = format!("SELECT DISTINCT ?s ?label WHERE {{ {BODY} }} ORDER BY ?s ?label");
    let expected: Vec<_> = (4..96).flat_map(|i| ["A", "B"].map(|l| format!("<urn:s{i:02}> \"{l}\""))).collect();
    let (rows, trace) = select(&snap, &query, None);
    assert_eq!(rows, expected);
    // Both links from the reference itself are visited before the inequality runs.
    assert!(trace.contains("witness-union"), "{trace}");
    assert!(trace.contains("witnesses_removed=65"), "{trace}");
    let sliced = format!("{query} LIMIT 9 OFFSET 7");
    assert_eq!(select(&snap, &sliced, None).0, expected[7..16]);
    let (reference, trace) = select(&snap, &query, Some(&MemoryBudget::new(1 << 20)));
    assert!(!trace.contains("witnesses_removed"), "{trace}");
    assert_eq!(reference, rows);
}

#[test]
fn observable_witnesses_survive_projection_order_late_filters_and_inner_limits() {
    let snap = fixture();
    let budget = MemoryBudget::new(1 << 20);
    for (query, count) in [
        (format!("SELECT ?s ?label WHERE {{ {BODY} }} ORDER BY ?s ?label"), 304),
        (format!("SELECT DISTINCT ?s ?label ?f WHERE {{ {BODY} }} ORDER BY ?s ?f ?label"), 304),
        (format!("SELECT DISTINCT ?s ?label WHERE {{ {BODY} }} ORDER BY DESC(STR(?f)) ?s ?label"), 184),
        (format!("SELECT DISTINCT ?s ?label WHERE {{ {BODY} FILTER(?f = <urn:b> && ?n < 64) }} ORDER BY ?s ?label"), 120),
        (format!("SELECT DISTINCT ?s WHERE {{ SELECT ?s WHERE {{ {BODY} }} ORDER BY ?s LIMIT 4 }}"), 1),
        (format!("SELECT DISTINCT ?s ?label WHERE {{ {BODY} FILTER(RAND() >= 0) }} ORDER BY ?s ?label"), 184),
    ] {
        let (rows, trace) = select(&snap, &query, None);
        assert_eq!(rows.len(), count, "{query}\n{trace}");
        assert_eq!(rows, select(&snap, &query, Some(&budget)).0);
        assert!(!trace.contains("witnesses_removed"), "{query}\n{trace}");
    }
}

#[test]
fn unfiltered_shared_links_keep_the_contributing_subjects() {
    let snap = fixture();
    let body = "<urn:seed> <urn:via> ?f . ?s <urn:via> ?f . ?s <urn:label> ?label";
    let query = format!("SELECT DISTINCT ?s ?label WHERE {{ {body} }} ORDER BY ?s ?label");
    let (rows, trace) = select(&snap, &query, None);
    // The seed itself has two witnesses, but no labels.
    assert!(trace.contains("witnesses_removed=65"), "{trace}");
    assert_eq!(rows.len(), 192);
    assert_eq!(rows, select(&snap, &query, Some(&MemoryBudget::new(1 << 20))).0);
}
