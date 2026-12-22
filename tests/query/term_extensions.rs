//! A bare variable or literal in Extend keeps its RDF term, even when its value is numeric.
use triplelight::exec::{QueryResult, query};
use triplelight::storage::MemorySnapshot;

const DATA: &str = r#"
<urn:s> <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
<urn:s> <urn:p> "1"^^<http://www.w3.org/2001/XMLSchema#integer> .
"#;
const XSD: &str = "http://www.w3.org/2001/XMLSchema#";

fn answers(source: &str) -> Vec<String> {
    let snapshot = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let request = format!("PREFIX xsd: <{XSD}> {source}");
    let QueryResult::Solutions { vars, rows } = query(&snapshot, &request).unwrap() else {
        panic!("expected solutions")
    };
    assert_eq!(vars.len(), 1);
    let mut result: Vec<_> = rows
        .iter()
        .map(|r| {
            r[0].as_ref()
                .map_or_else(|| "-".into(), ToString::to_string)
        })
        .collect();
    result.sort_unstable();
    result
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
