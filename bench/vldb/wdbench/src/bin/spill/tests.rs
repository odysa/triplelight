//! Small genuine SELECTs cover both sides of the blocking-scope
//! decision. No external graph or private corpus is needed.
use super::{Limits, Sample, budget, reply, shape};
use std::{fs, path::PathBuf, time::Duration};
use triplelight::storage::MemorySnapshot;

const SOURCE: &str = "SELECT * WHERE { ?x <urn:a> <urn:v> . ?x <urn:b> <urn:z> }";
const EMPTY: &str = "SELECT * WHERE { ?x <urn:a> <urn:v> . ?x <urn:b> <urn:missing> }";
const LARGE: &str = "SELECT * WHERE { { SELECT * WHERE { ?x <urn:a> <urn:v> } } { SELECT * WHERE { ?x <urn:b> <urn:z> } } }";
const SMALL: &str = "SELECT * WHERE { { SELECT * WHERE { ?x <urn:b> <urn:z> } } { SELECT * WHERE { ?x <urn:a> <urn:v> } } }";

fn store() -> MemorySnapshot {
    let mut source = String::new();
    for i in 0..20 {
        source.push_str(&format!("<urn:s{i:02}> <urn:a> <urn:v> .\n"));
    }
    for i in 13..42 {
        source.push_str(&format!("<urn:s{i:02}> <urn:b> <urn:z> .\n"));
    }
    MemorySnapshot::from_ntriples(source.as_bytes()).unwrap()
}

struct Scratch(PathBuf);

