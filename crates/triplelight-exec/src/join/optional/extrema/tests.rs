use super::*;
use crate::storage::Dictionary;
use crate::views::fixture::{MemSnap, int, iri};
use crate::{Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with};
use triplelight_rdf::{Literal, NamedNode, Term, vocab::xsd};

const MIRROR: &str = "
 ?d <urn:type> ?t . ?t <urn:is> <urn:valid> .
 ?k <urn:name> ?n . ?d <urn:value> ?v . ?d <urn:key> ?k
 OPTIONAL {
   ?e <urn:key> ?j . ?e <urn:value> ?w . ?u <urn:is> <urn:valid> . ?e <urn:type> ?u
   FILTER (?k = ?j && ?w < ?v)
 }";
const SHARED: &str = "
 ?d <urn:key> ?k . ?d <urn:value> ?v
 OPTIONAL { ?e <urn:key> ?k . ?e <urn:value> ?w FILTER (?w < ?v) }";

fn fixture(last: Term) -> MemSnap {
    let mut facts = vec![];
    for t in ["urn:one", "urn:two"] {
        facts.push((iri(t), iri("urn:is"), iri("urn:valid")));
    }
    for (doc, key, value, twice) in [
        ("urn:a", "urn:A", int(2), true),
        (
            "urn:b",
            "urn:A",
            Literal::new_typed_literal("+02", xsd::INT).into(),
            false,
        ),
        ("urn:c", "urn:A", int(3), false),
        ("urn:d", "urn:B", int(4), true),
        ("urn:e", "urn:C", last, false),
    ] {
        facts.push((iri(doc), iri("urn:key"), iri(key)));
        facts.push((iri(doc), iri("urn:value"), value));
        facts.push((iri(doc), iri("urn:type"), iri("urn:one")));
        if twice {
            facts.push((iri(doc), iri("urn:type"), iri("urn:two")));
        }
    }
    facts.push((iri("urn:c"), iri("urn:keep"), iri("urn:yes")));
    // Identical labels do not make A and B the same key. C has no labels.
    for (key, label) in [("urn:A", "same"), ("urn:A", "second"), ("urn:B", "same")] {
        facts.push((
            iri(key),
            iri("urn:name"),
            Literal::new_simple_literal(label).into(),
        ));
    }
    MemSnap::new(&facts)
}

fn solve(snap: &MemSnap, query: &str) -> (Vec<Vec<Option<Term>>>, Vec<String>) {
    let memory = MemoryBudget::new(1 << 20).with_accounting();
    let options = Options {
        memory_budget: Some(&memory),
        ..Options::default()
    };
    let (result, trace) = plan_trace::capture(|| query_with(snap, query, &options).unwrap());
    let QueryResult::Solutions { rows, .. } = result else {
        unreachable!()
    };
    let QueryResult::Ids(ids) = query_with(
        snap,
        query,
        &Options {
            raw_ids: true,
            ..options
        },
    )
    .unwrap() else {
        unreachable!()
    };
    let QueryResult::Solutions { rows: decoded, .. } = ids.decode(snap) else {
        unreachable!()
    };
    assert_eq!(rows, decoded);
    assert_eq!(memory.used(), 0);
    (rows, trace)
}

fn paired(
    snap: &MemSnap,
    body: &str,
    marker: &str,
    selection: &str,
    expected: Option<&str>,
) -> Vec<Vec<Option<Term>>> {
    let query = |guard: &str| format!("SELECT {selection} WHERE {{ {body} FILTER ({guard}) }}");
    let (ordinary, base) = solve(snap, &query(&format!("IF(BOUND({marker}),false,true)")));
    let (actual, trace) = solve(snap, &query(&format!("!BOUND({marker})")));
    assert_eq!(actual, ordinary, "{body}");
    let details = |log: &[String]| {
        log.iter()
            .filter(|s| s.contains("strategy=optional-extrema "))
            .cloned()
            .collect::<Vec<_>>()
    };
    assert!(details(&base).is_empty());
    match expected {
        None => assert!(details(&trace).is_empty(), "{body} {trace:?}"),
        Some(expected) => {
            assert_eq!(details(&trace).len(), 1, "{body} {trace:?}");
            assert!(details(&trace)[0].contains(expected), "{body} {trace:?}");
        }
    }
    actual
}

