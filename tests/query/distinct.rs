//! DISTINCT across joins and ordering. Early duplicate removal must preserve
//! projected bindings, stable tie order and the number of distinct winners.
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

#[test]
fn projected_top_counts_distinct_bindings_and_preserves_tie_order() {
    let snap = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let mut values = String::new();
    for i in 0..128 {
        let id = (i * 37) % 32;
        let value = if id % 5 == 0 { "UNDEF".to_owned() } else { (id % 3).to_string() };
        write!(values, "(<urn:s{id:02}> {value} {}) ", 128 - i).unwrap();
    }
    let body = format!("WHERE {{ VALUES (?s ?v ?hidden) {{ {values} }} }}");
    let budget = MemoryBudget::new(1 << 20);
    let full = Options { memory_budget: Some(&budget), ..Default::default() };
    let rows = |query: &str, options: &Options| {
        let QueryResult::Solutions { rows, .. } = query_with(&snap, query, options).unwrap()
            else { panic!("expected solutions") };
        rows
    };
    for (projection, order, optimized) in [
        ("?s", "?s", true),
        ("?s ?v", "?v", true),
        ("?s ?v", "DESC(?v) ?s", true),
        ("?s ?v", "?hidden", false),
        ("?s ?v", "STR(?s)", false),
        ("?s (?v AS ?alias)", "?alias", true),
        ("?s (?v AS ?alias)", "?v", false),
        ("?s (1/0 AS ?alias)", "?alias", true),
    ] {
        let query = format!("SELECT DISTINCT {projection} {body} ORDER BY {order}");
        let wanted = rows(&query, &full);
        let sliced = format!("{query} LIMIT 7 OFFSET 3");
        let options = Options::default();
        assert_eq!(rows(&sliced, &options), wanted[3..10], "{order}");
        let plan = plan_trace::explain(&snap, &sliced, &options).unwrap();
        let sort = plan.lines().find(|line| line.contains("OrderBy keys=")).unwrap();
        let expected = if optimized { 10 } else { 128 };
        assert!(sort.contains(&format!("rows_out={expected} ")), "{plan}");
    }
}
