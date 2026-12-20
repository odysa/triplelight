//! Stable top-k through DISTINCT is valid only when each projected row
//! determines its sort keys, and duplicates count once before the cutoff.
use std::fmt::Write as _;
use triplelight::exec::{MemoryBudget, Options, QueryResult, plan_trace, query_with};
use triplelight::storage::MemorySnapshot;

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
