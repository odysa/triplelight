//! A fixed-key stream can replace the mandatory scan. Every subsequent
//! OPTIONAL still sees the same complete live domain in the same order.
use super::reader::{Access, Reader};
use super::*;
use crate::{MemoryBudget, QueryErrorKind, plan_trace};
use std::process::Command;
use triplelight_rdf::{BlankNode, vocab::xsd};

const BASE: &str = "?k <urn:kind> <urn:A> . ?k <urn:gate> <urn:ok>";
const P: &str = "OPTIONAL { ?k <urn:p> ?x }";
const Q: &str = "OPTIONAL { ?k <urn:q> ?y }";

fn num(value: &str) -> Term {
    Literal::new_typed_literal(value, xsd::INTEGER).into()
}

fn graph() -> MemSnap {
    let mut facts = Vec::new();
    for key in ["urn:a", "urn:b", "urn:c", "urn:d"] {
        facts.push((iri(key), iri("urn:kind"), iri("urn:A")));
        if key != "urn:d" {
            facts.push((iri(key), iri("urn:gate"), iri("urn:ok")));
            facts.push((iri("urn:list"), iri("urn:contains"), iri(key)));
        }
    }
    let a = iri("urn:a");
    let b = iri("urn:b");
    let blank = Term::BlankNode(BlankNode::new("a").unwrap());
    facts.extend([
        (a.clone(), iri("urn:p"), blank.clone()),
        (a.clone(), iri("urn:p"), blank),
        (a.clone(), iri("urn:p"), num("1")),
        (a.clone(), iri("urn:p"), iri("urn:a")),
        (b.clone(), iri("urn:p"), num("1")),
        (a.clone(), iri("urn:tag"), num("01")),
        (b.clone(), iri("urn:tag"), num("1")),
        (a.clone(), iri("urn:tag"), num("bad")),
        (iri("urn:r"), iri("urn:back"), a.clone()),
        (iri("urn:s"), iri("urn:back"), a),
        (iri("urn:d"), iri("urn:other"), iri("urn:ok")),
    ]);
    for i in 0..3 {
        if i != 2 {
            facts.push((b.clone(), iri("urn:q"), Literal::from(i).into()));
        }
        facts.push((iri("urn:c"), iri("urn:q"), Literal::from(i).into()));
    }
    MemSnap::new(facts)
}

fn scalar(body: &str) -> String {
    format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}")
}

