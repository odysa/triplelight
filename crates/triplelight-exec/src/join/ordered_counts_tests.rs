//! Whole-query activation, fallback and typed result checks. The environment
//! is changed only in child processes, never underneath a concurrent query.
use crate::results::{JsonQuery, query_for_json, serialize_ids_to};
use crate::views::fixture::{MemSnap, int, iri};
use crate::{
    Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, plan_trace, query_with,
};
use triplelight_rdf::{Literal, Term};

const QUERY: &str = "SELECT ?x (COUNT(*) AS ?n) (COUNT(DISTINCT ?y) AS ?d)
    (COUNT(DISTINCT ?g) AS ?k) WHERE {
    ?a <urn:in> ?g . ?a <urn:label> ?x .
    ?b <urn:in> ?g . ?b <urn:label> ?y .
    FILTER(?x < ?y)
} GROUP BY ?x";

fn text(s: &str) -> Term {
    Literal::new_simple_literal(s).into()
}

fn sample() -> MemSnap {
    let mut graph = vec![(iri("urn:irrelevant"), iri("urn:stored"), int(2))];
    // A:a has three witnesses in two groups. A:é has two, a:é one.
    // Equal labels never pass, even on distinct hidden witnesses.
    for (i, (g, s)) in [
        (0, "A"),
        (0, "a"),
        (0, "A"),
        (0, "é"),
        (1, "A"),
        (1, "a"),
        (2, "z"),
    ]
    .into_iter()
    .enumerate()
    {
        let who = iri(&format!("urn:who{i}"));
        graph.push((who.clone(), iri("urn:in"), iri(&format!("urn:g{g}"))));
        graph.push((who, iri("urn:label"), text(s)));
    }
    graph.push(graph.last().unwrap().clone());
    MemSnap::new(&graph)
}

type Rows = Vec<Vec<Option<Term>>>;

fn run(s: &MemSnap, query: &str, opts: &Options<'_>, expected: Option<&str>) -> Rows {
    let (out, trace) = plan_trace::capture(|| query_with(s, query, opts));
    let plans: Vec<_> = trace
        .iter()
        .filter(|line| line.contains("strategy=ordered-count-"))
        .collect();
    assert_eq!(
        plans.len(),
        usize::from(expected.is_some()),
        "{query}\n{trace:?}"
    );
    if let Some(mode) = expected {
        assert!(
            plans[0].contains(&format!("strategy=ordered-count-{mode} ")),
            "{trace:?}"
        );
    }
    let QueryResult::Solutions { rows, .. } = out.unwrap() else {
        panic!("expected decoded SELECT")
    };
    rows
}

fn expect(rows: &Rows, want: &[(&str, &[i64])]) {
    assert_eq!(rows.len(), want.len());
    for &(name, values) in want {
        let mut row = vec![Some(text(name))];
        row.extend(values.iter().map(|&v| Some(int(v))));
        assert!(rows.contains(&row), "missing {row:?} in {rows:?}");
    }
}

// One missing predicate proves emptiness before a separate arm builds
// 2^8 mappings. This arm alone would exceed the 16 KiB grant.
fn missing_constant() {
    let store = MemSnap::new(&[
        (iri("urn:a"), iri("urn:k"), iri("urn:K")),
        (iri("urn:a"), iri("urn:n"), text("a")),
        (iri("urn:a"), iri("urn:p"), iri("urn:A")),
        (iri("urn:a"), iri("urn:p"), iri("urn:B")),
    ]);
    let budget = MemoryBudget::new(16 << 10).with_accounting();
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let q = "SELECT ?x (COUNT(*) AS ?n) (COUNT(DISTINCT ?y) AS ?d)
         (COUNT(DISTINCT ?j) AS ?k) WHERE {
        ?a <urn:k> ?j . ?a <urn:n> ?x .
        ?a <urn:p> ?p0, ?p1, ?p2, ?p3, ?p4, ?p5, ?p6, ?p7 .
        ?b <urn:k> ?j . ?b <urn:missing> ?y FILTER(?x < ?y)
    } GROUP BY ?x";
    assert!(run(&store, q, &opts, None).is_empty());
    // The term exists as an object, but no triple uses it as a predicate.
    let absent = q.replace("<urn:missing>", "<urn:A>");
    assert!(run(&store, &absent, &opts, None).is_empty());
    // Both terms occur in these positions, but never together.
    let absent_pair = q.replace("?b <urn:missing> ?y", "?b <urn:n> ?y . ?b <urn:p> <urn:K>");
    assert!(run(&store, &absent_pair, &opts, None).is_empty());
    let report = budget.report().unwrap();
    assert_eq!(report.flat_rows, 0);
    assert_eq!(report.refusals, 0);
    assert_eq!(budget.used(), 0);
}

