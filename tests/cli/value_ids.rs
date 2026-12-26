//! A writer process selects the experimental formats. The parent reopens
//! them and compares exact RDF bags with the legacy, unfiltered access path.
use std::{fs, path::Path, process::Command};
use triplelight::{
    exec::{Options, QueryResult, query_with},
    storage::{DiskBase, DiskSnapshot, Snapshot},
    store::{Store, StoreUpdate},
};

fn build(root: &Path, inline: bool) -> Store {
    let dir = root.join(if inline { "values" } else { "original" });
    fs::create_dir(&dir).unwrap();
    let base = dir.join("base-0");
    let output = Command::new(env!("CARGO_BIN_EXE_triplelight"))
        .env("TL_VALUE_IDS", if inline { "1" } else { "0" })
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

fn compare(original: &Store, values: &Store, n: usize) {
    let a = original.snapshot();
    let b = values.snapshot();
    assert!(b.inline_values());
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
