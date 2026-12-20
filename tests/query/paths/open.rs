//! Open suffixes keep one binding for each distinct middle term.
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, plan_trace, query_dataset_with, query_with},
    model::{Change, DatasetChange, GraphTarget},
    storage::MemorySnapshot,
    store::Overlay,
};
use triplelight_rdf::{BlankNode, Literal, NamedNode, Term, Triple};

fn iri(s: &str) -> NamedNode {
    NamedNode::new(format!("urn:{s}")).unwrap()
}
fn edge(s: &str, p: &str, o: &str) -> Triple {
    Triple::new(iri(s), iri(p), iri(o))
}

fn fixture() -> MemorySnapshot {
    MemorySnapshot::from_triples([
        edge("a", "p", "b"),
        edge("a", "p", "c"),
        edge("a", "p", "e"),
        edge("b", "p", "a"),
        edge("b", "p", "c"),
        edge("c", "p", "c"),
        edge("a", "q", "x"),
        edge("b", "q", "x"),
        edge("b", "q", "y"),
        edge("c", "q", "x"),
        edge("iso", "q", "z"),
        edge("d", "u", "e"),
        edge("a", "other", "iso"),
        edge("d", "other", "c"),
        Triple::new(iri("c"), iri("q"), BlankNode::new("visible").unwrap()),
        Triple::new(iri("iso"), iri("q"), Literal::new_simple_literal("end")),
    ])
}

fn execute(graph: &MemorySnapshot, text: &str) -> (Vec<Vec<Option<Term>>>, String) {
    let budget = MemoryBudget::new(1 << 20);
    let options = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let request = format!("PREFIX : <urn:> {text}");
    let (answer, trace) = plan_trace::capture(|| query_with(graph, &request, &options).unwrap());
    assert_eq!(budget.used(), 0);
    let QueryResult::Solutions { rows, .. } = answer else {
        panic!("{text}")
    };
    (rows, trace.join(" "))
}

fn arm() -> Option<String> {
    if std::env::var_os("TL_CRJ_STRIP").is_some() {
        return None;
    }
    std::env::var("TL_CRJ_OPEN").ok().filter(|name| {
        matches!(
            name.as_str(),
            "witness"
                | "overlap"
                | "count"
                | "pivot"
                | "lazy"
                | "compact"
                | "chain"
                | "cover"
                | "recover"
                | "reciprocal"
                | "orbit"
                | "transpose"
                | "selective"
                | "hybrid"
        )
    })
}

#[test]
fn open_star_preserves_private_keys_and_the_full_order_in_both_directions() {
    let graph = fixture();
    for (step, disjoint) in [
        (":p", false),
        ("^:p", false),
        (":u", true),
        (":missing", true),
    ] {
        for projection in ["*", "DISTINCT ?s ?y", "(COUNT(*) AS ?n)"] {
            let request = format!("SELECT {projection} WHERE {{ ?s ({step})*/:q ?y }}");
            let reference = request.replace(&format!("({step})*"), &format!("({step}|:absent)*"));
            let (rows, trace) = execute(&graph, &request);
            assert_eq!(rows, execute(&graph, &reference).0, "{request}");
            if let Some(plan) = arm() {
                let strategy = if projection.starts_with('(')
                    && !matches!(plan.as_str(), "witness" | "overlap")
                {
                    if step == ":missing" {
                        "open-count".to_string()
                    } else if plan == "selective" {
                        "open-compact".to_string()
                    } else if plan == "hybrid" {
                        "open-orbit".to_string()
                    } else {
                        format!("open-{plan}")
                    }
                } else if plan != "witness" && disjoint {
                    "open-empty".to_string()
                } else {
                    "open-witness".to_string()
                };
                assert!(
                    trace.contains(&format!("strategy={strategy}")),
                    "{request} {trace}"
                );
                assert!(trace.contains("fallback=false"), "{trace}");
            }
        }
    }
    let (rows, _) = execute(&graph, "SELECT * WHERE { ?s :p*/:q ?y }");
    assert_eq!(rows.len(), 14);
    assert_eq!(
        rows.iter()
            .filter(|r| r[0] == Some(Term::NamedNode(iri("a")))
                && r[1] == Some(Term::NamedNode(iri("x"))))
            .count(),
        3
    );
}

#[test]
fn optional_scope_bound_sources_and_projection_do_not_lose_duplicates() {
    let graph = fixture();
    for q in [
        "SELECT ?s ?y WHERE { VALUES ?s { :a :a :unknown } OPTIONAL { ?s :p*/:q ?y } }",
        "SELECT ?s ?y WHERE { VALUES ?y { :x :x :y } ?s :p*/:q ?y }",
        "SELECT ?s WHERE { { SELECT ?s WHERE { ?s :p*/:q ?y } } VALUES ?v { 1 1 } }",
        "SELECT ?s WHERE { ?s :p*/:q ?y } LIMIT 5 OFFSET 2",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p*/:q ?y } GROUP BY ?s",
        "SELECT (COUNT(DISTINCT ?y) AS ?n) WHERE { ?s :p*/:q ?y }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p*/:q ?s }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p* ?s . ?s :q ?o }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p* ?k . ?k :q ?k }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p* ?k . ?k ?pred ?y }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s :p*/:q :x }",
    ] {
        let (rows, trace) = execute(&graph, q);
        assert_eq!(
            rows,
            execute(&graph, &q.replace(":p*", "(:p|:missing)*")).0,
            "{q}"
        );
        assert!(
            !trace.contains("strategy=open-count")
                && !trace.contains("strategy=open-pivot")
                && !trace.contains("strategy=open-lazy")
                && !trace.contains("strategy=open-compact")
                && !trace.contains("strategy=open-chain")
                && !trace.contains("strategy=open-cover")
                && !trace.contains("strategy=open-recover")
                && !trace.contains("strategy=open-reciprocal")
                && !trace.contains("strategy=open-orbit")
                && !trace.contains("strategy=open-transpose"),
            "{q} {trace}"
        );
    }
}