fn exercise(mode: &str) {
    let separate = matches!(mode, "direct" | "sparse" | "dense");
    let sharing = matches!(mode, "replay" | "mirror");
    let active = separate || sharing;
    let store = sample();
    let budget = MemoryBudget::new(8 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    embedded_scope(&store, &opts, active);
    missing_constant();
    let wanted = [("A", &[5, 2, 2][..]), ("a", &[1, 1, 1][..])];
    expect(&run(&store, QUERY, &opts, active.then_some(mode)), &wanted);
    // Compare strings lexically, but keep both RDF terms for the same integer.
    let mut triples = Vec::new();
    for lexical in ["01", "1"] {
        let key = Literal::new_typed_literal(lexical, triplelight_rdf::vocab::xsd::INTEGER);
        for label in ["10", "2"] {
            let subject = iri(&format!("urn:article:{lexical}:{label}"));
            triples.push((subject.clone(), iri("urn:in"), key.clone().into()));
            triples.push((subject, iri("urn:label"), text(label)));
        }
    }
    let lexical = MemSnap::new(&triples);
    expect(
        &run(&lexical, QUERY, &opts, active.then_some(mode)),
        &[("10", &[2, 1, 2])],
    );
    // The threshold only forces the spill path with a scratch directory.
    for (budget, forced) in [
        (MemoryBudget::spilling(8 << 20).with_spill_rows(0), true),
        (MemoryBudget::new(8 << 20).with_spill_rows(0), false),
    ] {
        let control = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let expected = (active && !forced).then_some(mode);
        expect(&run(&store, QUERY, &control, expected), &wanted);
        assert_eq!(budget.used(), 0);
    }
    let reverse = QUERY
        .replace("SELECT ?x", "SELECT ?y")
        .replace("DISTINCT ?y", "DISTINCT ?x")
        .replace("?x < ?y", "?y > ?x")
        .replace("GROUP BY ?x", "GROUP BY ?y");
    expect(
        &run(&store, &reverse, &opts, active.then_some(mode)),
        &[("a", &[3, 1, 2]), ("é", &[3, 2, 1])],
    );
    let bag = QUERY
        .replace("COUNT(*)", "COUNT(?g)")
        .replace("DISTINCT ?y", "?y")
        .replace("DISTINCT ?g", "DISTINCT ?x");
    expect(
        &run(&store, &bag, &opts, separate.then_some("bag")),
        &[("A", &[5, 5, 1]), ("a", &[1, 1, 1])],
    );
    let keys = QUERY.replace("COUNT(DISTINCT ?y)", "COUNT(?x)");
    expect(
        &run(&store, &keys, &opts, separate.then_some("keys")),
        &[("A", &[5, 5, 2]), ("a", &[1, 1, 1])],
    );
    // The requested key forces the hinge through the right witness.
    // A has three such witnesses in two journals.
    let forced = QUERY.replace("COUNT(DISTINCT ?g)", "COUNT(DISTINCT ?b)");
    expect(
        &run(&store, &forced, &opts, separate.then_some(mode)),
        &[("A", &[5, 2, 3]), ("a", &[1, 1, 1])],
    );
    // A direct aggregate alias may reuse a hidden witness slot.
    // Distinct input identity and bag multiplicity remain independent.
    let aliases = QUERY.replace("AS ?d", "AS ?y").replace("AS ?k", "AS ?g");
    expect(
        &run(&store, &aliases, &opts, active.then_some(mode)),
        &wanted,
    );
    let unbound = QUERY.replace("COUNT(*)", "COUNT(?absent)");
    expect(
        &run(&store, &unbound, &opts, None),
        &[("A", &[0, 2, 2]), ("a", &[0, 1, 1])],
    );
    let repeated = QUERY.replace("FILTER(", "VALUES ?extra { 0 0 } FILTER(");
    expect(
        &run(&store, &repeated, &opts, None),
        &[("A", &[10, 2, 2]), ("a", &[2, 1, 1])],
    );
    // A present predicate with no joined labels still exercises empty output.
    let empty = QUERY.replace("urn:label", "urn:stored");
    assert!(run(&store, &empty, &opts, active.then_some(mode)).is_empty());
    for general in [
        Options {
            count_pushdown: false,
            ..Options::default()
        },
        Options {
            general_group: true,
            ..Options::default()
        },
    ] {
        expect(&run(&store, QUERY, &general, None), &wanted);
    }
    for sql in [
        format!("{QUERY} ORDER BY ?x"),
        format!("{QUERY} LIMIT 2"),
        QUERY.replace("COUNT(*)", "COUNT(DISTINCT *)"),
        QUERY.replace("COUNT(*)", "COUNT(STR(?x))"),
        QUERY.replace("?x < ?y", "?x < ?y && BOUND(?x)"),
    ] {
        expect(&run(&store, &sql, &opts, None), &wanted);
    }
    let bad = MemSnap::new(&[
        (iri("urn:a"), iri("urn:x"), text("a")),
        (iri("urn:a"), iri("urn:y"), text("b")),
        (iri("urn:b"), iri("urn:y"), int(7)),
    ]);
    // Verify all input roles before unmatched keys or impossible orders disappear.
    let hidden = "SELECT ?x (COUNT(*) AS ?c) WHERE { ?j <urn:x> ?x . ?j <urn:y> ?y FILTER (?x < ?y) } GROUP BY ?x";
    expect(&run(&bad, hidden, &opts, None), &[("a", &[1])]);
    if sharing {
        let changed = QUERY.replace("?b <urn:label>", "?b <urn:absent>");
        assert!(run(&store, &changed, &opts, None).is_empty());
        let invalid = MemSnap::new(&[
            (iri("urn:a"), iri("urn:x"), text("a")),
            (iri("urn:a"), iri("urn:x"), text("b")),
            (iri("urn:b"), iri("urn:x"), int(7)),
        ]);
        let source = "SELECT ?x (COUNT(DISTINCT ?y) AS ?c) WHERE {
             ?j <urn:x> ?x . ?j <urn:x> ?y FILTER (?x < ?y) } GROUP BY ?x";
        expect(&run(&invalid, source, &opts, None), &[("a", &[1])]);
    }
    assert_eq!(budget.used(), 0);

    let quota = MemoryBudget::spilling(128 << 20);
    let interrupt = Interrupt::new();
    let opts = Options {
        raw_ids: true,
        memory_budget: Some(&quota),
        interrupt: Some(&interrupt),
        ..Options::default()
    };
    let (web, trace) = plan_trace::capture(|| query_for_json(&store, QUERY, &opts));
    let JsonQuery::Buffered(QueryResult::Ids(ids)) = web.unwrap() else {
        panic!("expected raw IDs")
    };
    assert_eq!(
        trace
            .iter()
            .any(|line| line.contains("strategy=ordered-count-")),
        active
    );
    if sharing {
        verify_sharing(&trace, mode);
    }
    assert_eq!((ids.rows, ids.ids.len(), ids.scratch.len()), (2, 8, 2));
    assert_eq!(quota.used(), 0);
    let mut bytes = Vec::new();
    serialize_ids_to(&ids, &store, false, &mut bytes).unwrap();
    let body = String::from_utf8(bytes).unwrap();
    assert_eq!(body.matches("\"type\":\"literal\"").count(), 8);
    assert_eq!(
        body.matches("http://www.w3.org/2001/XMLSchema#integer")
            .count(),
        6
    );
    if active {
        let zero = MemoryBudget::new(0);
        let limited = Options {
            memory_budget: Some(&zero),
            ..Options::default()
        };
        assert_eq!(
            query_with(&store, QUERY, &limited).unwrap_err().kind,
            QueryErrorKind::ResourceLimit
        );
        assert_eq!(zero.used(), 0);
        interrupt.cancel();
        assert_eq!(
            query_with(&store, QUERY, &opts).unwrap_err().kind,
            QueryErrorKind::Cancelled
        );
    }
}