fn check(snap: &MemSnap, access: Access, body: &str, n: u64) -> (Vec<String>, usize) {
    let expected = vec![vec![Some(num(&n.to_string()))]];
    let query = scalar(body);
    let explicit = format!("SELECT * WHERE {{ {body} }}");
    let plain = Options {
        count_pushdown: false,
        general_group: true,
        ..Options::default()
    };
    assert_eq!(
        sorted_rows(query_with(snap, &explicit, &plain).unwrap()).len(),
        n as usize,
        "{body}"
    );
    assert_eq!(
        sorted_rows(query_with(snap, &query, &plain).unwrap()),
        expected,
        "{body}"
    );
    let reader = Reader::new(snap, access, None);
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let mut log = Vec::new();
    for raw_ids in [true, false] {
        let options = Options {
            raw_ids,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (result, plan) = plan_trace::capture(|| query_with(&reader, &query, &options).unwrap());
        let answer = match result {
            QueryResult::Ids(ids) => ids.decode(&reader),
            owned => owned,
        };
        assert_eq!(sorted_rows(answer), expected, "{body}");
        assert_eq!(budget.used(), 0);
        log = plan;
    }
    (log, reader.calls())
}

fn stage(log: &[String]) -> &str {
    log.iter()
        .find(|s| s.contains("strategy=optional-mass "))
        .unwrap_or_else(|| panic!("{log:?}"))
}

fn equivalence(snap: &MemSnap, active: bool, called: bool, direct: bool) {
    let alias = "OPTIONAL { ?k <urn:p> ?v }";
    let mut cases = vec![
        (format!("{BASE} {P} {alias}"), 11, 3),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:p> ?x . ?k <urn:p> ?v }}"),
            11,
            3,
        ),
        (format!("{BASE} {P} {Q}"), 8, 3),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:p> ?x . ?k <urn:q> ?y }}"),
            4,
            3,
        ),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:p> ?x . ?k <urn:missing> ?y }}"),
            3,
            3,
        ),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:p> ?x . ?k <urn:tag> 1 }}"),
            3,
            3,
        ),
        (format!("{BASE} {P} OPTIONAL {{ ?v <urn:back> ?k }}"), 8, 3),
        (format!("{BASE} . {BASE} {P}"), 5, 3),
        (format!("{BASE} . ?k <urn:other> <urn:ok> {P}"), 0, 0),
        (format!("{BASE} . ?k <urn:tag> 1 {P}"), 1, 1),
        (
            format!(
                r#"{BASE} . ?k <urn:tag> "01"^^<http://www.w3.org/2001/XMLSchema#integer> {P}"#
            ),
            3,
            1,
        ),
        (
            format!(
                r#"{BASE} . ?k <urn:tag> "bad"^^<http://www.w3.org/2001/XMLSchema#integer> {P}"#
            ),
            3,
            1,
        ),
        (
            format!("?k <urn:kind> <urn:A> . <urn:list> <urn:contains> ?k {P}"),
            5,
            3,
        ),
    ];
    // Multiply the OPTIONAL component by a separate scalar factor.
    cases.push((format!("{BASE} . ?z <urn:gate> <urn:ok> {P}"), 15, 3));
    for (body, n, d) in cases {
        let (log, calls) = check(snap, Access::Ordered, &body, n);
        let line = stage(&log);
        assert_eq!(calls, usize::from(called) * 2, "{line}");
        if active || !direct {
            assert!(line.contains(&format!("live={d} ")), "{line}");
        } else {
            assert!(!line.contains("joined="));
        }
        if direct {
            assert!(line.contains("exceptions=0 "), "{line}");
            assert!(!line.contains("heads_bytes="));
        }
        if active {
            assert!(line.contains("root_requests=1 "), " {line}");
            assert!(
                line.contains(&format!(
                    "root_declines={} root_keys={} ",
                    usize::from(!called),
                    if called { d } else { 0 }
                )),
                "{line}"
            );
        } else {
            assert!(!line.contains("root_requests="));
        }
    }
    for (body, n) in [
        (format!("{BASE} {P} FILTER(!BOUND(?x))"), 1),
        // Numeric equality also accepts the lexical form "01".
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:tag> ?v . ?k <urn:p> ?x FILTER(?v = 1) }}"),
            5,
        ),
        (
            format!(
                "{BASE} OPTIONAL {{ ?k <urn:tag> ?v . ?k <urn:p> ?x FILTER(sameTerm(?v, 1)) }}"
            ),
            3,
        ),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:p> ?x FILTER(?x < 0) }} {alias}"),
            5,
        ),
        (
            format!(
                "{BASE} OPTIONAL {{ ?k <urn:p> ?x FILTER(?x < 0) }} OPTIONAL {{ ?k <urn:q> ?x }}"
            ),
            6,
        ),
        (
            format!("{BASE} OPTIONAL {{ ?k <urn:tag> ?x FILTER(?x < 0) }}"),
            3,
        ),
        (format!("{BASE} {P} OPTIONAL {{ ?k <urn:p> ?x }}"), 5),
    ] {
        let (log, _) = check(snap, Access::Ordered, &body, n);
        assert!(
            !log.iter().any(|s| s.contains("strategy=optional-mass ")),
            "{body} {log:?}"
        );
    }
}

fn recovery(snap: &MemSnap) {
    let body = format!("{BASE} {P} {Q}");
    let text = scalar(&body);
    let (log, calls) = check(snap, Access::Refused, &body, 8);
    assert_eq!(calls, 2);
    assert!(stage(&log).contains("root_declines=1 root_keys=0 "));
    let budget = MemoryBudget::new(1 << 20);
    for access in [
        Access::Unbound,
        Access::Duplicate,
        Access::WrongCount,
        Access::PartialRefusal,
        Access::NestedFailure,
        Access::FailingTail,
    ] {
        for cancel in [false, true] {
            if cancel && access != Access::FailingTail {
                continue;
            }
            let interrupt = crate::Interrupt::new();
            let reader = Reader::new(snap, access, cancel.then_some(&interrupt));
            let opts = Options {
                interrupt: Some(&interrupt),
                memory_budget: Some(&budget),
                ..Options::default()
            };
            let error = query_with(&reader, &text, &opts).unwrap_err();
            assert_eq!(reader.calls(), 1);
            assert_eq!(
                error.kind,
                if cancel {
                    QueryErrorKind::Cancelled
                } else {
                    QueryErrorKind::Storage
                }
            );
            assert_eq!(budget.used(), 0);
            let clean = Reader::new(snap, Access::Ordered, None);
            let opts = Options {
                memory_budget: Some(&budget),
                ..Options::default()
            };
            assert_eq!(
                sorted_rows(query_with(&clean, &text, &opts).unwrap()),
                vec![vec![Some(num("8"))]]
            );
            assert_eq!(clean.calls(), 1);
            assert_eq!(budget.used(), 0);
        }
    }
}

