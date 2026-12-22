//! SPARQL 1.1 substitutes the surrounding solution into EXISTS. The
//! pinned 1.2 draft joins a context solution with the variable pattern.
use super::{ask, rows, v};

const SUBSTITUTE: bool = !cfg!(feature = "rdf-12");

#[test]
fn correlation_and_ordinary_joins_have_different_scope_in_11() {
    for anchor in [":gone", ":p", "\"not present\""] {
        for body in [
            "?x :p* ?y",
            "?y :p? ?x",
            "?x (:p*)+ ?y",
            "?x :p* ?x",
            "?x ^(:p*/:q*) ?x",
            "?x :p*/:q* ?x",
        ] {
            let supply = format!("VALUES ?x {{ {anchor} }}");
            assert!(!ask(&format!("ASK {{ {supply} {body} }}")), "{body}");
            for (op, want) in [("EXISTS", SUBSTITUTE), ("NOT EXISTS", !SUBSTITUTE)] {
                let q = format!("ASK {{ {supply} FILTER {op} {{ {body} }} }}");
                assert_eq!(ask(&q), want, "{q}");
            }
        }
    }
    for fixed in [":missing", ":p"] {
        let both =
            format!("ASK {{ VALUES ?x {{ {fixed} }} FILTER EXISTS {{ ?x ^(:p*/:q*) {fixed} }} }}");
        assert_eq!(ask(&both), SUBSTITUTE);
    }
    assert!(ask("ASK { VALUES ?x { :a } FILTER EXISTS { ?x :p+ ?y } }"));
    assert!(!ask(
        "ASK { VALUES ?x { :gone } FILTER EXISTS { ?x :p+ ?y } }"
    ));
    assert_eq!(
        ask("ASK { BIND(BNODE() AS ?x) FILTER EXISTS { ?x :p* ?x } }"),
        SUBSTITUTE
    );
}

#[test]
fn new_bindings_are_local_until_the_next_exists() {
    for bind in ["VALUES ?x { :gone }", "BIND(:gone AS ?x)"] {
        assert!(!ask(&format!(
            "ASK {{ FILTER EXISTS {{ {bind} ?x :p* ?y }} }}"
        )));
        let nested = format!("ASK {{ FILTER EXISTS {{ {bind} FILTER EXISTS {{ ?x :p* ?y }} }} }}");
        assert_eq!(ask(&nested), SUBSTITUTE);
    }
    let outer = "ASK { VALUES ?x { :gone } FILTER EXISTS { FILTER EXISTS { ?x :p* ?y } } }";
    assert_eq!(ask(outer), SUBSTITUTE);
    let unset = "ASK { VALUES ?x { UNDEF } FILTER EXISTS { ?x :p* :gone } }";
    assert!(ask(unset));
    // Enter a nested scope and then use the original substitution again.
    let again = "ASK { VALUES ?x { :gone } FILTER EXISTS {
        { VALUES ?tag { :a } FILTER EXISTS { ?tag :p+ ?b } } ?x :p* ?y
    } }";
    assert_eq!(ask(again), SUBSTITUTE);
}

#[test]
fn a_subquery_can_shadow_the_correlated_name() {
    let q = "ASK { VALUES ?x { :gone } FILTER EXISTS {
        { SELECT ?tag WHERE { VALUES ?tag { 1 } VALUES ?x { :gone } ?x :p* ?y } }
    } }";
    assert!(!ask(q));
    let q = "ASK { VALUES ?x { :gone } FILTER EXISTS {
        { SELECT ?tag WHERE { VALUES ?tag { 1 } VALUES ?x { :a } ?x :p+ ?y } }
    } }";
    assert!(ask(q));
    let q = "ASK { VALUES ?x { :gone } FILTER EXISTS {
        { SELECT ?tag WHERE { VALUES ?tag { 1 } VALUES ?x { :gone } FILTER EXISTS { ?x :p* ?y } } }
    } }";
    assert_eq!(ask(q), SUBSTITUTE);
}

#[test]
fn memoized_outcomes_and_siblings_retain_the_binding_domain() {
    let q = "SELECT ?x WHERE {
        VALUES ?x { :gone :a :gone :p }
        FILTER EXISTS { ?x :p* ?y }
    }";
    let expected = if SUBSTITUTE {
        v(&["<a>", "<gone>", "<gone>", "<p>"])
    } else {
        v(&["<a>"])
    };
    assert_eq!(rows(q), expected);
    let q =
        "ASK { VALUES ?x { :gone } FILTER EXISTS { ?x :p* ?y } FILTER NOT EXISTS { ?x :p* ?y } }";
    assert!(!ask(q));
}

#[test]
fn scalar_and_all_representative_widths_agree() {
    let terms = ":gone :p :a :gone ".repeat(20);
    for path in ["?x :p* ?x", "?x :p* ?y", "?x :p* ?y . ?z :p :b"] {
        for filter in [
            format!("FILTER EXISTS {{ {path} }}"),
            format!("FILTER (EXISTS {{ {path} }} = true)"),
        ] {
            let q = format!("SELECT ?x WHERE {{ VALUES ?x {{ {terms} }} {filter} }}");
            let answers = rows(&q);
            for (value, n) in [("<a>", 20), ("<gone>", 40), ("<p>", 20)] {
                let expected = if value == "<a>" || SUBSTITUTE { n } else { 0 };
                assert_eq!(
                    answers.iter().filter(|x| *x == value).count(),
                    expected,
                    "{filter}"
                );
            }
            assert_eq!(answers.len(), if SUBSTITUTE { 80 } else { 20 });
        }
    }
}