#[test]
fn dispatch() {
    const CHILD: &str = "TL_TEST_LT_GROUP";
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(&mode);
        return;
    }
    let name = concat!(module_path!(), "::dispatch");
    for mode in [
        "unset", "invalid", "direct", "sparse", "dense", "replay", "mirror",
    ] {
        let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
        cmd.args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode);
        if mode == "unset" {
            cmd.env_remove("TL_LT_GROUP");
        } else {
            cmd.env("TL_LT_GROUP", mode);
        }
        let out = cmd.output().unwrap();
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && stdout.contains("1 passed"),
            "mode={mode} {stdout} {}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
}

fn verify_sharing(trace: &[String], mode: &str) {
    let marker = format!("strategy=ordered-count-{mode} ");
    let headers: Vec<_> = trace.iter().filter(|s| s.contains(&marker)).collect();
    assert_eq!(headers.len(), 1, "{trace:?}");
    let header = headers[0];
    let has = |token| assert!(header.split_whitespace().any(|v| v == token), "{header}");
    for token in [
        "left_roles=7",
        "right_roles=0",
        "reused_roles=7",
        "matched_atoms=2",
        "role_evaluations=1",
        "bag_total=6",
        "distinct_pairs=3",
    ] {
        has(token);
    }
    if mode == "mirror" {
        has("ranked_occurrences=7");
        has("nontrivial_incidences=5");
        has("signature_incidences=2");
        has("posting_bytes=32");
        has("kernel_bytes=124");
    } else {
        has("ranked_occurrences=14");
        has("kernel_bytes=92");
    }
}

