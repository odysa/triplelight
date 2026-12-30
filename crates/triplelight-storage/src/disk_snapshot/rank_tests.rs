//! Exercise the real query entry point over a four-order V5 base.
//! The environment modes run in isolated processes.
use super::*;
use crate::{
    exec::{MemoryBudget, Options, QueryResult, plan_trace, query_with},
    model::Change,
    store::Overlay,
    wide_tables::WithTables,
};
use std::{process::Command, sync::Arc};
use triplelight_rdf::{NamedNode, Triple};

#[test]
fn rank_page_uses_only_unchanged_v5_prefixes() {
    const CHILD: &str = "TL_TEST_RANK_PAGE_V5";
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(&mode);
        return;
    }
    let name = concat!(
        module_path!(),
        "::rank_page_uses_only_unchanged_v5_prefixes"
    );
    for mode in ["1", "rank", "adaptive", "profile", "suffix"] {
        let output = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode)
            .env("TL_FACTOR_PAGE", mode)
            .env_remove("TL_ADAPTIVE")
            .env_remove("TL_SHARED_POS")
            .output()
            .unwrap();
        let stdout = String::from_utf8_lossy(&output.stdout);
        assert!(
            output.status.success() && stdout.contains("1 passed"),
            "{mode} {stdout} {}",
            String::from_utf8_lossy(&output.stderr)
        );
    }
}

fn exercise(mode: &str) {
    let rank = mode != "1";
    let dir = std::env::temp_dir().join(format!("tl-v5-page-{}", std::process::id()));
    let iri = |v: &str| NamedNode::new(format!("urn:{v}")).unwrap();
    let triple = |s: &str, p: &str, o: &str| Triple::new(iri(s), iri(p), iri(o));
    let mut edges = vec![triple("a", "p", "hub"), triple("b", "p", "hub")];
    for i in 0..513 {
        edges.push(triple(&format!("leaf{i}"), "q", "hub"));
        edges.push(triple("hub", "r", &format!("leaf{i}")));
    }
    if mode == "adaptive" {
        for i in 0..4609 {
            let subject = format!("subject{i}");
            edges.push(triple(&subject, "u", "a"));
            edges.push(triple(&subject, "v", "b"));
        }
    }
    let groups = if mode == "suffix" { 128 } else { 64 };
    if matches!(mode, "profile" | "suffix") {
        for i in 0..groups * 32 {
            edges.push(triple(
                &format!("subject{i:04}"),
                "u",
                &format!("k{}", i % groups),
            ));
        }
    }
    let source = Overlay::from_base(Arc::new(MemorySnapshot::from_triples(edges)));
    crate::external_build::from_dataset_keeping(&dir, &source, REQUIRED_ORDERS).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    let [q, hub] = ["q", "hub"].map(|v| disk.lookup(&iri(v).into()).unwrap().unwrap());
    // No conversion through a derived order, even for an equivalent key.
    assert!(
        !disk
            .visit_tail_ranks(
                Perm::Ops,
                &[hub, q],
                513,
                &[0..1, 512..513],
                &|| {},
                &mut |_, _| panic!()
            )
            .unwrap()
    );
    let wrapped = WithTables::build(disk, Default::default()).unwrap();
    let base = Overlay::from_base(Arc::new(wrapped));
    if mode == "adaptive" {
        compare_merged(&base);
    }
    if matches!(mode, "profile" | "suffix") {
        compare_profile(&base, groups * 32 * 32, mode, true);
        let (edited, _) = base
            .with_changes(&[(Change::Insert, triple("subject9999", "u", "k0"))])
            .unwrap();
        compare_profile(&edited, groups * 32 * 32 + 65, mode, false);
    }
    let incoming = "?b :q ?k";
    compare(&base, incoming, rank);
    compare(&base, "?k :r ?b", rank);

    let (other, _) = base
        .with_changes(&[(Change::Insert, triple("other", "q", "elsewhere"))])
        .unwrap();
    compare(&other, incoming, rank);
    // Same cardinality and different ranks. Reading the base would be stale.
    let (edited, _) = other
        .with_changes(&[
            (Change::Delete, triple("leaf0", "q", "hub")),
            (Change::Insert, triple("new", "q", "hub")),
        ])
        .unwrap();
    assert_eq!(edited.count(Perm::Pos, &[q, hub]).unwrap(), 513);
    compare(&edited, incoming, false);
    compare(&edited, "?k :r ?b", rank);
    fs::remove_dir_all(dir).unwrap();
}

