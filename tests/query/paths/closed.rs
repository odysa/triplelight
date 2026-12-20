//! Closed sequences keep every distinct assignment to fixed-link slots.
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, plan_trace, query_dataset_with, query_with},
    model::{Change, DatasetChange, GraphTarget},
    storage::MemorySnapshot,
    store::Overlay,
};
use triplelight_rdf::{NamedNode, Term, Triple};

fn node(s: &str) -> NamedNode {
    NamedNode::new(format!("urn:{s}")).unwrap()
}

fn edge(x: &str, y: &str) -> Triple {
    Triple::new(node(x), node("p"), node(y))
}

fn graph() -> MemorySnapshot {
    let edges = [
        ("a", "a"),
        ("a", "b"),
        ("b", "a"),
        ("b", "b"),
        ("c", "d"),
        ("d", "c"),
        ("e", "e"),
        // A one-way edge between two cyclic components.
        ("a", "c"),
        ("f", "b"),
        ("e", "g"),
    ];
    MemorySnapshot::from_triples(edges.map(|(x, y)| edge(x, y)))
}

fn solve(graph: &MemorySnapshot, projection: &str, body: &str) -> (Vec<Vec<Option<Term>>>, String) {
    let text = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }}");
    let budget = MemoryBudget::new(1 << 20);
    let options = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(graph, &text, &options).unwrap());
    assert_eq!(budget.used(), 0);
    let QueryResult::Solutions { rows, .. } = answer else {
        panic!("{text}")
    };
    (rows, trace.join(" "))
}

fn expected_dispatch(trace: &str) {
    // CI and standalone replays can force each arm in a fresh worker.
    if let Ok(name) = std::env::var("TL_CRJ_CLOSED") {
        if std::env::var_os("TL_CRJ_STRIP").is_some() {
            return;
        }
        let capable = matches!(std::env::var("TL_CRJ").as_deref(), Ok("meeting" | "paired"));
        if name == "components" || (capable && matches!(name.as_str(), "domain" | "vertices")) {
            assert!(
                trace.contains(&format!("strategy=closed-{name}")),
                "{trace}"
            );
            assert!(trace.contains("fallback=false"), "{trace}");
        }
    }
}

#[test]
fn projection_preserves_hidden_witnesses_on_cycles_and_loops() {
    let snap = graph();
    let mut expected = vec!["a", "a", "a", "a", "b", "b", "b", "b", "c", "d", "e"];
    expected.sort_unstable();
    for body in [
        "?x :p/:p/:p+ ?x",
        "?x :p/:p/:p* ?x",
        "?x :p ?m . ?m :p ?t . ?x ^(:p+) ?t",
    ] {
        let (rows, trace) = solve(&snap, "?x", body);
        expected_dispatch(&trace);
        let mut got = rows
            .iter()
            .map(|r| {
                let Some(Term::NamedNode(x)) = &r[0] else {
                    panic!("{r:?}")
                };
                x.as_str().strip_prefix("urn:").unwrap()
            })
            .collect::<Vec<_>>();
        got.sort_unstable();
        assert_eq!(got, expected);
        assert_eq!(solve(&snap, "DISTINCT ?x", body).0.len(), 5);
    }
    let all = "?x :p ?m . ?m :p ?t . ?t :p+ ?x";
    let reference = all.replace(":p+", "(:p|:absent)+");
    assert_eq!(
        solve(&snap, "?x ?m ?t", all).0,
        solve(&snap, "?x ?m ?t", &reference).0
    );
}

#[test]
fn unsupported_shapes_keep_their_ordinary_path_semantics() {
    let snap = graph();
    for (body, n) in [
        ("?x :p ?m . ?m :p ?x . ?x :p+ ?x", 7),
        ("?x :p ?m . ?m :absent ?t . ?t :p+ ?x", 0),
        ("?x :p ?m . ?m :p ?t . ?t :absent* ?x", 7),
        ("?x :p ?m . ?m :p ?t . ?t :p? ?x", 11),
        ("?x :p ?m . ?m :p ?t . ?t (:p|:missing)+ ?x", 11),
        ("VALUES ?x { :a :a } ?x :p ?m . ?m :p ?t . ?t :p+ ?x", 8),
    ] {
        let (answers, trace) = solve(&snap, "?x", body);
        assert_eq!(answers.len(), n, "{body}");
        assert!(!trace.contains("strategy=closed-"), "{trace}");
    }
}

#[test]
fn a_return_can_only_use_the_active_snapshot() {
    let base = Overlay::from_base(std::sync::Arc::new(graph()));
    let left = GraphTarget::Named(node("left"));
    let right = GraphTarget::Named(node("right"));
    let steps = [
        DatasetChange::Quad(GraphTarget::Default, Change::Delete, edge("e", "e")),
        DatasetChange::Quad(left.clone(), Change::Insert, edge("x", "y")),
        DatasetChange::Quad(left, Change::Insert, edge("y", "z")),
        DatasetChange::Quad(right.clone(), Change::Insert, edge("x", "y")),
        DatasetChange::Quad(right, Change::Insert, edge("z", "x")),
    ];
    let changed = base.with_dataset_changes(&steps).unwrap().0;
    for (ds, from, n) in [
        (&base, "", 11),
        (&changed, "", 10),
        (&changed, "FROM :left", 0),
        (&changed, "FROM :right", 0),
        (&changed, "FROM :left FROM :right", 3),
    ] {
        let q = format!("PREFIX : <urn:> SELECT ?x {from} WHERE {{ ?x :p/:p/:p+ ?x }}");
        let (answer, trace) =
            plan_trace::capture(|| query_dataset_with(ds, ds, &q, &Options::default()).unwrap());
        expected_dispatch(&trace.join(" "));
        let QueryResult::Solutions { rows, .. } = answer else {
            panic!("{q}")
        };
        assert_eq!(rows.len(), n);

        // The aggregate sees the same active graph as row enumeration.
        // A shared edge in two merged graphs contributes once.
        let count = q
            .replace("SELECT ?x", "SELECT (COUNT(*) AS ?n)")
            .replace(":p+", ":p*");
        let (answer, trace) = plan_trace::capture(|| {
            query_dataset_with(ds, ds, &count, &Options::default()).unwrap()
        });
        let QueryResult::Solutions { rows, vars } = answer else {
            panic!("{count}")
        };
        assert_eq!(vars.len(), 1);
        assert_eq!(rows.len(), 1);
        let Some(Term::Literal(value)) = &rows[0][0] else {
            panic!("{count}")
        };
        assert_eq!(value.value(), n.to_string());
        assert_eq!(value.datatype(), triplelight_rdf::vocab::xsd::INTEGER);
        if std::env::var("TL_CRJ_CLOSED").as_deref() == Ok("count")
            && std::env::var_os("TL_CRJ_STRIP").is_none()
        {
            assert!(
                trace.join(" ").contains("strategy=closed-count"),
                "{trace:?}"
            );
        }
    }
}