// ReadSnapshot supplies both traits even for a simple default-graph
// BGP. Explicit FROM and FROM NAMED must still respect their views.
fn embedded_scope(store: &MemSnap, opts: &Options<'_>, active: bool) {
    use crate::model::TermId;
    use crate::storage::{DatasetView, Dictionary, Snapshot, StorageError};
    use crate::udf::{FunctionLookup, QueryExtensions, RegisteredFunction};

    struct Service<'a>(&'a MemSnap);
    impl FunctionLookup for Service<'_> {
        fn scalar(&self, _: &str) -> Option<&RegisteredFunction> {
            None
        }
    }
    impl DatasetView for Service<'_> {
        fn default_graph(&self) -> &dyn Snapshot {
            self.0
        }
        fn graph(&self, id: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
            Ok((Some(id) == self.0.lookup(&iri("urn:stored"))?).then_some(self.0))
        }
        fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
            Ok(vec![self.0.lookup(&iri("urn:stored"))?.unwrap()])
        }
    }
    let service = Service(store);
    let extensions = QueryExtensions {
        functions: Some(&service),
        ..Default::default()
    };
    for (clause, rows) in [
        ("", 2),
        ("FROM <urn:stored>", 2),
        ("FROM NAMED <urn:stored>", 0),
    ] {
        let q = QUERY.replace("WHERE", &format!("{clause} WHERE"));
        let (out, trace) = plan_trace::capture(|| {
            crate::query_with_extensions(store, Some(&service), &q, opts, extensions)
        });
        assert_eq!(
            trace
                .iter()
                .filter(|line| line.contains("strategy=ordered-count-"))
                .count(),
            usize::from(clause.is_empty() && active),
            "{q}\n{trace:?}"
        );
        let QueryResult::Solutions { rows: answer, .. } = out.unwrap() else {
            panic!("expected solutions")
        };
        assert_eq!(answer.len(), rows, "{q}");
        if rows > 0 {
            expect(&answer, &[("A", &[5, 2, 2][..]), ("a", &[1, 1, 1][..])]);
        }
    }
}
