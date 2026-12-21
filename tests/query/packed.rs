//! Whole-query bag checks over retained and derived disk permutations.
use std::fmt::Write;
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, query_with},
    storage::{DiskSnapshot, MemorySnapshot, Snapshot, write_disk_snapshot},
};
use triplelight_rdf::Term;

fn rows(graph: &impl Snapshot, query: &str) -> Vec<Vec<Option<Term>>> {
    let text = format!("PREFIX : <urn:> SELECT {query}");
    let budget = MemoryBudget::new(32 << 20);
    let options = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let QueryResult::Solutions { rows, .. } = query_with(graph, &text, &options).unwrap() else {
        panic!("{text}")
    };
    assert_eq!(budget.used(), 0);
    rows
}

#[test]
fn unary_intersection_preserves_witnesses_slices_and_typed_values() {
    const N: usize = 3073;
    let mut nt = String::new();
    for i in 0..N {
        let x = format!("<urn:x{i:04}>");
        writeln!(nt, "<urn:root> <urn:all> {x} .").unwrap();
        writeln!(nt, "{x} <urn:leaf> \"a\"@en .").unwrap();
        if i % 2 == 0 {
            writeln!(nt, "{x} <urn:two> <urn:yes> .").unwrap();
        }
        if i % 3 == 0 {
            writeln!(nt, "{x} <urn:three> <urn:yes> .").unwrap();
        }
        if i % 4 == 0 {
            writeln!(nt, "{x} <urn:leaf> \"b\"@fr .").unwrap();
        }
    }
    let memory = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let dir = std::env::temp_dir().join(format!("rdf-packed-bags-{}", std::process::id()));
    write_disk_snapshot(&dir, &memory).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    let patterns = "?x :two :yes . ?x :three :yes . :root :all ?x";
    let n = N.div_ceil(6);
    let twice = N.div_ceil(12);
    for (body, expected) in [
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y }}"),
            n + twice,
        ),
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y . ?x :leaf [] }}"),
            n + 3 * twice,
        ),
        (
            format!("?x WHERE {{ {patterns} . ?x :leaf ?hidden . ?x :two :yes }}"),
            n + twice,
        ),
        (
            format!("DISTINCT ?x WHERE {{ {patterns} . ?x :leaf ?hidden }}"),
            n,
        ),
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y }} ORDER BY ?x ?y OFFSET 11 LIMIT 37"),
            37,
        ),
    ] {
        let mut want = rows(&memory, &body);
        let mut got = rows(&disk, &body);
        assert_eq!(want.len(), expected);
        if !body.contains("ORDER BY") {
            let key = |row: &Vec<Option<Term>>| {
                row.iter()
                    .map(|v| v.as_ref().unwrap().to_string())
                    .collect::<Vec<_>>()
            };
            want.sort_by_cached_key(key);
            got.sort_by_cached_key(key);
        }
        assert_eq!(got, want, "{body}");
    }
    for (body, count) in [
        (patterns.to_string(), n),
        (format!("{patterns} . ?x :leaf []"), n + twice),
    ] {
        let query = format!("(COUNT(*) AS ?n) WHERE {{ {body} }}");
        assert_eq!(
            rows(&disk, &query),
            vec![vec![Some(Term::from(triplelight_rdf::Literal::from(
                count as i64
            )))]]
        );
    }
    drop(disk);
    std::fs::remove_dir_all(dir).unwrap();
}
