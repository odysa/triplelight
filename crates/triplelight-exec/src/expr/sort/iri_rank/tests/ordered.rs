use super::super::project::compact;
use super::*;
use crate::UNBOUND;

#[test]
fn ordered223_differential_mixed_directions_and_projected_positions() {
    let words = ["urn:a0", "urn:a", "urn:%41", "urn:A", "urn:α", "urn:a"];
    let dict = Dict::new(words.iter().map(|s| node(s)).collect());
    let mut input = Vec::new();
    for i in 0..257 {
        let row = vec![
            id(i % 6),
            id(i / 6 % 6),
            id(i * 3 % 6),
            id(i / 36 % 6),
            TermId(i as u64),
        ];
        for _ in 0..=i % 3 {
            input.push(row.clone());
        }
    }
    for width in 1..=4 {
        let cols = [1, 0, 3, 2];
        let projection: Vec<_> = (0..width).rev().take(3).collect();
        for bits in 0usize..1 << width {
            let desc: Vec<_> = (0..width).map(|k| bits & (1 << k) != 0).collect();
            let keys: Vec<_> = cols.into_iter().zip(desc.iter().copied()).collect();
            let order = order(input.len(), &desc, None, |i, k| {
                Some(dict.term(input[i][cols[k]]).clone())
            });
            let mut expected = Vec::new();
            for i in order {
                for &k in &projection {
                    expected.push(input[i][cols[k]]);
                }
            }
            let actual = compact(&dict, &input, &keys, &projection, || {}).unwrap();
            assert_eq!(actual, expected, "width={width} bits={bits}");
        }
    }
}

#[test]
fn ordered223_equal_lexical_keys_preserve_distinct_ids_and_witness_order() {
    let dict = Dict::new(vec![node("urn:a0"), node("urn:a"), node("urn:a")]);
    let input = [2, 2, 0, 1, 2, 0, 1].map(|i| vec![id(i)]);
    for (desc, expected) in [
        (false, [2, 2, 1, 2, 1, 0, 0]),
        (true, [0, 0, 2, 2, 1, 2, 1]),
    ] {
        dict.1.set(0);
        let values = compact(&dict, &input, &[(0, desc)], &[0], || {}).unwrap();
        assert_eq!(values, expected.map(id));
        assert_eq!(dict.1.get(), 3);
    }
}

#[test]
fn ordered223_large_run_retains_bag_and_polls_during_expansion() {
    let dict = Dict::new(vec![node("urn:z"), node("urn:a")]);
    let mut rows = vec![vec![id(0)]; 65537];
    rows.push(vec![id(1)]);
    let after_lookup = Cell::new(0);
    let result = compact(&dict, &rows, &[(0, false)], &[0], || {
        if dict.1.get() == 2 {
            after_lookup.set(after_lookup.get() + 1);
        }
    })
    .unwrap();
    assert_eq!(result.len(), rows.len());
    assert_eq!(result[0], id(1));
    assert!(result[1..].iter().all(|&t| t == id(0)));
    assert!(after_lookup.get() >= 64);
}

#[test]
fn ordered223_invalid_or_oversize_declines_before_moving_rows() {
    let dict = Dict::new(vec![node("urn:a"), node("relative")]);
    for bad in [UNBOUND, TermId(crate::SCRATCH), TermId(2 << 60), id(1)] {
        let rows = vec![vec![id(0)], vec![bad]];
        assert!(compact(&dict, &rows, &[(0, false)], &[0], || {}).is_none());
    }
    let many: Vec<_> = (0..=65536).map(|i| vec![id(i)]).collect();
    dict.1.set(0);
    for (keys, projection) in [
        (vec![(0, false); 5], vec![0]),
        (vec![(1, false)], vec![0]),
        (vec![(0, false)], vec![1]),
        (vec![(0, false)], vec![0]),
    ] {
        assert!(compact(&dict, &many, &keys, &projection, || {}).is_none());
    }
    assert_eq!(dict.1.get(), 0);
}

#[test]
fn ordered223_partial_dictionary_error_and_cancellation_propagate() {
    let dict = Dict::new((0..BLOCK).map(|i| node(&format!("urn:{i}"))).collect());
    let input: Vec<_> = (0..=BLOCK).map(|i| vec![id(i)]).collect();
    let failure = catch_unwind(AssertUnwindSafe(|| {
        compact(&dict, &input, &[(0, false)], &[0], || {})
    }));
    assert!(failure.unwrap_err().is::<crate::StorageFailure>());
    assert_eq!(dict.1.get(), BLOCK + 1);
    let stopped = catch_unwind(AssertUnwindSafe(|| {
        compact(&dict, &input, &[(0, false)], &[0], || panic!("cancel"))
    }));
    assert!(stopped.is_err());
    assert_eq!(dict.1.get(), BLOCK + 1);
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
        for mode in ["stock", "rows", "1", "mask"] {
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
                cmd.env("TL_BRIDGE", "bits-few")
                    .env("TL_ORDERED_PROJECT", "1");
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