fn exercise(active: bool) {
    let accepted = active.then_some("outcome=accepted");
    let snap = fixture(int(-1));
    for (op, n) in [
        ("?w < ?v", 8),
        ("?v > ?w", 8),
        ("?w > ?v", 4),
        ("?v < ?w", 4),
    ] {
        let body = MIRROR.replace("?w < ?v", op);
        for b in [
            body.clone(),
            body.replace("?k = ?j", "sameTerm(?j,?k)"),
            body.replace(&format!("?k = ?j && {op}"), &format!("{op} && ?j = ?k")),
        ] {
            let rows = paired(&snap, &b, "?j", "?n ?d ?v", accepted);
            assert_eq!(rows.len(), n);
            assert_eq!(
                paired(&snap, &b, "?w", "(COUNT(*) AS ?m)", accepted),
                vec![vec![Some(int(n as i64))]]
            );
        }
    }
    let ordered = paired(&snap, MIRROR, "?u", "?d ?n ?v ?j", accepted);
    assert!(ordered.iter().all(|r| r[3].is_none()));
    assert_eq!(
        ordered
            .iter()
            .filter(|r| r[0] == Some(iri("urn:a")))
            .count(),
        4
    );
    assert_eq!(
        ordered
            .iter()
            .filter(|r| r[0] == Some(iri("urn:b")))
            .count(),
        2
    );
    assert_eq!(
        ordered
            .iter()
            .filter(|r| r[0] == Some(iri("urn:d")))
            .count(),
        2
    );
    assert_eq!(paired(&snap, SHARED, "?w", "?k ?v", accepted).len(), 4);
    assert!(paired(&MemSnap::new(&[]), MIRROR, "?j", "*", accepted).is_empty());
    let page = |guard: &str| {
        format!(
            "SELECT ?n ?v ?d WHERE {{ {MIRROR} FILTER({guard}) }} ORDER BY ?v ?n LIMIT 4 OFFSET 1"
        )
    };
    let (paged, log) = solve(&snap, &page("!BOUND(?j)"));
    assert_eq!(paged.len(), 4);
    assert_eq!(paged, solve(&snap, &page("IF(BOUND(?j),false,true)")).0);
    assert_eq!(
        log.iter().any(|s| s.contains("strategy=optional-extrema ")),
        active
    );
    if !active {
        return;
    }
    adversaries(&snap);
}

