//! Process-level opt-in. Keep the switch immutable while queries are in flight.
use std::{process::Command, sync::Arc};
use triplelight::{
    exec::{
        MemoryBudget, Options, QueryErrorKind, QueryResult, plan_trace, query_dataset_with,
        query_with,
    },
    model::{Change, DatasetChange, GraphTarget},
    storage::MemorySnapshot,
    store::Overlay,
};
use triplelight_rdf::{NamedNode, Triple};

const BODY: &str = "?x <urn:p> ?a . ?b <urn:q> ?x . ?z <urn:r> ?v";

fn name(s: &str) -> NamedNode {
    NamedNode::new(format!("urn:{s}")).unwrap()
}

fn triple(s: &str, p: &str, o: &str) -> Triple {
    Triple::new(name(s), name(p), name(o))
}

fn rows(result: QueryResult) -> usize {
    let QueryResult::Solutions { rows, .. } = result else {
        panic!("expected SELECT")
    };
    rows.len()
}

fn randomized_bags(options: &Options<'_>) {
    use std::collections::BTreeMap;
    // Independent construction of the projected bag from the degree of
    // each predicate at a shared endpoint. Every hidden leaf multiplies it.
    let mut seed = 0x6711_5e34_d6b8_83c7_u64;
    for _ in 0..128 {
        let mut graph = Vec::new();
        let mut degrees = [[0; 4]; 4];
        for (i, key) in degrees.iter_mut().enumerate() {
            for (j, predicate) in ["p", "q", "s", "t"].iter().enumerate() {
                seed ^= seed << 13;
                seed ^= seed >> 7;
                seed ^= seed << 17;
                key[j] = seed as usize % 3;
                let center = format!("k{i}");
                for n in 0..key[j] {
                    let leaf = format!("l{n}");
                    graph.push(if j % 2 == 0 {
                        triple(&center, predicate, &leaf)
                    } else {
                        triple(&leaf, predicate, &center)
                    });
                }
            }
        }
        let snapshot = MemorySnapshot::from_triples(graph);
        let query = "SELECT ?x ?y WHERE { ?x <urn:p> ?a . ?y <urn:s> ?c .
                                           ?b <urn:q> ?x . ?d <urn:t> ?y }";
        let QueryResult::Solutions { rows, .. } = query_with(&snapshot, query, options).unwrap()
        else {
            panic!("expected SELECT")
        };
        let mut actual = BTreeMap::new();
        for row in rows {
            let names: Vec<_> = row.into_iter().map(|v| v.unwrap().to_string()).collect();
            *actual.entry(names).or_insert(0) += 1;
        }
        let mut expected = BTreeMap::new();
        for (i, x) in degrees.iter().enumerate() {
            for (j, y) in degrees.iter().enumerate() {
                let n = x[0] * x[1] * y[2] * y[3];
                if n != 0 {
                    expected.insert(vec![format!("<urn:k{i}>"), format!("<urn:k{j}>")], n);
                }
            }
        }
        assert_eq!(actual, expected);
    }
}

