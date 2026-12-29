//! Terminal bridge acceptance and fallback are observable through query results
//! and EXPLAIN. Exercise both at the SELECT boundary, above the rank kernel.

#[test]
fn covered_bridge_orders_iri_bags_in_both_directions() {
    use crate::views::fixture::{MemSnap, iri};
    use crate::{MemoryBudget, Options, QueryResult, query_with};

    const CHILD: &str = "TL_TEST_BRIDGE_COVERED273";
    if std::env::var_os(CHILD).is_none() {
        let name = concat!(
            module_path!(),
            "::covered_bridge_orders_iri_bags_in_both_directions"
        );
        for (group, marker) in [
            ("1", "GROUP253 packed rows=6"),
            ("mask", "GROUP253 mask rows=6"),
        ] {
            let out = std::process::Command::new(std::env::current_exe().unwrap())
                .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, group)
                .env_remove("TL_CRJ")
                .env_remove("TL_TICKET_CONTROL")
                .env_remove("TL_IRI_RANK")
                .env("TL_BRIDGE", "bits-few")
                .env("TL_GROUP_PROJECT", group)
                .env("TL_ORDERED_PROJECT", "1")
                .env("TL_ORDERED_PROJECT_TRACE", "1")
                .env("TL_BRIDGE_TRACE", "1")
                .output()
                .unwrap();
            let stdout = String::from_utf8_lossy(&out.stdout);
            let stderr = String::from_utf8_lossy(&out.stderr);
            assert!(
                out.status.success() && stdout.contains("1 passed"),
                "{group}: {stdout} {stderr}"
            );
            // The four unrestricted combinations and one EXPLAIN activate.
            // A budget or the no-CSR ablation must skip the bridge entirely.
            assert_eq!(stderr.matches(marker).count(), 5, "{group}: {stderr}");
            assert!(!stderr.contains("BRIDGE190 fallback"), "{group}: {stderr}");
        }
        return;
    }
    let t = |name: &str| iri(&format!("urn:{name}"));
    let store = MemSnap::new(&[
        (t("k"), t("kind"), t("yes")),
        (t("k"), t("left"), t("a0")),
        (t("k"), t("left"), t("a")),
        (t("k"), t("right"), t("z0")),
        (t("k"), t("right"), t("z")),
        (t("k"), t("right"), t("β")),
        (t("a0"), t("tag"), t("t1")),
        (t("a0"), t("tag"), t("t2")),
        (t("a"), t("tag"), t("t3")),
        (t("a0"), t("edge"), t("z")),
        (t("a0"), t("edge"), t("z0")),
        (t("a"), t("edge"), t("z")),
        (t("a"), t("edge"), t("mid")),
        (t("mid"), t("edge"), t("z")),
        (t("mid"), t("edge"), t("β")),
    ]);
    let by_x = [
        ("a", "β"),
        ("a", "z"),
        ("a0", "z0"),
        ("a0", "z0"),
        ("a0", "z"),
        ("a0", "z"),
    ];
    let by_y = [
        ("a0", "z"),
        ("a0", "z"),
        ("a", "z"),
        ("a0", "z0"),
        ("a0", "z0"),
        ("a", "β"),
    ];
    for path in ["?x :edge+ ?y", "?y ^(:edge+) ?x"] {
        for (keys, order) in [("?x DESC(?y)", by_x), ("?y DESC(?x)", by_y)] {
            let text = format!(
                "PREFIX : <urn:> SELECT ?x ?y WHERE {{
                ?k :kind :yes ; :left ?x ; :right ?y .
                ?x :tag ?hidden . {path} .
            }} ORDER BY {keys}"
            );
            let expected = order.map(|(x, y)| vec![Some(t(x)), Some(t(y))]);
            if path.starts_with("?x") && keys.starts_with("?x") {
                let report =
                    crate::plan_trace::explain(&store, &text, &Options::default()).unwrap();
                assert!(
                    report.contains("physical ordered-projection bridge=accepted"),
                    "{report}"
                );
                assert!(
                    report.contains("OrderBy keys=2 calls=1 bindings_in=1 rows_out=6"),
                    "{report}"
                );
            }
            let budget = MemoryBudget::new(8 << 20);
            for (csr_paths, memory_budget) in [(true, None), (true, Some(&budget)), (false, None)] {
                let opts = Options {
                    raw_ids: true,
                    csr_paths,
                    memory_budget,
                    ..Options::default()
                };
                let QueryResult::Ids(ids) = query_with(&store, &text, &opts).unwrap() else {
                    panic!("expected raw SELECT")
                };
                let QueryResult::Solutions { rows, .. } = ids.decode(&store) else {
                    panic!("expected decoded rows")
                };
                assert_eq!(rows.as_slice(), expected.as_slice(), "{text}");
                assert_eq!(budget.used(), 0);
            }
        }
    }
}
#[test]
fn bridge_decline_keeps_visible_numeric_ties_in_input_order() {
    use crate::views::fixture::{MemSnap, int, iri as term_iri};
    use crate::{Options, QueryResult, query_with};
    use triplelight_rdf::{Literal, NamedNode};

    const CHILD: &str = "TL_TEST_BRIDGE_TIE273";
    if std::env::var_os(CHILD).is_none() {
        let name = concat!(
            module_path!(),
            "::bridge_decline_keeps_visible_numeric_ties_in_input_order"
        );
        for mode in ["stock", "expanded", "rows", "1", "mask"] {
            let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
            cmd.args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_BRIDGE")
                .env_remove("TL_CRJ")
                .env_remove("TL_TICKET_CONTROL")
                .env_remove("TL_IRI_RANK")
                .env_remove("TL_GROUP_PROJECT")
                .env_remove("TL_ORDERED_PROJECT")
                .env("TL_ORDERED_PROJECT_TRACE", "1")
                .env("TL_BRIDGE_TRACE", "1");
            if mode != "stock" {
                cmd.env("TL_BRIDGE", "bits-few");
            }
            if matches!(mode, "rows" | "1" | "mask") {
                cmd.env("TL_ORDERED_PROJECT", "1");
            }
            if mode == "1" || mode == "mask" {
                cmd.env("TL_GROUP_PROJECT", mode);
            }
            let out = cmd.output().unwrap();
            let stdout = String::from_utf8_lossy(&out.stdout);
            let stderr = String::from_utf8_lossy(&out.stderr);
            assert!(
                out.status.success() && stdout.contains("1 passed"),
                "{mode}: {stdout} {stderr}"
            );
            // Ascending and descending run the bridge. The slice cases
            // do not. The expanded control also explains a decline. Both
            // expanded strategies finish production before the tie check.
            let declines = stderr.matches("BRIDGE190 fallback").count();
            let expected = match mode {
                "stock" => 0,
                "expanded" => 3,
                _ => 2,
            };
            assert_eq!(declines, expected, "{mode}: {stderr}");
            if matches!(mode, "expanded" | "rows") {
                assert_eq!(
                    stderr.matches("BRIDGE190 Bits Few ").count(),
                    expected,
                    "{mode}: {stderr}"
                );
            }
        }
        return;
    }

    // The goal-major bridge discovers y1 first, while ordinary evaluation
    // reads x1 first. Tied numbers still represent different RDF terms.
    let t = |name: &str| term_iri(&format!("urn:{name}"));
    let decimal = triplelight_rdf::Term::Literal(Literal::new_typed_literal(
        "1.0",
        NamedNode::new_unchecked("http://www.w3.org/2001/XMLSchema#decimal"),
    ));
    let store = MemSnap::new(&[
        (t("k"), t("kind"), t("yes")),
        (t("k"), t("left"), t("x1")),
        (t("k"), t("left"), t("x2")),
        (t("k"), t("right"), t("y1")),
        (t("k"), t("right"), t("y2")),
        (t("k"), t("right"), t("y3")),
        (t("x1"), t("weight"), int(1)),
        (t("x2"), t("weight"), decimal.clone()),
        (t("x1"), t("edge"), t("y2")),
        (t("x2"), t("edge"), t("y1")),
    ]);
    let base = "PREFIX : <urn:> SELECT ?n WHERE {
        ?k :kind :yes ; :left ?x ; :right ?y .
        ?x :weight ?n . ?x :edge+ ?y .
    } ORDER BY";
    let expected = [vec![Some(int(1))], vec![Some(decimal)]];
    let opts = Options {
        raw_ids: true,
        ..Options::default()
    };
    if std::env::var(CHILD).as_deref() == Ok("expanded") {
        let report = crate::plan_trace::explain(&store, &format!("{base} ?n"), &opts).unwrap();
        assert!(
            report.contains("physical ordered-projection bridge=fallback"),
            "{report}"
        );
        assert!(
            report.contains("OrderBy keys=1 calls=1 bindings_in=1 rows_out=2"),
            "{report}"
        );
    }
    for (suffix, range) in [
        ("?n", 0..2),
        ("DESC(?n)", 0..2),
        ("?n LIMIT 1", 0..1),
        ("?n OFFSET 1", 1..2),
    ] {
        let text = format!("{base} {suffix}");
        let QueryResult::Ids(ids) = query_with(&store, &text, &opts).unwrap() else {
            panic!("expected raw IDs")
        };
        let QueryResult::Solutions { rows, .. } = ids.decode(&store) else {
            panic!("expected decoded rows")
        };
        assert_eq!(rows.as_slice(), &expected[range], "{text}");
    }
}
