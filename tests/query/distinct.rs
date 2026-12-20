//! DISTINCT across joins and ordering. Early duplicate removal must preserve
//! projected bindings, stable tie order and the number of distinct winners.
use std::collections::HashSet;
use std::fmt::Write as _;
use triplelight::exec::{MemoryBudget, Options, QueryResult, plan_trace, query, query_dataset_with, query_with};
use triplelight::storage::MemorySnapshot;
use triplelight_rdf::{Literal, NamedNode, Term, Triple};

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
    let rows = rows(result).into_iter().map(|row| {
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

const GRAPH: &str = r#"
<urn:a> <urn:p> <urn:x> .
<urn:a> <urn:q> <urn:x> .
<urn:b> <urn:p> <urn:x> .
<urn:b> <urn:q> <urn:b> .
<urn:c> <urn:p> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:c> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
_:d <urn:p> "1"@en .
_:e <urn:p> "1"@fr .
"#;

fn rows(result: QueryResult) -> Vec<Vec<Option<Term>>> {
    let QueryResult::Solutions { rows, .. } = result else { panic!("expected solutions") };
    rows
}

#[test]
fn distinct_matches_stable_dedup_of_projected_bindings() {
    let snap = MemorySnapshot::from_ntriples(GRAPH.as_bytes()).unwrap();
    for (projection, body) in [
        ("?s ?p ?o", "?s ?p ?o"),
        ("?o ?s ?p ?extra", "?s ?p ?o FILTER(BOUND(?p))"),
        ("?s ?o ?extra", "?s ?p ?o"),
        ("?p ?o ?s", "?s ?p ?o . ?s ?p ?o"),
        ("?p ?o ?extra", "[] ?p ?o"),
        ("?p ?o ?extra", "?s ?p ?o . ?s <urn:p> ?other"),
        ("?p ?s ?o", "?s ?p ?o . ?s <urn:p> ?other"),
        ("?s ?p ?o", "{ ?s ?p ?o } UNION { ?s <urn:p> ?o }"),
        ("?x ?y ?z", "VALUES (?x ?y ?z) { (1 UNDEF 2) (1 UNDEF 2) (1 2 UNDEF) }"),
    ] {
        let base = format!("{projection} WHERE {{ {body} }}");
        let mut all = rows(query(&snap, &format!("SELECT {base}")).unwrap());
        let mut seen = HashSet::new();
        all.retain(|row| seen.insert(row.clone()));
        for keyword in ["DISTINCT", "REDUCED"] {
            let q = format!("SELECT {keyword} {base}");
            assert_eq!(rows(query(&snap, &q).unwrap()), all, "{q}");
            let part = format!("{q} OFFSET 1 LIMIT 3");
            let want: Vec<_> = all.iter().skip(1).take(3).cloned().collect();
            assert_eq!(rows(query(&snap, &part).unwrap()), want, "{part}");
        }
    }
}

#[test]
fn filtered_solution_counts_keep_other_distinct_arguments_independent() {
    let snap = MemorySnapshot::from_ntriples(GRAPH.as_bytes()).unwrap();
    for body in [
        "?s ?p ?o FILTER(BOUND(?s))",
        "?s ?p ?o . ?s ?p ?o FILTER(BOUND(?p))",
        "[] ?p ?o FILTER(BOUND(?o))",
        "?s ?p ?s FILTER(BOUND(?p))",
        "?s ?p ?o FILTER(!BOUND(?s))",
        "{ ?s ?p ?o } UNION { ?s ?p ?o }",
    ] {
        let q = format!(
            "SELECT (COUNT(DISTINCT *) AS ?d) (COUNT(*) AS ?n) (COUNT(DISTINCT ?o) AS ?v) WHERE {{ {body} }}"
        );
        let opts = Options { general_group: true, count_pushdown: false, ..Default::default() };
        assert_eq!(rows(query(&snap, &q).unwrap()), rows(query_with(&snap, &q, &opts).unwrap()), "{q}");
    }
}

#[test]
fn named_graph_identity_and_merged_defaults_are_distinct_domains() {
    use triplelight::model::{Change, DatasetChange, GraphTarget};
    use triplelight::store::Overlay;
    let iri = |s: &str| NamedNode::new(format!("urn:{s}")).unwrap();
    let changes: Vec<_> = [
        ("g1", "a", "x"), ("g1", "a", "y"), ("g1", "b", "x"),
        ("g2", "a", "x"), ("g2", "c", "z"),
    ].into_iter().map(|(g, s, o)| {
        DatasetChange::Quad(GraphTarget::Named(iri(g)), Change::Insert, Triple::new(iri(s), iri("p"), iri(o)))
    }).collect();
    let dataset = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([])))
        .with_dataset_changes(&changes).unwrap().0;
    let run = |q: &str| rows(query_dataset_with(&dataset, &dataset, q, &Options::default()).unwrap());
    for (from, body, distinct, n) in [
        ("FROM <urn:g1> FROM <urn:g2>", "?s <urn:p> ?o FILTER(BOUND(?s))", 4, 4),
        ("FROM <urn:g1> FROM <urn:g2>", "[] <urn:p> ?o FILTER(BOUND(?o))", 3, 4),
        ("", "GRAPH ?g { ?s <urn:p> ?o }", 5, 5),
        ("FROM NAMED <urn:g1>", "GRAPH ?g { ?s <urn:p> ?o }", 3, 3),
    ] {
        let q = format!("SELECT (COUNT(DISTINCT *) AS ?d) (COUNT(*) AS ?n) {from} WHERE {{ {body} }}");
        let want = [distinct, n].map(|c| Some(Term::from(Literal::from(i64::from(c)))));
        assert_eq!(run(&q), [want.to_vec()], "{q}");
    }
    assert_eq!(run("SELECT DISTINCT ?s ?o WHERE { GRAPH ?g { ?s <urn:p> ?o } }").len(), 4);
}