#[test]
fn disjoint_star_gate() {
    if std::env::var_os("TL_DISJOINT_CHILD").is_none() {
        for setting in [
            None,
            Some("0"),
            Some("true"),
            Some("1"),
            Some("loop-guards"),
            Some("star-loop-guards"),
            Some("shared"),
            Some("minimal"),
        ] {
            let mut command = Command::new(std::env::current_exe().unwrap());
            command
                .args(["--exact", "disjoint_star::disjoint_star_gate"])
                .env("TL_DISJOINT_CHILD", "1")
                .env_remove("TL_CRJ_DISJOINT");
            if let Some(value) = setting {
                command.env("TL_CRJ_DISJOINT", value);
            }
            assert!(command.status().unwrap().success(), "setting {setting:?}");
        }
        return;
    }
    let enabled = matches!(
        std::env::var("TL_CRJ_DISJOINT").as_deref(),
        Ok("1" | "star-loop-guards")
    );
    let shared = std::env::var("TL_CRJ_DISJOINT").as_deref() == Ok("shared");
    let minimal = std::env::var("TL_CRJ_DISJOINT").as_deref() == Ok("minimal");
    let mut data: Vec<_> = (0..8)
        .flat_map(|i| {
            let n = i.to_string();
            [
                triple("left", "p", &n),
                triple(&n, "q", "right"),
                triple(&n, "r", "tail"),
            ]
        })
        .collect();
    let empty = MemorySnapshot::from_triples(data.clone());
    let sql = format!("SELECT * WHERE {{ {BODY} }}");
    let small = MemoryBudget::new(128);
    let options = Options {
        memory_budget: Some(&small),
        ..Default::default()
    };
    let (result, trace) = plan_trace::capture(|| query_with(&empty, &sql, &options));
    assert!(!trace.iter().any(|s| s.contains("loop_outcome=")));
    assert_eq!(
        trace.iter().any(|s| s.contains("strategy=disjoint-star")),
        enabled
    );
    assert_eq!(
        trace.iter().any(|s| s.contains("strategy=disjoint-shared")),
        shared
    );
    assert_eq!(
        trace
            .iter()
            .any(|s| s.contains("strategy=disjoint-minimal")),
        minimal
    );
    if enabled || shared || minimal {
        assert_eq!(rows(result.unwrap()), 0);
    } else {
        assert_eq!(result.unwrap_err().kind, QueryErrorKind::ResourceLimit);
    }

    // A single extra triple makes the star live. The guard must leave an
    // actual over-budget result and every duplicate of the projection intact.
    data.push(triple("middle", "q", "left"));
    let live = MemorySnapshot::from_triples(data);
    assert_eq!(
        query_with(&live, &sql, &options).unwrap_err().kind,
        QueryErrorKind::ResourceLimit
    );
    let larger = MemoryBudget::new(1 << 20);
    let options = Options {
        memory_budget: Some(&larger),
        ..Default::default()
    };
    let projected = format!("SELECT ?x WHERE {{ {BODY} }}");
    randomized_bags(&options);
    assert_eq!(rows(query_with(&live, &projected, &options).unwrap()), 64);
    let optional = format!("SELECT ?k ?x WHERE {{ VALUES ?k {{ 1 1 2 }} OPTIONAL {{ {BODY} }} }}");
    let QueryResult::Solutions { rows: left, .. } =
        query_with(&empty, &optional, &options).unwrap()
    else {
        panic!("expected SELECT")
    };
    assert_eq!(left.len(), 3);
    assert!(left.iter().all(|r| r[0].is_some() && r[1].is_none()));
    assert_eq!(rows(query_with(&live, &optional, &options).unwrap()), 192);

    // The stored default graph lacks a shared key. A named graph with
    // precisely the same predicates does have one. Check both view forms.
    let mut changes = vec![DatasetChange::Create {
        graph: name("g"),
        silent: false,
    }];
    changes.extend(
        [
            triple("x", "p", "a"),
            triple("b", "q", "x"),
            triple("z", "r", "v"),
        ]
        .map(|t| DatasetChange::Quad(GraphTarget::Named(name("g")), Change::Insert, t)),
    );
    let store = Overlay::from_base(Arc::new(empty))
        .with_dataset_changes(&changes)
        .unwrap()
        .0;
    for graph_query in [
        format!("SELECT * WHERE {{ GRAPH <urn:g> {{ {BODY} }} }}"),
        format!("SELECT * FROM <urn:g> WHERE {{ {BODY} }}"),
    ] {
        assert_eq!(
            rows(query_dataset_with(&store, &store, &graph_query, &options).unwrap()),
            1
        );
    }
    if shared || minimal {
        scoped_rows(
            &options,
            if minimal {
                "strategy=disjoint-minimal"
            } else {
                "strategy=disjoint-shared"
            },
        );
    }
}

fn scoped_rows(options: &Options<'_>, strategy: &str) {
    // Each named graph misses a different spoke. Their set union and the
    // stored default graph are live. The shared independent factor occurs
    // in both named graphs and must appear exactly once in their union.
    let p = triple("x", "p", "a");
    let q = triple("b", "q", "x");
    let r = triple("z", "r", "v");
    let default = MemorySnapshot::from_triples(vec![p.clone(), q.clone(), r.clone()]);
    let mut edits = Vec::new();
    for (key, fact) in [("one", p), ("two", q)] {
        let graph = name(key);
        edits.push(DatasetChange::Create {
            graph: graph.clone(),
            silent: false,
        });
        for t in [fact, r.clone()] {
            edits.push(DatasetChange::Quad(
                GraphTarget::Named(graph.clone()),
                Change::Insert,
                t,
            ));
        }
    }
    let store = Overlay::from_base(Arc::new(default))
        .with_dataset_changes(&edits)
        .unwrap()
        .0;
    let run = |query: &str| query_dataset_with(&store, &store, query, options).unwrap();
    for graph in ["<urn:one>", "<urn:two>", "?g"] {
        let query = format!("SELECT * WHERE {{ GRAPH {graph} {{ {BODY} }} }}");
        let (answer, trace) = plan_trace::capture(|| run(&query));
        assert_eq!(rows(answer), 0);
        assert!(trace.iter().any(|s| s.contains(strategy)), "{trace:?}");
    }
    assert_eq!(
        rows(run(&format!(
            "SELECT * FROM <urn:one> FROM <urn:two> WHERE {{ {BODY} }}"
        ))),
        1
    );
    assert_eq!(rows(run(&format!("SELECT * WHERE {{ {BODY} }}"))), 1);
    let optional = format!(
        "SELECT ?g ?x WHERE {{ VALUES ?g {{ <urn:one> <urn:one> <urn:two> }} OPTIONAL {{ GRAPH ?g {{ {BODY} }} }} }}"
    );
    let QueryResult::Solutions { rows: result, .. } = run(&optional) else {
        panic!("expected SELECT")
    };
    assert_eq!(result.len(), 3);
    assert!(result.iter().all(|r| r[0].is_some() && r[1].is_none()));
    let values = "VALUES ?a { <urn:b> UNDEF <urn:a> <urn:a> }";
    assert_eq!(
        rows(run(&format!("SELECT ?x WHERE {{ {values} {BODY} }}"))),
        3
    );
    assert_eq!(
        rows(run(&format!(
            "SELECT ?x WHERE {{ {values} GRAPH <urn:one> {{ {BODY} }} }}"
        ))),
        0
    );
}
