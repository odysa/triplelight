use super::*;
use triplelight_exec::{MemoryBudget, Options, query_with, results};
use triplelight_rdf::{Literal, NamedNode};

fn triple(i: usize, value: impl Into<Term>) -> Triple {
    Triple::new(
        NamedNode::new(format!("urn:s{i}")).unwrap(),
        NamedNode::new("urn:p").unwrap(),
        value.into(),
    )
}
fn integer(text: &str) -> Literal {
    Literal::new_typed_literal(text, xsd::INTEGER)
}
fn count(filter: &str) -> String {
    format!("SELECT (COUNT(*) AS ?n) WHERE {{ ?s <urn:p> ?o FILTER({filter}) }}")
}
fn run(s: &impl Snapshot, q: &str, on: bool) -> String {
    let opts = Options {
        numeric_range_pushdown: on,
        ..Default::default()
    };
    results::serialize(&query_with(s, q, &opts).unwrap()).1
}

#[test]
fn lexical_membership_and_residuals() {
    let mut triples: Vec<_> = [
        "-576460752303423488",
        "-0",
        "0",
        "05",
        "+5",
        "5",
        "5",
        "6",
        "576460752303423487",
        "576460752303423488",
        "abc",
        "9007199254740993",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, t)| triple(i, integer(t)))
    .collect();
    triples.extend([
        triple(20, Literal::new_typed_literal("5.0", xsd::DECIMAL)),
        triple(21, Literal::new_typed_literal("NaN", xsd::DOUBLE)),
        triple(22, Literal::new_simple_literal("5")),
        triple(23, NamedNode::new("urn:value").unwrap()),
        triple(24, integer("05")),
        triple(25, Literal::new_typed_literal("5E0", xsd::DOUBLE)),
    ]);
    triples.push(triples[5].clone());
    let snap = IntegerSnapshot::try_from_triples(triples.clone()).unwrap();
    for t in &triples {
        let id = snap.lookup(&t.object).unwrap().unwrap();
        assert_eq!(snap.resolve(id).unwrap(), t.object);
        if id_tag::of(id) == id_tag::INLINE_INT {
            assert!(snap.0.lookup(&t.object).unwrap().is_none())
        }
    }
    let missing: Term = integer("7").into();
    assert_eq!(snap.lookup(&missing).unwrap(), None);
    let absent = encode(missing.as_ref(), false).unwrap();
    assert!(snap.with_term(absent, &mut |_| panic!()).is_err());
    let reference = MemorySnapshot::from_triples(triples);
    for filter in [
        "?o = 5",
        "?o > 5",
        "5 > ?o",
        "5 >= ?o",
        "?o <= 5",
        "?o < 6 && 5 <= ?o",
        "?o > 6 && ?o <= 5",
        "?o >= -576460752303423488",
        "?o <= 576460752303423487",
        "?o > 9007199254740992",
        "?o < 576460752303423488",
        "?o = 5 || ?o = 6",
        "sameTerm(?o,5)",
        "?o = 5 && ?s = <urn:s5>",
    ] {
        let q = count(filter);
        let expected = run(&reference, &q, false);
        assert_eq!(run(&snap, &q, false), expected, "storage {filter}");
        assert_eq!(run(&snap, &q, true), expected, "pushdown {filter}");
    }
    for q in [
        "SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s",
        "SELECT (COUNT(*) AS ?n) WHERE { ?o <urn:p> ?o FILTER(?o > 0) }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:p> 5 }",
    ] {
        assert_eq!(run(&snap, q, true), run(&reference, q, false), "{q}");
    }
}

#[test]
fn pure_count_has_only_one_output_id_charge() {
    let snap =
        IntegerSnapshot::try_from_triples((0..1000).map(|i| triple(i, integer(&i.to_string()))))
            .unwrap();
    let budget = MemoryBudget::new(8).with_accounting();
    let q = count("10 <= ?o && ?o < 990");
    let opts = Options {
        numeric_range_pushdown: true,
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let result = query_with(&snap, &q, &opts).unwrap();
    assert_eq!(results::serialize_tsv(&result).unwrap().1.trim(), "?n\n980");
    assert_eq!(budget.report().unwrap().peak_reserved_bytes, 8);
}

#[test]
fn repeated_exceptions_are_compared_once_per_object() {
    let snap = IntegerSnapshot::try_from_triples(
        ["05", "05", "5", "+5", "6", "6"]
            .into_iter()
            .enumerate()
            .map(|(i, t)| triple(i, integer(t))),
    )
    .unwrap();
    for (filter, n) in [
        ("?o = 5", 4),
        ("?o > 5", 2),
        ("?o >= 5", 6),
        ("?o < 5", 0),
        ("?o <= 5", 4),
        ("5 < ?o", 2),
        ("5 <= ?o", 6),
        ("5 > ?o", 0),
        ("5 >= ?o", 4),
        ("5 = ?o", 4),
    ] {
        let (_, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &count(filter), true));
        let expected = format!("canonical=3 residual_rows=3 residual_terms=2 matches={n}");
        assert!(
            trace
                .iter()
                .any(|line| line.contains("strategy=integer-range-count")
                    && line.contains(&expected)),
            "{filter} {trace:?}"
        );
    }
}