#[cfg(feature = "rdf-12")]
#[test]
fn triple_term_witnesses_are_hidden_but_nested_variables_count() {
    let graph = b"<urn:a> <urn:says> <<( <urn:x> <urn:p> <urn:o> )>> .\n\
                  <urn:a> <urn:says> <<( <urn:y> <urn:p> <urn:o> )>> .\n\
                  <urn:b> <urn:says> <<( <urn:x> <urn:p> <urn:o> )>> .\n";
    let snap = MemorySnapshot::from_ntriples(&graph[..]).unwrap();
    for (inside, expected) in [("_:w", 2), ("?v", 3)] {
        let q = format!("SELECT (COUNT(DISTINCT *) AS ?d) WHERE {{ ?s <urn:says> <<( {inside} <urn:p> ?o )>> }}");
        let n = Some(Term::from(Literal::from(i64::from(expected))));
        assert_eq!(rows(query(&snap, &q).unwrap()), [vec![n]], "{q}");
    }
}

#[test]
fn sparse_reordered_projections_keep_exact_typed_rows_and_first_occurrence() {
    use std::fmt::Write;
    let mut graph = String::new();
    let terms = [
        r#""1"^^<http://www.w3.org/2001/XMLSchema#integer>"#,
        r#""01"^^<http://www.w3.org/2001/XMLSchema#integer>"#,
        r#""1"@en"#, r#""1"@fr"#, r#""𐀀""#, "<urn:x>", "_:object",
    ];
    for i in 0..210 {
        for (p, v) in [("a", i % 5), ("b", i % 13), ("c", i % 3)] {
            writeln!(graph, "<urn:i{i}> <urn:{p}> <urn:v{v}> .").unwrap();
        }
        writeln!(graph, "<urn:i{i}> <urn:d> {} .", terms[i % terms.len()]).unwrap();
    }
    let snap = MemorySnapshot::from_ntriples(graph.as_bytes()).unwrap();
    let body = "WHERE { ?s <urn:a> ?a ; <urn:b> ?b ; <urn:c> ?c ; <urn:d> ?d }";
    for projection in ["?d ?a ?c", "?d ?a ?missing ?c", "?s ?d ?c", "?b ?c ?d", "?a ?b ?c ?d"] {
        let base = format!("{projection} {body}");
        let mut all = rows(query(&snap, &format!("SELECT {base} LIMIT 1000")).unwrap());
        assert_eq!(all.len(), 210);
        let mut seen = HashSet::new();
        all.retain(|row| seen.insert(row.clone()));
        for (start, n) in [(0, 0), (0, 1), (20, 21), (60, 200), (209, 2)] {
            let q = format!("SELECT DISTINCT {base} OFFSET {start} LIMIT {n}");
            let want: Vec<_> = all.iter().skip(start).take(n).cloned().collect();
            assert_eq!(rows(query(&snap, &q).unwrap()), want, "{q}");
        }
    }
}

