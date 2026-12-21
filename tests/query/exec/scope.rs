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

/// SPARQL evaluates groups bottom-up: a FILTER or BIND inside a group must not see variables bound only outside it
/// (W3C bind07, bind10). Sideways passing is kept only where it cannot change the answer.
#[test]
fn group_scoping_is_bottom_up() {
    let xi = "<http://www.w3.org/2001/XMLSchema#integer>";
    let data = format!("<urn:s1> <urn:p> \"1\"^^{xi} .\n<urn:s4> <urn:p> \"4\"^^{xi} .\n");
    let s = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let rows = |q: &str| -> Vec<String> {
        match query(&s, q).unwrap() {
            QueryResult::Solutions { rows, .. } => {
                let mut v: Vec<String> = rows.into_iter().map(|r| format!("{r:?}")).collect();
                v.sort();
                v
            }
            r => panic!("{r:?}"),
        }
    };
    // bind07: ?o is not in scope inside the UNION branches, so ?z is unbound in all 4 rows.
    let r = rows("SELECT ?s ?o ?z { ?s ?p ?o . { BIND(?o+1 AS ?z) } UNION { BIND(?o+2 AS ?z) } }");
    assert_eq!(r.len(), 4);
    assert!(
        r.iter().all(|x| !x.contains("\"2\"")
            && !x.contains("\"3\"")
            && !x.contains("\"5\"")
            && !x.contains("\"6\"")),
        "{r:?}"
    );
    // bind10: ?z is not in scope in the inner FILTER, so it filters everything out.
    assert!(
        rows("SELECT ?s ?v ?z { BIND(4 AS ?z) { ?s <urn:p> ?v . FILTER(?v = ?z) } }").is_empty()
    );
    // The same filter at the outer level does see ?z.
    assert_eq!(
        rows("SELECT ?s ?v ?z { BIND(4 AS ?z) ?s <urn:p> ?v . FILTER(?v = ?z) }").len(),
        1
    );
    // OPTIONAL { P FILTER(F) } is LeftJoin(L, P, F): F sees the merged solution, so ?v > 2 matches s4 only.
    let c = rows(
        "SELECT (COUNT(?x) AS ?c) { ?s <urn:p> ?v OPTIONAL { ?s <urn:p> ?x FILTER(?v > 2) } }",
    );
    assert!(c[0].contains("\"1\""), "{c:?}");
    // A FILTER one group deeper is not the LeftJoin condition: there ?v is out of scope, so nothing matches.
    let c = rows(
        "SELECT (COUNT(?x) AS ?c) { ?s <urn:p> ?v OPTIONAL { { ?s <urn:p> ?x FILTER(?v > 2) } } }",
    );
    assert!(c[0].contains("\"0\""), "{c:?}");
}

/// A VALUES variable whose value is UNDEF is not bound: an outer binding of the same name must not leak into an inner
/// BIND (a review counterexample to the first scoping fix; agrees with Jena).
#[test]
fn values_undef_does_not_leak_outer_binding() {
    let s = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let rows = |q: &str| -> Vec<String> {
        match query(&s, q).unwrap() {
            QueryResult::Solutions { rows, .. } => {
                rows.into_iter().map(|r| format!("{r:?}")).collect()
            }
            r => panic!("{r:?}"),
        }
    };
    let r = rows("SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?x { UNDEF } BIND(?x AS ?y) } }");
    assert_eq!(r.len(), 1);
    assert_eq!(r[0].matches("Some(").count(), 1, "y must be unbound: {r:?}");
    // Control: an inner bound value is visible to BIND.
    let r = rows("SELECT ?x ?y WHERE { VALUES ?x { 1 } { VALUES ?x { 1 } BIND(?x AS ?y) } }");
    assert_eq!(r[0].matches("Some(").count(), 2, "{r:?}");
}

/// An inner group's BIND produces its own solution, which is then joined with the outer one: `{ BIND(2 AS ?x) }`
/// is incompatible with an outer x=1 (no rows), compatible with x=2, and an erroring BIND leaves the outer value.
#[test]
fn inner_bind_joins_with_outer_binding() {
    let s = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    let n = |q: &str| match query(&s, q).unwrap() {
        QueryResult::Solutions { rows, .. } => rows.len(),
        r => panic!("{r:?}"),
    };
    assert_eq!(n("SELECT ?x WHERE { VALUES ?x {1} { BIND(2 AS ?x) } }"), 0);
    assert_eq!(n("SELECT ?x WHERE { VALUES ?x {2} { BIND(2 AS ?x) } }"), 1);
    assert_eq!(
        n("SELECT ?x WHERE { VALUES ?x {1} { BIND(1/0 AS ?x) } }"),
        1
    );
}

/// A nested group is evaluated independently. An Extend there generates
/// one term per *inner* row, even when several outer rows use that term.
#[test]
fn an_outer_join_does_not_repeat_a_fresh_term_expression() {
    let graph = MemorySnapshot::from_ntriples(&b""[..]).unwrap();
    for fun in [
        "UUID()",
        "STRUUID()",
        "BNODE()",
        "BNODE('key')",
        "STR(UUID())",
    ] {
        for outer in [":a :a", ":a :b"] {
            for join in ["", "OPTIONAL"] {
                for nested in [
                    format!("BIND({fun} AS ?u)"),
                    format!("SELECT ?u WHERE {{ BIND({fun} AS ?u) }}"),
                    format!("SELECT ({fun} AS ?u) WHERE {{}}"),
                ] {
                    let q = format!(
                        "SELECT ?u WHERE {{ VALUES ?x {{ {outer} }} {join} {{ {nested} }} }}"
                    );
                    let rows = evaluate(&graph, &q);
                    assert_eq!(rows.len(), 2, "{q}");
                    assert!(rows[0][0].is_some(), "{q}");
                    assert_eq!(rows[0], rows[1], "{q}");
                }
            }
        }
        // Moving BIND up to the outer group changes the invocation domain.
        // The fresh expressions are now evaluated on two distinct solutions.
        let q = format!("SELECT ?u {{ VALUES ?x {{ :a :b }} BIND({fun} AS ?u) }}");
        let rows = evaluate(&graph, &q);
        assert_eq!(rows.len(), 2, "{q}");
        assert!(rows.iter().all(|row| row[0].is_some()), "{q}");
        assert_ne!(rows[0], rows[1], "{q}");
    }
}
