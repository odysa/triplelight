//! A writer process selects the experimental formats. The parent reopens
//! them and compares exact RDF bags with the legacy, unfiltered access path.
use std::{fs, path::Path, process::Command};
use triplelight::{
    exec::{Options, QueryResult, query_with},
    storage::{DiskBase, DiskSnapshot, Snapshot},
    store::{Store, StoreUpdate},
};

fn build(root: &Path, inline: bool) -> Store {
    build_with_mode(root, if inline { "1" } else { "0" })
}

fn build_with_mode(root: &Path, mode: &str) -> Store {
    let inline = mode != "0";
    let dir = root.join(if inline { "values" } else { "original" });
    fs::create_dir(&dir).unwrap();
    let base = dir.join("base-0");
    let output = Command::new(env!("CARGO_BIN_EXE_triplelight"))
        .env("TL_VALUE_IDS", mode)
        .env("TL_ADAPTIVE", if inline { "stratified" } else { "" })
        .arg("build-disk")
        .arg(root.join("source.nt"))
        .arg(&base)
        .args(["--build-external", "--orders=4", "--parallel-load=2"])
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let disk = DiskSnapshot::open(&base).unwrap();
    assert_eq!(disk.inline_values(), inline);
    disk.verify_with_scratch(root).unwrap();
    assert_eq!(
        &fs::read(base.join("spo")).unwrap()[..8],
        if inline { b"RDFIDX07" } else { b"RDFIDX05" }
    );
    fs::write(dir.join("CURRENT"), "base-0\n").unwrap();
    open(&dir)
}

fn open(path: &Path) -> Store {
    Store::open_with(path, None, Box::new(DiskBase { workers: 2 })).unwrap()
}

const XSD: &str = "http://www.w3.org/2001/XMLSchema#";

fn answers(snap: &impl Snapshot, text: &str, push: bool) -> Vec<String> {
    let opts = Options {
        range_pushdown: push,
        numeric_range_pushdown: push,
        ..Default::default()
    };
    let query = format!("PREFIX xsd: <{XSD}> {text}");
    let QueryResult::Solutions { rows, .. } = query_with(snap, &query, &opts).unwrap() else {
        panic!("expected a SELECT answer")
    };
    let mut rows: Vec<_> = rows.into_iter().map(|r| format!("{r:?}")).collect();
    rows.sort_unstable();
    rows
}