#[test]
fn residual_only_extremes_obey_integer_order() {
    let triples: Vec<_> = [
        "-9223372036854775808",
        "-576460752303423489",
        "-0",
        "+0",
        "000",
        "576460752303423488",
        "9223372036854775807",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, t)| triple(i, integer(t)))
    .collect();
    let reference = MemorySnapshot::from_triples(triples.clone());
    let snap = IntegerSnapshot::try_from_triples(triples).unwrap();
    for (filter, n) in [
        ("?o < -576460752303423488", 2),
        ("?o > 576460752303423487", 2),
        ("?o = 0", 3),
        ("?o > 0 && ?o < 0", 0),
        ("0 < ?o && ?o <= 1", 0),
    ] {
        let q = count(filter);
        let (result, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
        assert_eq!(result, run(&reference, &q, false));
        assert!(
            trace.iter().any(|line| line.contains(&format!(
                "canonical=0 residual_rows=7 residual_terms=7 matches={n} general=0"
            ))),
            "{filter} {trace:?}"
        );
    }
}

#[test]
fn signed_decimal_scale_is_identity_but_not_value_order() {
    let mut triples: Vec<_> = [
        "-1.001",
        "-1",
        "-0.50",
        "-0",
        "+0",
        "+0.00",
        "+0.000000000000001",
        "+0.8",
        "+1",
        "+1.0",
        "+1.00",
        "01.00",
        "+001",
        "1.0000000000000001",
        "+1.0000000000000001",
        "+999999999999999",
        "+1000000000000000",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, t)| triple(i, Literal::new_typed_literal(t, xsd::DECIMAL)))
    .collect();
    triples.extend([
        triple(31, integer("1")),
        triple(32, integer("01")),
        triple(33, Literal::new_simple_literal("1")),
    ]);
    let snap = IntegerSnapshot::with_signed_decimals(triples.clone()).unwrap();
    for t in &triples {
        let id = snap.lookup(&t.object).unwrap().unwrap();
        assert_eq!(snap.resolve(id).unwrap(), t.object);
    }
    let reference = MemorySnapshot::from_triples(triples);
    for filter in [
        "?o = 1",
        "?o = 0",
        "?o = -1",
        "?o < 1",
        "0 < ?o && ?o < 1",
        "?o > -1 && ?o <= 0",
        "?o >= 1 && ?o < 1",
        "?o < -999999999999999",
        "?o >= 1000000000000000",
        "?o >= -576460752303423488",
        "?o <= 576460752303423487",
        "sameTerm(?o,\"+1.00\"^^<http://www.w3.org/2001/XMLSchema#decimal>)",
    ] {
        let q = count(filter);
        assert_eq!(run(&snap, &q, true), run(&reference, &q, false), "{q}");
    }
}

