//! End-to-end SELECTs in fresh processes because guard selection is process-wide.
use crate::{
    MemoryBudget, Options, QueryResult, plan_trace, query_with,
    views::fixture::{MemSnap, iri},
};
use std::process::Command;
use triplelight_rdf::{BlankNode, Literal, Term, vocab::xsd};

fn graph() -> MemSnap {
    let named = |a, b, c| (iri(a), iri(b), iri(c));
    let mut data = vec![
        named("urn:a", "urn:p", "urn:a"),
        named("urn:a", "urn:p", "urn:a"),
        named("urn:b", "urn:p", "urn:a"),
        named("urn:c", "urn:p", "urn:c"),
        named("urn:c", "urn:q", "urn:v"),
        named("urn:c", "urn:q", "urn:w"),
        named("urn:b", "urn:only", "urn:v"),
        named("urn:b", "urn:no", "urn:c"),
        named("urn:a", "urn:no", "urn:b"),
        named("urn:a", "urn:k", "urn:v"),
        named("urn:b", "urn:k", "urn:v"),
        named("urn:a", "urn:j", "urn:w"),
    ];
    let blank: Term = BlankNode::new("same").unwrap().into();
    data.push((blank.clone(), iri("urn:blank"), blank.clone()));
    data.push((blank, iri("urn:out"), iri("urn:v")));
    for spelling in ["1", "01"] {
        data.push((
            iri("urn:c"),
            iri("urn:n"),
            Literal::new_typed_literal(spelling, xsd::INTEGER).into(),
        ));
    }
    MemSnap::new(&data)
}

fn compare(snap: &MemSnap, body: &str, n: usize, proof_seeks: Option<u64>) {
    let query = format!("PREFIX : <urn:> SELECT ?s WHERE {{ {body} }}");
    let QueryResult::Solutions { rows: expected, .. } =
        query_with(snap, &query, &Options::default()).unwrap()
    else {
        unreachable!()
    };
    assert_eq!(expected.len(), n, "{body}");
    for (raw_ids, limit) in [
        (false, 1024 * 1024),
        (true, 1024 * 1024),
        (true, super::BATCH_BYTES - 1),
    ] {
        let budget = MemoryBudget::new(limit).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            raw_ids,
            ..Options::default()
        };
        let (answer, trace) = plan_trace::capture(|| query_with(snap, &query, &options).unwrap());
        let answer = match answer {
            QueryResult::Ids(ids) => ids.decode(snap),
            other => other,
        };
        let QueryResult::Solutions { rows, .. } = answer else {
            unreachable!()
        };
        assert_eq!(expected, rows, "{body}: {trace:?}");
        assert_eq!(budget.used(), 0);
        let refused = limit < super::BATCH_BYTES;
        if let Some(seeks) = proof_seeks {
            let work: Vec<_> = trace
                .iter()
                .flat_map(|t| t.split_ascii_whitespace())
                .filter_map(|field| field.strip_prefix("loop_seeks="))
                .map(|n| n.parse::<u64>().unwrap())
                .collect();
            assert_eq!(work, [if refused { 0 } else { seeks }], "{trace:?}");
            if refused {
                assert!(trace.iter().any(|t| t.contains("loop_outcome=Budget")));
                assert_eq!(budget.report().unwrap().refusals, 1);
            }
        }
        assert!(!trace.iter().any(|t| t.contains("strategy=disjoint-star")));
        assert_eq!(
            trace.iter().any(|t| t.contains("strategy=disjoint-loop")),
            proof_seeks.is_some() && !refused,
            "{body}: {trace:?}"
        );
    }
}

fn check(mode: &str) {
    let snap = graph();
    let guarded = matches!(mode, "loop-guards" | "star-loop-guards");
    let active = guarded || mode == "loop";
    for body in [
        "?s :no ?s . ?u :q ?v",
        "?u :q ?v . ?s :no ?s",
        "?s :no ?s . ?x :only ?a . ?x :q ?b",
    ] {
        compare(&snap, body, 0, active.then_some(0));
    }
    // The only supported subject b lies between the two loop keys a and c.
    for body in [
        "?s :p ?s . ?s :only ?w . ?u :k :v",
        "?s :p ?s . ?s :only :v . ?u :k :v",
    ] {
        compare(&snap, body, 0, guarded.then_some(2));
    }
    for (body, n) in [
        // A live diagonal leaves even a disconnected empty star to fallback.
        ("?x :only ?a . ?x :q ?b . ?s :p ?s", 0),
        ("?x :k ?a . ?x :j ?b . ?s :p ?s", 2),
        ("?x :k ?a . ?x :j ?a . ?s :p ?s", 0),
        ("?s :p ?s . ?s :q ?w . ?u :k :v", 4),
        ("?s :p ?s . ?s :q ?w . ?s :q ?w . ?u :k :v", 4),
        ("?s :p ?s . ?s :k ?w . ?s :j ?w", 0),
        ("?s :p ?s . ?s :n 1 . ?s :n ?x", 2),
        ("?s :blank ?s . ?s :out ?z", 1),
        ("?s :p ?s . ?a :k ?x . OPTIONAL { ?s :q ?x }", 4),
        ("?s :q ?w OPTIONAL { ?s :no ?s . ?s :j ?w }", 2),
        ("?s :p ?s . ?s :q ?w FILTER (?w != :w)", 1),
        ("?s :p ?s . ?s :missing ?w", 0),
        ("VALUES ?s { :c :c UNDEF } ?s :p ?s . ?s :q ?w", 6),
        ("?s ?p ?s . ?s :q ?w", 2),
        ("?s :p ?s . ?s :q ?w . ?s :q ?v", 4),
    ] {
        compare(&snap, body, n, None);
    }
}

#[test]
fn original_order_and_duplicate_bindings_survive_every_guard() {
    const CHILD: &str = "TRIPLELIGHT_LOOP_TEST_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        check(&mode);
        return;
    }
    let name = "bgp::product::diagonal::tests::bags::original_order_and_duplicate_bindings_survive_every_guard";
    for mode in [
        "unset",
        "unknown",
        "1",
        "shared",
        "minimal",
        "loop",
        "loop-guards",
        "star-loop-guards",
    ] {
        let mut child = Command::new(std::env::current_exe().unwrap());
        child
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, mode);
        for (key, _) in std::env::vars_os() {
            if key.to_string_lossy().starts_with("TL_") {
                child.env_remove(key);
            }
        }
        if mode != "unset" {
            child.env("TL_CRJ_DISJOINT", mode);
        }
        let result = child.output().unwrap();
        let stdout = String::from_utf8_lossy(&result.stdout);
        assert!(
            result.status.success() && stdout.contains("1 passed"),
            "{mode} {stdout} {}",
            String::from_utf8_lossy(&result.stderr)
        );
    }
}
