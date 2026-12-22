use super::*;
use crate::sparql::{PropertyPathExpression as Path, Query};
use triplelight_rdf::{BlankNode, Variable};

pub(super) fn select(text: &str) -> GraphPattern {
    let Query::Select { pattern, .. } = crate::sparql::parse_query(&query(text), None).unwrap()
    else {
        panic!()
    };
    pattern
}

#[test]
fn oriented_incidence_exhaustion() {
    let x = Variable::new_unchecked("x");
    let y = Variable::new_unchecked("y");
    for width in [1, 2] {
        let vertex = |i| match i {
            0 => TermPattern::NamedNode(NamedNode::new_unchecked("urn:a")),
            1 => TermPattern::BlankNode(BlankNode::new_unchecked("u")),
            2 if width == 1 => TermPattern::BlankNode(BlankNode::new_unchecked("v")),
            2 => TermPattern::Variable(y.clone()),
            _ => TermPattern::Variable(x.clone()),
        };
        for code in 0..4096usize {
            let mut edge = [(0, 0); 3];
            let mut pattern = None;
            for (i, item) in edge.iter_mut().enumerate() {
                let s = code >> (i * 4) & 3;
                let o = code >> (i * 4 + 2) & 3;
                *item = (s.min(o), s.max(o));
                let atom = GraphPattern::Path {
                    subject: vertex(s),
                    path: Path::ZeroOrMore(Box::new(Path::NamedNode(NamedNode::new_unchecked(
                        "urn:p",
                    )))),
                    object: vertex(o),
                };
                pattern = Some(match pattern {
                    None => atom,
                    Some(left) => GraphPattern::Join {
                        left: Box::new(left),
                        right: Box::new(atom),
                    },
                });
            }
            edge.sort_unstable();
            // Check the undirected path independently. The two hidden nodes
            // or the two projected nodes can exchange positions.
            let legal = edge == [(0, 1), (1, 2), (2, 3)]
                || (width == 1 && edge == [(0, 2), (1, 2), (1, 3)])
                || (width == 2 && edge == [(0, 1), (1, 3), (2, 3)]);
            let select = GraphPattern::Project {
                inner: Box::new(pattern.unwrap()),
                variables: if width == 1 {
                    vec![x.clone()]
                } else {
                    vec![x.clone(), y.clone()]
                },
            };
            assert_eq!(Plan::compile(&select).is_some(), legal, "{width} {code}");
        }
    }
}

#[test]
fn preserves_nested_correlation_scope_modifiers_and_aliases() {
    let g = fixture(&[("a", "p", "b"), ("b", "p", "c"), ("a", "q", "d")]);
    for text in [
        "SELECT DISTINCT ?x { ?x :p*/:p*/:p* :a }",
        "SELECT REDUCED ?x { ?x :p*/:p*/:p* :a }",
        "SELECT * { ?x :p*/:p*/:p* :a } ORDER BY ?x",
        "SELECT * { ?x :p*/:p*/:p* :a } LIMIT 1",
        "SELECT * { ?x :p*/:p*/:p* :a } OFFSET 1",
        "SELECT (COUNT(*) AS ?n) { ?x :p*/:p*/:p* :a }",
        "SELECT (?x AS ?alias) { ?x :p*/:p*/:p* :a }",
        "SELECT ?alias { ?x :p*/:p*/:p* :a BIND(?x AS ?alias) }",
        "SELECT * { ?x :p*/:p*/:p* :a OPTIONAL { ?x :q ?o } }",
        "SELECT * { { ?x :p*/:p*/:p* :a } UNION { ?x :q ?y } }",
        "SELECT * { { SELECT ?x { ?x :p*/:p*/:p* :a } } ?x :q ?y }",
        "SELECT * { ?x :p*/:p*/:p* :a FILTER EXISTS { ?x :q ?y } }",
        "SELECT * { ?x :p*/:p*/:p* :a VALUES ?x { :a } }",
        "SELECT ?x { ?x :p*/:p* ?y . ?y :p :a }",
        "SELECT * { ?x :p*/:p* ?y . ?y ?p :a }",
        "SELECT * { ?x :p*/:p*/:p* :a . ?x :q ?x }",
        "SELECT * { ?x :p*/:p*/:p* :a . ?z :q ?y }",
        "SELECT * { ?x :p*/:p*/:p* :a . ?x :q :d }",
        "SELECT * { ?x :p*/:p+/:p* :a }",
        "SELECT * { ?x :p*/(:p|:q)*/:p* :a }",
        "SELECT * { ?x :p/:p/:p :a }",
        "SELECT * { ?x :p*/:p* :a }",
        "SELECT * { ?x :p*/:p*/:p*/:p*/:p*/:p*/:p*/:p*/:p* :a }",
        "SELECT * { :a :p _:u . _:u :p* _:v . _:v :q _:u . _:v :p ?x }",
    ] {
        assert!(Plan::compile(&select(text)).is_none(), "{text}");
        let b = budget(ChainMode::Masked);
        assert_eq!(
            bag(&g, text, Some(&b), false),
            bag(&g, text, None, false),
            "{text}"
        );
        assert!(b.anchored_chain_report().is_none(), "{text}");
    }
    for text in [
        "SELECT * { GRAPH ?g { ?x :p*/:p*/:p* :a } }",
        "SELECT * { GRAPH :g { ?x :p*/:p*/:p* :a } }",
        "SELECT * { ?x :p*/:p*/:p* :a FILTER(RAND()<0.5) }",
    ] {
        assert!(Plan::compile(&select(text)).is_none(), "{text}");
    }
    differential(&g, "SELECT * { :a :p _:u . _:u :p* _:v . _:v :p* ?x }");
}

