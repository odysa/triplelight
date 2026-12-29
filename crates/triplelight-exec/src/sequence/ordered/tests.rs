//! Exercise actual dispatch without mutating process-wide flags in the test runner.
use crate::results::{JsonQuery, query_for_json, serialize_ids};
use crate::views::fixture::{MemSnap, int, iri};
use crate::{MemoryBudget, Options, QueryResult, query_with};

mod dispatch;

fn store() -> MemSnap {
    let mut triples = Vec::new();
    for (i, event) in ["urn:z", "urn:a0", "urn:a", "urn:a"].iter().enumerate() {
        let witness = iri(&format!("urn:w{i}"));
        for (predicate, value) in [
            ("urn:event", iri(event)),
            ("urn:action", iri("urn:fixed")),
            ("urn:source", iri("urn:src")),
            ("urn:target", iri("urn:dst")),
            ("urn:num", int(i as i64)),
        ] {
            triples.push((witness.clone(), iri(predicate), value));
        }
    }
    triples.push((iri("urn:src"), iri("urn:old"), iri("urn:mid")));
    triples.push((iri("urn:mid"), iri("urn:old"), iri("urn:dst")));
    triples.push((iri("urn:src"), iri("urn:new"), iri("urn:other")));
    MemSnap::new(&triples)
}

fn exercise() {
    let store = store();
    let baseline = Options {
        raw_ids: true,
        force_wide_tables: true,
        ..Options::default()
    };
    let opts = Options {
        raw_ids: true,
        ..Options::default()
    };
    let check = |query: &str, options: &Options<'_>, count: usize| {
        let QueryResult::Ids(reference) = query_with(&store, query, &baseline).unwrap() else {
            panic!("expected raw SELECT")
        };
        assert_eq!(reference.rows, count, "{query}");
        let QueryResult::Ids(ids) = query_with(&store, query, options).unwrap() else {
            panic!("expected raw SELECT")
        };
        let JsonQuery::Buffered(QueryResult::Ids(web)) =
            query_for_json(&store, query, options).unwrap()
        else {
            panic!("expected buffered JSON for ordered SELECT")
        };
        for got in [ids, web] {
            assert_eq!(reference.vars, got.vars);
            assert_eq!(reference.rows, got.rows);
            assert_eq!(reference.ids, got.ids);
            assert_eq!(reference.scratch, got.scratch);
            assert_eq!(
                serialize_ids(&reference, &store).unwrap(),
                serialize_ids(&got, &store).unwrap()
            );
        }
    };
    // Two distinct witnesses project to the identical ordered tuple.
    let signed = "SELECT ?action ?event ?x ?y WHERE {
        ?w <urn:action> ?action ; <urn:event> ?event ; <urn:source> ?x ; <urn:target> ?y .
        ?x <urn:old>+ ?y . FILTER NOT EXISTS { ?x <urn:new>+ ?y }
    } ORDER BY ?action DESC(?event) ?x ?y";
    check(signed, &opts, 4);
    check(
        "SELECT ?x WHERE { ?w <urn:source> ?x ; <urn:event> ?e } ORDER BY ?e ?x",
        &opts,
        4,
    );
    // Data declines must still retain unbound slots, literal order and scratch IDs.
    check(
        "SELECT ?n WHERE { ?w <urn:num> ?n } ORDER BY DESC(?n)",
        &opts,
        4,
    );
    check(
        "SELECT ?n WHERE { VALUES ?n { UNDEF 2 1 } } ORDER BY ?n",
        &opts,
        3,
    );
    check(
        "SELECT ?n WHERE { VALUES ?n { <urn:s> <urn:r> <urn:s> } } ORDER BY ?n",
        &opts,
        3,
    );
    // Shape declines must not consume modifiers.
    check(
        "SELECT DISTINCT ?e WHERE { ?w <urn:event> ?e } ORDER BY ?e",
        &opts,
        3,
    );
    check(
        "SELECT ?e WHERE { ?w <urn:event> ?e } ORDER BY ?e LIMIT 2",
        &opts,
        2,
    );
    check(
        "SELECT ?e WHERE { ?w <urn:event> ?e } ORDER BY STR(?e)",
        &opts,
        4,
    );
    check(
        "SELECT ?e WHERE { ?w <urn:event> ?e } ORDER BY ?w",
        &opts,
        4,
    );
    let budget = MemoryBudget::new(8 << 20);
    let bounded = Options {
        raw_ids: true,
        memory_budget: Some(&budget),
        ..Options::default()
    };
    check(signed, &bounded, 4);
    assert_eq!(budget.used(), 0);
}

