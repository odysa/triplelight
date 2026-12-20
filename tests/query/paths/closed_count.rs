//! Only a projection-free global count can use the component recurrence.
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, plan_trace, query_with},
    storage::MemorySnapshot,
};
use triplelight_rdf::{NamedNode, Term, Triple};

pub(super) fn strategy() -> Option<&'static str> {
    if std::env::var_os("TL_CRJ_STRIP").is_some() {
        return None;
    }
    match std::env::var("TL_CRJ_CLOSED").as_deref() {
        Ok("count") => Some("strategy=closed-count"),
        Ok("packed") => Some("strategy=closed-packed-count"),
        Ok("grouped") => Some("strategy=closed-grouped-count"),
        Ok("interval") => Some("strategy=closed-interval-count"),
        Ok("regular") => Some("strategy=closed-regular-count"),
        Ok("compressed") => Some("strategy=closed-compressed-count"),
        _ => None,
    }
}

fn complete(n: usize) -> MemorySnapshot {
    let node = |i| NamedNode::new(format!("urn:v{i}")).unwrap();
    MemorySnapshot::from_triples((0..n).flat_map(|i| {
        (0..n).map(move |j| Triple::new(node(i), NamedNode::new("urn:p").unwrap(), node(j)))
    }))
}

fn counts(n: usize, text: &str, enabled: bool) -> (Vec<u64>, String) {
    let graph = complete(n);
    let budget = MemoryBudget::new(1 << 20);
    let options = Options {
        memory_budget: Some(&budget),
        count_pushdown: enabled,
        ..Options::default()
    };
    let q = format!("PREFIX : <urn:> {text}");
    let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &options).unwrap());
    assert_eq!(budget.used(), 0);
    let QueryResult::Solutions { rows, .. } = result else {
        panic!("SELECT")
    };
    let out = rows
        .iter()
        .map(|r| {
            let Some(Term::Literal(x)) = &r[0] else {
                panic!("count")
            };
            x.value().parse().unwrap()
        })
        .collect();
    (out, trace.join(" "))
}

#[test]
fn a_group_or_distinct_argument_cannot_consume_the_global_count() {
    for (q, expected) in [
        (
            "SELECT (COUNT(*) AS ?n) WHERE { ?x :p/:p/:p+ ?x } GROUP BY ?x",
            vec![9, 9, 9],
        ),
        (
            "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x :p/:p/:p+ ?x }",
            vec![3],
        ),
        (
            "SELECT (COUNT(?x) AS ?n) WHERE { ?x :p/:p/:p+ ?x }",
            vec![27],
        ),
        ("SELECT (COUNT(*) AS ?n) WHERE { ?x :p/:p+ ?y }", vec![27]),
        (
            "SELECT (COUNT(*) AS ?n) WHERE { ?x :p ?x . ?x :p+ ?x }",
            vec![3],
        ),
        (
            "SELECT (COUNT(*) AS ?n) WHERE { ?x :p ?m . ?m :p ?x . ?x :p* ?x }",
            vec![9],
        ),
        ("SELECT (COUNT(*) AS ?n) WHERE { ?x :missing* ?x }", vec![3]),
        (
            "SELECT (COUNT(*) AS ?n) WHERE { VALUES ?x { :v1 } ?x :p/:p/:p+ ?x }",
            vec![9],
        ),
    ] {
        let (actual, trace) = counts(3, q, true);
        assert_eq!(actual, expected, "{q}");
        if let Some(expected) = strategy() {
            assert!(!trace.contains(expected), "{trace}");
        }
    }
    let (actual, trace) = counts(
        3,
        "SELECT (COUNT(*) AS ?n) WHERE { ?x :p/:p/:p+ ?x }",
        false,
    );
    assert_eq!(actual, [27]);
    if let Some(expected) = strategy() {
        assert!(!trace.contains(expected), "{trace}");
    }
}

#[test]
fn aggregate_consumes_the_full_number_of_hidden_prefixes() {
    let q = "SELECT (COUNT(*) AS ?n) WHERE { ?x :p/:p/:p/:p/:p/:p/:p+ ?x }";
    let n = if strategy().is_some() { 64 } else { 2 };
    let (actual, trace) = counts(n, q, true);
    assert_eq!(actual, [(n as u64).pow(7)]);
    if let Some(expected) = strategy() {
        assert!(trace.contains(expected), "{trace}");
        assert!(trace.contains("prefixes=0"), "{trace}");
    }
}

#[test]
fn inverse_return_uses_the_same_forward_row_set_and_keeps_private_choices() {
    for q in [
        "SELECT (COUNT(*) AS ?n) WHERE { ?x :p ?m . ?m :p ?t . ?x ^(:p+) ?t }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?x :p/:p/:p* ?x }",
    ] {
        let (rows, trace) = counts(3, q, true);
        assert_eq!(rows, [27]);
        if let Some(expected) = strategy() {
            assert!(trace.contains(expected), "{trace}");
        }
    }
}
