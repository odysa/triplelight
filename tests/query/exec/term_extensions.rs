//! A bare variable or literal in Extend keeps its RDF term, even when its value is numeric.
use triplelight::exec::{QueryResult, query};
use triplelight::storage::MemorySnapshot;

const DATA: &str = r#"
<urn:s> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:s> <urn:p> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .
"#;
const XSD: &str = "http://www.w3.org/2001/XMLSchema#";

fn sorted_rows(snapshot: &MemorySnapshot, request: &str) -> Vec<Vec<String>> {
    let QueryResult::Solutions { rows, .. } = query(snapshot, request).unwrap() else {
        panic!("expected solutions")
    };
    let mut result: Vec<_> = rows
        .into_iter()
        .map(|row| {
            row.into_iter()
                .map(|t| t.map_or_else(|| "-".into(), |value| value.to_string()))
                .collect()
        })
        .collect();
    result.sort_unstable();
    result
}

fn answers(source: &str) -> Vec<String> {
    let snapshot = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let request = format!("PREFIX xsd: <{XSD}> {source}");
    sorted_rows(&snapshot, &request)
        .into_iter()
        .map(|mut row| {
            assert_eq!(row.len(), 1);
            row.pop().unwrap()
        })
        .collect()
}

fn integer(value: &str) -> String {
    format!(r#""{value}"^^<{XSD}integer>"#)
}

#[test]
fn aliases_and_bind_preserve_both_integer_spellings() {
    for request in [
        "SELECT (?v AS ?a) { <urn:s> <urn:p> ?v }",
        "SELECT ?a { <urn:s> <urn:p> ?v BIND(?v AS ?a) }",
        "SELECT DISTINCT (?v AS ?a) { <urn:s> <urn:p> ?v }",
        "SELECT ?a { <urn:s> <urn:p> ?v } GROUP BY (?v AS ?a)",
        "SELECT (SAMPLE(?v) AS ?a) { <urn:s> <urn:p> ?v } GROUP BY ?v",
    ] {
        assert_eq!(answers(request), [integer("01"), integer("1")], "{request}");
    }
}

#[test]
fn literal_and_variable_aliases_do_not_cast_or_replace_terms() {
    for (lex, ty) in [
        ("+001", "integer"),
        ("15", "unsignedByte"),
        ("-001.200", "decimal"),
        ("+1.0E2", "double"),
        ("01.00", "float"),
        ("invalid", "integer"),
    ] {
        let literal = format!(r#""{lex}"^^<{XSD}{ty}>"#);
        for request in [
            format!("SELECT ({literal} AS ?a) {{}}"),
            format!("SELECT ?a {{ BIND({literal} AS ?a) }}"),
            format!("SELECT (?v AS ?a) {{ VALUES ?v {{ {literal} }} }}"),
        ] {
            assert_eq!(answers(&request), [literal.as_str()], "{request}");
        }
    }
}

#[test]
fn downstream_consumers_observe_term_identity() {
    let body = "<urn:s> <urn:p> ?v BIND(?v AS ?a)";
    let cases = [
        (
            format!("SELECT ?a {{ {body} FILTER(sameTerm(?a, 1)) }}"),
            vec![integer("1")],
        ),
        (
            format!("SELECT ?a {{ {body} FILTER(?a = 1) }}"),
            vec![integer("01"), integer("1")],
        ),
        (
            format!("SELECT (COUNT(DISTINCT ?a) AS ?n) {{ {body} }}"),
            vec![integer("2")],
        ),
        (
            format!("SELECT (COUNT(*) AS ?n) {{ {body} }} GROUP BY ?a"),
            vec![integer("1"); 2],
        ),
    ];
    for (request, expected) in cases {
        assert_eq!(answers(&request), expected, "{request}");
    }
}

#[test]
fn compatibility_and_expression_errors_leave_outer_bindings_intact() {
    for request in [
        "SELECT ?a { VALUES ?a { 1 } { <urn:s> <urn:p> ?v BIND(?v AS ?a) } }",
        "SELECT ?a { VALUES ?a { 1 } { BIND(?missing AS ?a) } }",
        "SELECT ?a { VALUES ?a { 1 } { VALUES ?v { UNDEF } BIND(?v AS ?a) } }",
    ] {
        assert_eq!(answers(request), [integer("1")], "{request}");
    }
    assert_eq!(answers("SELECT (?missing AS ?a) {}"), ["-"]);
    assert!(answers("SELECT (1 AS ?a) { <urn:s> <urn:absent> ?v }").is_empty());
}

#[test]
fn arithmetic_still_returns_computed_numbers() {
    for (expression, expected) in [
        ("?v + 2", integer("3")),
        ("?v * 3", integer("3")),
        ("?v - ?v", integer("0")),
        ("?v / 0", "-".to_owned()),
    ] {
        let request = format!("SELECT ({expression} AS ?a) {{ <urn:s> <urn:p> ?v }}");
        assert_eq!(answers(&request), vec![expected; 2], "{request}");
    }
    let cast = answers("SELECT (xsd:float(?v) AS ?a) { <urn:s> <urn:p> ?v }");
    assert_eq!(cast.len(), 2);
    assert_eq!(cast[0], cast[1]);
    assert!(cast[0].ends_with(&format!("^^<{XSD}float>")));
}

/// The numeric path for BIND / SELECT expressions and HAVING (#121) gives exactly the general evaluator's values:
/// each expression is compared with the same expression wrapped in `COALESCE`, which the numeric path does not
/// compile. Values cover integers, decimals, floats, doubles, zero divisors, non-numeric literals and unbound.
#[test]
fn numeric_extend_and_having_match_the_general_evaluator() {
    let mut nt = String::new();
    let lits = [
        "\"7\"^^<http://www.w3.org/2001/XMLSchema#integer>",
        "\"0\"^^<http://www.w3.org/2001/XMLSchema#integer>",
        "\"-3\"^^<http://www.w3.org/2001/XMLSchema#integer>",
        "\"2.50\"^^<http://www.w3.org/2001/XMLSchema#decimal>",
        "\"1.25E1\"^^<http://www.w3.org/2001/XMLSchema#double>",
        "\"0.1\"^^<http://www.w3.org/2001/XMLSchema#float>",
        "\"9223372036854775807\"^^<http://www.w3.org/2001/XMLSchema#integer>",
        "\"abc\"",
        "\"3\"",
        "\"NaN\"^^<http://www.w3.org/2001/XMLSchema#double>",
    ];
    for (i, a) in lits.iter().enumerate() {
        for (j, b) in lits.iter().enumerate() {
            nt.push_str(&format!("<http://ex/s{i}_{j}> <http://ex/a> {a} .\n<http://ex/s{i}_{j}> <http://ex/b> {b} .\n<http://ex/s{i}_{j}> <http://ex/g> <http://ex/g{} > .\n", (i + j) % 4).replace(" >", ">"));
        }
    }
    nt.push_str(
        "<http://ex/lone> <http://ex/a> \"5\"^^<http://www.w3.org/2001/XMLSchema#integer> .\n",
    );
    let snap = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let rows = |q: &str| sorted_rows(&snap, q);
    let xsd = "PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> ";
    for e in [
        "?a",
        "?b",
        r#""01"^^xsd:byte"#,
        "?a / ?b",
        "xsd:float(?a) / ?b",
        "?a * ?b - 1",
        "xsd:float(?a)",
        "?a + 2.5",
        "(?a - ?b) / 3",
        "xsd:float(?a / ?b)",
    ] {
        let fast = format!(
            "{xsd}SELECT ?s ({e} AS ?r) WHERE {{ ?s <http://ex/a> ?a OPTIONAL {{ ?s <http://ex/b> ?b }} }}"
        );
        let slow = format!(
            "{xsd}SELECT ?s (COALESCE({e}) AS ?r) WHERE {{ ?s <http://ex/a> ?a OPTIONAL {{ ?s <http://ex/b> ?b }} }}"
        );
        assert_eq!(rows(&fast), rows(&slow), "{e}");
    }
    for h in [
        "COUNT(*) > 20",
        "SUM(?a) > 10",
        "xsd:float(COUNT(?b)) / COUNT(*) >= 1",
        "MAX(?a) < 8 && COUNT(*) > 0",
    ] {
        let fast = format!(
            "{xsd}SELECT ?g (COUNT(*) AS ?n) WHERE {{ ?s <http://ex/g> ?g . ?s <http://ex/a> ?a OPTIONAL {{ ?s <http://ex/b> ?b }} }} GROUP BY ?g HAVING ({h})"
        );
        let slow = format!(
            "{xsd}SELECT ?g (COUNT(*) AS ?n) WHERE {{ ?s <http://ex/g> ?g . ?s <http://ex/a> ?a OPTIONAL {{ ?s <http://ex/b> ?b }} }} GROUP BY ?g HAVING (COALESCE({h}))"
        );
        assert_eq!(rows(&fast), rows(&slow), "{h}");
    }
}

#[test]
fn named_blank_nodes_follow_each_solution_occurrence() {
    use super::store;
    let q = r#"
        SELECT (BNODE(?label) AS ?a) (BNODE("same"^^<http://www.w3.org/2001/XMLSchema#string>) AS ?b)
               (BNODE("other") AS ?c) (BNODE() AS ?fresh)
               (BNODE("same"@en) AS ?bad)
        WHERE { VALUES ?label { "same" "same" } }
    "#;
    let QueryResult::Solutions { rows, .. } = query(&store(), q).unwrap() else {
        panic!("expected solution mappings");
    };
    assert_eq!(rows.len(), 2);
    for row in &rows {
        assert!(matches!(row[0], Some(triplelight::rdf::Term::BlankNode(_))));
        assert_eq!(row[0], row[1]);
        assert_ne!(row[0], row[2]);
        assert_ne!(row[0], row[3]);
        assert_eq!(row[4], None);
    }
    assert_ne!(rows[0][0], rows[1][0]);
    assert_ne!(rows[0][3], rows[1][3]);

    let mixed = r#"
        PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
        SELECT (BNODE("same") AS ?a) (xsd:float(?n) / ?d AS ?ratio)
               (BNODE("same") AS ?b)
        WHERE { VALUES (?n ?d) { (9 2) } }
    "#;
    let QueryResult::Solutions { rows, .. } = query(&store(), mixed).unwrap() else {
        panic!("expected a blank node and a float");
    };
    assert_eq!(rows.len(), 1);
    assert!(matches!(
        rows[0][0],
        Some(triplelight::rdf::Term::BlankNode(_))
    ));
    assert_eq!(rows[0][0], rows[0][2]);
    let ratio =
        triplelight::rdf::Literal::new_typed_literal("4.5", triplelight_rdf::vocab::xsd::FLOAT);
    assert_eq!(rows[0][1], Some(ratio.into()));
    assert!(matches!(
        query(
            &store(),
            r#"ASK { FILTER(sameTerm(BNODE("x"), BNODE("x"))) }"#
        )
        .unwrap(),
        QueryResult::Boolean(true)
    ));
}