fn check_fold(triples: Vec<Triple>, agg: &str, filter: &str, expected_path: bool) {
    let q = format!("SELECT ({agg}(?o) AS ?n) WHERE {{ ?s <urn:p> ?o {filter} }}");
    let snap = IntegerSnapshot::with_signed_decimals(triples.clone()).unwrap();
    let (result, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
    assert_eq!(
        trace
            .iter()
            .any(|s| s.contains("strategy=numeric-interval-fold")),
        expected_path,
        "{q}: {trace:?}"
    );
    assert_eq!(result, run(&snap, &q, false), "{q} same snapshot");
    if expected_path {
        let reference = MemorySnapshot::from_triples(triples);
        let opts = Options {
            general_group: true,
            count_pushdown: false,
            ..Default::default()
        };
        let oracle = results::serialize(&query_with(&reference, &q, &opts).unwrap()).1;
        assert_eq!(result, oracle, "{q} general evaluator");
    }
}

fn decimal(text: &str) -> Literal {
    Literal::new_typed_literal(text, xsd::DECIMAL)
}

#[test]
fn compressed_folds_preserve_bags_and_empty_groups() {
    let data = vec![
        triple(0, integer("-7")),
        triple(1, decimal("-1.100")),
        triple(2, decimal("+0.25")),
        triple(3, decimal("+0.25")),
        triple(4, decimal("+0.250")),
        triple(5, integer("+1")),
        triple(6, decimal("1.75")),
        triple(7, decimal("+10.01")),
        triple(7, decimal("+10.01")),
    ];
    for agg in ["SUM", "AVG", "MIN", "MAX"] {
        for filter in [
            "",
            "FILTER(?o > 20)",
            "FILTER(?o >= -7 && ?o <= 2)",
            "FILTER(?o < 1 && ?o > -2)",
            "FILTER(?o > 0 && ?o < 1)",
        ] {
            check_fold(data.clone(), agg, filter, true);
        }
    }
}

#[test]
fn unsafe_prefixes_and_mixed_arithmetic_decline() {
    for agg in ["SUM", "AVG"] {
        let mut data: Vec<_> = (0..17)
            .map(|i| triple(i, integer("576460752303423487")))
            .collect();
        data.push(triple(17, integer("-576460752303423487")));
        check_fold(data, agg, "", false);
        check_fold(
            vec![
                triple(1, decimal("+35999999999999999")),
                triple(2, decimal("+0.000000000000001")),
            ],
            agg,
            "",
            false,
        );
        check_fold(
            vec![
                triple(1, integer("1")),
                triple(2, Literal::new_typed_literal("0.5", xsd::FLOAT)),
            ],
            agg,
            "",
            false,
        );
        check_fold(
            vec![
                triple(1, integer("1")),
                triple(2, Literal::new_simple_literal("oops")),
            ],
            agg,
            "",
            false,
        );
    }
}

#[test]
fn lexical_ties_select_the_original_pso_witness() {
    for agg in ["MIN", "MAX"] {
        check_fold(
            vec![triple(0, decimal("-0.00")), triple(1, decimal("+0"))],
            agg,
            "",
            true,
        );
        check_fold(
            vec![triple(1, integer("2")), triple(2, decimal("+2.0"))],
            agg,
            "",
            true,
        );
    }
}

#[test]
fn tied_extrema_follow_subject_order_across_residual_and_inline_runs() {
    let forms = [
        decimal("+1.00"),
        integer("1"),
        decimal("1.0"),
        decimal("+1"),
        decimal("+1.0"),
        integer("+1"),
    ];
    for rotation in 0..forms.len() {
        let mut data: Vec<_> = forms
            .iter()
            .cycle()
            .skip(rotation)
            .take(forms.len())
            .enumerate()
            .map(|(i, t)| triple(i, t.clone()))
            .collect();
        data.push(triple(20, forms[rotation].clone()));
        for agg in ["MIN", "MAX"] {
            check_fold(data.clone(), agg, "FILTER(?o = 1)", true);
        }
    }
    let same =
        IntegerSnapshot::with_signed_decimals(forms.into_iter().map(|t| triple(0, t))).unwrap();
    for agg in ["MIN", "MAX"] {
        let q = format!("SELECT ({agg}(?o) AS ?n) WHERE {{?s <urn:p> ?o}}");
        let (result, trace) = triplelight_exec::plan_trace::capture(|| run(&same, &q, true));
        assert_eq!(result, run(&same, &q, false));
        assert!(
            trace
                .iter()
                .any(|s| s.contains("strategy=numeric-interval-fold"))
        );
    }
}

#[test]
fn pure_folds_need_only_a_single_reserved_output_id() {
    let snapshot = IntegerSnapshot::with_signed_decimals(
        (0..4096).map(|i| triple(i, decimal(if i % 2 == 0 { "+1.25" } else { "-0.25" }))),
    )
    .unwrap();
    for (agg, n) in [
        ("SUM", "2048.0"),
        ("AVG", "0.5"),
        ("MIN", "-0.25"),
        ("MAX", "+1.25"),
    ] {
        let budget = MemoryBudget::new(8).with_accounting();
        let q = format!("SELECT ({agg}(?o) AS ?n) WHERE {{ ?s <urn:p> ?o }}");
        let opts = Options {
            numeric_range_pushdown: true,
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let result = query_with(&snapshot, &q, &opts).unwrap();
        let expected = results::serialize(&triplelight_exec::QueryResult::Solutions {
            vars: vec![triplelight_rdf::Variable::new("n").unwrap()],
            rows: vec![vec![Some(decimal(n).into())]],
        })
        .1;
        assert_eq!(results::serialize(&result).1, expected);
        assert_eq!(budget.report().unwrap().peak_reserved_bytes, 8);
    }
}

mod stars;

#[test]
fn residual_ranks_are_complete_budgeted_and_count_only() {
    let mut rows: Vec<_> = [
        "-9223372036854775808",
        "-0",
        "+0",
        "0",
        "+5",
        "05",
        "5",
        "05",
        "9223372036854775807",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, s)| triple(i, integer(s)))
    .collect();
    rows.push(rows[5].clone());
    rows.push(triple(20, Literal::new_typed_literal("+5.2", xsd::DECIMAL)));
    let make = |limit| {
        IntegerSnapshot::with_signed_decimals(rows.clone())
            .unwrap()
            .with_residual_ranks(limit)
            .unwrap()
    };
    let snap = make(usize::MAX);
    let p = snap
        .lookup(&NamedNode::new("urn:p").unwrap().into())
        .unwrap()
        .unwrap();
    let ranks = [i64::MIN, 0, 0, 5, 5, 5, i64::MAX];
    let need = size_of::<Ranks>() + size_of_val(&ranks);
    assert_eq!(snap.residual_rank_bytes(), need);
    assert_eq!(
        make(need).integer_residual_count(p, (i64::MIN, false)..(i64::MAX, true)),
        Some(ranks.len())
    );
    assert_eq!(
        make(need - 1).integer_residual_count(p, (i64::MIN, false)..(i64::MAX, true)),
        None
    );
    assert_eq!(make(0).residual_rank_bytes(), 0);
    let plain = MemorySnapshot::from_triples(rows);
    for filter in [
        "?o=5",
        "?o=0",
        "?o>5",
        "?o<0",
        "?o>=0 && ?o<=5",
        "?o>5 && ?o<5",
        "6>?o && ?o>5",
        "?o>=5 && ?o<6",
        "sameTerm(?o, \"05\"^^<http://www.w3.org/2001/XMLSchema#integer>)",
    ] {
        let q = count(filter);
        assert_eq!(run(&snap, &q, true), run(&plain, &q, false), "{q}");
    }
    for aggregate in ["SUM(?o)", "AVG(?o)", "COUNT(DISTINCT ?o)"] {
        let q = count("?o >= 0 && ?o <= 5").replace("COUNT(*)", aggregate);
        assert_eq!(run(&snap, &q, true), run(&plain, &q, false), "{q}");
    }
}

#[test]
fn unrepresentable_residual_declines_only_its_predicate() {
    for bad in [
        integer("++1"),
        Literal::new_typed_literal("5.2e4", xsd::DECIMAL),
        Literal::new_typed_literal("0.00000000000000000000000000001", xsd::DECIMAL),
        Literal::new_typed_literal("79228162514264337593543950336", xsd::DECIMAL),
        integer("9223372036854775808"),
        integer("1.2"),
        Literal::new_simple_literal("1"),
        Literal::new_typed_literal("1", xsd::DOUBLE),
    ] {
        let mut other = triple(3, integer("01"));
        other.predicate = NamedNode::new("urn:other").unwrap();
        let rows = vec![triple(1, integer("01")), triple(2, bad), other];
        let snap = IntegerSnapshot::try_from_triples(rows.clone())
            .unwrap()
            .with_residual_ranks(1024)
            .unwrap();
        let id = |s| {
            snap.lookup(&NamedNode::new(s).unwrap().into())
                .unwrap()
                .unwrap()
        };
        assert_eq!(
            snap.integer_residual_count(id("urn:p"), (1, false)..(1, true)),
            None
        );
        assert_eq!(
            snap.integer_residual_count(id("urn:other"), (1, false)..(1, true)),
            Some(1)
        );
        let q = count("?o = 1");
        assert_eq!(
            run(&snap, &q, true),
            run(&MemorySnapshot::from_triples(rows), &q, false)
        );
    }
}

#[test]
fn cumulative_counts_cover_every_boundary_and_keep_alias_multiplicities() {
    let terms = ["+0", "-0", "-03", "+5", "05", "005", "0001"];
    let rows: Vec<_> = (0..101)
        .map(|i| triple(i, integer(terms[i % terms.len()])))
        .collect();
    let need = size_of::<Ranks>() + terms.len() * size_of::<(i64, usize)>();
    let make = |b| {
        IntegerSnapshot::try_from_triples(rows.clone())
            .unwrap()
            .with_residual_ranks(b)
            .unwrap()
    };
    let snap = make(need);
    assert_eq!(snap.residual_rank_bytes(), need);
    assert_eq!(make(need - 1).residual_rank_bytes(), 0);
    let p = snap
        .lookup(&NamedNode::new("urn:p").unwrap().into())
        .unwrap()
        .unwrap();
    for lo in -4..=6 {
        for hi in -4..=6 {
            for (l, h) in [(false, false), (true, true), (false, true), (true, false)] {
                let cuts = (lo, l)..(hi, h);
                let expected = (0..101)
                    .filter(|&i| {
                        cuts.contains(&(terms[i % terms.len()].parse::<i64>().unwrap(), false))
                    })
                    .count();
                assert_eq!(snap.integer_residual_count(p, cuts), Some(expected));
            }
        }
    }
    let q = count("?o = 5");
    let (answer, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
    assert_eq!(answer, run(&MemorySnapshot::from_triples(rows), &q, false));
    assert!(
        trace
            .iter()
            .any(|line| line.contains("ranked_rows=101") && line.contains("residual_terms=0"))
    );
}

#[test]
fn integer_cuts_are_exact_for_negative_fractions_aliases_and_blank_nodes() {
    let values = [
        "-79228162514264337593543950335",
        "-1.999",
        "-1.000",
        "-0.001",
        "-0.0000",
        "0.0",
        "+0.0",
        "0.0000000000000000000000000001",
        "0.01",
        "1.0",
        "1.00000000000000000000000000000",
        "5.2",
        "79228162514264337593543950335",
    ];
    for repetitions in [1, 4] {
        let mut rows: Vec<_> = (0..values.len() * repetitions)
            .map(|i| {
                triple(
                    i,
                    Literal::new_typed_literal(values[i % values.len()], xsd::DECIMAL),
                )
            })
            .collect();
        rows.push(triple(80, triplelight_rdf::BlankNode::new("b").unwrap()));
        rows.push(triple(81, integer("+01")));
        rows.push(triple(82, integer("0")));
        let snap = IntegerSnapshot::with_signed_decimals(rows.clone())
            .unwrap()
            .with_residual_ranks(4096)
            .unwrap();
        let plain = MemorySnapshot::from_triples(rows);
        assert!(snap.residual_rank_bytes() > 0);
        for bound in [
            "-576460752303423488",
            "-2",
            "-1",
            "0",
            "1",
            "2",
            "5",
            "576460752303423487",
        ] {
            for op in [">", ">=", "=", "<=", "<"] {
                let q = count(&format!("?o {op} {bound}"));
                let (value, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
                assert_eq!(value, run(&plain, &q, false), "{q}");
                assert!(
                    trace.iter().any(|line| line.contains("ranked_rows=")),
                    "{q} {trace:?}"
                );
            }
        }
        let p = snap
            .lookup(&NamedNode::new("urn:p").unwrap().into())
            .unwrap()
            .unwrap();
        assert_eq!(
            snap.integer_residual_count(p, (0, false)..(1 << 59, true)),
            None
        );
    }
}

#[test]
fn subtotal_budget_signed_ranges_and_lexical_aliases() {
    let mut rows: Vec<_> = [
        "-3.10", "-3.09", "-0.9", "-0", "0.00", "1.2", "1.20", "+1.200", "+1.200", "2.0001",
        "2.01", "3.0",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, s)| triple(i, Literal::new_typed_literal(s, xsd::DECIMAL)))
    .collect();
    rows.push(rows[0].clone());
    rows.push(triple(
        20,
        triplelight_rdf::BlankNode::new("blank").unwrap(),
    ));
    let make = |b| {
        IntegerSnapshot::with_signed_decimals(rows.clone())
            .unwrap()
            .with_decimal_totals(b)
            .unwrap()
    };
    let snap = make(usize::MAX);
    let size = snap.decimal_totals_bytes();
    assert!(size > 0);
    assert_eq!(make(size - 1).decimal_totals_bytes(), 0);
    assert_eq!(make(size).decimal_totals_bytes(), size);
    let plain = MemorySnapshot::from_triples(rows);
    for expr in [
        "?o>=-4",
        "?o<0",
        "?o=-3",
        "?o<=0 && ?o>=0",
        "1<?o && ?o<2",
        "?o>1 && ?o<1",
        "?o>=2 && ?o<3",
        "?o > -4 && ?o < -3",
        "?o > -1 && ?o < 0",
    ] {
        for op in ["SUM(?o)", "AVG(?o)"] {
            let q = count(expr).replace("COUNT(*)", op);
            let (answer, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
            assert_eq!(answer, run(&plain, &q, false), "{q}");
            assert!(
                trace
                    .iter()
                    .any(|r| r.contains("strategy=decimal-cut-subtotals")),
                "{q} {trace:?}"
            );
        }
    }
    for q in [
        count("?o>=0").replace("COUNT(*)", "SUM(DISTINCT ?o)"),
        count("?o>1.1").replace("COUNT(*)", "SUM(?o)"),
        "SELECT (SUM(?o) AS ?n) WHERE { ?s <urn:p> ?o }".to_owned(),
    ] {
        let (answer, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
        assert_eq!(answer, run(&plain, &q, false), "{q}");
        assert!(
            !trace
                .iter()
                .any(|r| r.contains("strategy=decimal-cut-subtotals"))
        );
    }
}

#[test]
fn late_mass_refusal_leaves_no_partial_sum() {
    let rows: Vec<_> = [
        "9000000000000.0",
        "-9000000000000",
        "-0.00000000000000000001",
        "1.25",
    ]
    .into_iter()
    .enumerate()
    .map(|(i, v)| triple(i, Literal::new_typed_literal(v, xsd::DECIMAL)))
    .collect();
    let snap = IntegerSnapshot::with_signed_decimals(rows.clone())
        .unwrap()
        .with_decimal_totals(4096)
        .unwrap();
    let plain = MemorySnapshot::from_triples(rows);
    for (expr, used) in [
        ("?o < 10000000000000", false),
        ("?o>=0", true),
        ("?o>-1 && ?o<2", true),
    ] {
        let q = count(expr).replace("COUNT(*)", "SUM(?o)");
        let (answer, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
        assert_eq!(answer, run(&plain, &q, false), "{q}");
        assert_eq!(
            trace
                .iter()
                .any(|r| r.contains("strategy=decimal-cut-subtotals")),
            used,
            "{q}"
        );
    }
}

#[test]
fn unsupported_totals_decline_the_whole_predicate() {
    for invalid in [
        integer("1"),
        integer("+1"),
        Literal::new_typed_literal("1e5", xsd::DECIMAL),
        Literal::new_typed_literal("1.5", xsd::DOUBLE),
    ] {
        let rows = vec![
            triple(0, Literal::new_typed_literal("+1.25", xsd::DECIMAL)),
            triple(1, invalid),
        ];
        let snap = IntegerSnapshot::with_signed_decimals(rows)
            .unwrap()
            .with_decimal_totals(4096)
            .unwrap();
        assert_eq!(snap.decimal_totals_bytes(), 0);
    }
}

#[test]
fn overflow_requires_irreducible_coefficient_not_just_large_mass() {
    for (terms, overflow) in [
        (["79228162514264337593543950335", "1"], true),
        (["79228162514264337593543950335", "-1"], false),
        (["9000000000000", "0.00000000000000001"], true),
        (["7922816251426433759354395033.5", "0.5"], false),
        (
            [
                "9000000000000000000000000",
                "0.0000000000000000000000000001",
            ],
            false,
        ),
    ] {
        let rows: Vec<_> = terms
            .into_iter()
            .enumerate()
            .map(|(i, s)| triple(i, Literal::new_typed_literal(s, xsd::DECIMAL)))
            .collect();
        let plain = MemorySnapshot::from_triples(rows.clone());
        let snap = IntegerSnapshot::with_signed_decimals(rows)
            .unwrap()
            .with_decimal_totals(4096)
            .unwrap();
        for op in ["SUM(?o)", "AVG(?o)"] {
            let q = count("?o >= -1").replace("COUNT(*)", op);
            let (answer, trace) = triplelight_exec::plan_trace::capture(|| run(&snap, &q, true));
            assert_eq!(answer, run(&plain, &q, false), "{q} {terms:?}");
            assert_eq!(
                trace.iter().any(|r| r.contains("sum_overflow=1")),
                overflow,
                "{terms:?} {trace:?}"
            );
        }
    }
}
