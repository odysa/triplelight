//! Whole query checks against a transitive closure computed without the engine.
use std::fmt::Write;

use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, query_with},
    storage::MemorySnapshot,
};
use triplelight_rdf::Term;

fn solutions(graph: &MemorySnapshot, projection: &str, body: &str) -> Vec<Vec<Option<Term>>> {
    let text = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }}");
    let budget = MemoryBudget::new(1 << 20);
    let options = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let answer = query_with(graph, &text, &options).unwrap();
    assert_eq!(budget.used(), 0);
    let QueryResult::Solutions { rows, .. } = answer else {
        panic!("{text}")
    };
    rows
}

fn cardinality(graph: &MemorySnapshot, body: &str) -> u64 {
    let rows = solutions(graph, "(COUNT(*) AS ?n)", body);
    assert_eq!(rows.len(), 1);
    let Some(Term::Literal(n)) = &rows[0][0] else {
        panic!("{rows:?}")
    };
    n.value().parse().unwrap()
}

#[test]
fn products_agree_with_positive_closure_on_every_three_vertex_graph() {
    // The sets overlap at vertex 1. Its identity must come from a genuine
    // closed walk under plus. Vertex 2 has no source marker.
    let markers = "<urn:0> <urn:s> <urn:k> .\n<urn:1> <urn:s> <urn:k> .\n\
                   <urn:k> <urn:t> <urn:1> .\n<urn:k> <urn:t> <urn:2> .\n";
    for mask in 0..512 {
        let mut input = String::from(markers);
        let mut reach = [[false; 3]; 3];
        for (i, row) in reach.iter_mut().enumerate() {
            for (j, cell) in row.iter_mut().enumerate() {
                if mask & (1 << (3 * i + j)) != 0 {
                    writeln!(input, "<urn:{i}> <urn:p> <urn:{j}> .").unwrap();
                    *cell = true;
                }
            }
        }
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    reach[i][j] |= reach[i][k] && reach[k][j];
                }
            }
        }
        let graph = MemorySnapshot::from_ntriples(input.as_bytes()).unwrap();
        let mut expected = Vec::new();
        for (i, row) in reach.iter().enumerate().take(2) {
            for (j, &yes) in row.iter().enumerate().skip(1) {
                if yes {
                    expected.push(format!("<urn:{i}> <urn:{j}>"));
                }
            }
        }
        let n = expected.len() as u64;
        let direct = "?x :s :k . :k :t ?y . ?x :p+ ?y";
        assert_eq!(cardinality(&graph, direct), n, "direct {mask}");
        assert_eq!(
            cardinality(&graph, ":k :t ?y . ?x :s :k . ?y ^(:p+) ?x"),
            n,
            "inverse {mask}"
        );
        assert_eq!(
            cardinality(&graph, "?x :s :k . :k :t ?y . ?x :p* ?y"),
            n + u64::from(!reach[1][1]),
            "star {mask}"
        );
        let mut actual: Vec<_> = solutions(&graph, "?x ?y", direct)
            .into_iter()
            .map(|r| format!("{} {}", r[0].as_ref().unwrap(), r[1].as_ref().unwrap()))
            .collect();
        actual.sort();
        assert_eq!(actual, expected, "rows {mask}");
    }
}

#[test]
fn repeated_pairs_preserve_solution_multiplicity_and_scope() {
    let graph = MemorySnapshot::from_ntriples(
        &b"\
        <urn:a> <urn:member> <urn:x> .
        <urn:a> <urn:member> <urn:y> .
        <urn:b> <urn:member> <urn:x> .
        <urn:b> <urn:member> <urn:y> .
        <urn:x> <urn:p> <urn:y> .
        <urn:x> <urn:p> <urn:z> .
        <urn:z> <urn:p> <urn:y> .
        <urn:y> <urn:p> <urn:y> ."[..],
    )
    .unwrap();
    let body = "?c :member ?x . ?c :member ?y . ?x :p+ ?y";
    // x-to-y has two witnesses, y-to-y has a loop. Each pair contributes
    // once per center, twice after projecting the center away.
    assert_eq!(cardinality(&graph, body), 4);
    assert_eq!(solutions(&graph, "?x ?y", body).len(), 4);
    assert_eq!(solutions(&graph, "DISTINCT ?x ?y", body).len(), 2);
    let correlated = format!("VALUES ?x {{ :x :x :y }} {body}");
    assert_eq!(cardinality(&graph, &correlated), 6);
    assert_eq!(cardinality(&graph, "?c :member ?x . ?x :p+ ?x"), 2);
    assert_eq!(cardinality(&graph, "?c :member ?x . ?x :absent* ?x"), 4);
    assert_eq!(
        cardinality(&graph, ":a :member ?x . :b :member ?y . ?x :absent+ ?y"),
        0
    );
    assert_eq!(
        cardinality(&graph, ":a :member ?x . :b :member ?y . ?x :absent* ?y"),
        2
    );
}

#[test]
fn endpoint_sets_preserve_whole_solution_bags_and_guard_scope() {
    let mut data = String::new();
    for (i, labels) in [[0, 2], [1, 2], [1, 3], [0, 3]].iter().enumerate() {
        for label in labels {
            writeln!(data, "<urn:s{i}> <urn:label> <urn:v{label}> .").unwrap();
        }
        for j in 0..4 {
            if j != i {
                writeln!(data, "<urn:s{i}> <urn:link> <urn:s{j}> .").unwrap();
            }
        }
        if i != 2 {
            writeln!(data, "<urn:s{i}> <urn:guard> <urn:g> .").unwrap();
        }
    }
    for (a, b) in [(0, 1), (1, 0), (1, 2), (2, 3)] {
        writeln!(data, "<urn:v{a}> <urn:path> <urn:v{b}> .").unwrap();
    }
    let graph = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    for (n, guard) in ["", "?a :guard :g .", "?a :guard :g . ?b :guard :g ."]
        .iter()
        .enumerate()
    {
        for (inverse, zero, closure) in [
            (false, false, "?x :path+ ?y"),
            (true, true, "?y :path* ?x"),
            (false, false, "?y ^(:path+) ?x"),
        ] {
            let body = format!("?a :label ?x . ?b :label ?y . ?a :link ?b . {guard} {closure}");
            let mut expected = Vec::new();
            let sets = [[0, 2], [1, 2], [1, 3], [0, 3]];
            for (a, xs) in sets.iter().enumerate() {
                for (b, ys) in sets.iter().enumerate() {
                    if a == b || n >= 1 && a == 2 || n == 2 && b == 2 {
                        continue;
                    }
                    for &x in xs {
                        for &y in ys {
                            let (s, t) = if inverse { (y, x) } else { (x, y) };
                            if s <= 1 || s == 2 && t == 3 || zero && s == t {
                                expected
                                    .push(format!("<urn:s{a}> <urn:v{x}> <urn:s{b}> <urn:v{y}>"));
                            }
                        }
                    }
                }
            }
            let mut rows = solutions(&graph, "?a ?x ?b ?y", &body)
                .into_iter()
                .map(|row| {
                    row.iter()
                        .map(|v| v.as_ref().unwrap().to_string())
                        .collect::<Vec<_>>()
                        .join(" ")
                })
                .collect::<Vec<_>>();
            rows.sort();
            expected.sort();
            assert_eq!(rows, expected, "{body}");
            assert_eq!(cardinality(&graph, &body), expected.len() as u64);
        }
    }
}
