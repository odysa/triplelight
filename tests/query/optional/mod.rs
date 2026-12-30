//! Stable OPTIONAL expansion, including duplicate inputs and unbound cells.
mod star;

use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, QueryResult, plan_trace, query, query_with};
use triplelight::storage::{MemorySnapshot, Snapshot};
use triplelight_rdf::{NamedNode, Term, Triple};

fn graph() -> MemorySnapshot {
    let nt = br#"
<urn:a> <urn:p> <urn:u> .
<urn:a> <urn:p> <urn:v> .
<urn:b> <urn:p> <urn:u> .
<urn:b> <urn:p> <urn:w> .
<urn:c> <urn:p> <urn:c> .
<urn:d> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:d> <urn:p> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .
"#;
    MemorySnapshot::from_ntriples(&nt[..]).unwrap()
}

fn rows(result: QueryResult) -> Vec<Vec<Option<Term>>> {
    let QueryResult::Solutions { rows, .. } = result else { panic!("expected solutions") };
    rows
}

fn compare<S: Snapshot>(snap: &S, values: &str, pattern: &str, expected: usize, optimized: bool) {
    let select = |filter| format!(
        "PREFIX : <urn:> SELECT ?tag ?k ?v WHERE {{ VALUES (?tag ?k ?v) {{ {values} }}
         OPTIONAL {{ {pattern} {filter} }} }}"
    );
    // The always-true OPTIONAL expression keeps the ordinary per-row path.
    let (reference, slow) = plan_trace::capture(|| rows(query(snap, &select("FILTER(!BOUND(?guard))")).unwrap()));
    let (actual, fast) = plan_trace::capture(|| rows(query(snap, &select("")).unwrap()));
    let used = |trace: &[String]| trace.iter().any(|s| s.contains("strategy=optional-probe "));
    assert!(!used(&slow));
    assert_eq!(used(&fast), optimized);
    assert_eq!(actual.len(), expected);
    assert_eq!(actual, reference);
    let sliced = format!("{} OFFSET 1 LIMIT 4", select(""));
    assert_eq!(rows(query(snap, &sliced).unwrap()), actual.into_iter().skip(1).take(4).collect::<Vec<_>>());
}

#[test]
fn forward_inverse_bound_and_missing_endpoints() {
    let snap = graph();
    compare(&snap, "(1 :a UNDEF) (2 :a UNDEF) (3 :a :u) (4 :a :w) (5 :a UNDEF)
        (6 :missing UNDEF) (7 :missing UNDEF) (8 :b UNDEF) (9 :a UNDEF)", "?k :p ?v", 14, true);
    compare(&snap, "(1 UNDEF :u) (2 UNDEF :u) (3 :a :u) (4 :c :u) (5 UNDEF :missing) (6 UNDEF :c)",
        "?k :p ?v", 8, true);
    compare(&snap, "(1 :d UNDEF) (1 :d UNDEF)", "?k :p ?v", 4, true);
    compare(&snap, "(1 :a UNDEF) (1 :a UNDEF)", "?k :p []", 4, true);
    compare(&snap, "(1 :a UNDEF) (2 :b UNDEF)", "?k :absent ?v", 2, true);
    compare(&snap, "(1 :a UNDEF) (2 :c UNDEF)", "?k :p ?k", 2, false);
    compare(&snap, "(1 :a UNDEF) (2 UNDEF :u) (3 UNDEF UNDEF) (4 :missing UNDEF)", "?k :p ?v", 12, true);
}

#[test]
fn optional_column_matches_a_filtered_reference_on_every_two_vertex_graph() {
    let iris = ["urn:a", "urn:b"].map(|x| NamedNode::new(x).unwrap());
    // One variable in each nonempty subset of the three positions.
    // The two-node edge universe includes both predicates and self-loops.
    for mask in 0..256 {
        let snap = MemorySnapshot::from_triples((0..8).filter(|i| mask & (1 << i) != 0).map(|i| {
            Triple::new(iris[i / 4].clone(), iris[i / 2 % 2].clone(), iris[i % 2].clone())
        }));
        for pattern in ["?v :a :b", ":a ?v :b", ":a :b ?v", "?v ?v :a", "?v :a ?v", ":a ?v ?v", "?v ?v ?v"] {
            let run = |condition: &str| {
                let q = format!("PREFIX : <urn:> SELECT * WHERE {{
                    VALUES (?k ?v) {{ (1 :a) (2 UNDEF) (2 UNDEF) (3 :absent) (4 UNDEF) (5 42) }}
                    OPTIONAL {{ {pattern} {condition} }} }}");
                rows(query(&snap, &q).unwrap())
            };
            assert_eq!(run(""), run("FILTER(BOUND(?v))"), "mask {mask} pattern {pattern}");
        }
    }
}

