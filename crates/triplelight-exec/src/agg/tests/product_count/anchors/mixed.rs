//! A fixed posting is a one-key input to the same disjoint-product consumer.
use super::*;
mod exhaustive;

const DIRECT: &str = "<urn:r> <urn:p> ?y";

fn bags(snap: &MemSnap) {
    let pair = format!("{X} . {DIRECT}");
    let leaves = "?x <urn:leaf> ?a . <urn:r> <urn:leaf> ?y";
    let second = DIRECT.replace("?y", "?b");
    for (body, rows) in [
        (pair.clone(), 6),
        (pair.replace('*', "+"), 6),
        (format!("{DIRECT} . {X}"), 6),
        (format!("{pair} . {DIRECT}"), 6),
        (format!("{pair} . ?y <urn:q> <urn:n>"), 3),
        (format!("{X} . ?y ^<urn:p> <urn:r>"), 6),
        (format!("{X} . ?y <urn:p> <urn:m>"), 3),
        (format!("{X} . ?y <urn:leaf> 1"), 3),
        (format!("{X} . ?y <urn:leaf> <urn:absent>"), 0),
        (format!("{X} . <urn:r> <urn:none> ?y"), 0),
        (format!("{IDENTITY} . {DIRECT}"), 2),
        (format!("{} . {DIRECT}", IDENTITY.replace('*', "+")), 0),
        (format!("{pair} . ?y <urn:q> ?z"), 9),
        (format!("{pair} . ?z <urn:p> ?y"), 6),
        (format!("{pair} . {second}"), 12),
        (format!("{X} . {Y} . {second}"), 18),
        (format!("{X} . {Y} . {second} . <urn:s> <urn:p> ?c"), 18),
        (format!("{X} . {leaves}"), 24),
    ] {
        let select = compare(snap, &format!("SELECT * {{ {body} }}"), true);
        assert_eq!(select.len(), rows, "{body}");
        assert_eq!(
            compare(snap, &scalar(&body), true),
            vec![vec![Some(number(rows as u128))]]
        );
    }
    let projected = format!("SELECT ?a ?y ?x {{ {X} . {leaves} }}");
    let rows = compare(snap, &projected, true);
    for spelling in ["01", "1"] {
        let term = Some(Literal::new_typed_literal(spelling, xsd::INTEGER).into());
        assert_eq!(rows.iter().filter(|r| r[0] == term).count(), 6);
    }
    let blank = Some(Term::BlankNode(
        triplelight_rdf::BlankNode::new("shared").unwrap(),
    ));
    assert_eq!(
        rows.iter()
            .filter(|r| r[0] == blank && r[1] == blank)
            .count(),
        3
    );
}