#[test]
fn ordered223_dispatch() {
    const CHILD: &str = "TL_TEST_ORDERED223";
    if std::env::var_os(CHILD).is_some() {
        exercise();
        return;
    }
    let name = concat!(module_path!(), "::ordered223_dispatch");
    for mode in ["stock", "rank", "compact", "both", "invalid"] {
        let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
        cmd.args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode)
            .env_remove("TL_BRIDGE")
            .env_remove("TL_IRI_RANK")
            .env_remove("TL_ORDERED_PROJECT")
            .env("TL_ORDERED_PROJECT_TRACE", "1");
        if matches!(mode, "compact" | "both") {
            cmd.env("TL_ORDERED_PROJECT", "1");
        }
        if matches!(mode, "rank" | "both") {
            cmd.env("TL_IRI_RANK", "1");
        }
        if mode == "invalid" {
            cmd.env("TL_ORDERED_PROJECT", "invalid");
        }
        let out = cmd.output().unwrap();
        let stdout = String::from_utf8_lossy(&out.stdout);
        let stderr = String::from_utf8_lossy(&out.stderr);
        assert!(
            out.status.success() && stdout.contains("1 passed"),
            "{mode}: {stdout} {stderr}"
        );
        let packed = stderr.matches("ORDERED223 packed").count();
        let fallback = stderr.matches("ORDERED223 fallback").count();
        let expected = if mode == "compact" { (4, 6) } else { (0, 0) };
        assert_eq!((packed, fallback), expected, "{mode}: {stderr}");
    }
}

// The weighted BGP yields x1, x2, x3 in order on this MemSnap. A goal-major
// path factorization would visit x1, x3, x2, overflowing the second addition.
#[test]
fn bridge_preserves_checked_sum_across_endpoint_permutations() {
    const CHILD: &str = "TL_TEST_BRIDGE_SUM273";
    if std::env::var_os(CHILD).is_none() {
        let name = concat!(
            module_path!(),
            "::bridge_preserves_checked_sum_across_endpoint_permutations"
        );
        for mode in ["stock", "late-few", "bits-few"] {
            let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
            cmd.args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_BRIDGE")
                .env_remove("TL_CRJ")
                .env_remove("TL_TICKET_CONTROL")
                .env_remove("TL_IRI_RANK")
                .env("TL_BRIDGE_TRACE", "1")
                .env("TL_ORDERED_PROJECT", "1")
                .env("TL_GROUP_PROJECT", "mask");
            if mode != "stock" {
                cmd.env("TL_BRIDGE", mode);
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

    let text = "PREFIX : <urn:> SELECT (SUM(?v) AS ?sum) WHERE {
        ?k :kind :yes ; :left ?x ; :right ?y .
        ?x :weight ?v .
        ?x :edge+ ?y .
    }";
    let x = |i| iri(&format!("urn:x{i}"));
    let y = |i| iri(&format!("urn:y{i}"));
    // Fix the dictionary order of both endpoints before adding any edges.
    let mut base = vec![(iri("urn:k"), iri("urn:kind"), iri("urn:yes"))];
    for i in 1..=3 {
        base.push((iri("urn:k"), iri("urn:left"), x(i)));
    }
    for j in 1..=4 {
        base.push((iri("urn:k"), iri("urn:right"), y(j)));
    }
    for (i, v) in [(1, i64::MAX), (2, -1), (3, 1)] {
        base.push((x(i), iri("urn:weight"), int(v)));
    }
    for perm in [[1, 2, 3], [1, 3, 2], [2, 3, 1], [3, 1, 2]] {
        let mut triples = base.clone();
        for (i, j) in (1..=3).zip(perm) {
            triples.push((x(i), iri("urn:edge"), y(j)));
        }
        let store = MemSnap::new(&triples);
        for raw_ids in [false, true] {
            let opts = Options {
                raw_ids,
                ..Options::default()
            };
            let result = match query_with(&store, text, &opts).unwrap() {
                QueryResult::Ids(ids) => ids.decode(&store),
                value => value,
            };
            let QueryResult::Solutions { rows, .. } = result else {
                panic!("expected aggregate SELECT");
            };
            assert_eq!(
                rows,
                vec![vec![Some(int(i64::MAX))]],
                "perm={perm:?}, raw_ids={raw_ids}"
            );
        }
    }
}