#[test]
fn optional_column_keeps_each_duplicate_and_unbound_row_in_place() {
    let snap = graph();
    let values = "(1 :a :u) (2 :b UNDEF) (3 :a :missing) (2 :b UNDEF) (4 :c :u)";
    compare(&snap, values, ":a :p ?v", 7, false);
    compare(&snap, values, "?v :p :u", 7, false);
    compare(&snap, values, "?v :p ?v", 5, false);
    compare(&snap, values, "?v :absent ?v", 5, false);
    compare(&snap, values, ":d :p ?v", 7, false);
    compare(&snap, values, ":a :p :u", 5, false);
    compare(&snap, values, ":a :p :missing", 5, false);
}

#[cfg(feature = "rdf-12")]
#[test]
fn quoted_terms_as_values_and_structural_patterns() {
    let nt = b"<urn:a> <urn:p> <<( <urn:b> <urn:q> <urn:u> )>> .\n<urn:a> <urn:p> <<( <urn:b> <urn:q> <urn:v> )>> .\n";
    let snap = MemorySnapshot::from_ntriples(&nt[..]).unwrap();
    let keys = "(1 :a UNDEF) (2 :a UNDEF) (3 :missing UNDEF)";
    compare(&snap, keys, "?k :p ?v", 5, true);
    compare(&snap, keys, "?k :p <<( :b :q ?v )>>", 5, false);
}