#[test]
fn mixed_fold_keeps_bound_rows_and_aliases_separate() {
    let root = std::env::temp_dir().join(format!("tl-values-mixed-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let mut source = String::new();
    for (p, dt, lexical) in [
        ("i", "integer", ["+1", "-1", "9223372036854775807"]),
        ("d", "double", ["-1.0E18", "1.0E18", "5.0E0"]),
    ] {
        for value in lexical {
            source.push_str(&format!("<urn:s> <urn:{p}> \"{value}\"^^<{XSD}{dt}> .\n"));
        }
    }
    for w in 0..5 {
        source.push_str(&format!("<urn:s> <urn:w> <urn:w{w}> .\n"));
    }
    source.push_str("<urn:s> <urn:pair> <urn:w0> .\n<urn:s> <urn:pair> <urn:w1> .\n");
    // A tied MIN or MAX can select a different language tag when the
    // aggregate reads two independently reordered operands.
    for (predicate, numbers) in [
        ("tie", &[2, 10][..]),
        ("low", &[1, 2, 10]),
        ("high", &[2, 10, 11]),
    ] {
        for number in numbers {
            source.push_str(&format!(
                "<urn:s> <urn:{predicate}> \"{number}\"^^<{XSD}integer> .\n"
            ));
        }
    }
    fs::write(root.join("source.nt"), source).unwrap();
    let plain = build_with_mode(&root, "0");
    let inline = build_with_mode(&root, "source");
    let mut failures = Vec::new();
    for (p, bound) in [("i", "\"+1\"^^xsd:integer"), ("d", "\"5.0E0\"^^xsd:double")] {
        let star = format!("?k <urn:{p}> ?v . ?k <urn:w> ?w");
        let mut check = |text: String| {
            let expected = answers(&*plain.snapshot(), &text, false);
            let actual = answers(&*inline.snapshot(), &text, true);
            if expected != actual {
                failures.push((text, expected, actual));
            }
        };
        // With fewer witnesses than objects the planner can emit a
        // full object cycle per witness rather than a block per object.
        check(format!(
            "SELECT (SUM(?v) AS ?s) (SUM(DISTINCT ?v) AS ?d) (AVG(?v) AS ?avg)
             WHERE {{ VALUES ?v {{ UNDEF {bound} }} ?k <urn:pair> ?w . ?k <urn:{p}> ?v }}"
        ));
        // The filter is above the join. Every whole BGP expansion must
        // be restored before removing uneven or different witnesses.
        for filter in [
            format!("IF(sameTerm(?v, {bound}), ?w != <urn:w0>, ?w != <urn:w1>)"),
            format!("!sameTerm(?v, {bound}) || ?w != <urn:w1>"),
        ] {
            let input = format!("VALUES ?z {{ 2 1 }} {star} FILTER({filter})");
            check(format!("SELECT ?v ?k ?w WHERE {{ {input} }}"));
            check(format!(
                "SELECT (SUM(?v) AS ?s) (SUM(DISTINCT ?v) AS ?d) (COUNT(?w) AS ?n)
                 WHERE {{ {input} }}"
            ));
        }
        for seed in [
            format!("{bound} UNDEF"),
            format!("UNDEF {bound} UNDEF"),
            format!("UNDEF {bound}"),
            format!("UNDEF {bound} {bound} UNDEF UNDEF"),
        ] {
            let input = format!("VALUES ?v {{ {seed} }} {star}");
            check(format!("SELECT ?v ?k ?w WHERE {{ {input} }}"));
            check(format!(
                "SELECT (SUM(?v) AS ?s) (SUM(DISTINCT ?v) AS ?d) (COUNT(?w) AS ?n)
                 WHERE {{ {input} }}"
            ));
        }
        check(format!(
            "SELECT (SUM(?x) AS ?s) (SUM(DISTINCT ?y) AS ?d) (COUNT(?w) AS ?n)
             WHERE {{ VALUES ?z {{ 2 1 2 }} {star} BIND(?v AS ?x) BIND(?x AS ?y) }}"
        ));
    }
    for (op, seed, predicate) in [("MIN", "UNDEF 2", "high"), ("MAX", "2 UNDEF", "low")] {
        let query = format!(
            "SELECT (SUM(?v) AS ?s) ({op}(IF(?v=?w,\"x\"@en,\"x\"@fr)) AS ?language)
            WHERE {{ VALUES ?v {{ {seed} }} ?k <urn:tie> ?v . ?k <urn:{predicate}> ?w }}"
        );
        let expected = answers(&*plain.snapshot(), &query, false);
        let actual = answers(&*inline.snapshot(), &query, true);
        if expected != actual {
            failures.push((query, expected, actual));
        }
    }
    drop((plain, inline));
    fs::remove_dir_all(root).unwrap();
    assert!(failures.is_empty(), "{failures:#?}");
}

fn compare(original: &Store, values: &Store, n: usize) {
    use triplelight::{rdf::NamedNode, storage::Dictionary};
    let a = original.snapshot();
    let b = values.snapshot();
    assert!(b.inline_values());
    let lookup = |name| b.lookup(&NamedNode::new(name).unwrap().into()).unwrap();
    let predicate = lookup("urn:p").unwrap();
    for (name, count) in [("urn:s1", 1), ("urn:d", 4)] {
        if let Some(subject) = lookup(name) {
            assert_eq!(
                b.indexed_object_count(predicate, subject).unwrap(),
                Some(count)
            );
        }
    }
    let all = "SELECT * WHERE { ?s <urn:p> ?x }";
    assert_eq!(answers(&*b, all, true).len(), n);
    let check = |q: &str| {
        let exact = answers(&*a, q, false);
        assert_eq!(answers(&*b, q, false), exact, "residual {q}");
        assert_eq!(answers(&*b, q, true), exact, "pushed {q}");
    };
    check(all);
    for literal in [
        "-2",
        "0.0",
        "1.000001",
        "-0.000001",
        "1.0E0",
        "576460752303423487",
        r#""2024-02-29"^^xsd:date"#,
        r#""2024-02-29T00:00:00"^^xsd:dateTime"#,
    ] {
        for op in ["<", "<=", "=", "!=", ">=", ">"] {
            check(&format!(
                "SELECT ?s ?x WHERE {{ ?s <urn:p> ?x FILTER (?x {op} {literal}) }}"
            ));
        }
    }
    check("SELECT ?s ?x WHERE { ?s <urn:p> ?x FILTER (-1.1 < ?x && ?x <= 3 && ?s != <urn:d>) }");
    check(
        "SELECT (SUM(?x) AS ?sum) (AVG(?x) AS ?avg) (MIN(?x) AS ?lo) (MAX(?x) AS ?hi)
           WHERE { ?s <urn:p> ?x FILTER (?x >= -3 && ?x <= 4 && datatype(?x) = xsd:integer) }",
    );
    check(r#"SELECT ?s WHERE { ?s <urn:p> ?x FILTER (sameTerm(?x, "01"^^xsd:integer)) }"#);
}

#[test]
fn typed_bags_survive_mixed_tags_wal_replay_and_compaction() {
    let root = std::env::temp_dir().join(format!("tl-value-replay-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let terms = [
        ("-2", "integer"),
        ("01", "integer"),
        ("1", "integer"),
        ("+5", "integer"),
        ("-0.000001", "decimal"),
        ("1.0", "decimal"),
        ("1.00", "decimal"),
        ("1.0E0", "double"),
        ("1.5", "float"),
        ("NaN", "double"),
        ("true", "boolean"),
        ("2024-02-29", "date"),
        ("2024-02-29Z", "date"),
        ("2024-02-29T00:00:00", "dateTime"),
        ("2024-02-29T00:00:00.000001", "dateTime"),
        ("2024-02-29T00:00:00+02:00", "dateTime"),
        ("576460752303423488", "integer"),
    ];
    let n = 3 * 256 + 1;
    let rows: String = (0..n)
        .map(|i| {
            let (v, t) = terms[i % terms.len()];
            format!("<urn:s{i}> <urn:p> \"{v}\"^^<{XSD}{t}> .\n")
        })
        .collect();
    fs::write(root.join("source.nt"), rows).unwrap();
    let a = build(&root, false);
    let b = build(&root, true);
    compare(&a, &b, n);
    let update = format!(
        r#"PREFIX xsd: <{XSD}>
        DELETE DATA {{ <urn:s0> <urn:p> -2 }};
        INSERT DATA {{ <urn:d> <urn:p> -1.1, "+1"^^xsd:integer, 1, "3"^^xsd:int }}"#
    );
    for store in [&a, &b] {
        assert_eq!(store.update(&update).unwrap(), 5);
    }
    compare(&a, &b, n + 3);
    drop(b);
    let b = open(&root.join("values"));
    compare(&a, &b, n + 3);
    // The WAL contains "+1" and the base contains "1". Require identical
    // extrema even while the two stores are in different generations.
    b.compact().unwrap();
    compare(&a, &b, n + 3);
    a.compact().unwrap();
    compare(&a, &b, n + 3);
    drop((a, b));
    fs::remove_dir_all(root).unwrap();
}

fn ordered_aggregate(s: &impl Snapshot, total: f32, n: i32) {
    assert!(s.iri_source_order(&mut []).unwrap().is_some());
    for (function, expected) in [("SUM", total), ("AVG", total / n as f32)] {
        for filter in [
            "NOT EXISTS { ?k <urn:exclude> ?g }",
            "EXISTS { ?g <urn:include> ?k }",
        ] {
            let q = format!(
                r#"PREFIX xsd: <{XSD}>
            SELECT ?g ({function}(xsd:float(xsd:string(?v))) AS ?result)
            WHERE {{
                {{ SELECT DISTINCT ?g WHERE {{ ?root <urn:group> ?g }} }}
                ?k a <urn:Key> .
                ?w <urn:owner> ?k .
                ?w <urn:value> ?v .
                FILTER {filter}
            }} GROUP BY ?g"#
            );
            let QueryResult::Solutions { rows, .. } =
                query_with(s, &q, &Options::default()).unwrap()
            else {
                unreachable!()
            };
            assert_eq!(rows.len(), 1, "{q}");
            let rendered = rows[0][1].as_ref().unwrap().to_string();
            assert!(rendered.ends_with(&format!("^^<{XSD}float>")), "{rendered}");
            let value: f32 = rendered.split('"').nth(1).unwrap().parse().unwrap();
            assert_eq!(value, expected, "{q}");
        }
    }
}

#[test]
fn source_ordered_float_aggregation_survives_sharding_delta_and_compaction() {
    let root = std::env::temp_dir().join(format!("tl-ordered-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    // Both the hub and witness IRIs disagree with dictionary order.
    // (2^24 + 1) rounds down to 2^24 before cancellation by the next hub.
    let source = r#"<urn:root> <urn:group> <urn:g> .
<urn:z> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Key> .
<urn:a> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Key> .
<urn:w9> <urn:owner> <urn:z> .
<urn:w9> <urn:value> "16777216" .
<urn:w2> <urn:owner> <urn:z> .
<urn:w2> <urn:value> "1" .
<urn:w3> <urn:owner> <urn:a> .
<urn:w3> <urn:value> "-16777216" .
<urn:w4> <urn:owner> <urn:a> .
<urn:w4> <urn:value> "2" .
<urn:g> <urn:include> <urn:z> .
<urn:g> <urn:include> <urn:a> .
<urn:z> <urn:exclude> <urn:other> .
<urn:w9> <urn:owner> <urn:z> .
"#;
    let input = root.join("data.nt");
    fs::write(&input, source).unwrap();
    for (workers, dedup) in [(1, "0"), (4, "0"), (1, "1"), (4, "1")] {
        let dir = root.join(format!("db-{workers}-{dedup}"));
        fs::create_dir(&dir).unwrap();
        let base = dir.join("base-0");
        let out = Command::new(env!("CARGO_BIN_EXE_triplelight"))
            .env("TL_VALUE_IDS", "source")
            .env("TL_ADAPTIVE", "stratified")
            .env("TRIPLELIGHT_DEDUP_TERMS", dedup)
            .arg("build-disk")
            .arg(&input)
            .arg(&base)
            .args([
                "--build-external",
                "--orders=4",
                &format!("--parallel-load={workers}"),
            ])
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        let disk = DiskSnapshot::open(&base).unwrap();
        disk.verify_with_scratch(&root).unwrap();
        ordered_aggregate(&disk, 2.0, 4);
        drop(disk);
        fs::write(dir.join("CURRENT"), "base-0\n").unwrap();
        let store = open(&dir);
        ordered_aggregate(&*store.snapshot(), 2.0, 4);
        store
            .update(
                r#"INSERT DATA {
            <urn:0> a <urn:Key> . <urn:w0> <urn:owner> <urn:0> .
            <urn:w0> <urn:value> "1" . <urn:g> <urn:include> <urn:0> .
        }"#,
            )
            .unwrap();
        ordered_aggregate(&*store.snapshot(), 3.0, 5);
        store
            .update(r#"INSERT DATA { GRAPH <urn:extra> { <urn:z> <urn:other> 42 } }"#)
            .unwrap();
        ordered_aggregate(&*store.snapshot(), 3.0, 5);
        drop(store);
        let store = open(&dir);
        ordered_aggregate(&*store.snapshot(), 3.0, 5);
        store.compact().unwrap();
        ordered_aggregate(&*store.snapshot(), 3.0, 5);
        drop(store);
        let store = open(&dir);
        ordered_aggregate(&*store.snapshot(), 3.0, 5);
        // A second distinct amount at the same witness has no portable
        // source tie-break. Keep both rows in the ordinary wider fold.
        store
            .update(r#"INSERT DATA { <urn:w9> <urn:value> "1" }"#)
            .unwrap();
        ordered_aggregate(&*store.snapshot(), 5.0, 6);
        store.compact().unwrap();
        ordered_aggregate(&*store.snapshot(), 5.0, 6);
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn direct_folds_preserve_dictionary_order_and_checked_overflow() {
    use triplelight::exec::{MemoryBudget, QueryErrorKind};

    let root = std::env::temp_dir().join(format!("tl-fold-order-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let source = format!(
        r#"<urn:s> <urn:i> "+1"^^<{XSD}integer> .
<urn:s> <urn:i> "-1"^^<{XSD}integer> .
<urn:s> <urn:i> "9223372036854775807"^^<{XSD}integer> .
<urn:s> <urn:d> "-1.0E18"^^<{XSD}double> .
<urn:s> <urn:d> "1.0E18"^^<{XSD}double> .
<urn:s> <urn:d> "5.0E0"^^<{XSD}double> .
<urn:s> <urn:marker> <urn:yes> .
<urn:other> <urn:marker> <urn:no> .
<urn:s> <urn:groups> "1"^^<{XSD}integer> .
<urn:s> <urn:groups> "2"^^<{XSD}integer> .
<urn:s> <urn:groups> "10"^^<{XSD}integer> .
<urn:s> <urn:promotion> "0.0"^^<{XSD}decimal> .
<urn:s> <urn:promotion> "1"^^<{XSD}integer> .
<urn:s> <urn:promotion> "9223372036854775807"^^<{XSD}integer> .
<urn:a> <urn:o> "1"^^<{XSD}integer> .
<urn:b> <urn:o> "3"^^<{XSD}integer> .
<urn:c> <urn:o> "2"^^<{XSD}integer> .
"#
    );
    fs::write(root.join("source.nt"), source).unwrap();
    let legacy = build(&root, false);
    let inline = build(&root, true);
    let budget = MemoryBudget::new(1 << 20);
    let check = |query: &str| {
        let run = |store: &Store, general_group| {
            let opts = Options {
                general_group,
                memory_budget: Some(&budget),
                ..Default::default()
            };
            let QueryResult::Solutions { rows, .. } =
                query_with(&*store.snapshot(), query, &opts).unwrap()
            else {
                unreachable!()
            };
            rows
        };
        let expected = run(&legacy, true);
        assert!(!expected.is_empty());
        for general in [true, false] {
            assert_eq!(run(&inline, general), expected, "{query} general={general}");
        }
        expected
    };
    let ints = check("SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a) WHERE { <urn:s> <urn:i> ?v }");
    assert_eq!(
        ints[0][0].as_ref().unwrap().to_string(),
        format!(r#""{}"^^<{XSD}integer>"#, i64::MAX)
    );
    let doubles = check("SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a) WHERE { ?k <urn:d> ?v }");
    assert_eq!(
        doubles[0][0].as_ref().unwrap().to_string(),
        format!(r#""5"^^<{XSD}double>"#)
    );
    // The marker tests subject membership without introducing a second
    // object binding. Swapping the patterns must not change the fold.
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a)
               WHERE { ?k <urn:d> ?v . ?k <urn:marker> <urn:yes> }"
        ),
        doubles
    );
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a)
               WHERE { ?k <urn:marker> <urn:yes> . ?k <urn:i> ?v }"
        ),
        ints
    );
    check(
        "SELECT ?p (SUM(DISTINCT ?v) AS ?s) (AVG(?v) AS ?a)
         WHERE { <urn:s> ?p ?v FILTER(isNumeric(?v)) } GROUP BY ?p ORDER BY ?p",
    );
    let ordered = check(
        "SELECT (SUM(?v) AS ?s) WHERE { { SELECT ?v WHERE { <urn:s> <urn:d> ?v } ORDER BY ?v } }",
    );
    assert_ne!(ordered[0][0], doubles[0][0]);
    // Subject order is MAX, 1, -1. Sorting globally by object would mask the overflow.
    let overflow = check(
        "SELECT (SUM(IF(?k = <urn:a>, 9223372036854775807, IF(?k = <urn:b>, 1, -1))) AS ?s)
         WHERE { ?k <urn:o> ?v }",
    );
    assert!(overflow[0][0].is_none());
    // The inner integer sums are order independent. Their output order
    // still matters: 1, 10, 2 overflows while 1, 2, 10 would fit.
    let nested = check(
        "SELECT (SUM(IF(?x = 1, 9223372036854775807, IF(?x = 10, 1, -1))) AS ?s)
         WHERE { { SELECT ?v (SUM(?v) AS ?x) WHERE { <urn:s> <urn:groups> ?v } GROUP BY ?v } }",
    );
    assert!(nested[0][0].is_none());
    // Decimal promotion before adding MAX + 1 avoids integer overflow.
    // SAMPLE must observe the same first object as the sum.
    let promoted = check(
        "SELECT (SUM(?v) AS ?s) (SAMPLE(?v) AS ?first)
         WHERE { <urn:s> <urn:promotion> ?v }",
    );
    assert_eq!(
        promoted[0][0].as_ref().unwrap().to_string(),
        format!(r#""9223372036854775808.0"^^<{XSD}decimal>"#)
    );
    assert_eq!(
        promoted[0][1].as_ref().unwrap().to_string(),
        format!(r#""0.0"^^<{XSD}decimal>"#)
    );
    assert_eq!(budget.used(), 0);
    // Three rows alone fit. Retaining their rendered keys as well exceeds
    // the limit. Both grouping paths must release the reservation on error.
    let small = MemoryBudget::new(320);
    for general_group in [true, false] {
        let opts = Options {
            general_group,
            memory_budget: Some(&small),
            ..Default::default()
        };
        let query = "SELECT (SUM(?v) AS ?s) WHERE { <urn:s> <urn:d> ?v }";
        let error = query_with(&*inline.snapshot(), query, &opts).unwrap_err();
        assert_eq!(error.kind, QueryErrorKind::ResourceLimit);
        assert_eq!(small.used(), 0);
    }
    drop((legacy, inline));
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn inline_delta_folds_follow_intern_order_through_replay() {
    use triplelight::exec::query_dataset_with;

    let root = std::env::temp_dir().join(format!("tl-delta-fold-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    fs::write(
        root.join("source.nt"),
        format!("<urn:k> <urn:p> \"9\"^^<{XSD}integer> .\n"),
    )
    .unwrap();
    let legacy = build(&root, false);
    let inline = build(&root, true);
    for store in [&legacy, &inline] {
        // In insertion order 1e18 + 5 - 1e18 rounds to zero. Lexical
        // ordering would cancel the large values first and leave five.
        for value in ["1.0E18", "5.0E0", "-1.0E18"] {
            store
                .update(&format!(
                    r#"INSERT DATA {{ <urn:s> <urn:separate> "{value}"^^<{XSD}double> }}"#
                ))
                .unwrap();
        }
        // One commit exercises ties at the same DELTA position, a
        // dictionary exception between two inline objects, and GRAPH.
        store.update(&format!(
            r#"PREFIX xsd: <{XSD}> INSERT DATA {{
                <urn:s> <urn:batch> "-2.0E18"^^xsd:double, "2.0E18"^^xsd:double, "6.0E0"^^xsd:double .
                <urn:s> <urn:mixed> "4.0E18"^^xsd:double, "8"^^xsd:double, "-4.0E18"^^xsd:double .
                GRAPH <urn:g> {{
                    <urn:s> <urn:n> "-3.0E18"^^xsd:double, "3.0E18"^^xsd:double, "7.0E0"^^xsd:double .
                }}
            }}"#
        )).unwrap();
    }
    let compare = |a: &Store, b: &Store| {
        for body in [
            "<urn:s> <urn:separate> ?v",
            "<urn:s> <urn:batch> ?v",
            "<urn:s> <urn:mixed> ?v",
            "GRAPH <urn:g> { <urn:s> <urn:n> ?v }",
            "GRAPH ?g { <urn:s> <urn:n> ?v }",
            "GRAPH <urn:g> { ?k <urn:n> ?v OPTIONAL { ?k <urn:none> ?x } }",
            "GRAPH ?g { ?k <urn:n> ?v OPTIONAL { ?k <urn:none> ?x } }",
            "?k <urn:batch> ?v OPTIONAL { GRAPH <urn:g> { ?k <urn:none> ?x } }",
        ] {
            let text = format!("SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a) WHERE {{ {body} }}");
            let run = |store: &Store, general_group| {
                let snap = store.snapshot();
                let opts = Options {
                    general_group,
                    ..Default::default()
                };
                let QueryResult::Solutions { rows, .. } =
                    query_dataset_with(&*snap, &*snap, &text, &opts).unwrap()
                else {
                    unreachable!()
                };
                assert!(rows[0].iter().all(Option::is_some));
                rows
            };
            let expected = run(a, true);
            for general in [false, true] {
                assert_eq!(run(b, general), expected, "{text}, general={general}");
            }
        }
    };
    compare(&legacy, &inline);
    drop((legacy, inline));
    let legacy = open(&root.join("original"));
    let inline = open(&root.join("values"));
    compare(&legacy, &inline);
    // Compare like generations. Compaction moves default-graph objects
    // out of the delta and into the unified dictionary in both stores.
    legacy.compact().unwrap();
    inline.compact().unwrap();
    compare(&legacy, &inline);
    drop((legacy, inline));
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn memory_value_ids_preserve_first_interned_order_across_groups() {
    let root = std::env::temp_dir().join(format!("tl-memory-fold-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let file = root.join("source.nt");
    let mut source = String::new();
    // The integer exception and MAX stay in the dictionary. Moving -1
    // behind MAX would cause a checked overflow. The two double groups
    // distinguish first-interned order from both numeric and text order.
    for (s, datatype, terms) in [
        ("a", "integer", ["+1", "-1", "9223372036854775807"]),
        ("b", "double", ["-1.0E18", "1.0E18", "5.0E0"]),
        ("c", "double", ["2.0E18", "7.0E0", "-2.0E18"]),
    ] {
        for term in terms {
            source.push_str(&format!(
                "<urn:{s}> <urn:p> \"{term}\"^^<{XSD}{datatype}> .\n"
            ));
        }
    }
    fs::write(&file, source).unwrap();
    let query = "SELECT ?s (SUM(?v) AS ?sum) (AVG(?v) AS ?avg)
                 WHERE { ?s <urn:p> ?v } GROUP BY ?s ORDER BY ?s";
    // Keep the process-wide opt-in local to each loader.
    let run = |mode: &str, workers: usize| {
        let output = Command::new(env!("CARGO_BIN_EXE_triplelight"))
            .env("TL_VALUE_IDS", mode)
            .arg("query")
            .arg(&file)
            .arg(query)
            .arg(format!("--parallel-load={workers}"))
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        String::from_utf8(output.stdout).unwrap()
    };
    for workers in [1, 2] {
        let expected = run("0", workers);
        for mode in ["1", "source"] {
            assert_eq!(
                run(mode, workers),
                expected,
                "{mode} with {workers} workers"
            );
        }
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn grouped_join_folds_preserve_checked_integer_and_double_sums() {
    let root = std::env::temp_dir().join(format!("tl-join-fold-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let source = format!(
        r#"<urn:a> <urn:p> "+1"^^<{XSD}integer> .
<urn:a> <urn:p> "-1"^^<{XSD}integer> .
<urn:a> <urn:p> "9223372036854775807"^^<{XSD}integer> .
<urn:b> <urn:p> "-1.0E18"^^<{XSD}double> .
<urn:b> <urn:p> "1.0E18"^^<{XSD}double> .
<urn:b> <urn:p> "5.0E0"^^<{XSD}double> .
<urn:root> <urn:group> <urn:ga> .
<urn:root> <urn:group> <urn:gb> .
<urn:ga> <urn:include> <urn:a> .
<urn:gb> <urn:include> <urn:b> .
"#
    );
    fs::write(root.join("source.nt"), source).unwrap();
    let legacy = build(&root, false);
    let inline = build(&root, true);
    // Each group has exactly one contributing subject. A join and
    // a membership test therefore encounter the same three objects.
    for body in [
        "?g <urn:include> ?k . ?k <urn:p> ?v",
        "{ SELECT DISTINCT ?g WHERE { ?root <urn:group> ?g } }
         ?k <urn:p> ?v FILTER EXISTS { ?g <urn:include> ?k }",
    ] {
        for function in ["SUM", "AVG"] {
            let query = format!(
                "SELECT ?g ({function}(?v) AS ?result) WHERE {{ {body} }} GROUP BY ?g ORDER BY ?g"
            );
            let expected = answers(&*legacy.snapshot(), &query, false);
            assert_eq!(expected.len(), 2);
            for push in [true, false] {
                assert_eq!(
                    answers(&*inline.snapshot(), &query, push),
                    expected,
                    "{query}, push={push}"
                );
            }
        }
    }
    drop((legacy, inline));
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn source_ordered_float_fold_is_stable_when_wal_sorts_references() {
    let root = std::env::temp_dir().join(format!("tl-source-replay-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    fs::write(
        root.join("source.nt"),
        r#"<urn:root> <urn:group> <urn:g> .
<urn:k> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Key> .
<urn:a> <urn:marker> <urn:k> .
<urn:b> <urn:marker> <urn:k> .
<urn:c> <urn:marker> <urn:k> .
<urn:g> <urn:include> <urn:k> .
"#,
    )
    .unwrap();
    let store = build_with_mode(&root, "source");
    // Three new witness IRIs first occur as objects in order 1, 2, 3.
    // Sorting these statements by subject visits them in order 1, 3, 2.
    // In binary32 this changes which addition loses the unit contribution.
    store
        .update(
            r#"INSERT DATA {
        <urn:a> <urn:ref> <urn:w1> .
        <urn:c> <urn:ref> <urn:w2> .
        <urn:b> <urn:ref> <urn:w3> .
        <urn:w1> <urn:owner> <urn:k> . <urn:w1> <urn:value> "16777216" .
        <urn:w2> <urn:owner> <urn:k> . <urn:w2> <urn:value> "1" .
        <urn:w3> <urn:owner> <urn:k> . <urn:w3> <urn:value> "-16777216" .
    }"#,
        )
        .unwrap();
    let query = "SELECT ?g (SUM(xsd:float(xsd:string(?v))) AS ?result) WHERE {
        { SELECT DISTINCT ?g WHERE { ?root <urn:group> ?g } }
        ?k a <urn:Key> . ?w <urn:owner> ?k . ?w <urn:value> ?v .
        FILTER EXISTS { ?g <urn:include> ?k }
    } GROUP BY ?g";
    let before = answers(&*store.snapshot(), query, false);
    assert_eq!(before.len(), 1);
    drop(store);
    let reopened = open(&root.join("values"));
    assert_eq!(answers(&*reopened.snapshot(), query, false), before);
    reopened.compact().unwrap();
    assert_eq!(answers(&*reopened.snapshot(), query, false), before);
    drop(reopened);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn ordered_group_membership_crosses_word_boundaries_in_both_directions() {
    use triplelight::exec::MemoryBudget;

    let root = std::env::temp_dir().join(format!("tl-many-groups-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    // Hub a contributes three events whose sequential binary32 sum is
    // zero (the ordinary wide fold gives one). Hub b contributes six.
    let mut source = String::from(
        r#"<urn:a> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Key> .
<urn:b> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Key> .
<urn:w1> <urn:owner> <urn:a> .
<urn:w1> <urn:value> "16777216" .
<urn:w2> <urn:owner> <urn:a> .
<urn:w2> <urn:value> "1" .
<urn:w3> <urn:owner> <urn:a> .
<urn:w3> <urn:value> "-16777216" .
<urn:w4> <urn:owner> <urn:b> .
<urn:w4> <urn:value> "6" .
"#,
    );
    let membership = |i: usize| (i + 1) % 4;
    for i in 0..129 {
        for (hub, bit) in [("a", 1), ("b", 2)] {
            if membership(i) & bit != 0 {
                source.push_str(&format!("<urn:g{i:03}> <urn:include> <urn:{hub}> .\n<urn:{hub}> <urn:exclude> <urn:g{i:03}> .\n"));
            }
        }
    }
    fs::write(root.join("source.nt"), source).unwrap();
    let store = build_with_mode(&root, "source");
    let budget = MemoryBudget::new(1 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Default::default()
    };
    for n in [63, 64, 65, 129] {
        let group = |i: usize| format!("<urn:g{i:03}>");
        let values = (0..n).map(group).collect::<Vec<_>>().join(" ");
        for (filter, complement) in [
            ("EXISTS { ?g <urn:include> ?k }", 0),
            ("NOT EXISTS { ?k <urn:exclude> ?g }", 3),
        ] {
            for function in ["SUM", "AVG"] {
                let query = format!(
                    "PREFIX xsd: <{XSD}>
                    SELECT ?g ({function}(xsd:float(xsd:string(?v))) AS ?result)
                    WHERE {{ VALUES ?g {{ {values} }}
                        ?k a <urn:Key> . ?w <urn:owner> ?k . ?w <urn:value> ?v .
                        FILTER {filter}
                    }} GROUP BY ?g ORDER BY ?g"
                );
                let QueryResult::Solutions { rows, .. } =
                    query_with(&*store.snapshot(), &query, &opts).unwrap()
                else {
                    unreachable!()
                };
                let actual = rows
                    .iter()
                    .map(|row| {
                        let text = row[1].as_ref().unwrap().to_string();
                        assert!(text.ends_with(&format!("^^<{XSD}float>")));
                        let value = text.split('"').nth(1).unwrap().parse::<f32>().unwrap();
                        (row[0].as_ref().unwrap().to_string(), value)
                    })
                    .collect::<Vec<_>>();
                let expected = (0..n)
                    .filter_map(|i| {
                        let value: f32 = match membership(i) ^ complement {
                            0 => return None,
                            1 => 0.0,
                            3 if function == "AVG" => 1.5,
                            _ => 6.0,
                        };
                        Some((group(i), value))
                    })
                    .collect::<Vec<_>>();
                assert_eq!(actual, expected, "{n} {filter} {function}");
                assert_eq!(budget.used(), 0);
            }
        }
    }
    drop(store);
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn fold_input_preserves_checked_sums_before_optional_and_bind() {
    use triplelight::exec::MemoryBudget;

    let root = std::env::temp_dir().join(format!("tl-fold-input-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    fs::write(
        root.join("source.nt"),
        format!(
            r#"<urn:s> <urn:i> "+1"^^<{XSD}integer> .
<urn:s> <urn:i> "-1"^^<{XSD}integer> .
<urn:s> <urn:i> "9223372036854775807"^^<{XSD}integer> .
<urn:s> <urn:d> "-1.0E18"^^<{XSD}double> .
<urn:s> <urn:d> "1.0E18"^^<{XSD}double> .
<urn:s> <urn:d> "5.0E0"^^<{XSD}double> .
<urn:s> <urn:copy> <urn:a> .
<urn:s> <urn:copy> <urn:b> .
<urn:a> <urn:ref> "+1"^^<{XSD}integer> .
<urn:b> <urn:ref> "-1"^^<{XSD}integer> .
<urn:s> <urn:w> <urn:a> .
<urn:s> <urn:w> <urn:b> .
<urn:s> <urn:w> <urn:c> .
<urn:s> <urn:w> <urn:d> .
<urn:s> <urn:w> <urn:e> .
<urn:r> <urn:edge> <urn:s> .
<urn:s> <urn:t> "1"^^<{XSD}integer> .
<urn:s> <urn:t> "2"^^<{XSD}integer> .
<urn:s> <urn:t> "10"^^<{XSD}integer> .
<urn:a> <urn:key> "1"^^<{XSD}integer> .
<urn:b> <urn:key> "2"^^<{XSD}integer> .
<urn:c> <urn:key> "2"^^<{XSD}integer> .
<urn:d> <urn:key> "10"^^<{XSD}integer> .
<urn:e> <urn:key> "10"^^<{XSD}integer> .
<urn:f> <urn:key> "10"^^<{XSD}integer> .
<urn:a> <urn:round> "-1.0E18"^^<{XSD}double> .
<urn:a> <urn:round> "1.0E18"^^<{XSD}double> .
<urn:a> <urn:round> "5.0E0"^^<{XSD}double> .
<urn:a> <urn:mark> <urn:wa> .
<urn:b> <urn:round> "0.0E0"^^<{XSD}double> .
<urn:b> <urn:round> "5.0E0"^^<{XSD}double> .
<urn:b> <urn:round> "1.0E17"^^<{XSD}double> .
<urn:b> <urn:round> "7.0E0"^^<{XSD}double> .
<urn:b> <urn:mark> <urn:wb> .
"#
        ),
    )
    .unwrap();
    let legacy = build(&root, false);
    let values = build_with_mode(&root, "source");
    let budget = MemoryBudget::new(1 << 20);
    let check = |text: &str| {
        let run = |store: &Store, general_group| {
            let opts = Options {
                general_group,
                memory_budget: Some(&budget),
                ..Default::default()
            };
            let QueryResult::Solutions { rows, .. } =
                query_with(&*store.snapshot(), text, &opts).unwrap()
            else {
                panic!("expected SELECT")
            };
            assert_eq!(budget.used(), 0);
            rows
        };
        let expected = run(&legacy, true);
        for general in [true, false] {
            assert_eq!(run(&values, general), expected, "{text}, general={general}");
        }
        expected
    };
    let sum = check(
        "SELECT (SUM(?v) AS ?sum) (AVG(?v) AS ?avg) WHERE {
        ?k <urn:i> ?v OPTIONAL { ?k <urn:missing> ?marker } }",
    );
    assert_eq!(
        sum[0][0],
        Some(triplelight::rdf::Literal::from(i64::MAX).into())
    );
    // COUNT pushdown visits keys globally in POS order (1, 10, 2),
    // unlike scanning subjects and grouping first encounters (1, 2, 10).
    // Each key must keep its own count when their order is restored.
    let grouped = "SELECT (SUM(IF(?v=1, 9223372036854775807, IF(?v=10, -1, 1))) AS ?s)
        (SUM(?v * ?n) AS ?paired) WHERE {
        { SELECT ?v (COUNT(*) AS ?n) WHERE { ?k <urn:key> ?v } GROUP BY ?v } }";
    let weighted = check(grouped);
    assert_eq!(weighted[0][0], sum[0][0]);
    assert_eq!(
        weighted[0][1],
        Some(triplelight::rdf::Literal::from(35_i64).into())
    );
    // A second object leaf can expand every value before materialization.
    // The same five witnesses repeat in the same order for each object.
    let rectangle = check(
        "SELECT (SUM(?v) AS ?sum) (SUM(DISTINCT ?v) AS ?distinct) (COUNT(?w) AS ?n)
         WHERE { ?k <urn:d> ?v . ?k <urn:w> ?w }",
    );
    assert_eq!(
        rectangle[0][0].as_ref().unwrap().to_string(),
        format!(r#""25"^^<{XSD}double>"#)
    );
    assert_eq!(
        rectangle[0][1].as_ref().unwrap().to_string(),
        format!(r#""5"^^<{XSD}double>"#)
    );
    assert_eq!(
        rectangle[0][2],
        Some(triplelight::rdf::Literal::from(15_i64).into())
    );
    // Each arm reaches a complete BGP with one seed. The seed can
    // already bind its center or carry an unrelated value.
    for center in ["<urn:s>", "?k"] {
        let bgp = format!("{center} <urn:d> ?v . {center} <urn:w> ?w");
        for body in [
            format!("{{ {bgp} }} UNION {{ ?k <urn:none> ?v }}"),
            format!("{bgp} OPTIONAL {{ ?k <urn:none> ?m }}"),
            format!("VALUES ?z {{ 1 }} {bgp}"),
            format!("VALUES ?k {{ <urn:s> }} {bgp}"),
        ] {
            assert_eq!(
                check(&format!(
                    "SELECT (SUM(?v) AS ?sum) (SUM(DISTINCT ?v) AS ?distinct) (COUNT(?w) AS ?n)
                     WHERE {{ {body} }}"
                )),
                rectangle
            );
        }
    }
    assert_eq!(
        check(
            "SELECT (SUM(DISTINCT ?v) AS ?s) (AVG(DISTINCT ?v) AS ?a) WHERE {
             VALUES ?k { <urn:s> } ?k <urn:i> ?v . ?k <urn:i> ?w }"
        ),
        sum
    );
    // Two seeds still have independent multiplicities. A repeated
    // product must not lose a copy or change its witness pairing.
    let duplicate = check(
        "SELECT (SUM(IF(?v = 5, 1, 0)) AS ?fives) (COUNT(*) AS ?n) WHERE {
         VALUES ?k { <urn:s> <urn:s> } ?k <urn:d> ?v . ?k <urn:w> ?w }",
    );
    assert_eq!(
        duplicate[0],
        [10_i64, 30].map(|n| Some(triplelight::rdf::Literal::from(n).into()))
    );
    let repeated = "SELECT (SUM(?v) AS ?sum) (SUM(DISTINCT ?v) AS ?distinct) (COUNT(?w) AS ?n)
         WHERE { VALUES ?k { <urn:s> <urn:s> } ?k <urn:d> ?v . ?k <urn:w> ?w }";
    let repeated_sum = check(repeated);
    // Two independent passes each end in 25. Combining their equal
    // objects into one sorted run would instead leave 50.
    assert_eq!(repeated_sum[0][..2], rectangle[0][..2]);
    assert_eq!(repeated_sum[0][2], duplicate[0][1]);
    // The pushed filter removes one object from b only. Restoring a
    // before discovering that incomplete prefix shifts the sum by 16.
    let partial = check(
        "SELECT (SUM(?v) AS ?s) WHERE { VALUES ?k { <urn:a> <urn:b> }
        { ?k <urn:round> ?v . ?k <urn:mark> ?w FILTER(?v != 7) } }",
    );
    assert_eq!(
        partial[0][0].as_ref().unwrap().to_string(),
        format!(r#""100000000000000000"^^<{XSD}double>"#)
    );
    let groups = check(
        "SELECT ?k (SUM(?v) AS ?s) WHERE { VALUES ?k { <urn:a> <urn:b> }
        { ?k <urn:round> ?v . ?k <urn:mark> ?w FILTER(?v != 7) } } GROUP BY ?k ORDER BY ?k",
    );
    assert_eq!(groups[0][1], rectangle[0][1]);
    assert_eq!(groups[1][1], partial[0][0]);
    // A second branch can contain an overlapping prebound object.
    // Repairing the first independently perturbs the final rounding.
    let branches = check(&format!(
        r#"SELECT (SUM(?v) AS ?s) WHERE {{
        {{ VALUES ?z {{ 1 2 }} <urn:a> <urn:round> ?v . <urn:a> <urn:mark> ?w }}
        UNION {{ VALUES ?v {{ "0.0E0"^^<{XSD}double> UNDEF }}
        <urn:b> <urn:round> ?v . <urn:b> <urn:mark> ?w FILTER(?v != 7) }} }}"#
    ));
    assert_eq!(branches, partial);
    // The prebound term exists for b only. Its absence from the final
    // batch proves that every surviving binding of v was free.
    let absent_here = check(&format!(
        r#"SELECT (SUM(?v) AS ?s) WHERE {{ VALUES ?v {{ "7.0E0"^^<{XSD}double> UNDEF }}
        <urn:a> <urn:round> ?v . <urn:a> <urn:mark> ?w }}"#
    ));
    assert_eq!(absent_here[0][0], rectangle[0][1]);
    // A blank pattern label is the same hidden subject column in both arms.
    let blank = check(
        "SELECT (SUM(?v) AS ?s) WHERE {
         VALUES ?z { 1 2 } _:x <urn:d> ?v . _:x <urn:w> ?w }",
    );
    assert_eq!(blank[0][0], rectangle[0][0]);
    for (seeds, copies) in [
        ("VALUES ?k { <urn:s> <urn:a> }", 1),
        ("VALUES ?k { UNDEF <urn:s> }", 2),
        ("VALUES ?k { 1 <urn:s> <urn:absent> }", 1),
        ("VALUES ?z { 1 2 1 }", 3),
        ("VALUES ?v { 1 UNDEF }", 1),
    ] {
        let mixed = check(&repeated.replace("VALUES ?k { <urn:s> <urn:s> }", seeds));
        assert_eq!(mixed[0][..2], rectangle[0][..2]);
        assert_eq!(
            mixed[0][2],
            Some(triplelight::rdf::Literal::from(15_i64 * copies).into())
        );
    }
    // A real prebound hit overlaps the free expansion. Neither its
    // multiplicity nor its pairing with the other arm may be changed.
    let overlap = check(&format!(
        r#"SELECT (SUM(IF(?v=5,1,0)) AS ?fives) (SUM(IF(?v=5 && ?w=<urn:a>,1,0)) AS ?pairs)
        (COUNT(*) AS ?n) WHERE {{ VALUES ?v {{ "5.0E0"^^<{XSD}double> UNDEF }}
        ?k <urn:d> ?v . ?k <urn:w> ?w }}"#
    ));
    assert_eq!(
        overlap[0],
        [10_i64, 2, 20].map(|n| Some(triplelight::rdf::Literal::from(n).into()))
    );
    assert_eq!(
        check(
            "SELECT (SUM(DISTINCT ?v) AS ?s) (AVG(DISTINCT ?v) AS ?a) WHERE {
             VALUES ?k { <urn:s> <urn:s> <urn:s> } ?k <urn:i> ?v . ?k <urn:i> ?w }"
        ),
        sum
    );
    let two_runs = "SELECT (SUM(?v) AS ?sum) WHERE {
        { ?k <urn:d> ?v . ?k <urn:w> ?w } UNION { ?k <urn:d> ?v . ?k <urn:w> ?w } }";
    assert_eq!(check(two_runs)[0][0], rectangle[0][0]);
    assert_eq!(
        check("SELECT (SUM(DISTINCT ?v) AS ?s) WHERE { ?k <urn:w> ?w . ?k <urn:i> ?v }")[0][0],
        sum[0][0]
    );
    // Equal widths alone are insufficient. The two candidate blocks
    // differ in a middle witness, so changing their labels would break
    // the pairing measured by the second aggregate.
    let irregular = check(
        "SELECT (SUM(?v) AS ?sum) (SUM(IF(?v = 10 && ?w = <urn:c>, 1, 0)) AS ?paired)
         WHERE { ?k <urn:t> ?v . ?k <urn:w> ?w
         FILTER(IF(?v = 10, ?w != <urn:b>, ?w != <urn:c>)) }",
    );
    assert_eq!(
        irregular[0][1],
        Some(triplelight::rdf::Literal::from(1_i64).into())
    );
    for body in [
        "?k <urn:i> ?v MINUS { ?k <urn:missing> ?c }",
        "{ SELECT * WHERE { ?k <urn:i> ?v } }",
        "?k <urn:i> ?v VALUES ?z { 1 }",
        "{ ?k <urn:i> ?v } UNION { ?k <urn:missing> ?v }",
        "VALUES ?k { <urn:s> } ?k <urn:i> ?v",
        "VALUES ?z { 1 } ?k <urn:i> ?v",
        "{ SELECT DISTINCT ?v WHERE { ?k <urn:i> ?v } }",
        "{ SELECT ?v WHERE { ?k <urn:i> ?v } GROUP BY ?v }",
        "{ SELECT ?v (COUNT(*) AS ?n) WHERE { ?k <urn:i> ?v } GROUP BY ?v }",
        "?k <urn:i> ?v { SELECT ?k WHERE { ?k <urn:copy> <urn:a> } }",
        "?k <urn:i> ?v OPTIONAL { ?k <urn:copy> ?c FILTER(?c=<urn:a>) } FILTER(BOUND(?c))",
        "?k <urn:i> ?v OPTIONAL { ?k <urn:missing> ?o } FILTER EXISTS { ?k <urn:copy> ?c }",
        "?k <urn:i> ?v FILTER NOT EXISTS { ?k <urn:none> ?o }",
        "?k <urn:i> ?v FILTER(EXISTS { ?k <urn:copy> ?c } && ?v != 0)",
        "?k <urn:i> ?v FILTER(!EXISTS { ?k <urn:none> ?o } && ?v != 0)",
        "?k <urn:i> ?v FILTER NOT EXISTS { ?k <urn:copy> ?c FILTER(RAND() < 0) }",
        "?k <urn:copy> <urn:a> OPTIONAL { ?k <urn:i> ?v FILTER(?v != 0) }",
        "?k <urn:copy> <urn:a> OPTIONAL { ?k <urn:i> ?v BIND(?v AS ?x) }",
    ] {
        assert_eq!(
            check(&format!(
                "SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a) WHERE {{ {body} }}"
            )),
            sum
        );
    }
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?s) (SUM(?x) AS ?also)
               WHERE { ?k <urn:i> ?v BIND(?v AS ?x) }"
        )[0],
        [sum[0][0].clone(), sum[0][0].clone()]
    );
    // The checked sum can also be fed exclusively by the right-hand
    // probe. Each of its two left bindings must keep its own matches.
    let probes = check(
        "SELECT ?c (SUM(?v) AS ?sum) (AVG(?v) AS ?avg) WHERE {
        ?k <urn:copy> ?c OPTIONAL { ?k <urn:i> ?v } } GROUP BY ?c ORDER BY ?c",
    );
    assert_eq!(probes.len(), 2);
    for probe in probes {
        assert_eq!(probe[1..], sum[0]);
    }
    assert_eq!(
        check(
            "SELECT (SUM(?v + 0) AS ?s) WHERE {
        ?k <urn:copy> <urn:a> OPTIONAL { ?k <urn:i> ?v } }"
        )[0][0],
        sum[0][0]
    );
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?sum) (AVG(?v) AS ?avg) WHERE {
        ?k <urn:i> ?v OPTIONAL { ?k <urn:copy> ?c FILTER(?c = <urn:a>) } }"
        ),
        sum
    );
    assert_eq!(
        check(
            "SELECT (SUM(DISTINCT ?v) AS ?sum) (AVG(DISTINCT ?v) AS ?avg) WHERE {
        ?k <urn:i> ?v OPTIONAL { ?k <urn:copy> ?c } FILTER(BOUND(?c)) }"
        ),
        sum
    );
    assert_eq!(
        check(
            "SELECT (SUM(?x) AS ?sum) (AVG(?x) AS ?avg) WHERE {
        ?k <urn:i> ?v BIND(?v AS ?x) }"
        ),
        sum
    );
    let joined = check(
        "SELECT (SUM(?v) AS ?sum) (COUNT(?c) AS ?count) WHERE {
        ?k <urn:d> ?v OPTIONAL { ?k <urn:copy> ?c } }",
    );
    assert_eq!(
        joined[0][0].as_ref().unwrap().to_string(),
        format!(r#""10"^^<{XSD}double>"#)
    );
    assert_eq!(
        joined[0][1],
        Some(triplelight::rdf::Literal::from(6_i64).into())
    );
    // VALUES expands each object twice. UNION instead concatenates two
    // complete runs. Globally sorting those runs would change 5 into 10.
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?s) (COUNT(?v) AS ?n) WHERE {
        ?k <urn:d> ?v VALUES ?z { 1 1 } }"
        ),
        joined
    );
    let arms = check(
        "SELECT (SUM(?v + 0) AS ?s) (COUNT(?v) AS ?n) WHERE {
        { ?k <urn:d> ?v } UNION { ?k <urn:d> ?v } }",
    );
    assert_eq!(arms[0][1], joined[0][1]);
    assert_eq!(
        arms[0][0].as_ref().unwrap().to_string(),
        format!(r#""5"^^<{XSD}double>"#)
    );
    // Two independent OPTIONAL leaves choose the smaller posting first.
    // A pair of complete inner runs gives 5, while five copies of each
    // outer value give 25. Replay the latter for a duplicate input.
    let inner_star = "SELECT (SUM(?v) AS ?s) (COUNT(?c) AS ?n) WHERE {
        VALUES ?k { <urn:s> } OPTIONAL { ?k <urn:d> ?v . ?k <urn:copy> ?c } }";
    assert_eq!(check(inner_star), arms);
    let outer_star = check(
        "SELECT (SUM(?v) AS ?s) (SUM(DISTINCT ?v) AS ?one) (COUNT(?c) AS ?n) WHERE {
        VALUES ?k { <urn:s> <urn:s> } OPTIONAL { ?k <urn:w> ?c . ?k <urn:d> ?v } }",
    );
    assert_eq!(outer_star[0][..2], rectangle[0][..2]);
    assert_eq!(
        outer_star[0][2],
        Some(triplelight::rdf::Literal::from(30_i64).into())
    );
    for arm in ["?k <urn:copy> ?c", "?k <urn:w> ?c", "?c <urn:edge> ?k"] {
        assert_eq!(
            check(&format!(
                "SELECT (SUM(DISTINCT ?v) AS ?s) (AVG(DISTINCT ?v) AS ?a) WHERE {{
                VALUES ?k {{ <urn:s> }} OPTIONAL {{ ?k <urn:i> ?v . {arm} }} }}"
            )),
            sum
        );
    }
    // Each center has just one of the two arms. No partial hit may
    // leak through, even when both missing expansions are replayed.
    let misses = check(
        "SELECT (SUM(IF(BOUND(?v), ?v, 0)) AS ?s) (COUNT(?c) AS ?n) (COUNT(*) AS ?all)
         WHERE { VALUES ?k { <urn:a> <urn:a> <urn:s> <urn:s> }
         OPTIONAL { ?k <urn:key> ?v . ?k <urn:copy> ?c } }",
    );
    assert_eq!(
        misses[0],
        [0_i64, 0, 4].map(|n| Some(triplelight::rdf::Literal::from(n).into()))
    );
    // Two identical seeds start two independent scans. Coalescing them
    // would give the same incorrect 10 as merging both UNION arms.
    for body in [
        "VALUES ?z { 1 1 } ?k <urn:d> ?v",
        "VALUES ?k { <urn:s> <urn:s> } ?k <urn:d> ?v",
        r#"VALUES ?v { UNDEF UNDEF "42" } ?k <urn:d> ?v"#,
        "VALUES ?k { <urn:s> <urn:s> } OPTIONAL { ?k <urn:d> ?v }",
        "VALUES ?z { 1 1 } OPTIONAL { <urn:s> <urn:d> ?v }",
    ] {
        assert_eq!(
            check(&format!(
                "SELECT (SUM(?v) AS ?s) (COUNT(?v) AS ?n) WHERE {{ {body} }}"
            )),
            arms
        );
    }
    // Unlike a required scan, OPTIONAL keeps an unmatched scratch
    // binding between the two copies. Its 7 must not move to the end.
    let absent = check(
        r#"SELECT (SUM(IF(isNumeric(?v), ?v, 7)) AS ?s) (COUNT(?v) AS ?n) WHERE {
        VALUES ?v { UNDEF "42" UNDEF } OPTIONAL { <urn:s> <urn:d> ?v } }"#,
    );
    assert_eq!(absent[0][0], arms[0][0]);
    assert_eq!(
        absent[0][1],
        Some(triplelight::rdf::Literal::from(7_i64).into())
    );
    // Existing terms are actual seeds. Their supplied order gives zero.
    let supplied = check(&format!(
        r#"SELECT (SUM(?v) AS ?s) WHERE {{
        VALUES ?v {{ "1.0E18"^^<{XSD}double> "5.0E0"^^<{XSD}double> "-1.0E18"^^<{XSD}double> }}
        <urn:s> <urn:d> ?v }}"#
    ));
    assert_eq!(
        supplied[0][0].as_ref().unwrap().to_string(),
        format!(r#""0"^^<{XSD}double>"#)
    );
    // The first arm must remain charged while the second arm holds
    // rendered keys. Measure that workspace rather than assuming a
    // particular string capacity or machine word size.
    let single = "SELECT (SUM(?v) AS ?s) WHERE { ?k <urn:d> ?v }";
    let union = "SELECT (SUM(?v) AS ?s) WHERE {
        { ?k <urn:d> ?v } UNION { ?k <urn:d> ?v } }";
    let bounded = |store: &Store, text: &str, limit| {
        let memory = MemoryBudget::new(limit).with_accounting();
        let opts = Options {
            general_group: true,
            memory_budget: Some(&memory),
            ..Default::default()
        };
        let result = query_with(&*store.snapshot(), text, &opts);
        assert_eq!(memory.used(), 0);
        (result, memory.report().unwrap().peak_reserved_bytes)
    };
    let (one, baseline) = bounded(&values, single, 1 << 20);
    one.unwrap();
    let (both, peak) = bounded(&values, union, 1 << 20);
    both.unwrap();
    assert!(peak > baseline);
    bounded(&values, union, peak).0.unwrap();
    assert_eq!(
        bounded(&values, union, peak - 1).0.unwrap_err().kind,
        triplelight::exec::QueryErrorKind::ResourceLimit
    );
    bounded(&legacy, union, peak - 1).0.unwrap();
    // Both layouts hold all result rows. The extra rank workspace is
    // exactly one copy, independent of the number of identical seeds.
    let rank_bytes = |query: &str| {
        let (old, rows) = bounded(&legacy, query, 1 << 20);
        let (new, total) = bounded(&values, query, 1 << 20);
        old.unwrap();
        new.unwrap();
        total.checked_sub(rows).unwrap()
    };
    let rank_peak = rank_bytes(repeated);
    assert!(rank_peak > 0);
    assert_eq!(
        rank_bytes(&repeated.replace("<urn:s> <urn:s>", "<urn:s>")),
        rank_peak
    );
    for query in [
        grouped,
        inner_star,
        two_runs,
        repeated,
        "SELECT (SUM(?v) AS ?s) WHERE {
         VALUES ?z { 1 2 1 } <urn:s> <urn:d> ?v . <urn:s> <urn:w> ?w }",
        "SELECT (SUM(?v) AS ?s) WHERE {
         VALUES ?k { <urn:s> } OPTIONAL { ?k <urn:d> ?v . ?k <urn:w> ?c } }",
        "SELECT (SUM(?v) AS ?s) WHERE { ?k <urn:d> ?v . ?k <urn:w> ?w }",
    ] {
        let (result, peak) = bounded(&values, query, 1 << 20);
        result.unwrap();
        bounded(&values, query, peak).0.unwrap();
        assert_eq!(
            bounded(&values, query, peak - 1).0.unwrap_err().kind,
            triplelight::exec::QueryErrorKind::ResourceLimit
        );
    }
    let correlated = check(
        "SELECT (SUM(?v) AS ?sum) (SUM(IF(BOUND(?a), IF(?a = <urn:a>, ?v, -?v), 0)) AS ?hits)
        WHERE { ?k <urn:i> ?v OPTIONAL { ?a <urn:ref> ?v } }",
    );
    assert_eq!(
        correlated[0][1],
        Some(triplelight::rdf::Literal::from(2_i64).into())
    );
    // A projected, ordered slice controls its own input order. Here MAX + 1
    // overflows before -1 arrives. Sorting the outer input would hide it.
    let ordered = check(
        "SELECT (SUM(?v) AS ?sum) WHERE {
        { SELECT ?k ?v WHERE { ?k <urn:i> ?v } ORDER BY DESC(?v) LIMIT 3 }
        OPTIONAL { ?k <urn:missing> ?c } }",
    );
    assert_eq!(ordered[0][0], None);
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?sum) WHERE {
             { SELECT DISTINCT ?v WHERE { VALUES ?k { <urn:s> }
               ?k <urn:i> ?v . ?k <urn:w> ?w } ORDER BY DESC(?v) LIMIT 3 } }"
        ),
        ordered
    );
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?sum) WHERE {
        { SELECT ?v WHERE { ?k <urn:i> ?v } ORDER BY DESC(?v) } }"
        ),
        ordered
    );
    #[cfg(feature = "rdf-12")]
    assert_eq!(
        check(
            "SELECT (SUM(?v) AS ?sum) (AVG(?v) AS ?avg) WHERE {
        ?k <urn:i> ?v BIND(TRIPLE(?k, <urn:i>, ?v) AS ?t)
        FILTER(sameTerm(OBJECT(?t), ?v)) }"
        ),
        sum
    );
    drop((values, legacy));
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn mixed_folds_must_not_repair_only_one_of_two_ordered_operands() {
    let root = std::env::temp_dir().join(format!("tl-fold-linked-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let mut data = String::new();
    for (s, p, values) in [
        ("seedA", "step", &[3][..]),
        ("seedB", "step", &[1, 2, 10]),
        ("a", "key", &[3]),
        ("b0", "key", &[1]),
        ("b5", "key", &[2]),
        ("b17", "key", &[10]),
        ("a", "i", &[1, 2, 10]),
        ("b", "i", &[4]),
        ("a", "w", &[3]),
        ("b", "w", &[1, 2, 10]),
        ("a", "r", &[100, 200, 1000]),
        ("b", "r", &[1, 2, 3]),
    ] {
        for n in values {
            data.push_str(&format!("<urn:{s}> <urn:{p}> \"{n}\"^^<{XSD}integer> .\n"));
        }
    }
    for (s, value) in [
        ("a", "-1.0E18"),
        ("a", "1.0E18"),
        ("a", "5.0E0"),
        ("b0", "0.0E0"),
        ("b5", "5.0E0"),
        ("b17", "1.0E17"),
    ] {
        data.push_str(&format!("<urn:{s}> <urn:d> \"{value}\"^^<{XSD}double> .\n"));
    }
    fs::write(root.join("source.nt"), data).unwrap();
    let legacy = build(&root, false);
    let values = build_with_mode(&root, "source");
    let compare = |query: &str| {
        let expected = answers(&*legacy.snapshot(), query, false);
        assert_eq!(expected.len(), 1);
        assert_eq!(
            answers(&*values.snapshot(), query, false),
            expected,
            "{query}"
        );
    };
    // A second remapped object determines the order of visited subjects.
    compare(
        "SELECT (SUM(?v) AS ?s) WHERE { VALUES ?seed { <urn:seedA> <urn:seedB> }
        ?seed <urn:step> ?w . ?k <urn:key> ?w . ?k <urn:d> ?v }",
    );
    // The sibling expression depends on both arms.
    compare(
        "SELECT (SUM(?v) AS ?c)
        (SUM(IF(?v=4,IF(?w=1,0.0E0,IF(?w=2,5.0E0,1.0E17)),
            IF(?v=1,-1.0E18,IF(?v=2,5.0E0,1.0E18)))) AS ?s)
        WHERE { VALUES ?k { <urn:a> <urn:b> } ?k <urn:i> ?v . ?k <urn:w> ?w }",
    );
    // The same coupling can be hidden in a filter or a BIND.
    let condition = "?k=<urn:a> || (?w=1 && ?v=3) || (?w=2 && ?v=2) || (?w=10 && ?v=1)";
    for body in [
        format!("{{ ?k <urn:w> ?w . ?k <urn:r> ?v FILTER({condition}) }}"),
        format!("?k <urn:w> ?w . ?k <urn:r> ?v BIND(({condition}) AS ?ok) FILTER(?ok)"),
    ] {
        compare(&format!(
            "SELECT (SUM(IF(?v=100,-1.0E18,IF(?v=1000,1.0E18,
              IF(?v=1,1.0E17,IF(?v=3,0.0E0,5.0E0))))) AS ?s)
            WHERE {{ VALUES ?k {{ <urn:a> <urn:b> }} {body} }}"
        ));
    }
    drop((legacy, values));
    fs::remove_dir_all(root).unwrap();
}
