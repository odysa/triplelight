use super::*;

fn edge(i: usize, p: &str, v: Literal) -> Triple {
    Triple::new(
        NamedNode::new(format!("urn:s{i}")).unwrap(),
        NamedNode::new(format!("urn:{p}")).unwrap(),
        v,
    )
}

fn check(rows: &[Triple], aggregate: &str, body: &str, route: &str) {
    let q = format!("SELECT ({aggregate} AS ?n) WHERE {{ {body} }}");
    let plain = MemorySnapshot::from_triples(rows.iter().cloned());
    let split = IntegerSnapshot::with_signed_decimals(rows.iter().cloned()).unwrap();
    let opts = Options {
        general_group: true,
        count_pushdown: false,
        range_pushdown: false,
        ..Default::default()
    };
    let reference = results::serialize(&query_with(&plain, &q, &opts).unwrap()).1;
    let (result, trace) = triplelight_exec::plan_trace::capture(|| run(&split, &q, true));
    assert_eq!(reference, result, "{q}: {trace:?}");
    let chosen = trace
        .iter()
        .flat_map(|l| l.split_whitespace())
        .filter_map(|t| t.strip_prefix("strategy="))
        .find(|s| s.starts_with("numeric-star-"));
    assert_eq!(chosen.unwrap_or("ordinary"), route, "{q}: {trace:?}");
}

#[test]
fn residual_decimal_can_exceed_an_unbounded_integer_cut() {
    let data = [
        edge(1, "p", decimal("100000000000000000000.1")),
        edge(1, "p", decimal("-100000000000000000000.9")),
        edge(1, "q", integer("1")),
    ];
    for cmp in [">", "<"] {
        check(
            &data,
            "COUNT(*)",
            &format!("?s <urn:p> ?x . ?s <urn:q> ?y FILTER(?x {cmp} 0)"),
            "numeric-star-merge",
        );
    }
}

#[test]
fn selective_union_deduplicates_centers_but_preserves_each_degree() {
    let mut data = Vec::new();
    for i in 0..512 {
        data.extend([
            edge(i, "p", integer("5")),
            edge(i, "q", integer("2")),
            edge(i, "r", decimal("+2.50")),
        ]);
    }
    for i in [8, 215, 510] {
        data.extend([
            edge(i, "p", integer("1")),
            edge(i, "p", decimal("+1.00")),
            edge(i, "p", integer("01")),
            edge(i, "q", integer("3")),
            edge(i, "r", decimal("-0.25")),
        ]);
    }
    data.push(edge(8, "p", integer("1")));
    let star = "?s <urn:p> ?x . ?s <urn:q> ?y . ?s <urn:r> ?z";
    for agg in [
        "COUNT(*)", "SUM(?x)", "AVG(?z)", "SUM(?y)", "MAX(?z)", "MIN(?y)",
    ] {
        for (filter, route) in [
            ("?x = 1", "numeric-star-seek"),
            ("?x > 0 && ?z > 0", "numeric-star-merge"),
            ("?x < 0 && ?x > 1", "numeric-star-seek"),
        ] {
            check(&data, agg, &format!("{star} FILTER({filter})"), route);
        }
    }
}

#[test]
fn correlations_and_unsupported_filters_are_not_independent() {
    let data = [edge(1, "p", integer("1")), edge(1, "q", integer("2"))];
    for body in [
        "?s <urn:p> ?x . ?s <urn:q> ?x FILTER(?x > 0)",
        "?s <urn:p> ?x . ?x <urn:q> ?y FILTER(?x > 0)",
        "?s <urn:p> ?x . ?s <urn:q> ?y FILTER(?x < ?y)",
        "?s <urn:p> ?x . ?s <urn:q> ?y FILTER(?x = 1 || ?y = 2)",
    ] {
        check(&data, "COUNT(*)", body, "ordinary");
    }
}

#[test]
fn billion_bag_uses_only_arm_state() {
    let rows = ["p", "q", "r"]
        .into_iter()
        .flat_map(|p| (0..1000).map(move |i| edge(1, p, Literal::from(i as i64))));
    let snap = IntegerSnapshot::with_signed_decimals(rows).unwrap();
    for (agg, expected) in [("SUM(?x)", "499500000000"), ("COUNT(*)", "1000000000")] {
        let budget = MemoryBudget::new(512).with_accounting();
        let opts = Options {
            numeric_range_pushdown: true,
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let q = format!(
            "SELECT ({agg} AS ?n) WHERE {{ ?s <urn:p> ?x . ?s <urn:q> ?y . ?s <urn:r> ?z }}"
        );
        let (result, trace) =
            triplelight_exec::plan_trace::capture(|| query_with(&snap, &q, &opts).unwrap());
        assert!(trace.iter().any(|s| s.contains("numeric-star-merge")));
        let json = results::serialize(&result).1;
        assert!(json.contains(&format!(r#""value":"{expected}""#)), "{json}");
        assert!((1..=512).contains(&budget.report().unwrap().peak_reserved_bytes));
    }
}

#[test]
fn repeated_predicate_keeps_independent_variables_and_ambiguous_extrema_decline() {
    let data = [edge(1, "p", integer("1")), edge(1, "p", integer("01"))];
    let body = "?s <urn:p> ?x . ?s <urn:p> ?y FILTER(?x = 1)";
    check(&data, "COUNT(*)", body, "numeric-star-merge");
    // Equal-valued terms can have different physical orders in the two
    // stores. Neither occurrence order is a portable lexical oracle.
    let q = format!("SELECT (MIN(?y) AS ?n) WHERE {{ {body} }}");
    let split = IntegerSnapshot::with_signed_decimals(data).unwrap();
    let (actual, trace) = triplelight_exec::plan_trace::capture(|| run(&split, &q, true));
    assert!(!trace.iter().any(|s| s.contains("numeric-star-")));
    assert_eq!(actual, run(&split, &q, false));
    assert!(actual.contains(r#""value":"1""#) || actual.contains(r#""value":"01""#));
}