#[test]
fn overlay_changes_and_multi_value_budget() {
    use std::sync::Arc;
    use triplelight::{model::Change, store::Overlay};
    let iri = |s: &str| NamedNode::new(format!("urn:{s}")).unwrap();
    let base = Overlay::from_base(Arc::new(graph()));
    let changed = base.with_changes(&[
        (Change::Delete, Triple::new(iri("a"), iri("p"), iri("u"))),
        (Change::Insert, Triple::new(iri("new"), iri("p"), iri("u"))),
        (Change::Insert, Triple::new(iri("new"), iri("p"), iri("new"))),
    ]).unwrap().0;
    compare(&changed, "(1 :a UNDEF) (2 :new UNDEF) (3 :new UNDEF)", "?k :p ?v", 5, true);
    compare(&changed, "(1 UNDEF :u) (2 UNDEF :u)", "?k :p ?v", 4, true);
    compare(&base, "(1 :a UNDEF) (2 :new UNDEF) (3 :new UNDEF)", "?k :p ?v", 4, true);

    let many = MemorySnapshot::from_triples((0..4103).map(|i| Triple::new(iri("a"), iri("p"), iri(&i.to_string()))));
    compare(&many, "(1 :a UNDEF) (2 :a UNDEF) (3 :missing UNDEF)", "?k :p ?v", 8207, true);
    let budget = MemoryBudget::new(4096);
    let opts = Options { memory_budget: Some(&budget), ..Default::default() };
    let q = "SELECT * WHERE { VALUES ?k { <urn:a> <urn:a> } OPTIONAL { ?k <urn:p> ?v } }";
    assert_eq!(query_with(&many, q, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(budget.used(), 0);
}

#[test]
fn standalone_and_filtered_bags_keep_order_and_are_bounded() {
    let snap = graph();
    let eval = |values: &str, rhs: &str, filter: &str, opts: &Options| {
        let q = format!("PREFIX : <urn:> SELECT ?k ?v WHERE {{ VALUES ?k {{ {values} }} OPTIONAL {{ {rhs} {filter} }} }}");
        query_with(&snap, &q, opts)
    };
    let local = "?k :p ?v";
    // A slice forces bottom-up evaluation, then a compatibility join.
    let sliced = "{ SELECT ?k ?v WHERE { ?k :p ?v } LIMIT 7 }";
    let values = ":a :a :missing :c UNDEF";
    let filter = "FILTER(!sameTerm(?v,:u))";
    let a = rows(eval(values, local, filter, &Options::default()).unwrap());
    let b = rows(eval(values, sliced, filter, &Options::default()).unwrap());
    assert_eq!(a, b);
    assert_eq!(a.len(), 9);
    assert_eq!(a[0], a[1]);
    assert_eq!(a[2][1], None);

    for (rhs, filter) in [(local, ""), (local, "FILTER(BOUND(?v))"), (sliced, "")] {
        let keys = ":a ".repeat(32);
        let budget = MemoryBudget::new(2500);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        assert_eq!(eval(&keys, rhs, filter, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
        assert_eq!(budget.used(), 0);
        let enough = MemoryBudget::new(8192);
        let opts = Options { memory_budget: Some(&enough), ..Default::default() };
        assert_eq!(rows(eval(&keys, rhs, filter, &opts).unwrap()).len(), 64);
        assert_eq!(enough.used(), 0);
    }
}

#[test]
fn active_graph_and_union_default() {
    use triplelight::exec::query_dataset_with;
    use triplelight::model::{Change, DatasetChange, GraphTarget};
    use triplelight::store::Overlay;
    let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
    let quads = [("g1","a","u"), ("g1","a","v"), ("g2","a","u"), ("g2","b","t")].map(|(g,s,o)| {
        DatasetChange::Quad(GraphTarget::Named(iri(g)), Change::Insert, Triple::new(iri(s), iri("p"), iri(o)))
    });
    let ds = Overlay::from_base(std::sync::Arc::new(MemorySnapshot::from_triples([]))).with_dataset_changes(&quads).unwrap().0;
    for (head, block, count) in [
        ("SELECT ?g ?k ?v", "GRAPH ?g", 7),
        ("SELECT ?k ?v FROM :g1 FROM :g2", "", 5)
    ] {
        let budget = MemoryBudget::new(2048);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        let run = |filter| {
            let q = format!("PREFIX : <urn:> {head} WHERE {{ {block} {{ VALUES ?k {{ :a UNDEF }} OPTIONAL {{ ?k :p ?v {filter} }} }} }}");
            rows(query_dataset_with(&ds, &ds, &q, &opts).unwrap())
        };
        let result = run("");
        assert_eq!(result.len(), count);
        assert_eq!(result, run("FILTER(BOUND(?v))"));
        assert_eq!(budget.used(), 0);
    }
}

mod stops {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
    use triplelight::exec::Interrupt;
    use triplelight::model::{Perm, TermId, TripleBatch};
    use triplelight::storage::{Dictionary, StorageError};

    // Use the default seek-backed Probe so the test observes every tail
    // visit, including cancellation and an I/O error after a partial hit.
    struct Observed {
        graph: MemorySnapshot,
        scans: AtomicUsize,
        seeks: AtomicUsize,
        counts: AtomicUsize,
        interrupt: Option<Interrupt>,
        fail: bool,
    }
    impl Observed {
        fn new(graph: MemorySnapshot) -> Self {
            Self { graph, scans: 0.into(), seeks: 0.into(), counts: 0.into(), interrupt: None, fail: false }
        }
    }
    impl Dictionary for Observed {
        fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.graph.lookup(t) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.graph.resolve(id) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>)) -> Result<(), StorageError> {
            self.graph.with_term(id, f)
        }
    }
    impl Snapshot for Observed {
        fn scan<'a>(&'a self, p: Perm, k: &[TermId]) -> Box<dyn Iterator<Item=Result<TripleBatch, StorageError>> + 'a> {
            self.scans.fetch_add(1, Relaxed);
            self.graph.scan(p, k)
        }
        fn count(&self, p: Perm, k: &[TermId]) -> Result<u64, StorageError> {
            self.counts.fetch_add(1, Relaxed);
            self.graph.count(p, k)
        }
        fn seek(&self, p: Perm, k: &[TermId], t: TermId) -> Result<Option<TermId>, StorageError> {
            if self.seeks.fetch_add(1, Relaxed) == 1 {
                if self.fail { return Err(StorageError::new(std::io::ErrorKind::PermissionDenied, "seek failed")) }
                if let Some(stop) = &self.interrupt { stop.cancel() }
            }
            self.graph.seek(p, k, t)
        }
    }

    #[test]
    fn repeated_right_inputs_visit_each_distinct_group_once() {
        let run = |n: usize| {
            let snap = Observed::new(graph());
            let values: String = (0..n).map(|i| format!("(:u {i}) (:z {i}) (:v {i}) ")).collect();
            let q = format!("PREFIX : <urn:> SELECT ?key ?s ?tag WHERE {{
                VALUES (?key ?tag) {{ {values} }} OPTIONAL {{ ?s :p :u . ?s :p ?key }} }}");
            assert_eq!(rows(query(&snap, &q).unwrap()).len(), n * 4);
            snap.scans.load(Relaxed) + snap.seeks.load(Relaxed) + snap.counts.load(Relaxed)
        };
        let one = run(1);
        assert!(one > 0);
        assert_eq!(run(64), one);

        let snap = Observed::new(graph());
        let q = "PREFIX : <urn:> SELECT * WHERE {
            VALUES (?s ?o) { (:a :u) (:b :v) } OPTIONAL { ?s :p ?o } }";
        assert_eq!(rows(query(&snap, q).unwrap()).len(), 2);
        assert_eq!(snap.scans.load(Relaxed) + snap.seeks.load(Relaxed) + snap.counts.load(Relaxed), 0);
    }

    #[test]
    fn optional_conjunction_skips_ground_tests_and_reuses_both_tails() {
        let ground = Observed::new(graph());
        let q = "PREFIX : <urn:> SELECT ?s ?o WHERE {
            VALUES (?s ?o) { (:a :u) (:a :v) (:b :v) }
            OPTIONAL { ?s :p ?o . ?s :p ?s . ?s :p :u } }";
        assert_eq!(rows(query(&ground, q).unwrap()).len(), 3);
        assert_eq!(ground.scans.load(Relaxed) + ground.seeks.load(Relaxed) + ground.counts.load(Relaxed), 0);

        let repeated = Observed::new(graph());
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{ VALUES ?s {{ {} }}
            OPTIONAL {{ ?s :p ?x . ?s :p ?y }} }}", ":a ".repeat(512));
        let answer = rows(query(&repeated, &q).unwrap());
        assert_eq!(answer.len(), 2048);
        assert_eq!(repeated.seeks.load(Relaxed), 7);
        let budget = MemoryBudget::new(60_000);
        let error = query_with(&repeated, &q, &Options { memory_budget: Some(&budget), ..Options::default() });
        assert!(matches!(error, Err(e) if e.kind == QueryErrorKind::ResourceLimit));
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn one_right_column_needs_no_scan_for_bound_rows_and_one_for_all_holes() {
        let bound = Observed::new(graph());
        let select = |values: &str| format!("PREFIX : <urn:> SELECT * WHERE {{
            VALUES ?v {{ {values} }} OPTIONAL {{ ?v :p ?v }} OPTIONAL {{ :a :p ?v }} }}");
        let actual = rows(query(&bound, &select(":a :a :missing :c")).unwrap());
        assert_eq!(actual.len(), 4);
        assert_eq!(bound.scans.load(Relaxed) + bound.seeks.load(Relaxed) + bound.counts.load(Relaxed), 0);

        let sparse = Observed::new(graph());
        let values = ":missing UNDEF ".repeat(64);
        let actual = rows(query(&sparse, &select(&values)).unwrap());
        assert_eq!(actual.len(), 128);
        assert!(actual.as_chunks::<2>().0.iter().all(|p| p[0] != p[1]));
        // Resolving all holes in the first step makes the second redundant.
        assert_eq!(sparse.scans.load(Relaxed), 1);
    }

    #[test]
    fn repeated_free_rows_can_be_rejected_by_exact_single_column_count() {
        let snap = Observed::new(graph());
        let values = "1 ".repeat(256);
        let select = format!("SELECT * WHERE {{ VALUES ?tag {{ {values} }} OPTIONAL {{ <urn:a> <urn:p> ?v }} }}");
        let budget = MemoryBudget::new(20 << 10);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        assert_eq!(query_with(&snap, &select, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
        assert_eq!(budget.used(), 0);
        assert_eq!(snap.counts.load(Relaxed), 1);
        assert_eq!(snap.scans.load(Relaxed), 0);
    }

    #[test]
    fn self_join_charges_matches_instead_of_raw_edges_and_releases_on_failure() {
        let budget = MemoryBudget::new(32 << 10);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        let iri = |s| NamedNode::new(format!("urn:{s}")).unwrap();
        let values = "1 ".repeat(128);
        let q = format!("SELECT * WHERE {{ VALUES ?tag {{ {values} }} OPTIONAL {{ ?v <urn:p> ?v }} }}");
        for loops in [0, 1, 2, 64] {
            let snap = Observed::new(MemorySnapshot::from_triples((0..8192).map(|i|
                Triple::new(iri(i), NamedNode::new("urn:p").unwrap(), iri(if i < loops { i } else { i+1 })))));
            let result = query_with(&snap, &q, &opts);
            if loops == 64 {
                assert_eq!(result.unwrap_err().kind, QueryErrorKind::ResourceLimit);
            } else {
                assert_eq!(rows(result.unwrap()).len(), 128 * loops.max(1));
            }
            assert_eq!(snap.scans.load(Relaxed), 1);
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn free_edges_fail_before_scan_then_replay_once_when_budgeted() {
        let snap = Observed::new(graph());
        let values = "1 ".repeat(16);
        let q = format!("SELECT * WHERE {{ VALUES ?tag {{ {values} }} OPTIONAL {{ ?k <urn:p> ?v }} }}");
        let budget = MemoryBudget::new(1800);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        assert_eq!(query_with(&snap, &q, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
        assert_eq!(budget.used(), 0);
        assert_eq!(snap.counts.load(Relaxed), 1);
        assert_eq!(snap.scans.load(Relaxed), 0);
        assert_eq!(snap.seeks.load(Relaxed), 0);
        let enough = MemoryBudget::new(8192);
        let opts = Options { memory_budget: Some(&enough), ..Default::default() };
        assert_eq!(rows(query_with(&snap, &q, &opts).unwrap()).len(), 16 * 7);
        assert_eq!(snap.scans.load(Relaxed), 1);
        assert_eq!(enough.used(), 0);
    }

    #[test]
    fn duplicate_keys_share_one_visit_and_guarded_expansion_stops_early() {
        let keys = "<urn:a> ".repeat(32);
        let select = |filter| format!(
            "SELECT * WHERE {{ VALUES ?k {{ {keys} }} OPTIONAL {{ ?k <urn:p> ?v {filter} }} }}"
        );
        let work = |s: &Observed| s.seeks.load(Relaxed) + s.scans.load(Relaxed);
        let fast = Observed::new(graph());
        let all = rows(query(&fast, &select("")).unwrap());
        assert_eq!(all.len(), 64);
        // Two terminal IDs and the end of the same prefix, once.
        assert_eq!(fast.seeks.load(Relaxed), 3);
        let guarded = select("FILTER(BOUND(?v))");
        let full = Observed::new(graph());
        assert_eq!(rows(query(&full, &guarded).unwrap()), all);
        let stopped = Observed::new(graph());
        let budget = MemoryBudget::new(2500);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        assert_eq!(query_with(&stopped, &guarded, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
        assert!(work(&stopped) < work(&full));
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn failed_and_interrupted_probes_return_no_partial_answer() {
        let q = "SELECT * WHERE { VALUES ?k { <urn:a> } OPTIONAL { ?k <urn:p> ?v } }";
        let budget = MemoryBudget::new(1 << 20);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        let mut faulty = Observed::new(graph());
        faulty.fail = true;
        assert_eq!(query_with(&faulty, q, &opts).unwrap_err().kind, QueryErrorKind::Storage);
        assert_eq!(budget.used(), 0);
        let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
        let many = MemorySnapshot::from_triples((0..9000).map(|i| Triple::new(iri("a"), iri("p"), iri(&i.to_string()))));
        let mut snap = Observed::new(many);
        snap.interrupt = Some(Interrupt::default());
        let opts = Options { interrupt: snap.interrupt.as_ref(), ..opts };
        assert_eq!(query_with(&snap, q, &opts).unwrap_err().kind, QueryErrorKind::Cancelled);
        assert!((2..=4097).contains(&snap.seeks.load(Relaxed)));
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn optional_arms_form_one_product_or_exactly_one_unchanged_row() {
    let iris = ["urn:a", "urn:b"].map(|x| NamedNode::new(x).unwrap());
    for mask in 0..256 {
        let snap = MemorySnapshot::from_triples((0..8).filter(|i| mask & (1 << i) != 0).map(|i| {
            Triple::new(iris[i / 4].clone(), iris[i / 2 % 2].clone(), iris[i % 2].clone())
        }));
        for first in ["?k :a ?x", "?x :a ?k"] {
            for second in ["?k :b ?y", "?y :b ?k"] {
                // Distinct payloads on adjacent equal centers must survive
                // replay. Opposite degrees exercise both greedy orders.
                let run = |filter: &str| {
                    let q = format!("PREFIX : <urn:> SELECT ?k ?tag ?x ?y WHERE {{
                        VALUES (?k ?tag) {{ (:a 0) (:a 1) (:a 1) }}
                        OPTIONAL {{ {first} . {second} {filter} }} }}");
                    rows(query(&snap, &q).unwrap())
                };
                assert_eq!(run(""), run("FILTER(!BOUND(?absent))"), "{mask}, {first}, {second}");
            }
        }
    }
}

#[test]
fn optional_star_keeps_shared_leaves_partial_bindings_and_unsorted_inputs() {
    let snap = graph();
    for pattern in ["?k :p ?x . ?k :p ?y", "?x :p ?k . ?y :p ?k", "?k :p ?x . ?k :p ?x",
                    "?k :p ?x . ?x :p ?y", "?x :p ?k . ?k :p ?y", "?k :p ?k . ?k :p ?k"] {
        for input in ["(:a UNDEF) (:b UNDEF) (:c UNDEF) (:d UNDEF)",
                      "(:b UNDEF) (:a UNDEF) (:c UNDEF) (:a UNDEF)",
                      "(:u UNDEF) (:u UNDEF) (:u UNDEF)", "(:a :u) (UNDEF :w) (:u UNDEF)"] {
            let run = |condition: &str| {
                let q = format!("PREFIX : <urn:> SELECT ?k ?x ?y WHERE {{ VALUES (?k ?x) {{ {input} }}
                    OPTIONAL {{ {pattern} {condition} }} }} OFFSET 1 LIMIT 5");
                rows(query(&snap, &q).unwrap())
            };
            assert_eq!(run(""), run("FILTER(!BOUND(?unused))"), "{pattern} {input}");
        }
    }
}

#[test]
fn optional_replay_keeps_partial_bindings_payloads_and_multiplicities() {
    let snap = graph();
    for pattern in ["?s :p :u . ?s :p ?key", "?s :p ?key . ?key :p ?v",
                    "?s :p ?key . ?s :p ?v . ?s :p :u", "_:t :p ?key . _:t :p ?v",
                    "?s ?p ?key . ?s :p ?v", "?s :p ?key . ?v :p ?key"] {
        for stride in 1..=6 {
            // One change in the second period must invalidate that slot,
            // even if the first period correctly predicts its neighbours.
            let seeds = [":u UNDEF", ":z :b", ":v UNDEF", "UNDEF :a", ":u :a", "UNDEF UNDEF"];
            for changed in 0..=stride {
                let inputs: String = (0..stride * 4 + 1).map(|i| {
                    let pair = if i == stride + changed { ":w :b" } else { seeds[i % stride] };
                    format!("({pair} {i}) ")
                }).collect();
                let run = |filter: &str| {
                    let q = format!("PREFIX : <urn:> SELECT ?key ?s ?tag ?v WHERE {{
                        VALUES (?key ?s ?tag) {{ {inputs} }} OPTIONAL {{ {pattern} {filter} }} }}");
                    rows(query(&snap, &q).unwrap())
                };
                assert_eq!(run(""), run("FILTER(!BOUND(?unused))"), "{pattern} {stride} {changed}");
            }
        }
    }
}
