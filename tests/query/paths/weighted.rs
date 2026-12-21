//! Run each physical policy in a fresh process. Answer equality alone
//! cannot distinguish an active optimization from a silent fallback.
use std::{env, fs, path::Path, process::Command};
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, query_with},
    storage::MemorySnapshot,
};
use triplelight_rdf::{Literal, Term, vocab::xsd};

const GRAPH: &[u8] = include_bytes!("../../../docs/vldb/example/graph.nt");
const QUERY: &str = include_str!("../../../docs/vldb/example/weighted.rq");

fn count(graph: &MemorySnapshot, query: &str, expected: u64) {
    let term: Term = Literal::new_typed_literal(expected.to_string(), xsd::INTEGER).into();
    for raw_ids in [false, true] {
        let budget = MemoryBudget::new(1 << 20);
        let options = Options {
            memory_budget: Some(&budget),
            raw_ids,
            ..Default::default()
        };
        let result = match query_with(graph, query, &options).unwrap() {
            QueryResult::Ids(ids) => ids.decode(graph),
            other => other,
        };
        let QueryResult::Solutions { rows, .. } = result else {
            panic!("{query}")
        };
        assert_eq!(
            rows,
            vec![vec![Some(term.clone())]],
            "{query} ids={raw_ids}"
        );
        assert_eq!(budget.used(), 0);
    }
}

fn arm(log: &Path, sweep: &str) {
    let graph = MemorySnapshot::from_ntriples(GRAPH).unwrap();
    count(&graph, QUERY, 11);
    count(
        &graph,
        &QUERY.replace("?s <urn:edge>+ ?t", "?t ^(<urn:edge>+) ?s"),
        11,
    );
    let records = || {
        fs::read_to_string(log)
            .unwrap_or_default()
            .lines()
            .filter(|s| s.contains(r#""shape":"rectangle""#))
            .map(str::to_owned)
            .collect::<Vec<_>>()
    };
    let accepted = records();
    if matches!(sweep, "auto" | "row" | "column") {
        assert_eq!(accepted.len(), 4, "{accepted:?}");
        for line in &accepted {
            assert!(line.contains(r#""outcome":"Accepted""#), "{line}");
            assert!(line.contains(r#""inputs":[2, 2]"#), "{line}");
            if sweep == "row" {
                assert!(line.contains("RowFirst"))
            }
            if sweep == "column" {
                assert!(line.contains("ColumnFirst"))
            }
        }
    } else {
        assert!(accepted.is_empty(), "{accepted:?}");
    }
    // These changes respectively invalidate independence, positive length,
    // the global bag-count algebra and a single-link closure.
    count(&graph, &QUERY.replace("?r .", "?l ."), 0);
    count(&graph, &QUERY.replace("edge>+", "edge>*"), 11);
    count(&graph, &QUERY.replace("COUNT(*)", "COUNT(DISTINCT ?s)"), 2);
    count(
        &graph,
        &QUERY.replace("<urn:edge>+", "<urn:edge>/<urn:edge>"),
        17,
    );
    assert_eq!(records(), accepted);
}

#[test]
fn weighted_reachability_counts_preserve_rdf_bags_and_dispatch() {
    if let Ok(sweep) = env::var("TL_TEST_WEIGHTED_PATH") {
        arm(Path::new(&env::var_os("TL_REPR_LOG").unwrap()), &sweep);
        return;
    }
    let test = std::thread::current().name().unwrap().to_owned();
    let root = env::temp_dir().join(format!("tl-weighted-path-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    for (mode, policy, sweep) in [
        ("paired", "matching", "off"),
        ("paired", "matching", "invalid"),
        ("paired", "matching", "row"),
        ("paired", "two_matched", "column"),
        ("paired", "retire", "auto"),
        ("paired", "two", "row"),
        ("paired", "hub", "column"),
        ("paired", "cells", "auto"),
        ("forward", "cells", "row"),
        ("reverse", "cells", "column"),
        ("heuristic", "cells", "row"),
        ("independent", "cells", "row"),
        ("meeting", "cells", "row"),
    ] {
        let mut command = Command::new(env::current_exe().unwrap());
        for (name, _) in env::vars_os() {
            if name.to_string_lossy().starts_with("TL_") {
                command.env_remove(name);
            }
        }
        if policy == "two" {
            command
                .env("TL_CRJ_STRIP", "2")
                .env("TL_CRJ_STRIP_RETIRE", "1");
        }
        let output = command
            .args(["--exact", &test, "--nocapture"])
            .env("TL_TEST_WEIGHTED_PATH", sweep)
            .env("TL_CRJ", mode)
            .env("TL_CRJ_FACTOR", policy)
            .env("TL_CRJ_SWEEP", sweep)
            .env(
                "TL_REPR_LOG",
                root.join(format!("{mode}-{policy}-{sweep}.jsonl")),
            )
            .output()
            .unwrap();
        assert!(
            output.status.success() && String::from_utf8_lossy(&output.stdout).contains("1 passed"),
            "{mode} {policy} {sweep}\n{}\n{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        );
    }
    fs::remove_dir_all(&root).unwrap();
}
