//! Bottom-up joins on bags with unbound and conflicting variables.
use triplelight::exec::{QueryResult, query};
use triplelight::storage::MemorySnapshot;
use triplelight_rdf::Term;

type Pair = (Option<String>, Option<String>);

fn evaluate(graph: &MemorySnapshot, query_text: &str) -> Vec<Vec<Option<Term>>> {
    let q = format!("PREFIX : <urn:> {query_text}");
    let QueryResult::Solutions { rows, .. } = query(graph, &q).unwrap() else {
        panic!("expected solutions")
    };
    rows
}

fn check(graph: &MemorySnapshot, pattern: &str, mut expected: Vec<Pair>) {
    let select = format!("SELECT ?x ?y WHERE {{ {pattern} }}");
    let name = |t: &Option<Term>| match t {
        None => None,
        Some(Term::NamedNode(value)) => Some(value.as_str().to_owned()),
        _ => panic!("expected IRI"),
    };
    let mut actual = evaluate(graph, &select)
        .into_iter()
        .map(|row| (name(&row[0]), name(&row[1])))
        .collect::<Vec<_>>();
    actual.sort();
    expected.sort();
    assert_eq!(actual, expected, "{select}");
    let count = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {pattern} }}");
    let result = evaluate(graph, &count);
    assert_eq!(result.len(), 1);
    let Some(Term::Literal(total)) = &result[0][0] else {
        panic!("missing count")
    };
    assert_eq!(total.value(), expected.len().to_string(), "{count}");
}

fn iri(local: &str) -> Option<String> {
    Some(format!("urn:{local}"))
}

#[test]
fn two_optional_levels_have_different_scopes() {
    let graph = MemorySnapshot::from_ntriples(
        &br#"
<urn:a> <urn:r> <urn:c> .
<urn:b> <urn:p> <urn:d> .
<urn:b> <urn:p> <urn:e> .
<urn:e> <urn:q> <urn:d> .
"#[..],
    )
    .unwrap();
    let nested = "?x :r :c OPTIONAL { :b :p ?y OPTIONAL { ?x :q :d } }";
    check(&graph, nested, vec![(iri("a"), None)]);
    let flat = "?x :r :c OPTIONAL { :b :p ?y } OPTIONAL { :b :p ?y . ?x :q :d }";
    check(
        &graph,
        flat,
        vec![(iri("a"), iri("d")), (iri("a"), iri("e"))],
    );
    check(
        &graph,
        "?x :r :c { :b :p ?y OPTIONAL { ?x :q :d } }",
        vec![],
    );
}

#[test]
fn compatible_pairs_match_the_independent_bag_on_every_two_by_two_relation() {
    let keys = ["a", "z"];
    let values = ["d", "e"];
    for mask in 0u32..16 {
        let mut nt = String::new();
        let mut right = Vec::new();
        for (j, y) in values.iter().enumerate() {
            nt += &format!("<urn:b> <urn:p> <urn:{y}> .\n");
            let initial = right.len();
            for (i, x) in keys.iter().enumerate() {
                if mask & (1 << (2 * j + i)) != 0 {
                    nt += &format!("<urn:{x}> <urn:q> <urn:{y}> .\n");
                    right.push((iri(x), iri(y)));
                }
            }
            if initial == right.len() {
                right.push((None, iri(y)));
            }
        }
        let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
        for optional in [false, true] {
            let mut expected = Vec::new();
            for left in [iri("a"), iri("a"), iri("z"), None] {
                let start = expected.len();
                for (x, y) in &right {
                    if left.is_none() || x.is_none() || left == *x {
                        expected.push((left.clone().or_else(|| x.clone()), y.clone()));
                    }
                }
                if optional && start == expected.len() {
                    expected.push((left, None));
                }
            }
            let op = if optional { "OPTIONAL" } else { "" };
            let pattern = format!(
                "VALUES ?x {{ :a :a :z UNDEF }} {op} {{ :b :p ?y OPTIONAL {{ ?x :q ?y }} }}"
            );
            check(&graph, &pattern, expected);
        }
    }
}

#[test]
fn outer_value_does_not_decide_minus_or_make_a_local_variable_mandatory() {
    let graph = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    check(
        &graph,
        "VALUES ?x { :a } { VALUES ?y { :b } MINUS { VALUES ?x { :a } } }",
        vec![(iri("a"), iri("b"))],
    );
    check(
        &graph,
        "VALUES ?x { :a } OPTIONAL {
           VALUES (?x ?y) { (UNDEF :b) (:a :c) }
           OPTIONAL { VALUES ?x { :z } }
        }",
        vec![(iri("a"), iri("c"))],
    );
    check(
        &graph,
        "VALUES ?x { :a } {
           { VALUES ?y { :b } } UNION { VALUES (?x ?y) { (:a :c) } }
           OPTIONAL { VALUES ?x { :z } }
        }",
        vec![(iri("a"), iri("c"))],
    );
}

#[test]
fn a_distinct_subquery_cannot_deduplicate_outer_rows() {
    let graph = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    check(
        &graph,
        "VALUES ?x { :a :a } { SELECT DISTINCT ?y WHERE { VALUES ?y { :b :b } } }",
        vec![(iri("a"), iri("b")); 2],
    );
}
