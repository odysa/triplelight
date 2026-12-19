//! Compare weighted GROUP BY with full bag enumeration. Eligible queries order by their unique key.
use triplelight::exec::{Options, QueryResult, plan_trace, query_with};
use triplelight::storage::MemorySnapshot;
use triplelight_rdf::{Literal, NamedNode, Term};

fn compare(snap: &MemorySnapshot, q: &str, strategy: Option<&str>) -> Vec<Vec<Option<Term>>> {
    let run = |count_pushdown| {
        let opts = Options {
            count_pushdown,
            ..Default::default()
        };
        let QueryResult::Solutions { vars, rows } = query_with(snap, q, &opts).unwrap() else {
            panic!("expected SELECT")
        };
        (vars, rows)
    };
    let (actual, trace) = plan_trace::capture(|| run(true));
    assert_eq!(actual, run(false), "{q}");
    let chosen = trace
        .iter()
        .flat_map(|line| line.split_whitespace())
        .filter_map(|word| word.strip_prefix("strategy="))
        .find(|s| s.starts_with("count-weighted"));
    assert_eq!(chosen, strategy, "{q}\n{trace:?}");
    actual.1
}

fn graph() -> MemorySnapshot {
    let data = r#"
        @prefix : <urn:> .
        :a :key :x, :y ; :date 0, 1, 2, "not a number" .
        :b :key :x ; :date 2, 3 .
        :c :key :z ; :date 3 .
        :d :key :x .
        :e :date 1, 2 .
        :u :link :a, :b .
        :v :link :a, :c .
    "#;
    MemorySnapshot::from_turtle(data.as_bytes()).unwrap()
}

#[test]
fn independent_spokes_multiply_in_either_direction() {
    let snap = graph();
    let star = "?c <urn:key> ?k . ?c <urn:date> ?d . ?u <urn:link> ?c";
    for (key, count) in [("?c", "*"), ("?k", "?d"), ("?u", "?c")] {
        let q = format!(
            "SELECT {key} (COUNT({count}) AS ?n) WHERE {{ {star} }} GROUP BY {key} ORDER BY {key}"
        );
        compare(&snap, &q, Some("count-weighted"));
    }
}

#[test]
fn overlapping_filters_count_each_lane_before_having() {
    let snap = graph();
    let q = "SELECT ?k ?a ?b WHERE {
        { SELECT ?k (COUNT(?c) AS ?a) WHERE {
            ?c <urn:key> ?k . ?c <urn:date> ?d FILTER(?d <= 2)
        } GROUP BY ?k }
        { SELECT ?k (COUNT(?c) AS ?b) WHERE {
            ?c <urn:key> ?k . ?c <urn:date> ?d FILTER(?d >= 2)
        } GROUP BY ?k HAVING (COUNT(?c) > 1) }
    } ORDER BY ?k";
    // ?y fails HAVING, ?z has no first-window group and a nonnumeric date passes neither filter.
    let rows = compare(&snap, q, Some("count-weighted-pair"));
    assert_eq!(
        rows,
        vec![vec![
            Some(NamedNode::new("urn:x").unwrap().into()),
            Some(Literal::from(4_i64).into()),
            Some(Literal::from(3_i64).into())
        ]]
    );
}

#[test]
fn bsbm_q3_joins_by_product_even_when_different_reviews_supply_the_counts() {
    let data = r#"
        @prefix b: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/> .
        @prefix dc: <http://purl.org/dc/elements/1.1/> .
        @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
        <urn:a> b:reviewFor <urn:x>, <urn:y> ; dc:date "2008-04-26"^^xsd:date .
        <urn:b> b:reviewFor <urn:x> ; dc:date "2008-03-29"^^xsd:date .
        <urn:c> b:reviewFor <urn:y> ; dc:date "2008-05-24"^^xsd:date .
    "#;
    let snap = MemorySnapshot::from_turtle(data.as_bytes()).unwrap();
    let q = include_str!("../../bench/profile/v4/queries/bi100/m002_p01_q3.rq");
    let rows = compare(&snap, q, Some("count-weighted-pair"));
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0][0], Some(NamedNode::new("urn:x").unwrap().into()));
}