fn compare(view: &Overlay, inner: &str, ranked: bool) {
    let text = format!("PREFIX : <urn:> SELECT ?b ?k ?a WHERE {{ ?a :p ?k . {inner} }}");
    let options = Options {
        raw_ids: true,
        ..Default::default()
    };
    let QueryResult::Ids(full) = query_with(view, &text, &options).unwrap() else {
        unreachable!()
    };
    let budget = MemoryBudget::new(96).with_accounting();
    let options = Options {
        memory_budget: Some(&budget),
        ..options
    };
    let page = format!("{text} LIMIT 4 OFFSET 511");
    let (answer, trace) = plan_trace::capture(|| query_with(view, &page, &options).unwrap());
    let QueryResult::Ids(ids) = answer else {
        unreachable!()
    };
    assert_eq!(ids.rows, 4);
    assert_eq!(ids.ids, full.ids[511 * 3..515 * 3]);
    assert_eq!(budget.used(), 0);
    assert_eq!(budget.report().unwrap().peak_reserved_bytes, 96);
    let status = if ranked {
        "page_rank_reads=1 page_rank_ids=4"
    } else {
        "page_rank_reads=0 page_rank_ids=0"
    };
    assert!(
        trace
            .iter()
            .any(|s| s.contains("strategy=factor-page ") && s.contains(status)),
        "{trace:?}"
    );
}

// Both physical scans cross the 4096-row storage batch boundary.
// The projected page straddles it too.
fn compare_merged(view: &Overlay) {
    let text = "PREFIX : <urn:> SELECT ?k ?a ?b WHERE { ?k :u ?a . ?k :v ?b }";
    let options = Options {
        raw_ids: true,
        ..Default::default()
    };
    let QueryResult::Ids(full) = query_with(view, text, &options).unwrap() else {
        unreachable!()
    };
    let budget = MemoryBudget::new(4 << 20).with_accounting();
    let options = Options {
        memory_budget: Some(&budget),
        ..options
    };
    let page = format!("{text} OFFSET 4094 LIMIT 7");
    let (answer, trace) = plan_trace::capture(|| query_with(view, &page, &options).unwrap());
    let QueryResult::Ids(ids) = answer else {
        unreachable!()
    };
    assert_eq!(ids.ids, full.ids[4094 * 3..4101 * 3]);
    assert_eq!(budget.used(), 0);
    assert_eq!(
        budget.report().unwrap().peak_reserved_bytes,
        (4096 + 7) * 3 * 8
    );
    assert!(
        trace.iter().any(|s| s
            .contains("page_merge_runs=4101 page_merge_rows=4609 page_merge_retired=0")
            && s.contains("page_rank_reads=0 ")
            && s.contains("page_inner_ranges=0 ")),
        "{trace:?}"
    );
}

// Scattered object IDs force a profile over POS. Updating one center
// must change the certificate, including for the empty page at the end.
fn compare_profile(view: &Overlay, rows: usize, mode: &str, clean: bool) {
    let text = "PREFIX : <urn:> SELECT ?a ?k ?b WHERE { ?a :u ?k . ?b :u ?k }";
    let options = Options {
        raw_ids: true,
        ..Default::default()
    };
    let QueryResult::Ids(full) = query_with(view, text, &options).unwrap() else {
        unreachable!()
    };
    assert_eq!(full.rows, rows);
    let budget = MemoryBudget::new(4 << 20).with_accounting();
    let options = Options {
        memory_budget: Some(&budget),
        ..options
    };
    for offset in [rows - 35, rows] {
        let page = format!("{text} OFFSET {offset} LIMIT 41");
        let (answer, trace) = plan_trace::capture(|| query_with(view, &page, &options).unwrap());
        let QueryResult::Ids(ids) = answer else {
            unreachable!()
        };
        assert_eq!(ids.ids, full.ids[offset * 3..]);
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().unwrap().refusals, 0);
        assert!(
            trace
                .iter()
                .any(|s| s.contains(&format!("page_mode={mode}"))
                    && (mode != "suffix"
                        || s.contains(&format!(
                            "page_suffix_used={}",
                            u8::from(clean && offset < rows)
                        )))
                    && s.contains("page_profile_points=64 ")
                    && s.contains(&format!(
                        "page_profile_complete=1 page_profile_total={rows}"
                    ))),
            "{trace:?}"
        );
    }
}
