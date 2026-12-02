//! A typed v8 base must return the same date-filter bag through every access path.
//! This is a separate test target because the build's typed-ID switch is process-global.

use std::path::Path;
use triplelight::exec::{Options, QueryResult, query_with};
use triplelight::storage::external_build::set_typed_ids;
use triplelight::storage::wide_tables::{BuildOptions, WithTables};
use triplelight::storage::{DiskSnapshot, MemorySnapshot, write_disk_snapshot};

fn bag(result: QueryResult) -> Vec<String> {
    let QueryResult::Solutions { rows, .. } = result else {
        panic!("expected solutions");
    };
    let mut rows: Vec<_> = rows.into_iter().map(|row| format!("{row:?}")).collect();
    rows.sort();
    rows
}

fn build(dir: &Path, source: &MemorySnapshot, typed: bool) {
    set_typed_ids(typed);
    let built = write_disk_snapshot(dir, source);
    set_typed_ids(false);
    built.unwrap();
}

#[test]
fn canonical_dates_match_with_default_index_and_forced_table() {
    let dir = std::env::temp_dir().join(format!(
        "triplelight-typed-date-parity-{}",
        std::process::id()
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir(&dir).unwrap();
    let date = "http://www.w3.org/2001/XMLSchema#date";
    let mut data = String::new();
    for i in 0..300 {
        let form = format!("2007-{:02}-{:02}", 1 + i / 28, 1 + i % 28);
        data.push_str(&format!(
            "<urn:r{i}> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Review> .\n<urn:r{i}> <urn:date> \"{form}\"^^<{date}> .\n<urn:r{i}> <urn:for> <urn:p{}> .\n",
            i % 7
        ));
    }
    let source = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let plain = dir.join("plain");
    let typed = dir.join("typed");
    build(&plain, &source, false);
    build(&typed, &source, true);
    let plain = DiskSnapshot::open(&plain).unwrap();
    let typed = DiskSnapshot::open(&typed).unwrap();
    assert!(!plain.typed_ids());
    assert!(typed.typed_ids());

    let query = format!(
        "SELECT ?r ?p ?d WHERE {{ ?r <urn:for> ?p . ?r <urn:date> ?d . FILTER(?d >= \"2007-10-10\"^^<{date}> && ?d < \"2007-10-15\"^^<{date}>) }}"
    );
    let no_pushdown = Options {
        range_pushdown: false,
        ..Options::default()
    };
    let expected = bag(query_with(&plain, &query, &no_pushdown).unwrap());
    assert_eq!(expected.len(), 5);
    assert_eq!(
        bag(query_with(&typed, &query, &no_pushdown).unwrap()),
        expected
    );
    assert_eq!(
        bag(query_with(&typed, &query, &Options::default()).unwrap()),
        expected
    );

    // The same RDF term must get one ID whether it came from storage, VALUES,
    // or a constructor in BIND. These joins use term identity, not value equality.
    for join in [
        "VALUES ?d { \"2007-10-12\"^^xsd:date } ?r <urn:date> ?d",
        "BIND(xsd:date(\"2007-10-12\") AS ?d) ?r <urn:date> ?d",
    ] {
        let query = format!(
            "PREFIX xsd: <{date}> SELECT ?r ?d WHERE {{ {join} }}",
            date = "http://www.w3.org/2001/XMLSchema#"
        );
        let plain_rows = bag(query_with(&plain, &query, &Options::default()).unwrap());
        assert_eq!(plain_rows.len(), 1, "{join}");
        assert_eq!(
            bag(query_with(&typed, &query, &Options::default()).unwrap()),
            plain_rows,
            "{join}"
        );
    }

    let wide = WithTables::build(
        DiskSnapshot::open(dir.join("typed")).unwrap(),
        BuildOptions {
            min_fill: 0.0,
            min_share: 0.0,
        },
    )
    .unwrap();
    assert!(wide.table_count() > 0);
    let table_off = Options {
        force_wide_tables: true,
        range_pushdown: false,
        ..Options::default()
    };
    let table_on = Options {
        force_wide_tables: true,
        ..Options::default()
    };
    assert_eq!(
        bag(query_with(&wide, &query, &table_off).unwrap()),
        expected
    );
    assert_eq!(bag(query_with(&wide, &query, &table_on).unwrap()), expected);
    // A noncanonical date remains a literal-tag term. The narrow date proof
    // declines this predicate, and the residual FILTER keeps the fallback.
    let mut mixed_data = data;
    mixed_data.push_str(&format!(
        "<urn:fallback> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <urn:Review> .\n<urn:fallback> <urn:date> \"2007-10-12Z\"^^<{date}> .\n<urn:fallback> <urn:for> <urn:p0> .\n"
    ));
    let mixed_source = MemorySnapshot::from_ntriples(mixed_data.as_bytes()).unwrap();
    let mixed_dir = dir.join("mixed");
    build(&mixed_dir, &mixed_source, true);
    let mixed = DiskSnapshot::open(&mixed_dir).unwrap();
    let mixed_expected = bag(query_with(&mixed_source, &query, &Options::default()).unwrap());
    assert_eq!(mixed_expected.len(), 6);
    assert_eq!(
        bag(query_with(&mixed, &query, &Options::default()).unwrap()),
        mixed_expected
    );
    let mixed_wide = WithTables::build(
        DiskSnapshot::open(&mixed_dir).unwrap(),
        BuildOptions {
            min_fill: 0.0,
            min_share: 0.0,
        },
    )
    .unwrap();
    assert_eq!(
        bag(query_with(&mixed_wide, &query, &table_on).unwrap()),
        mixed_expected
    );
    drop(mixed_wide);
    drop(mixed);
    drop(wide);
    drop(typed);
    drop(plain);
    std::fs::remove_dir_all(dir).unwrap();
}
