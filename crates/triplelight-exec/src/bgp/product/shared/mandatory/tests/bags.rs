//! Use a fresh process per control. Besides the ordinary execution, each
//! case has a hand-computed multiset including duplicate and unbound cells.
use crate::{
    MemoryBudget, Options, QueryResult, plan_trace, query_with,
    views::fixture::{MemSnap, iri},
};
use std::process::Command;
use triplelight_rdf::Term;

fn graph() -> MemSnap {
    let triples = [
        ("a", "p", "r"),
        ("b", "p", "s"),
        ("a", "link", "s"),
        ("a", "k", "v"),
        ("s", "j", "w"),
        ("r", "j", "other"),
        ("a", "out", "x"),
        ("a", "out", "y"),
        ("a", "left", "flag"),
        ("b", "left", "flag"),
    ]
    .map(|(s, p, o)| {
        (
            iri(&format!("urn:{s}")),
            iri(&format!("urn:{p}")),
            iri(&format!("urn:{o}")),
        )
    });
    MemSnap::new(&triples)
}

type Cell = Option<String>;

fn bag(rows: &[Vec<Option<Term>>]) -> Vec<Vec<Cell>> {
    let mut values = rows
        .iter()
        .map(|row| {
            row.iter()
                .map(|cell| {
                    cell.as_ref().map(|t| {
                        let Term::NamedNode(n) = t else {
                            panic!("expected an IRI")
                        };
                        n.as_str().to_string()
                    })
                })
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();
    values.sort();
    values
}

fn check_case(snap: &MemSnap, mode: &str, body: &str, known: &[(&str, &str)], proof: Option<bool>) {
    let query = format!("PREFIX : <urn:> SELECT ?x ?z WHERE {{ {body} }}");
    let QueryResult::Solutions { rows: baseline, .. } =
        query_with(snap, &query, &Options::default()).unwrap()
    else {
        unreachable!()
    };
    let value = |v: &str| (!v.is_empty()).then(|| format!("urn:{v}"));
    let mut expected = known
        .iter()
        .map(|&(x, z)| vec![value(x), value(z)])
        .collect::<Vec<_>>();
    expected.sort();
    assert_eq!(bag(&baseline), expected, "{body}");
    for raw_ids in [false, true] {
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let options = Options {
            raw_ids,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (result, trace) = plan_trace::capture(|| query_with(snap, &query, &options).unwrap());
        let result = match result {
            QueryResult::Ids(ids) => ids.decode(snap),
            other => other,
        };
        let QueryResult::Solutions { rows, .. } = result else {
            unreachable!()
        };
        assert_eq!(rows, baseline, "{body} {trace:?}");
        assert_eq!(bag(&rows), expected);
        assert_eq!(budget.used(), 0);
        let probe = trace.iter().any(|line| line.contains("mandatory_outcome="));
        let empty = trace
            .iter()
            .any(|line| line.contains("strategy=disjoint-mandatory "));
        if mode != "mandatory" {
            assert!(!probe && !empty);
        } else if let Some(proved) = proof {
            assert!(probe, "{body} {trace:?}");
            assert_eq!(empty, proved, "{body} {trace:?}");
        }
    }
}

fn exercises(mode: &str) {
    let snap = graph();
    let test = |body: &str, expected: &[(&str, &str)], proof| {
        check_case(&snap, mode, body, expected, proof)
    };
    test("?x :k :v . ?x :p ?z . ?z :j :w", &[], Some(true));
    test("?x :p ?z . ?x :link ?z", &[], Some(true));
    test(
        "?x :p ?z . ?x :k :v . ?z :j :other",
        &[("a", "r")],
        Some(false),
    );
    test(
        "?x :k :v . ?x :link ?z . ?z :j :w",
        &[("a", "s")],
        Some(false),
    );
    test(
        "?x :k :v . ?x :out ?m . ?x :out ?n",
        &[("a", ""); 4],
        Some(false),
    );
    test(
        "?x :k :v . ?x :out ?z . ?x :out ?z",
        &[("a", "x"), ("a", "y")],
        Some(false),
    );
    test(
        "?x :k :v . ?x :out ?z . ?x :out ?z . :a :k :w",
        &[],
        Some(true),
    );
    test(
        "VALUES ?x { :a :a UNDEF } ?x :k :v . ?x :link ?z . ?z :j :w",
        &[("a", "s"); 3],
        None,
    );
    test(
        "?x :left :flag OPTIONAL { ?x :k :v . ?x :p ?z . ?z :j :w }",
        &[("a", ""), ("b", "")],
        None,
    );
    test(
        "?x :left :flag OPTIONAL { ?x :k :v . ?x :p ?z . ?z :j :w OPTIONAL { ?x :out ?m } }",
        &[("a", ""), ("b", "")],
        None,
    );
    test(
        "?x :left :flag OPTIONAL { ?m :left :flag OPTIONAL { ?m :k :v . ?m :p ?z . ?z :j :w } }",
        &[("a", ""), ("b", ""), ("a", ""), ("b", "")],
        None,
    );
    // The inner right operand refers to x from outside the immediate
    // left operand. Its independent solutions only bind x to a.
    test(
        "?x :left :flag OPTIONAL { ?m :left :flag OPTIONAL { ?x :k :v . ?x :link ?z . ?z :j :w } }",
        &[("a", "s"), ("a", "s"), ("b", "")],
        None,
    );
    test(
        "?x :k :v . ?x :p ?z . ?z :j :w OPTIONAL { ?x :out ?m OPTIONAL { ?m :j ?b } }",
        &[],
        Some(true),
    );
}

#[test]
fn independent_nested_rights_preserve_typed_bags_and_order() {
    const CHILD: &str = "TRIPLELIGHT_MANDATORY_TEST_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        exercises(&mode);
        return;
    }
    let test = "bgp::product::shared::mandatory::tests::bags::independent_nested_rights_preserve_typed_bags_and_order";
    for mode in ["unset", "unknown", "minimal", "shared", "mandatory"] {
        let mut child = Command::new(std::env::current_exe().unwrap());
        child
            .args(["--exact", test, "--nocapture"])
            .env(CHILD, mode);
        for (k, _) in std::env::vars_os() {
            if k.to_string_lossy().starts_with("TL_") {
                child.env_remove(k);
            }
        }
        if mode != "unset" {
            child.env("TL_CRJ_DISJOINT", mode);
        }
        let output = child.output().unwrap();
        let out = String::from_utf8_lossy(&output.stdout);
        assert!(
            output.status.success() && out.contains("1 passed"),
            "{mode} {out} {}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
}
