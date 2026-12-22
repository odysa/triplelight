//! Run each physical policy in a fresh process. Answer equality alone
//! cannot distinguish an active optimization from a silent fallback.
mod parking;

use std::{env, fs, path::Path, process::Command};
use triplelight::{
    exec::{MemoryBudget, Options, QueryResult, query_with},
    storage::MemorySnapshot,
};
use triplelight_rdf::{Literal, Term, vocab::xsd};

const GRAPH: &[u8] = include_bytes!("../../../docs/vldb/example/graph.nt");
const QUERY: &str = include_str!("../../../docs/vldb/example/weighted.rq");

// Distinct endpoint keys (a,b) and (a,d) have masses (2,1) and
// (1,2). Their overlap contributes exactly two zero-length witnesses.
const OVERLAP: &[u8] = br#"<urn:a> <urn:k> <urn:A> .
<urn:a> <urn:k> <urn:B> .
<urn:a> <urn:owner> <urn:o2> .
<urn:a> <urn:owner> <urn:o1> .
<urn:a> <urn:q> <urn:yes> .
<urn:a> <urn:allow> <urn:z1> .
<urn:a> <urn:tag> <urn:v1> .
<urn:a> <urn:tag> <urn:v2> .
<urn:a> <urn:also> <urn:o2> .
<urn:a> <urn:name> "word"@en .
<urn:a> <urn:edge> <urn:c> .
<urn:a> <urn:edge> <urn:d> .
<urn:o2> <urn:rel> <urn:z1> .
<urn:o2> <urn:rel> <urn:z3> .
<urn:b> <urn:k> <urn:A> .
<urn:b> <urn:owner> <urn:o2> .
<urn:b> <urn:q> <urn:yes> .
<urn:b> <urn:allow> <urn:z2> .
<urn:b> <urn:other> <urn:w1> .
<urn:b> <urn:other> <urn:w2> .
<urn:b> <urn:also> <urn:o2> .
<urn:b> <urn:edge> <urn:a> .
<urn:c> <urn:k> <urn:A> .
<urn:c> <urn:owner> <urn:o2> .
<urn:c> <urn:also> <urn:o2> .
<urn:c> <urn:edge> <urn:d> .
<urn:d> <urn:k> <urn:B> .
<urn:d> <urn:name> "word"@en .
<urn:d> <urn:name> "word"@de .
<urn:d> <urn:edge> <urn:c> .
<urn:o1> <urn:rel> <urn:z1> .
"#;

fn overlap(path: &str) -> String {
    format!(
        "SELECT (COUNT(*) AS ?count) WHERE {{ \
       ?s <urn:k> <urn:A> . ?s <urn:q> <urn:yes> . ?s <urn:owner> ?u . \
       ?t <urn:k> <urn:B> . ?t <urn:name> ?v . ?s {path} ?t . }}"
    )
}

fn receipts(log: &Path, key: &str) -> Vec<String> {
    fs::read_to_string(log)
        .unwrap_or_default()
        .lines()
        .filter(|s| s.contains(key))
        .map(str::to_owned)
        .collect()
}

