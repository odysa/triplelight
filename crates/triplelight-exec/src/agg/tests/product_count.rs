//! End-to-end bag, result spelling and fallback checks for terminal products.
mod anchors;
mod guarded;
use super::reader::{Access, Reader};
use super::*;
use crate::{Interrupt, MemoryBudget, QueryErrorKind, plan_trace, results};
use std::process::Command;
use triplelight_rdf::vocab::xsd;

fn graph(n: i32) -> MemSnap {
    let mut triples = (0..n)
        .map(|i| (iri("urn:s"), iri("urn:p"), Literal::from(i).into()))
        .collect::<Vec<_>>();
    triples.push((iri("urn:s"), iri("urn:p"), Literal::from(0).into()));
    triples.push((
        iri("urn:s"),
        iri("urn:q"),
        Literal::new_typed_literal("01", xsd::INTEGER).into(),
    ));
    triples.push((
        iri("urn:s"),
        iri("urn:q"),
        Literal::new_typed_literal("1", xsd::INTEGER).into(),
    ));
    let blank = Term::BlankNode(triplelight_rdf::BlankNode::new("key").unwrap());
    triples.push((blank, iri("urn:b"), iri("urn:s")));
    MemSnap::new(triples)
}

fn scalar(body: &str) -> String {
    format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}")
}

fn factors(n: usize) -> String {
    (0..n).map(|i| format!("?s{i} <urn:p> ?x{i} . ")).collect()
}

fn number(n: u128) -> Term {
    Literal::new_typed_literal(n.to_string(), xsd::INTEGER).into()
}

fn check(snap: &MemSnap, text: &str, expected: Option<u128>, enabled: bool) {
    check_stage(
        snap,
        text,
        expected,
        enabled,
        "strategy=count-product-wide ",
    );
}