fn adversaries(snap: &MemSnap) {
    // Restricting the witness itself can remove the earlier value from
    // the left only. The unmodified right side still rejects the later row.
    let mismatch = SHARED.replace("OPTIONAL", ". ?d <urn:keep> <urn:yes> OPTIONAL");
    assert!(paired(snap, &mismatch, "?w", "*", None).is_empty());
    // Projection and all conditions are stable under bag duplicates and tied lexical forms.
    let mut ordered = MIRROR.to_owned();
    ordered.push_str(" FILTER(true)");
    paired(snap, &ordered, "?j", "*", None);
    for b in [
        MIRROR.replace("?k <urn:name> ?n", "?d <urn:name> ?n"),
        MIRROR.replace("?k = ?j", "?n = ?j"),
        MIRROR.replace("?e <urn:value>", "?e <urn:key>"),
        MIRROR.replace("?w < ?v", "?w <= ?v"),
        MIRROR.replace("?w < ?v", "?missing < ?v"),
        MIRROR.replace("?w < ?v", "?w < ?v || ?w > ?v"),
        MIRROR.replace("?u <urn:is>", "?t <urn:is>"),
        MIRROR.replace("?d <urn:type> ?t", "?d <urn:type> []"),
        MIRROR.replace("?k <urn:name> ?n", "?k <urn:name> ?n . ?d <urn:key> ?k"),
        format!("VALUES ?k {{ <urn:A> }} {MIRROR}"),
    ] {
        paired(snap, &b, "?j", "*", None);
    }
    for marker in ["?k", "?missing"] {
        paired(snap, MIRROR, marker, "*", None);
    }
    for value in [
        Literal::new_typed_literal("3.25", xsd::DECIMAL).into(),
        Literal::new_typed_literal("not-a-number", xsd::INTEGER).into(),
        Literal::new_typed_literal("NaN", xsd::DOUBLE).into(),
        Literal::new_typed_literal("9223372036854775808", xsd::INTEGER).into(),
        Literal::new_typed_literal("v", NamedNode::new_unchecked("urn:unknown")).into(),
        Literal::new_simple_literal("1").into(),
        iri("urn:value-as-node"),
    ] {
        let snap = fixture(value);
        paired(&snap, SHARED, "?w", "*", Some("outcome=type"));
        // The ill-typed value is on a key absent from the left domain.
        paired(&snap, MIRROR, "?j", "*", Some("outcome=accepted"));
    }
    let values = MemSnap::new(&[
        (iri("urn:a"), iri("urn:key"), int(1)),
        (iri("urn:a"), iri("urn:value"), int(2)),
        (
            iri("urn:b"),
            iri("urn:key"),
            Literal::new_typed_literal("01", xsd::INTEGER).into(),
        ),
        (iri("urn:b"), iri("urn:value"), int(3)),
    ]);
    let explicit = SHARED
        .replace("?e <urn:key> ?k", "?e <urn:key> ?j")
        .replace("?w < ?v", "?k = ?j && ?w < ?v");
    assert_eq!(paired(&values, &explicit, "?j", "*", None).len(), 1);
    assert_eq!(
        paired(
            &values,
            &explicit.replace("?k = ?j", "sameTerm(?k,?j)"),
            "?j",
            "*",
            Some("outcome=accepted")
        )
        .len(),
        2
    );
}

#[test]
fn extrema_dispatch() {
    const CHILD: &str = "TL_TEST_EXTREMA";
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(mode == "1");
        return;
    }
    let name = concat!(module_path!(), "::extrema_dispatch");
    for mode in ["off", "1", "unset"] {
        let mut child = std::process::Command::new(std::env::current_exe().unwrap());
        child
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode);
        if mode == "unset" {
            child.env_remove("TL_OPTIONAL_EXTREMA");
        } else {
            child.env("TL_OPTIONAL_EXTREMA", mode);
        }
        let out = child.output().unwrap();
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && stdout.contains("1 passed"),
            "mode={mode} {stdout} {}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
}

/// Exercise the already-materialized phase without hiding its threshold
/// behind different BGP, DISTINCT or result buffer allocations.
fn reduce(
    snap: &MemSnap,
    rows: &mut Vec<Row>,
    direction: Direction,
    limit: u64,
    cancel: bool,
) -> (
    Result<Result<(), &'static str>, QueryErrorKind>,
    crate::limits::MemoryReport,
) {
    let budget = MemoryBudget::new(limit).with_accounting();
    let interrupt = Interrupt::new();
    let plan = Plan {
        key: 0,
        value: 1,
        direction,
    };
    let result = crate::catching_query_failure(|| {
        let resolve = |id| {
            if cancel {
                interrupt.cancel()
            }
            snap.resolve(id)
                .unwrap_or_else(|e| crate::storage_failure(e))
        };
        Ok(plan.retain(
            Some(&budget),
            resolve,
            || interrupt.check(),
            rows,
            &mut None,
        ))
    });
    assert_eq!(budget.used(), 0);
    (result.map_err(|e| e.kind), budget.report().unwrap())
}