fn limits(snap: &MemSnap, direct: bool) {
    let body = format!("{BASE} {P} {Q}");
    let query = scalar(&body);
    let (log, _) = check(snap, Access::Ordered, &body, 8);
    let bytes = |prefix: &str| {
        stage(&log)
            .split_whitespace()
            .find_map(|word| word.strip_prefix(prefix))
            .unwrap()
            .parse::<u64>()
            .unwrap()
    };
    let plan = bytes("descriptor_bytes=");
    // The direct consumer uses exactly the descriptor charge even
    // when its root producer calls into the posting reader.
    let full = if direct {
        plan
    } else {
        plan + bytes("heads_bytes=")
    };
    assert_eq!(full > plan, !direct);
    for limit in (full - u64::from(!direct))..=full {
        let reader = Reader::new(snap, Access::Ordered, None);
        let budget = MemoryBudget::new(limit).with_accounting();
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, log) = plan_trace::capture(|| query_with(&reader, &query, &opts).unwrap());
        assert_eq!(sorted_rows(answer), vec![vec![Some(num("8"))]]);
        assert_eq!(budget.used(), 0);
        assert_eq!(reader.calls(), usize::from(limit == full));
        let report = budget.report().unwrap();
        assert_eq!(
            report.peak_reserved_bytes,
            if limit == full { full } else { plan }
        );
        assert_eq!(report.refusals, u64::from(limit < full));
        if direct {
            assert!(!stage(&log).contains("heads_refused="));
        } else {
            assert!(stage(&log).contains(&format!("heads_refused={} ", usize::from(limit < full))));
        }
    }
}

fn overflow() {
    let mut facts = vec![
        (iri("urn:a"), iri("urn:kind"), iri("urn:A")),
        (iri("urn:a"), iri("urn:gate"), iri("urn:ok")),
    ];
    for i in 0..256 {
        facts.push((iri("urn:a"), iri("urn:p"), Literal::from(i).into()));
    }
    let graph = MemSnap::new(facts);
    let arms = (0..8)
        .map(|i| format!("?k <urn:p> ?v{i}"))
        .collect::<Vec<_>>()
        .join(" . ");
    let raw = scalar(&format!("{BASE} OPTIONAL {{ {arms} }}"));
    let padded = scalar(&format!(
        "{BASE} OPTIONAL {{ {arms} . ?k <urn:absent> ?z }}"
    ));
    let budget = MemoryBudget::new(1 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let reader = Reader::new(&graph, Access::Ordered, None);
    let failure = query_with(&reader, &raw, &opts).unwrap_err();
    assert_eq!(failure.kind, QueryErrorKind::Storage);
    assert!(failure.message.contains("aggregate count overflow"));
    assert_eq!(budget.used(), 0);
    let retained = query_with(&reader, &padded, &opts).unwrap();
    assert_eq!(sorted_rows(retained), vec![vec![Some(num("1"))]]);
    assert_eq!(budget.used(), 0);
    assert_eq!(reader.calls(), 2);
}

#[test]
fn live_roots() {
    const CHILD: &str = "TL_TEST_OPTIONAL_ROOTS";
    let Ok(choice) = std::env::var(CHILD) else {
        let name = std::thread::current().name().unwrap().to_owned();
        for mode in ["direct", "joined", "follow", "defer"] {
            for choice in ["scalar", "cursor", "packed"] {
                let output = Command::new(std::env::current_exe().unwrap())
                    .args(["--exact", &name, "--nocapture"])
                    .env(CHILD, choice)
                    .env("TL_OPTIONAL_MASS", mode)
                    .env(
                        "TL_OPTIONAL_ROOTS",
                        if choice == "scalar" { "off" } else { "packed" },
                    )
                    .env(
                        "TL_REPR_INTERSECT",
                        if choice == "cursor" {
                            "cursor"
                        } else {
                            "packed"
                        },
                    )
                    .env_remove("TL_REPR_LOG")
                    .env_remove("TL_FACTOR_COUNT")
                    .output()
                    .unwrap();
                assert!(
                    output.status.success()
                        && String::from_utf8_lossy(&output.stdout).contains("1 passed"),
                    "{mode}/{choice}\n{}\n{}",
                    String::from_utf8_lossy(&output.stdout),
                    String::from_utf8_lossy(&output.stderr)
                );
            }
        }
        return;
    };
    let snap = graph();
    let direct = std::env::var("TL_OPTIONAL_MASS").as_deref() == Ok("direct");
    equivalence(&snap, choice != "scalar", choice == "packed", direct);
    if choice == "packed" {
        recovery(&snap);
        limits(&snap, direct);
        overflow();
    }
}