impl Scratch {
    fn new(name: &str) -> Self {
        let dir =
            std::env::temp_dir().join(format!("tl-spill-probe-{}-{name}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        Self(dir)
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir(&self.0).unwrap();
    }
}

fn limits() -> Limits {
    Limits {
        timeout: Duration::from_secs(10),
        rows: 7,
        bytes: 4096,
    }
}

fn check(sample: &Sample) {
    assert_eq!((sample.status, sample.count), ("ok", 7));
    let first = sample.binding_ns.unwrap();
    assert!(sample.query_ns <= first && first <= sample.encoded_ns);
    let json = std::str::from_utf8(&sample.body).unwrap();
    for i in 13..20 {
        assert_eq!(json.matches(&format!("urn:s{i:02}")).count(), 1);
    }
}

#[test]
fn original_and_projected_bags_use_different_paths() {
    let db = store();
    let scratch = Scratch::new("grid");
    assert_eq!(shape::classify(SOURCE), "excluded_scope_safe");
    assert_eq!(shape::counts(&db, SOURCE), Ok([20, 29]));
    assert_eq!(shape::counts(&db, EMPTY), Ok([20, 0]));
    for query in [LARGE, SMALL] {
        assert_eq!(shape::classify(query), "possible_projection");
        assert!(shape::counts(&db, query).is_err());
    }
    for force in ["auto", "force"] {
        for policy in ["legacy", "stream", "packed", "observed"] {
            for raw in [true, false] {
                for query in [SOURCE, LARGE, SMALL] {
                    let runtime = budget(&scratch.0, 1 << 20, policy, force).unwrap();
                    let sample = limits().run(&db, &runtime, raw, query);
                    check(&sample);
                    let report = runtime.report().unwrap();
                    assert_eq!(report.spill_bytes > 0, force == "force" && query != SOURCE);
                    assert_eq!(
                        (
                            report.reserved_bytes,
                            report.live_spill_bytes,
                            report.cleanup_failures
                        ),
                        (0, 0, 0)
                    );
                    assert!(scratch.0.read_dir().unwrap().next().is_none());
                    let mut frame = Vec::new();
                    reply(&mut frame, &sample, &runtime).unwrap();
                    let offset = frame.iter().position(|&b| b == b'\n').unwrap();
                    let header = std::str::from_utf8(&frame[..offset]).unwrap();
                    assert_eq!(header.split_whitespace().count(), 47);
                    assert_eq!(&frame[offset + 1..], sample.body);
                }
            }
        }
    }
}

#[test]
fn failed_calls_have_no_marker_or_partial_body() {
    let db = store();
    let scratch = Scratch::new("failure");
    assert!(budget(&scratch.0, 1, "default", "auto").is_err());
    assert!(budget(&scratch.0, 1, "legacy", "unknown").is_err());
    for raw in [true, false] {
        let runtime = budget(&scratch.0, 1 << 20, "observed", "force").unwrap();
        let empty = limits().run(&db, &runtime, raw, EMPTY);
        assert_eq!(
            (empty.status, empty.count, empty.binding_ns),
            ("ok", 0, None)
        );
        assert!(!empty.body.is_empty());
        let tiny = budget(&scratch.0, 1, "observed", "force").unwrap();
        for (expected, sample) in [
            ("memory_limit", limits().run(&db, &tiny, raw, LARGE)),
            (
                "oversized_rows",
                Limits {
                    rows: 6,
                    ..limits()
                }
                .run(&db, &runtime, raw, SMALL),
            ),
            (
                "oversized_bytes",
                Limits {
                    bytes: 4,
                    ..limits()
                }
                .run(&db, &runtime, raw, SOURCE),
            ),
            ("syntax", limits().run(&db, &runtime, raw, "SELECT")),
        ] {
            assert_eq!(sample.status, expected);
            assert!(sample.body.is_empty() && sample.binding_ns.is_none());
            assert!(sample.query_ns <= sample.encoded_ns);
            assert!(scratch.0.read_dir().unwrap().next().is_none());
        }
    }
}

#[cfg(target_pointer_width = "64")]
#[test]
fn a_join_ledger_does_not_bound_simultaneously_materialized_inputs() {
    // Keep this parser-depth check independent of the test runner's
    // small thread-stack default. No stack bytes enter the bound.
    std::thread::Builder::new()
        .stack_size(8 << 20)
        .spawn(nested_input_floor)
        .unwrap()
        .join()
        .unwrap();
}

#[cfg(target_pointer_width = "64")]
fn nested_input_floor() {
    let scratch = Scratch::new("overlap");
    // The answer is empty. Each projected unary vector takes at least
    // 2,048 * (24 + 8) bytes of used headers and IDs at join entry.
    let mut data = String::new();
    for i in 0..2048 {
        data.push_str(&format!("<urn:left:{i}> <urn:a> <urn:v> .\n"));
        data.push_str(&format!("<urn:right:{i}> <urn:b> <urn:z> .\n"));
    }
    let db = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    assert_eq!(shape::counts(&db, SOURCE), Ok([2048, 2048]));
    for depth in [2u64, 4, 8, 16] {
        let mut query = "SELECT * WHERE { ?x <urn:b> <urn:z> }".to_owned();
        for _ in 1..depth {
            query = format!(
                "SELECT * WHERE {{ {{ SELECT * WHERE {{ ?x <urn:a> <urn:v> }} }} {{ {query} }} }}"
            );
        }
        if depth == 2 {
            assert_eq!(query, LARGE);
        }
        let floor = depth * 2048 * (size_of::<Vec<u64>>() + size_of::<u64>()) as u64;
        for kib in [63, 96] {
            let cap = kib << 10;
            let runtime = budget(&scratch.0, cap, "stream", "auto").unwrap();
            let result = limits().run(&db, &runtime, true, &query);
            let report = runtime.report().unwrap();
            assert_eq!(report.reserved_bytes, 0);
            assert_eq!(report.live_spill_bytes, 0);
            assert!(report.peak_reserved_bytes <= cap && cap < floor);
            assert_eq!((result.count, result.binding_ns), (0, None));
            if kib == 63 {
                assert_eq!(result.status, "memory_limit");
                assert!(result.body.is_empty());
                assert_eq!(report.spill_bytes, 0);
            } else {
                // Each earlier left projection is still needed at
                // the bottom join. Empty intermediate answers force
                // every later join to have an empty right input.
                assert_eq!(result.status, "ok");
                assert_eq!(report.spill_bytes, 2 * 2048 * 16);
                assert_eq!(report.materialized_rows, (2 * depth - 1) * 2048);
                assert!(report.materialized_bytes >= floor);
            }
            eprintln!(
                "spill-overlap {depth} {cap} {floor} {} {} {} {}",
                result.status,
                report.peak_reserved_bytes,
                report.spill_bytes,
                report.materialized_bytes
            );
            assert!(scratch.0.read_dir().unwrap().next().is_none());
        }
    }
}