fn product_examples(log: &Path, sweep: &str, mode: &str) {
    let dispatch = log.with_extension("dispatch");
    let contact = mode == "meeting";
    let tag = if contact {
        r#""contact""#
    } else {
        r#""rectangle_cover""#
    };
    let planned = || receipts(&dispatch, tag);
    let representation = || receipts(log, r#""shape":"rectangle""#);
    let tie = mode == "cover-reverse";
    let column = sweep == "column";
    let check = |lines: &[String], start: usize, roots: [usize; 2], reverse: bool| {
        for line in &lines[start..] {
            let selected = if reverse { "reverse" } else { "forward" };
            let size = roots[0].min(roots[1]);
            if contact {
                let transposed = roots[0] < roots[1];
                for key in [
                    format!(r#""contact_matched":{size},"#),
                    format!(r#""contact_transposed":{transposed},"#),
                    r#""fallback":false"#.to_owned(),
                ] {
                    assert!(line.contains(&key), "missing {key} in {line}");
                }
                continue;
            }
            let opened = if reverse { [0, size] } else { [size, 0] };
            for tag in [
                format!(r#""rectangle_cover":"{selected}""#),
                format!(
                    r#""sources":{},"targets":{},"pairs":{},"#,
                    roots[0],
                    roots[1],
                    roots[0] * roots[1]
                ),
                format!(r#""matched_pairs":{size},"matching_probes":0,"matching_passes":0,"#),
                format!(
                    r#""opened_forward":{},"opened_reverse":{},"#,
                    opened[0], opened[1]
                ),
                r#""fallback":false"#.to_owned(),
            ] {
                assert!(line.contains(&tag), "missing {tag} in {line}");
            }
        }
    };
    let first = planned();
    assert_eq!(first.len(), 4, "{first:?}");
    check(&first, 0, [2, 2], tie);
    for (i, line) in first.iter().enumerate() {
        let inverse = column ^ (i >= 2);
        assert!(line.contains(&format!(r#""inverse":{inverse},"#)), "{line}");
    }
    for (extra, expect, mut roots) in [
        ("<urn:s3> <urn:b> <urn:B> .\n", 14, [3, 2]),
        (
            "<urn:t3> <urn:d> <urn:D> .\n<urn:t3> <urn:right> <urn:r1> .\n",
            11,
            [2, 3],
        ),
    ] {
        let mut data = GRAPH.to_vec();
        data.push(b'\n');
        data.extend_from_slice(extra.as_bytes());
        let graph = MemorySnapshot::from_ntriples(data.as_slice()).unwrap();
        let start = planned().len();
        count(&graph, QUERY, expect);
        if column {
            roots.swap(0, 1)
        }
        let lines = planned();
        assert_eq!(lines.len(), start + 2);
        check(&lines, start, roots, roots[1] < roots[0]);
    }
    let graph = MemorySnapshot::from_ntriples(OVERLAP).unwrap();
    let start = planned().len();
    count(&graph, &overlap("<urn:edge>+"), 7);
    count(&graph, &overlap("^(<urn:edge>+)"), 0);
    let lines = planned();
    assert_eq!(lines.len(), start + 4);
    check(&lines, start, [2, 2], tie);
    let accepted = representation();
    assert_eq!(accepted.len(), lines.len());
    assert!(
        accepted
            .iter()
            .all(|s| s.contains(r#""outcome":"Accepted""#))
    );
    count(&graph, &overlap("<urn:edge>*"), 9);
    count(&graph, &overlap("^(<urn:edge>*)"), 2);
    assert_eq!(planned(), lines);
    assert_eq!(representation(), accepted);
    if contact {
        // The original example has one live negative. The all-positive
        // hub instead closes six distinct demands without a pair scan.
        assert!(first.iter().all(|s| s.contains(r#""contact":"meeting""#)));
        let mut data = std::str::from_utf8(GRAPH)
            .unwrap()
            .split("<urn:s1> <urn:edge>")
            .next()
            .unwrap()
            .to_owned();
        data.push_str("<urn:s3> <urn:b> <urn:B> .\n");
        for s in ["s1", "s2", "s3"] {
            data.push_str(&format!("<urn:{s}> <urn:edge> <urn:h> .\n"));
        }
        for t in ["t1", "t2"] {
            data.push_str(&format!("<urn:h> <urn:edge> <urn:{t}> .\n"));
        }
        let hub = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
        count(&hub, QUERY, 16);
        let all = planned();
        assert_eq!(all.len(), lines.len() + 2);
        for line in &all[lines.len()..] {
            for key in [
                r#""contact":"certified""#,
                r#""contact_reserved":1,"#,
                r#""contact_bulk":6"#,
                r#""pairs":0,"#,
                r#""events":5,"#,
            ] {
                assert!(line.contains(key), "missing {key} in {line}");
            }
        }
    }
}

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
    if sweep == "row-twin" {
        parking::paired_deadlines(log);
        return;
    }
    if sweep == "row-park" {
        parking::shared_deadline(log);
        return;
    }
    let graph = MemorySnapshot::from_ntriples(GRAPH).unwrap();
    count(&graph, QUERY, 11);
    count(
        &graph,
        &QUERY.replace("?s <urn:edge>+ ?t", "?t ^(<urn:edge>+) ?s"),
        11,
    );
    let records = || receipts(log, r#""shape":"rectangle""#);
    let accepted = records();
    if let Some(order) = sweep.strip_suffix("-refuse") {
        // A forced cap is incompatible with the all-cells control.
        // Both fresh decisions must decline with no visited role or
        // published subtotal. Ordinary evaluation still returns the bag.
        let mode = env::var("TL_CRJ").unwrap();
        let side = if mode == "cover" {
            "forward"
        } else {
            "reverse"
        };
        let direction = if order == "row" {
            "RowFirst"
        } else {
            "ColumnFirst"
        };
        assert_eq!(accepted.len(), 4);
        for line in &accepted {
            assert!(
                line.contains(direction) && line.contains(r#""outcome":"Declined""#),
                "{line}"
            );
        }
        let contact = mode == "meeting";
        let key = if contact {
            r#""contact":"refused""#
        } else {
            r#""rectangle_cover""#
        };
        let declined = receipts(&log.with_extension("dispatch"), key);
        assert_eq!(declined.len(), 4, "{declined:?}");
        for line in declined {
            assert!(
                contact || line.contains(&format!(r#""rectangle_cover":"{side}""#)),
                "{line}"
            );
            assert!(
                line.contains(r#""fallback":true"#) && line.contains(r#""reason":"policy""#),
                "{line}"
            );
            assert!(
                line.contains(r#""pairs":0,"#) && line.contains(r#""events":0,"#),
                "{line}"
            );
            assert!(
                line.contains(if contact {
                    r#""sources":0,"targets":0"#
                } else {
                    r#""opened_forward":0,"opened_reverse":0"#
                }),
                "{line}"
            );
        }
        assert!(!log.with_extension("factors").exists());
        return;
    }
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
    let mode = env::var("TL_CRJ").unwrap();
    if mode.starts_with("cover")
        || env::var("TL_CRJ_FACTOR").is_ok_and(|p| p.starts_with("contact"))
    {
        product_examples(log, sweep, &mode);
    }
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
        ("meeting", "contact", "row"),
        ("meeting", "contact", "column"),
        ("meeting", "contact", "row-refuse"),
        ("meeting", "contact", "column-refuse"),
        ("meeting", "contact-live", "row"),
        ("meeting", "contact-live", "column"),
        ("meeting", "contact-groups", "row"),
        ("meeting", "contact-groups", "column"),
        ("meeting", "contact-retire", "row"),
        ("meeting", "contact-forecast", "row"),
        ("meeting", "contact-rent", "row"),
        ("meeting", "contact-paid", "row"),
        ("meeting", "contact-replay", "row"),
        ("meeting", "contact-full", "row"),
        ("meeting", "contact-restore", "row"),
        ("meeting", "contact-sorted", "row"),
        ("meeting", "contact-window", "row"),
        ("meeting", "contact-compact", "row"),
        ("meeting", "contact-reclaim", "row"),
        ("meeting", "contact-stream", "row"),
        ("meeting", "contact-trim", "row"),
        ("meeting", "contact-robin", "row"),
        ("meeting", "contact-saturate", "row"),
        ("meeting", "contact-points", "row"),
        ("meeting", "contact-labels", "row"),
        ("meeting", "contact-mixed", "row"),
        ("meeting", "contact-park", "row"),
        ("meeting", "contact-thread", "row"),
        ("meeting", "contact-wide", "row"),
        ("meeting", "contact-twin", "row"),
        ("meeting", "contact-mixed", "row-park"),
        ("meeting", "contact-park", "row-park"),
        ("meeting", "contact-thread", "row-park"),
        ("meeting", "contact-wide", "row-park"),
        ("meeting", "contact-twin", "row-park"),
        ("meeting", "contact-wide", "row-twin"),
        ("meeting", "contact-twin", "row-twin"),
        ("meeting", "contact-recover", "row"),
        ("meeting", "contact-retire", "column"),
        ("meeting", "contact-forecast", "column"),
        ("meeting", "contact-rent", "column"),
        ("meeting", "contact-paid", "column"),
        ("meeting", "contact-replay", "column"),
        ("meeting", "contact-full", "column"),
        ("meeting", "contact-restore", "column"),
        ("meeting", "contact-sorted", "column"),
        ("meeting", "contact-window", "column"),
        ("meeting", "contact-compact", "column"),
        ("meeting", "contact-reclaim", "column"),
        ("meeting", "contact-stream", "column"),
        ("meeting", "contact-trim", "column"),
        ("meeting", "contact-robin", "column"),
        ("meeting", "contact-saturate", "column"),
        ("meeting", "contact-points", "column"),
        ("meeting", "contact-labels", "column"),
        ("meeting", "contact-mixed", "column"),
        ("meeting", "contact-park", "column"),
        ("meeting", "contact-thread", "column"),
        ("meeting", "contact-wide", "column"),
        ("meeting", "contact-twin", "column"),
        ("meeting", "contact-recover", "column"),
        ("meeting", "contact-retire", "row-refuse"),
        ("meeting", "contact-forecast", "row-refuse"),
        ("meeting", "contact-rent", "row-refuse"),
        ("meeting", "contact-paid", "row-refuse"),
        ("meeting", "contact-replay", "row-refuse"),
        ("meeting", "contact-full", "row-refuse"),
        ("meeting", "contact-restore", "row-refuse"),
        ("meeting", "contact-sorted", "row-refuse"),
        ("meeting", "contact-window", "row-refuse"),
        ("meeting", "contact-compact", "row-refuse"),
        ("meeting", "contact-reclaim", "row-refuse"),
        ("meeting", "contact-stream", "row-refuse"),
        ("meeting", "contact-trim", "row-refuse"),
        ("meeting", "contact-robin", "row-refuse"),
        ("meeting", "contact-saturate", "row-refuse"),
        ("meeting", "contact-points", "row-refuse"),
        ("meeting", "contact-labels", "row-refuse"),
        ("meeting", "contact-mixed", "row-refuse"),
        ("meeting", "contact-park", "row-refuse"),
        ("meeting", "contact-thread", "row-refuse"),
        ("meeting", "contact-wide", "row-refuse"),
        ("meeting", "contact-twin", "row-refuse"),
        ("meeting", "contact-recover", "row-refuse"),
        ("meeting", "contact-retire", "column-refuse"),
        ("meeting", "contact-forecast", "column-refuse"),
        ("meeting", "contact-rent", "column-refuse"),
        ("meeting", "contact-paid", "column-refuse"),
        ("meeting", "contact-replay", "column-refuse"),
        ("meeting", "contact-full", "column-refuse"),
        ("meeting", "contact-restore", "column-refuse"),
        ("meeting", "contact-sorted", "column-refuse"),
        ("meeting", "contact-window", "column-refuse"),
        ("meeting", "contact-compact", "column-refuse"),
        ("meeting", "contact-reclaim", "column-refuse"),
        ("meeting", "contact-stream", "column-refuse"),
        ("meeting", "contact-trim", "column-refuse"),
        ("meeting", "contact-robin", "column-refuse"),
        ("meeting", "contact-saturate", "column-refuse"),
        ("meeting", "contact-points", "column-refuse"),
        ("meeting", "contact-labels", "column-refuse"),
        ("meeting", "contact-mixed", "column-refuse"),
        ("meeting", "contact-park", "column-refuse"),
        ("meeting", "contact-thread", "column-refuse"),
        ("meeting", "contact-wide", "column-refuse"),
        ("meeting", "contact-twin", "column-refuse"),
        ("meeting", "contact-recover", "column-refuse"),
        ("meeting", "contact-frontier", "row"),
        ("meeting", "contact-frontier", "column"),
        ("meeting", "contact-frontier", "row-refuse"),
        ("meeting", "contact-frontier", "column-refuse"),
        ("meeting", "contact-pivot", "row"),
        ("meeting", "contact-double", "row"),
        ("meeting", "contact-prefix", "row"),
        ("meeting", "contact-universal", "row"),
        ("meeting", "contact-dense", "row"),
        ("meeting", "contact-runs", "row"),
        ("meeting", "contact-bits", "row"),
        ("meeting", "contact-cache", "row"),
        ("meeting", "contact-branch", "row"),
        ("meeting", "contact-fold", "row"),
        ("meeting", "contact-switch", "row"),
        ("meeting", "contact-pivot", "column"),
        ("meeting", "contact-double", "column"),
        ("meeting", "contact-prefix", "column"),
        ("meeting", "contact-universal", "column"),
        ("meeting", "contact-dense", "column"),
        ("meeting", "contact-runs", "column"),
        ("meeting", "contact-bits", "column"),
        ("meeting", "contact-cache", "column"),
        ("meeting", "contact-branch", "column"),
        ("meeting", "contact-fold", "column"),
        ("meeting", "contact-switch", "column"),
        ("meeting", "contact-pivot", "row-refuse"),
        ("meeting", "contact-double", "row-refuse"),
        ("meeting", "contact-prefix", "row-refuse"),
        ("meeting", "contact-universal", "row-refuse"),
        ("meeting", "contact-dense", "row-refuse"),
        ("meeting", "contact-runs", "row-refuse"),
        ("meeting", "contact-bits", "row-refuse"),
        ("meeting", "contact-cache", "row-refuse"),
        ("meeting", "contact-branch", "row-refuse"),
        ("meeting", "contact-fold", "row-refuse"),
        ("meeting", "contact-switch", "row-refuse"),
        ("meeting", "contact-pivot", "column-refuse"),
        ("meeting", "contact-double", "column-refuse"),
        ("meeting", "contact-prefix", "column-refuse"),
        ("meeting", "contact-universal", "column-refuse"),
        ("meeting", "contact-dense", "column-refuse"),
        ("meeting", "contact-runs", "column-refuse"),
        ("meeting", "contact-bits", "column-refuse"),
        ("meeting", "contact-cache", "column-refuse"),
        ("meeting", "contact-branch", "column-refuse"),
        ("meeting", "contact-fold", "column-refuse"),
        ("meeting", "contact-switch", "column-refuse"),
        ("cover", "cells", "row"),
        ("cover", "cells", "column"),
        ("cover-reverse", "cells", "row"),
        ("cover-reverse", "cells", "column"),
        ("cover", "cells", "row-refuse"),
        ("cover-reverse", "cells", "column-refuse"),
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
        if sweep.ends_with("-refuse") {
            command.env("TL_CRJ_STRIP", "2").env(
                "TL_CRJ_FACTOR_LOG",
                root.join(format!("{mode}-{policy}-{sweep}.factors")),
            );
        }
        if mode.starts_with("cover") || policy.starts_with("contact") {
            command.env(
                "TL_CRJ_LOG",
                root.join(format!("{mode}-{policy}-{sweep}.dispatch")),
            );
        }
        let output = command
            .args(["--exact", &test, "--nocapture"])
            .env("TL_TEST_WEIGHTED_PATH", sweep)
            .env("TL_CRJ", mode)
            .env("TL_CRJ_FACTOR", policy)
            .env(
                "TL_CRJ_SWEEP",
                sweep
                    .trim_end_matches("-refuse")
                    .trim_end_matches("-park")
                    .trim_end_matches("-twin"),
            )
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