#[test]
fn incoming_steps_and_suffix_rows_are_confined_to_the_same_active_graph() {
    let graph = Overlay::from_base(std::sync::Arc::new(fixture()));
    let l = GraphTarget::Named(iri("left"));
    let r = GraphTarget::Named(iri("right"));
    let next = graph
        .with_dataset_changes(&[
            DatasetChange::Quad(GraphTarget::Default, Change::Delete, edge("iso", "q", "z")),
            DatasetChange::Quad(l.clone(), Change::Insert, edge("x", "p", "k")),
            DatasetChange::Quad(l, Change::Insert, edge("iso", "q", "y")),
            DatasetChange::Quad(r.clone(), Change::Insert, edge("iso", "q", "y")),
            DatasetChange::Quad(r, Change::Insert, edge("k", "q", "y")),
        ])
        .unwrap()
        .0;
    for (from, expected) in [
        ("", 13),
        ("FROM :left", 1),
        ("FROM :right", 2),
        ("FROM :left FROM :right", 3),
    ] {
        for projection in ["*", "(COUNT(*) AS ?n)"] {
            let q = format!("PREFIX : <urn:> SELECT {projection} {from} WHERE {{ ?s :p*/:q ?y }}");
            let QueryResult::Solutions { rows, .. } =
                query_dataset_with(&next, &next, &q, &Options::default()).unwrap()
            else {
                panic!("{q}")
            };
            if projection == "*" {
                assert_eq!(rows.len(), expected, "{q}")
            } else {
                let Some(Term::Literal(n)) = &rows[0][0] else {
                    panic!("{q}")
                };
                assert_eq!(n.value(), expected.to_string(), "{q}");
            }
        }
    }
}

#[test]
fn a_reused_step_predicate_preserves_named_and_existential_middle_slots() {
    let graph = fixture();
    for (step, expected) in [(":p", 13), ("^:p", 21)] {
        // The same posting can participate in discovery and supply the suffix.
        // There are 2, 2, 3 starts for a, b, c respectively in the forward
        // orientation and 4, 4, 1 in reverse. The suffix degrees are 3, 2, 1.
        for (projection, body) in [
            ("?s ?k ?y", "?s STEP ?k . ?k :p ?y"),
            ("?s ?y", "?s STEP _:hidden . _:hidden :p ?y"),
            ("?s ?y", "?s STEP/:p ?y"),
            ("(COUNT(*) AS ?n)", "?s STEP/:p ?y"),
            ("(COUNT(*) AS ?n)", "_:source STEP/:p _:target"),
        ] {
            let query = format!("SELECT {projection} WHERE {{ {body} }}");
            let text = query.replace("STEP", &format!("({step})*"));
            let ordinary = query.replace("STEP", &format!("({step}|:absent)*"));
            let (rows, trace) = execute(&graph, &text);
            assert_eq!(rows, execute(&graph, &ordinary).0, "{text}");
            if projection.starts_with('(') {
                let Some(Term::Literal(n)) = &rows[0][0] else {
                    panic!("{text}")
                };
                assert_eq!(n.value(), expected.to_string(), "{text}");
            } else {
                assert_eq!(rows.len(), expected, "{text}");
            }
            assert_eq!(
                trace.contains("strategy=open-"),
                arm().is_some(),
                "{text} {trace}"
            );
        }
    }
}

#[test]
fn disabling_count_pushdown_keeps_ordinary_grouping_over_the_row_plan() {
    let snapshot = fixture();
    let opts = Options {
        count_pushdown: false,
        ..Options::default()
    };
    let query = "PREFIX : <urn:> SELECT (COUNT(*) AS ?n) WHERE { ?s :p*/:p ?y }";
    let (result, plan) = plan_trace::capture(|| query_with(&snapshot, query, &opts).unwrap());
    let QueryResult::Solutions { rows, .. } = result else {
        panic!("missing projection")
    };
    let Some(Term::Literal(n)) = &rows[0][0] else {
        panic!("missing count")
    };
    assert_eq!(n.value(), "13");
    let trace = plan.join(" ");
    assert_eq!(
        trace.contains("strategy=open-witness"),
        arm().is_some(),
        "{trace}"
    );
    for policy in [
        "count",
        "pivot",
        "lazy",
        "compact",
        "chain",
        "cover",
        "recover",
        "reciprocal",
        "orbit",
        "transpose",
    ] {
        assert!(
            !trace.contains(&format!("strategy=open-{policy}")),
            "{trace}"
        );
    }
}
