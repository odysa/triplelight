//! Endpoint scope in a nested nullable path when the tested term is outside nodes(G).
use super::{MemorySnapshot, QueryResult, ask, rows, v};
use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_dataset_with, query_with};

#[test]
fn positive_repetition_has_to_complete_one_body_application() {
    // A sequence with one anchor has a fresh variable-only side. For the
    // initial application of '+' the opposite endpoint is also fresh.
    for anchor in [":missing", ":p"] {
        for path in [
            "(:p*/:q*)+",
            "^((:p*/:q*)+)",
            "(^(:p*/:q*))+",
            "((:p*/:q*)+)+",
            "(:p?/^:q*)+",
            "((:p*/:q*)|:p)+",
            "((:p*|:q?)/(:r*|:q*))+",
        ] {
            for body in [format!("?x {path} {anchor}"), format!("{anchor} {path} ?x")] {
                assert!(
                    rows(&format!("SELECT ?x WHERE {{ {body} }}")).is_empty(),
                    "{body}"
                );
            }
            assert!(
                !ask(&format!("ASK {{ {anchor} {path} {anchor} }}")),
                "{path}"
            );
        }
    }
    for path in [
        "(:p*/:q*)*",
        "(:p*/:q*)?",
        "(:p*)+",
        "(:p?)+",
        "((:p*/:q*)|:p*)+",
        "((:p*/:q*)?)+",
        "((:p*/:q*)+)*",
    ] {
        assert_eq!(
            rows(&format!("SELECT ?x {{ ?x {path} :missing }}")),
            v(&["<missing>"]),
            "{path}"
        );
        assert!(
            ask(&format!("ASK {{ :missing {path} :missing }}")),
            "{path}"
        );
        assert!(
            !ask(&format!("ASK {{ :missing {path} :different }}")),
            "{path}"
        );
    }
}

#[test]
fn an_explicit_pair_can_anchor_both_sides_of_one_sequence() {
    let x = ":missing";
    for (path, one, both) in [
        ("^(:p*/:q*)", 0, 1),
        ("^((:p*|:r?)/(:q*|:z?))", 0, 4),
        ("^(:p*/:q*/:r*)", 0, 0),
        ("(:p*/:q*|:q?|^:q?)", 2, 3),
        ("((:p*|:q*)/(:q*|:z?)|(:r*/:q*)+)", 0, 4),
        ("(:p*|(:r*/:q*)+|:p*)", 2, 2),
    ] {
        let one_term = format!("SELECT * WHERE {{ {x} {path} ?y }}");
        let two_terms = format!("SELECT * WHERE {{ {x} {path} {x} }}");
        assert_eq!(rows(&one_term), vec!["<missing>"; one], "{path}");
        assert_eq!(rows(&two_terms), vec![""; both], "{path}");
        // VALUES constrains a column without making it a second explicit term.
        let bound = format!("SELECT * WHERE {{ VALUES ?y {{ {x} {x} }} {x} {path} ?y }}");
        assert_eq!(rows(&bound), vec!["<missing>"; 2 * one], "{path}");
    }
}

#[test]
fn joins_and_filters_cannot_create_nested_matches() {
    let path = "(:p*/:q*)+";
    for body in [
        format!("VALUES ?x {{ :missing }} ?x {path} :missing"),
        format!(":missing {path} ?x FILTER(?x = :missing)"),
        format!("?x {path} :missing . ?x :p? :missing"),
        format!("?x :p? :missing . ?x {path} :missing"),
        format!("VALUES ?x {{ :missing }} ?x {path} ?y"),
        format!("VALUES (?x ?y) {{ (:missing :missing) }} ?x {path} ?y"),
    ] {
        assert!(
            rows(&format!("SELECT * WHERE {{ {body} }} LIMIT 1")).is_empty(),
            "{body}"
        );
    }
    let optional = "SELECT ?x WHERE { VALUES ?tag { 1 } OPTIONAL { ?x (:p*/:q*)+ :missing } }";
    assert_eq!(rows(optional), v(&["-"]));
    let filter =
        "SELECT ?x WHERE { VALUES ?x { :missing } FILTER NOT EXISTS { ?y (:p*/:q*)+ :missing } }";
    assert_eq!(rows(filter), v(&["<missing>"]));
}

#[test]
fn the_active_graph_decides_which_terms_are_nodes() {
    use triplelight::model::{Change, DatasetChange, GraphTarget};
    use triplelight::store::Overlay;
    use triplelight_rdf::{NamedNode, Triple};

    let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
    let base = MemorySnapshot::from_triples([Triple::new(iri("a"), iri("p"), iri("b"))]);
    let old = Overlay::from_base(std::sync::Arc::new(base));
    let (ds, _) = old
        .with_dataset_changes(&[DatasetChange::Quad(
            GraphTarget::Named(iri("g")),
            Change::Insert,
            Triple::new(iri("p"), iri("label"), iri("only-object")),
        )])
        .unwrap();
    let evaluate = |from, node| {
        let q =
            format!("PREFIX : <urn:> SELECT ?x {from} WHERE {{ ?x (:none*/:other?)+ :{node} }}");
        let QueryResult::Solutions { rows, .. } =
            query_dataset_with(&ds, &ds, &q, &Options::default()).unwrap()
        else {
            panic!("SELECT")
        };
        rows.len()
    };
    assert_eq!(evaluate("", "p"), 0);
    assert_eq!(evaluate("FROM :g", "p"), 1);
    assert_eq!(evaluate("FROM :g", "only-object"), 1);
    assert_eq!(evaluate("FROM :g", "label"), 0);
    assert_eq!(evaluate("", "a"), 1);
    assert_eq!(evaluate("FROM NAMED :g", "a"), 0);
}

#[test]
fn surviving_external_copies_obey_the_output_budget() {
    let db = MemorySnapshot::from_ntriples(super::DATA.as_bytes()).unwrap();
    let path = std::iter::repeat_n(":r*", 64).collect::<Vec<_>>().join("|");
    let q = format!("PREFIX : <http://ex/> SELECT ?x WHERE {{ ?x ((:p*/:q*)+|{path}) :missing }}");
    let run = |cap| {
        let budget = MemoryBudget::new(cap);
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let result = query_with(&db, &q, &opts);
        assert_eq!(budget.used(), 0);
        result
    };
    let QueryResult::Solutions { rows, .. } = run(1 << 20).unwrap() else {
        panic!("SELECT")
    };
    assert_eq!(rows.len(), 64);
    assert_eq!(run(512).unwrap_err().kind, QueryErrorKind::ResourceLimit);
}