fn boundaries(snap: &MemSnap) {
    let pair = format!("{X} . {DIRECT}");
    for q in [
        format!("SELECT * {{ {X} . {Y} }}"),
        format!("SELECT * {{ {DIRECT} . <urn:r> <urn:p> ?x }}"),
        format!("SELECT ?x {{ {pair} }}"),
        format!("SELECT DISTINCT * {{ {pair} }}"),
        format!("SELECT * {{ {pair} }} ORDER BY ?x ?y LIMIT 4"),
        format!("SELECT * {{ {pair} . FILTER (?x != ?y) }}"),
        format!("SELECT * {{ {pair} . ?x <urn:p> ?y }}"),
        format!("SELECT * {{ {pair} . ?y <urn:q> ?y }}"),
        format!("SELECT * {{ {pair} . ?x <urn:p> ?v . ?v <urn:q> ?y }}"),
        format!("SELECT * {{ {pair} . ?x <urn:p> _:v . _:v <urn:q> ?y }}"),
        format!("SELECT * {{ {pair} . ?x ?p ?v }}"),
        format!("SELECT * {{ {pair} . {X} }}"),
        format!("SELECT * {{ {pair} . ?x <urn:p> ?v . ?x <urn:p> ?v }}"),
        format!("SELECT * {{ {pair} . <urn:r> <urn:p> ?b, ?c, ?d }}"),
        format!("SELECT * {{ {X} OPTIONAL {{ {DIRECT} }} }}"),
        format!("SELECT * {{ {{ {pair} }} UNION {{ {pair} }} }}"),
        format!("SELECT * {{ {{SELECT * {{ {pair} }} }} }}"),
        format!("SELECT (COUNT(DISTINCT *) AS ?n) {{ {pair} }}"),
        format!("SELECT (COUNT(?x) AS ?n) {{ {pair} }}"),
    ] {
        compare(snap, &q, false);
    }
    let catalog = Catalog(snap);
    let budget = MemoryBudget::new(1 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    for (dataset, size) in [("", 6), ("FROM <urn:t>", 6), ("FROM NAMED <urn:t>", 0)] {
        let q = format!("SELECT * {dataset} WHERE {{ {pair} }}");
        let (result, trace) =
            plan_trace::capture(|| crate::query_dataset_with(snap, &catalog, &q, &opts));
        assert!(!trace.iter().any(|s| s.contains(STAGE)));
        assert_eq!(sorted_rows(result.unwrap()).len(), size);
    }
    let named = format!("SELECT * WHERE {{ GRAPH <urn:t> {{ {pair} }} }}");
    let (named, trace) =
        plan_trace::capture(|| crate::query_dataset_with(snap, &catalog, &named, &opts));
    assert!(!trace.iter().any(|s| s.contains(STAGE)));
    assert_eq!(sorted_rows(named.unwrap()).len(), 6);

    // Test only row counts for volatile projection and unordered slicing.
    for (q, rows) in [
        (format!("SELECT ?x ?y (RAND() AS ?r) {{ {pair} }}"), 6),
        (format!("SELECT * {{ {pair} }} OFFSET 2 LIMIT 3"), 3),
    ] {
        let (result, trace) = plan_trace::capture(|| query_with(snap, &q, &opts));
        assert!(!trace.iter().any(|s| s.contains(STAGE)), "{trace:?}");
        assert_eq!(sorted_rows(result.unwrap()).len(), rows);
    }
    assert_eq!(budget.used(), 0);
}

fn restart(snap: &MemSnap) {
    // First pass succeeds, but the final 12 cells compete with the
    // three-key closure on replay. One byte less must decline cleanly.
    let q = format!("SELECT * {{ {X} . {DIRECT} }}");
    let expected = ordinary(snap, &q);
    let size = 128 * (8 + 3) + 12 * size_of::<TermId>() as u64;
    let budget = MemoryBudget::new(size).with_accounting();
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    for (held, outcome) in [
        (1, "frontier"),
        (0, "accepted"),
        (size - 1151, "budget"),
        (0, "accepted"),
    ] {
        let pin = budget.try_charge(held).unwrap();
        let (answer, trace) = plan_trace::capture(|| query_with(snap, &q, &opts));
        let stage = trace.iter().find(|l| l.contains(STAGE)).unwrap();
        assert!(stage.contains(&format!("outcome={outcome}")), "{stage}");
        if outcome == "frontier" {
            assert!(stage.contains("passes=2 ") && stage.contains("cells=0 "));
        }
        match answer {
            Ok(a) => assert_eq!(sorted_rows(a), expected),
            Err(e) if held > 0 => assert_eq!(e.kind, QueryErrorKind::ResourceLimit),
            Err(e) => panic!("{e}"),
        }
        assert_eq!(budget.used(), held);
        drop(pin);
    }
    assert_eq!(budget.used(), 0);
    assert_eq!(budget.report().unwrap().peak_reserved_bytes, size);
}

fn cancel_direct(snap: &MemSnap) {
    // The fourth leaf lookup occurs on the direct component in the
    // scatter pass, after the path columns have already been assigned.
    let q = format!(
        "SELECT * {{ {IDENTITY} . <urn:s> <urn:p> ?y . ?x <urn:leaf> ?a . ?z <urn:p> ?y }}"
    );
    let budget = MemoryBudget::new(1 << 20);
    for stop in [None, Some(Interrupt::new())] {
        let reader = Reader::new(snap, Access::FailingCount, stop.as_ref());
        let opts = Options {
            memory_budget: Some(&budget),
            interrupt: stop.as_ref(),
            ..Options::default()
        };
        let err = query_with(&reader, &q, &opts).unwrap_err();
        assert_eq!(
            err.kind,
            if stop.is_some() {
                QueryErrorKind::Cancelled
            } else {
                QueryErrorKind::Storage
            }
        );
        assert_eq!(reader.calls(), 4);
        assert_eq!(budget.used(), 0);
        let clean = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        assert_eq!(
            sorted_rows(query_with(snap, &q, &clean).unwrap()),
            ordinary(snap, &q)
        );
        assert_eq!(budget.used(), 0);
    }
}

fn checked_counts() {
    let snap = graph(1024);
    let axes = "?x <urn:q>/<urn:none>* 1 . ?y <urn:q> 1";
    for (n, tail, expected) in [
        (12, "", Some(1_u128 << 120)),
        (13, "", None),
        (13, " . ?z <urn:missing> 1", Some(0)),
    ] {
        let leaves = (0..n)
            .map(|i| format!(" . ?x <urn:p> ?v{i}"))
            .collect::<String>();
        let q = scalar(&format!("{axes}{leaves}{tail}"));
        let budget = MemoryBudget::new(1 << 20);
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (out, trace) = plan_trace::capture(|| query_with(&snap, &q, &opts));
        let stage = trace.iter().find(|s| s.contains(STAGE)).unwrap();
        assert!(stage.contains("leaf_ids=0 cells=0 "));
        if let Some(mass) = expected {
            assert!(stage.contains("outcome=accepted"));
            assert_eq!(sorted_rows(out.unwrap()), vec![vec![Some(number(mass))]]);
        } else {
            assert!(stage.contains("outcome=overflow"));
            assert!(
                out.unwrap_err()
                    .message
                    .contains("aggregate count overflow")
            );
        }
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn mixed_terminal() {
    const CHILD: &str = "TL_TEST_MIXED_CHILD";
    let Ok(mode) = std::env::var(CHILD) else {
        let name = std::thread::current().name().unwrap().to_owned();
        for mode in ["off", "product", "mixed"] {
            let mut child = Command::new(std::env::current_exe().unwrap());
            child
                .args(["--exact", &name, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_FACTOR_ANCHORS")
                .env_remove("TL_FACTOR_PRODUCT");
            if mode != "off" {
                child.env("TL_FACTOR_ANCHORS", mode);
            }
            let result = child.output().unwrap();
            assert!(
                result.status.success(),
                "{mode} {}\n{}",
                String::from_utf8_lossy(&result.stdout),
                String::from_utf8_lossy(&result.stderr)
            );
        }
        return;
    };
    let snap = fixture();
    if mode == "mixed" {
        bags(&snap);
        boundaries(&snap);
        restart(&snap);
        cancel_direct(&snap);
        checked_counts();
    } else {
        let body = format!("{X} . {DIRECT}");
        compare(&snap, &format!("SELECT * {{ {body} }}"), false);
        compare(&snap, &scalar(&body), false);
    }
}