fn check_stage(snap: &MemSnap, text: &str, expected: Option<u128>, enabled: bool, stage: &str) {
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    for raw_ids in [false, true] {
        let opts = Options {
            raw_ids,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (got, log) = plan_trace::capture(|| query_with(snap, text, &opts));
        assert_eq!(budget.used(), 0);
        let Some(n) = expected else {
            let e = got.unwrap_err();
            assert_eq!(e.kind, QueryErrorKind::Storage);
            assert!(e.message.contains("aggregate count overflow"), "{e}");
            if enabled {
                assert!(
                    log.iter()
                        .any(|line| line.contains(stage) && line.contains("outcome=overflow"))
                );
            }
            continue;
        };
        let stages = log.iter().filter(|a| a.contains(stage)).collect::<Vec<_>>();
        assert_eq!(stages.len(), usize::from(enabled), "{text}\n{log:#?}");
        if let Some(stage) = stages.first() {
            assert!(
                stage
                    .split_whitespace()
                    .any(|field| field == "materialized_rows=0"),
                "{stage}"
            );
            assert!(stage.contains(&format!("bits={} ", u128::BITS - n.leading_zeros())));
        }
        let res = match got.unwrap() {
            QueryResult::Ids(ids) => {
                let written = results::serialize_ids(&ids, snap).unwrap();
                let owned = ids.decode(snap);
                assert_eq!(written, results::serialize(&owned).1);
                owned
            }
            other => other,
        };
        let json = results::serialize(&res).1;
        assert!(json.contains(&format!(r#""value":"{n}""#)), "{json}");
        assert!(json.contains(xsd::INTEGER.as_str()), "{json}");
        assert_eq!(sorted_rows(res), vec![vec![Some(number(n))]]);
    }
}

fn differential() {
    let snap = graph(3);
    let body = factors(2);
    for (q, enabled) in [
        (scalar(&body), true),
        (scalar("?s ?p ?o . ?t ?q ?r"), true),
        (scalar("?s <urn:b> ?o . ?t <urn:p> ?r"), true),
        (scalar("?s <urn:p> ?o . ?t <urn:q> ?r"), true),
        (scalar("<urn:s> <urn:p> 1 . <urn:s> <urn:p> 1"), true),
        (
            scalar(
                r#"<urn:s> <urn:q> "01"^^<http://www.w3.org/2001/XMLSchema#integer> . ?t <urn:q> 1"#,
            ),
            true,
        ),
        (scalar("?s <urn:p> ?o . ?t <urn:absent> ?r"), true),
        (scalar("?s <urn:p> ?o . ?s <urn:q> ?r"), false),
        (scalar("?s ?p ?o . ?t ?p ?r"), false),
        (scalar("?s <urn:p> ?s . ?t <urn:q> ?r"), false),
        (scalar("_:x <urn:p> ?o . ?t <urn:q> ?r"), false),
        (scalar("?s <urn:p> ?o OPTIONAL { ?t <urn:q> ?r }"), false),
        (
            scalar("?s <urn:p> ?o . ?t <urn:q> ?r FILTER(?o > 0)"),
            false,
        ),
        (
            format!("SELECT (COUNT(DISTINCT *) AS ?n) {{ {body} }}"),
            false,
        ),
        (format!("SELECT (COUNT(?x0) AS ?n) {{ {body} }}"), false),
        (
            format!("SELECT (COUNT(*) AS ?n) {{ {body} }} GROUP BY ?x0"),
            false,
        ),
        (
            format!("SELECT (COUNT(*) AS ?n) {{ {body} }} HAVING (COUNT(*) > 0)"),
            false,
        ),
        (format!("SELECT (COUNT(*) + 1 AS ?n) {{ {body} }}"), false),
        (format!("SELECT (COUNT(*) = 9 AS ?n) {{ {body} }}"), false),
        (
            format!(
                "SELECT (<http://www.w3.org/2001/XMLSchema#decimal>(COUNT(*)) AS ?n) {{ {body} }}"
            ),
            false,
        ),
        (
            format!("SELECT ?n {{ {{ {} }} FILTER(?n > 0) }}", scalar(&body)),
            false,
        ),
        (format!("{} LIMIT 0", scalar(&body)), false),
        (scalar(""), false),
    ] {
        let baseline = Options {
            count_pushdown: false,
            general_group: true,
            ..Options::default()
        };
        let (old, before) = plan_trace::capture(|| query_with(&snap, &q, &baseline).unwrap());
        let (got, after) =
            plan_trace::capture(|| query_with(&snap, &q, &Options::default()).unwrap());
        assert!(
            !before
                .iter()
                .any(|s| s.contains("strategy=count-product-wide "))
        );
        assert_eq!(
            after
                .iter()
                .any(|s| s.contains("strategy=count-product-wide ")),
            enabled,
            "{q}\n{after:#?}"
        );
        assert_eq!(sorted_rows(got), sorted_rows(old), "{q}");
    }
}

fn output_budget(snap: &MemSnap) {
    let q = scalar(&factors(10));
    let size = size_of::<TermId>() as u64;
    let budget = MemoryBudget::new(size).with_accounting();
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let held = budget.try_charge(1).unwrap();
    let error = query_with(snap, &q, &opts).unwrap_err();
    assert_eq!(error.kind, QueryErrorKind::ResourceLimit);
    assert_eq!(budget.used(), 1);
    drop(held);
    let got = query_with(snap, &q, &opts).unwrap();
    assert_eq!(sorted_rows(got), vec![vec![Some(number(1 << 80))]]);
    assert_eq!(budget.used(), 0);
    let report = budget.report().unwrap();
    assert_eq!(report.peak_reserved_bytes, size);
    assert_eq!(report.refusals, 1);
    assert_eq!(report.materialized_rows, 0);
}

fn partial_failure(snap: &MemSnap) {
    check_recovery(snap, &scalar(&factors(10)));
}

fn check_recovery(snap: &MemSnap, q: &str) {
    let budget = MemoryBudget::new(1 << 20);
    for cancel in [false, true] {
        let interrupt = Interrupt::new();
        let reader = Reader::new(snap, Access::FailingCount, cancel.then_some(&interrupt));
        let opts = Options {
            interrupt: Some(&interrupt),
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let e = query_with(&reader, q, &opts).unwrap_err();
        assert_eq!(reader.calls(), 4);
        assert_eq!(
            e.kind,
            if cancel {
                QueryErrorKind::Cancelled
            } else {
                QueryErrorKind::Storage
            }
        );
        assert_eq!(budget.used(), 0);
        let clean = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let got = query_with(snap, q, &clean).unwrap();
        assert_eq!(sorted_rows(got), vec![vec![Some(number(1 << 80))]]);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn terminal_product() {
    const CHILD: &str = "TL_TEST_PRODUCT_CHILD";
    let Ok(mode) = std::env::var(CHILD) else {
        let test = std::thread::current().name().unwrap().to_owned();
        for mode in ["off", "other", "wide"] {
            let mut command = Command::new(std::env::current_exe().unwrap());
            command
                .args(["--exact", &test, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_OPTIONAL_MASS")
                .env_remove("TL_FACTOR_COUNT")
                .env_remove("TL_FACTOR_PRODUCT");
            if mode != "off" {
                command.env("TL_FACTOR_PRODUCT", mode);
            }
            let out = command.output().unwrap();
            assert!(
                out.status.success(),
                "{mode}: {}",
                String::from_utf8_lossy(&out.stderr)
            );
        }
        return;
    };
    let snap = graph(256);
    let wide = mode == "wide";
    check(&snap, &scalar(&factors(7)), Some(1 << 56), wide);
    check(&snap, &scalar(&factors(8)), wide.then_some(1 << 64), wide);
    if !wide {
        return;
    }
    // Each pattern adds two unique variables beside the aggregate and
    // output alias. The final representable slot and the next refusal
    // must both yield the same exact scalar.
    let unit = graph(1);
    check(&unit, &scalar(&factors(63)), Some(1), true);
    check(&unit, &scalar(&factors(64)), Some(1), false);
    check(&snap, &scalar(&factors(10)), Some(1 << 80), true);
    check(&snap, &scalar(&factors(15)), Some(1 << 120), true);
    check(&snap, &scalar(&factors(16)), None, true);
    for zero in ["<urn:s> <urn:p> <urn:s>", "?x <urn:missing> ?y"] {
        for body in [
            format!("{} {zero}", factors(17)),
            format!("{zero} . {}", factors(17)),
        ] {
            check(&snap, &scalar(&body), Some(0), true);
        }
    }
    for expr in [
        "COUNT(*) + 1",
        "COUNT(*) > 1",
        "<http://www.w3.org/2001/XMLSchema#decimal>(COUNT(*))",
    ] {
        let q = format!("SELECT ({expr} AS ?n) WHERE {{ {} }}", factors(10));
        check(&snap, &q, None, false);
    }
    differential();
    output_budget(&snap);
    partial_failure(&snap);
}