#[test]
fn materialized_distinct_crosses_bitmap_words_and_respects_row_budgets() {
    use std::fmt::Write;
    use triplelight::exec::QueryErrorKind;
    let mut body = String::from("?v ?w WHERE { VALUES (?v ?w) { ");
    for i in 0..4200 {
        let v = match i {
            1 | 63 | 64 | 65 | 127 | 128 | 129 | 4095 | 4096 | 4097 => 0,
            x => x,
        };
        write!(body, "({v} {}) ", v % 37).unwrap();
    }
    body.push_str("} }");
    let snap = MemorySnapshot::from_triples([]);
    let mut expected = rows(query(&snap, &format!("SELECT {body}")).unwrap());
    let mut seen = HashSet::new();
    expected.retain(|row| seen.insert(row.clone()));
    assert_eq!(expected.len(), 4190);
    let q = format!("SELECT DISTINCT {body}");
    assert_eq!(rows(query(&snap, &q).unwrap()), expected);
    let roomy = MemoryBudget::new(16 << 20);
    let opts = Options { memory_budget: Some(&roomy), ..Default::default() };
    assert_eq!(rows(query_with(&snap, &q, &opts).unwrap()), expected);
    assert_eq!(roomy.used(), 0);
    let small = MemoryBudget::new(128);
    let opts = Options { memory_budget: Some(&small), ..Default::default() };
    assert_eq!(query_with(&snap, &q, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(small.used(), 0);
}

#[test]
fn subquery_projection_clears_hidden_bindings_before_joining_back() {
    let snap = MemorySnapshot::from_triples([]);
    let outer = "VALUES (?a ?n) { (10 1) (20 2) }";
    let expected = format!("SELECT ?a ?n ?x ?z WHERE {{ {outer} VALUES (?n ?x) {{ (1 30) (2 40) }} }} ORDER BY ?a");
    for inner in [
        "SELECT DISTINCT ?n ?x WHERE { VALUES (?n ?a ?x ?z) { (1 99 30 12) (1 98 30 14) (2 97 40 16) } }",
        "SELECT ?n ?x WHERE { VALUES (?n ?a ?x ?z) { (1 99 30 12) (2 97 40 16) } }",
    ] {
        let q = format!("SELECT ?a ?n ?x ?z WHERE {{ {outer} {{ {inner} }} }} ORDER BY ?a");
        let got = rows(query(&snap, &q).unwrap());
        assert_eq!(got.len(), 2);
        assert_eq!(got, rows(query(&snap, &expected).unwrap()), "{q}");
    }
}

#[test]
fn full_projection_permutations_fit_one_id_buffer() {
    let mut data = String::new();
    for i in 0..500 {
        data.push_str(&format!("<urn:i{i}> <urn:p> <urn:v{}> .\n", i % 19));
    }
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let input = rows(query(&snap, "SELECT ?s ?o ?p ?u WHERE { ?s ?p ?o }").unwrap());
    let budget = MemoryBudget::new(18_000);
    let opts = Options { memory_budget: Some(&budget), ..Default::default() };
    for (cols, order) in [
        ("?u ?s ?o ?p", [3, 0, 1, 2]),
        ("?o ?s ?u ?p", [1, 0, 3, 2]),
        ("?p ?o ?s ?u", [2, 1, 0, 3]),
    ] {
        for (suffix, offset, n) in [("", 0, 500), ("OFFSET 37 LIMIT 317", 37, 317)] {
            let q = format!("SELECT DISTINCT {cols} WHERE {{ ?s ?p ?o }} {suffix}");
            let expected: Vec<_> = input.iter().skip(offset).take(n)
                .map(|r| order.map(|i| r[i].clone()).to_vec()).collect();
            assert_eq!(rows(query_with(&snap, &q, &opts).unwrap()), expected, "{q}");
            assert_eq!(budget.used(), 0);
        }
    }
}