#[test]
fn a_center_can_span_scan_batches() {
    let mut data = String::from("<urn:a> <urn:key> <urn:x>, <urn:y> .\n");
    for i in 0..8200 {
        data.push_str(&format!(
            "<urn:a> <urn:date> {i} .\n<urn:b{i}> <urn:key> <urn:z> .\n"
        ));
    }
    let snap = MemorySnapshot::from_turtle(data.as_bytes()).unwrap();
    let q = "SELECT ?k (COUNT(*) AS ?n) WHERE {
        ?c <urn:key> ?k . ?c <urn:date> ?d FILTER(?d >= 4095)
    } GROUP BY ?k ORDER BY ?k";
    let rows = compare(&snap, q, Some("count-weighted"));
    assert_eq!(rows.len(), 2);
    assert!(
        rows.iter()
            .all(|r| r[1] == Some(Literal::from(4105_i64).into()))
    );
}

#[test]
fn dependent_leaves_volatile_filters_and_order_sensitive_consumers_fall_back() {
    let snap = graph();
    let star = "?c <urn:key> ?k . ?c <urn:date> ?d";
    for (arg, extra, suffix) in [
        ("DISTINCT ?d", "", "ORDER BY ?k"),
        ("?unused", "", "ORDER BY ?k"),
        ("*", "FILTER(?d != ?k)", "ORDER BY ?k"),
        ("*", "FILTER(?d + RAND() >= 0)", "ORDER BY ?k"),
        ("*", ". ?u <urn:link> ?k", "ORDER BY ?k"),
        ("*", "", "LIMIT 1"),
    ] {
        let q = format!(
            "SELECT ?k (COUNT({arg}) AS ?n) WHERE {{ {star} {extra} }} GROUP BY ?k {suffix}"
        );
        compare(&snap, &q, None);
    }
}

#[test]
fn products_can_exceed_addressable_memory_but_not_the_count_domain() {
    let data = b"<urn:a> <urn:p> <urn:x> .\n<urn:a> <urn:p> <urn:y> .\n<urn:b> <urn:q> <urn:z> .";
    let snap = MemorySnapshot::from_ntriples(&data[..]).unwrap();
    let star = (0..63)
        .map(|i| format!("?s <urn:p> ?x{i} . "))
        .collect::<String>();
    let run = |extra: &str| {
        let q = format!("SELECT ?s (COUNT(*) AS ?n) WHERE {{ {star} {extra} }} GROUP BY ?s");
        query_with(&snap, &q, &Options::default())
    };
    let QueryResult::Solutions { rows, .. } = run("").unwrap() else {
        panic!()
    };
    let Some(Term::Literal(n)) = &rows[0][1] else {
        panic!()
    };
    assert_eq!(n.value(), (1u64 << 63).to_string());
    let err = run("?s <urn:p> ?x63").err().unwrap();
    assert!(err.message.contains("aggregate count overflow"));
    // No complete binding reaches this product. An overflow here would be spurious.
    let QueryResult::Solutions { rows, .. } = run("?s <urn:p> ?x63 . ?s <urn:q> ?z").unwrap()
    else {
        panic!()
    };
    assert!(rows.is_empty());
}

#[test]
fn rejected_values_do_not_exhaust_the_budget_on_optional_memos() {
    use triplelight::exec::MemoryBudget;
    let mut data = String::new();
    for i in 0..256 {
        data.push_str(&format!(
            "<urn:a> <urn:date> {i} .\n<urn:a> <urn:key> <urn:k{i}> .\n"
        ));
    }
    let snap = MemorySnapshot::from_turtle(data.as_bytes()).unwrap();
    let q = "SELECT ?k (COUNT(*) AS ?n) WHERE { ?c <urn:date> ?d . ?c <urn:key> ?k FILTER(?d < 0) } GROUP BY ?k";
    let budget = MemoryBudget::new(1024);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let QueryResult::Solutions { rows, .. } = query_with(&snap, q, &opts).unwrap() else {
        panic!()
    };
    assert!(rows.is_empty());
    assert_eq!(budget.used(), 0);
}