#[test]
fn workspace_and_unwind() {
    let snap = fixture(int(i64::MIN));
    let id = |n| snap.lookup(&int(n)).unwrap().unwrap();
    let key = TermId(u64::MAX - 1);
    let mut rows = Vec::with_capacity(97);
    // A late winner replaces 65 ties across a bitmap boundary.
    for i in 1..=65 {
        rows.push(vec![key, id(2), TermId(i)]);
    }
    rows.extend([
        vec![key, id(i64::MIN), TermId(66)],
        vec![TermId(1), id(3), TermId(67)],
        vec![key, id(i64::MIN), TermId(68)],
    ]);
    let expected = rows.clone();
    let bytes = workspace(&rows, || {}).unwrap();
    let (answer, refusal) = reduce(&snap, &mut rows, Direction::Minimum, bytes - 1, false);
    assert_eq!(answer, Ok(Err("budget")));
    assert_eq!(refusal.refusals, 1);
    assert_eq!(refusal.refused_bytes, bytes);
    assert_eq!(rows, expected);
    assert_eq!(
        reduce(&snap, &mut rows, Direction::Minimum, bytes, true).0,
        Err(QueryErrorKind::Cancelled)
    );
    assert_eq!(rows, expected);
    let (answer, peak) = reduce(&snap, &mut rows, Direction::Minimum, bytes, false);
    assert_eq!(answer, Ok(Ok(())));
    assert_eq!(peak.peak_reserved_bytes, bytes);
    assert_eq!(rows, &expected[65..]);

    let mut rows = expected.clone();
    rows.last_mut().unwrap()[1] = snap
        .lookup(&Literal::new_simple_literal("same").into())
        .unwrap()
        .unwrap();
    let saved = rows.clone();
    assert_eq!(
        reduce(&snap, &mut rows, Direction::Minimum, bytes, false).0,
        Ok(Err("type"))
    );
    assert_eq!(rows, saved);
    rows.last_mut().unwrap()[1] = UNBOUND;
    let saved = rows.clone();
    assert_eq!(
        reduce(&snap, &mut rows, Direction::Maximum, bytes, false).0,
        Ok(Err("unbound"))
    );
    assert_eq!(rows, saved);
    rows.last_mut().unwrap()[1] = TermId(0x3000_0000_0000_ffff);
    let saved = rows.clone();
    assert_eq!(
        reduce(&snap, &mut rows, Direction::Maximum, bytes, false).0,
        Err(QueryErrorKind::Storage)
    );
    assert_eq!(rows, saved);
}

#[test]
fn against_pairwise_dominance() {
    let snap = fixture(int(i64::MIN));
    let numbers = [2, 3, i64::MIN];
    let values = numbers.map(|n| snap.lookup(&int(n)).unwrap().unwrap());
    let number = |r: &Row| numbers[values.iter().position(|&id| id == r[1]).unwrap()];
    for n in 0..6usize.pow(4) {
        let source: Vec<_> = (0..4)
            .map(|i| {
                let v = (n / 6usize.pow(i)) % 6;
                vec![
                    TermId(1 + (v / 3) as u64),
                    values[v % 3],
                    TermId(1 + i as u64),
                ]
            })
            .collect();
        for low in [true, false] {
            let expected: Vec<_> = source
                .iter()
                .filter(|a| {
                    !source.iter().any(|b| {
                        a[0] == b[0]
                            && if low {
                                number(b) < number(a)
                            } else {
                                number(b) > number(a)
                            }
                    })
                })
                .cloned()
                .collect();
            let mut rows = source.clone();
            let dir = if low {
                Direction::Minimum
            } else {
                Direction::Maximum
            };
            assert_eq!(reduce(&snap, &mut rows, dir, 1 << 20, false).0, Ok(Ok(())));
            assert_eq!(rows, expected);
        }
    }
}