#[test]
fn only_the_unmodified_default_graph_is_used() {
    struct Catalog(MemSnap);
    impl crate::storage::DatasetView for Catalog {
        fn default_graph(&self) -> &dyn Snapshot {
            &self.0
        }
        fn graph(&self, _: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
            Ok(None)
        }
        fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
            Ok(Vec::new())
        }
    }
    let ds = Catalog(fixture(&[("a", "p", "a")]));
    for (text, n) in [
        (THREE, 1),
        ("SELECT * { GRAPH ?g { ?x :p*/:p*/:p* :a } }", 0),
    ] {
        let b = budget(ChainMode::Weighted);
        let result = crate::query_dataset_with(
            &ds.0,
            &ds,
            &query(text),
            &Options {
                raw_ids: true,
                memory_budget: Some(&b),
                ..Default::default()
            },
        )
        .unwrap();
        let QueryResult::Ids(ids) = result else {
            panic!()
        };
        assert_eq!(ids.len(), n);
        assert!(b.anchored_chain_report().is_none());
    }
}

/// Syntax only. Candidate hashes stay in an optional private file for
/// separate anti-joins with frozen receipts. No data graph is opened.
#[test]
#[ignore = "requires a private pinned WDBENCH query checkout"]
fn anchored_chain_eligibility() {
    use sha2::{Digest, Sha256};
    use std::fs;
    let sha = |text: &str| {
        use std::fmt::Write;
        let mut hash = String::with_capacity(64);
        for octet in Sha256::digest(text.as_bytes()) {
            write!(&mut hash, "{octet:02x}").unwrap();
        }
        hash
    };
    let root = std::path::PathBuf::from(std::env::var_os("WDBENCH").unwrap()).join("Queries");
    let mut all = Vec::new();
    let mut selected = Vec::new();
    let mut groups = [0; 5];
    for (i, name) in ["single_bgps", "multiple_bgps", "opts", "paths", "c2rpqs"]
        .iter()
        .enumerate()
    {
        let input = fs::read_to_string(root.join(format!("{name}.txt"))).unwrap();
        for line in input.lines() {
            let (_, body) = line.split_once(',').unwrap();
            let text = format!("SELECT * WHERE {{ {body} }}");
            let hash = format!("\"{}\"", sha(&text));
            all.push(hash.clone());
            let Ok(Query::Select {
                dataset: None,
                pattern,
                ..
            }) = crate::sparql::parse_query(&text, None)
            else {
                panic!("nonstandard query in pinned corpus")
            };
            if Plan::compile(&pattern).is_some() {
                groups[i] += 1;
                selected.push(hash);
            }
        }
    }
    let roster = |mut hashes: Vec<String>| {
        hashes.sort_unstable();
        format!("[{}]", hashes.join(","))
    };
    assert_eq!(all.len(), 2658);
    assert_eq!(
        sha(&roster(all)),
        "e5e81a9a6b7e052da5051b43686696e93606566f17fae0d4e0d94528e9b6816d"
    );
    let count = selected.len();
    let keys = roster(selected);
    let digest = sha(&keys);
    eprintln!("chain-ast {count} {groups:?} {digest}");
    assert_eq!((count, groups), (37, [0, 0, 0, 4, 33]));
    assert_eq!(
        digest,
        "84b08b547b4510f1ebe2a755f476793d2076f80eee080997fac02f167d0fe09f"
    );
    if let Some(path) = std::env::var_os("WDBENCH_CHAIN_KEYS") {
        use std::io::Write;
        let mut options = fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut out = options.open(path).expect("new private file");
        writeln!(out, "{keys}").unwrap();
    }
}
