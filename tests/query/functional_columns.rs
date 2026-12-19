//! Run the same requests before, during and after admission. Compare the
//! optimized result with the general evaluator, including duplicate counts.
use std::fmt::Write;
use std::sync::Arc;
use triplelight::exec::{Options, QueryResult, query_with};
use triplelight::storage::{Dictionary, DiskSnapshot, Snapshot, build_disk_snapshot};
use triplelight::store::{Change, Overlay};
use triplelight_rdf::{Literal, NamedNode, Triple};

fn answers(snap: &impl Snapshot, q: &str, general: bool) -> Vec<String> {
    let opts = Options {
        general_group: general,
        count_pushdown: !general,
        ..Options::default()
    };
    let QueryResult::Solutions { rows, .. } = query_with(snap, q, &opts).unwrap() else {
        panic!()
    };
    let mut rows: Vec<_> = rows.iter().map(|r| format!("{r:?}")).collect();
    rows.sort();
    rows
}

#[test]
fn disk_columns_respect_partial_domains_reuse_and_overlay_changes() {
    let dir = std::env::temp_dir().join(format!("triplelight-columns-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let source = dir.join("input.nt");
    let store = dir.join("base");
    let _ = std::fs::remove_dir_all(&store);
    let mut data = String::new();
    for i in 0..10_000 {
        let s = format!("<urn:s{i:05}>");
        if i % 17 != 0 {
            writeln!(data, "{s} <urn:key> <urn:g{}> .", i % 19).unwrap();
        }
        if i % 13 != 0 {
            writeln!(
                data,
                "{s} <urn:n> \"{}\"^^<http://www.w3.org/2001/XMLSchema#integer> .",
                i % 41 - 20
            )
            .unwrap();
        }
        writeln!(
            data,
            "{s} <urn:date> \"2025-04-{:02}\"^^<http://www.w3.org/2001/XMLSchema#date> .",
            1 + i % 26
        )
        .unwrap();
        writeln!(data, "{s} <urn:link> <urn:x{}> .", i % 29).unwrap();
        writeln!(data, "{s} <urn:multi> <urn:x0> .").unwrap();
    }
    data.push_str("<urn:s09999> <urn:multi> <urn:x1> .\n");
    for i in 0..29 {
        writeln!(data, "<urn:x{i}> <urn:tag> <urn:t{}> .", i % 2).unwrap();
    }
    std::fs::write(&source, data).unwrap();
    build_disk_snapshot(&store, Some(&source)).unwrap();
    let snap = DiskSnapshot::open(&store).unwrap();
    let id = |s: &str| {
        snap.lookup(&NamedNode::new_unchecked(s).into())
            .unwrap()
            .unwrap()
    };
    let (key, n, multi) = (id("urn:key"), id("urn:n"), id("urn:multi"));
    // A tight work cap must leave admission available to the next query.
    // An interrupted builder cannot poison the cache or publish a prefix.
    let cold = DiskSnapshot::open(&store).unwrap();
    let no_scan = || panic!("unexpected scan");
    assert!(
        cold.functional_column(key, u64::MAX, &no_scan)
            .unwrap()
            .is_none()
    );
    assert!(cold.functional_column(key, 10, &no_scan).unwrap().is_none());
    let interrupted = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        let _ = cold.functional_column(key, u64::MAX, &|| {
            assert!(
                cold.functional_column(key, u64::MAX, &no_scan)
                    .unwrap()
                    .is_none()
            );
            panic!("cancel admission");
        });
    }));
    assert!(interrupted.is_err());
    let rebuilt = cold
        .functional_column(key, u64::MAX, &|| {})
        .unwrap()
        .unwrap();
    assert_eq!(rebuilt.get(id("urn:s09999")), Some(id("urn:g5")));
    // Evict stale seen-only entries without losing an admitted column.
    for i in 0..300 {
        let predicate = id(&format!("urn:s{i:05}"));
        assert!(
            cold.functional_column(predicate, u64::MAX, &no_scan)
                .unwrap()
                .is_none()
        );
    }
    assert!(Arc::ptr_eq(
        &rebuilt,
        &cold.functional_column(key, 0, &no_scan).unwrap().unwrap()
    ));
    drop(cold);
    let group = "SELECT ?g (COUNT(*) AS ?c) (SUM(?v) AS ?s) (AVG(?v) AS ?a) WHERE { ?x <urn:key> ?g . ?x <urn:n> ?v } GROUP BY ?g";
    let tree = "SELECT ?g (COUNT(?s) AS ?c) WHERE { ?s <urn:key> ?g . ?s <urn:link> ?x . ?x <urn:tag> <urn:t1> } GROUP BY ?g";
    let ranges = r#"PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
        SELECT ?g ?a ?b WHERE {
          { SELECT ?g (COUNT(?s) AS ?a) WHERE {
              ?s <urn:key> ?g . ?s <urn:date> ?d . FILTER(?d >= "2025-04-05"^^xsd:date)
          } GROUP BY ?g }
          { SELECT ?g (COUNT(?s) AS ?b) WHERE {
              ?s <urn:key> ?g . ?s <urn:date> ?d . FILTER(?d < "2025-04-20"^^xsd:date)
          } GROUP BY ?g }
        }"#;
    for q in [
        group,
        tree,
        ranges,
        &tree.replace("urn:t1", "urn:t0"),
        &ranges.replace("04-20", "04-09"),
    ] {
        let expected = answers(&snap, q, true);
        assert_eq!(expected.len(), 19);
        for _ in 0..3 {
            assert_eq!(answers(&snap, q, false), expected);
        }
    }
    let keys = snap
        .functional_column(key, u64::MAX, &|| panic!("should be cached"))
        .unwrap()
        .unwrap();
    assert_eq!(keys.get(id("urn:s00000")), None);
    assert_eq!(keys.get(id("urn:s00001")), Some(id("urn:g1")));
    for _ in 0..3 {
        assert!(
            snap.functional_column(multi, u64::MAX, &|| {})
                .unwrap()
                .is_none()
        );
    }
    let base = Overlay::from_base(Arc::new(snap));
    let change = Triple::new(
        NamedNode::new_unchecked("urn:s00001"),
        NamedNode::new_unchecked("urn:n"),
        Literal::from(502i64),
    );
    let (changed, _) = base.with_changes(&[(Change::Insert, change)]).unwrap();
    assert!(
        changed
            .functional_column(n, u64::MAX, &|| {})
            .unwrap()
            .is_none()
    );
    assert!(Arc::ptr_eq(
        &keys,
        &changed
            .functional_column(key, u64::MAX, &|| {})
            .unwrap()
            .unwrap()
    ));
    assert_ne!(
        answers(&base, group, false),
        answers(&changed, group, false)
    );
    assert_eq!(
        answers(&changed, group, false),
        answers(&changed, group, true)
    );
    std::fs::remove_dir_all(dir).unwrap();
}
