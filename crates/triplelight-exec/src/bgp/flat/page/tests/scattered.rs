//! Compare exact slices against unsliced execution. The PSO order visits
//! 64 different keys each round. The last rounds have no inner support.
use super::*;

const MIXED: &str = "PREFIX : <urn:> SELECT ?a ?k ?b ?missing WHERE { ?a :p ?k . ?b :q ?k }";
const SAME: &str = "PREFIX : <urn:> SELECT ?a ?k ?b WHERE { ?a :p ?k . ?b :p ?k }";

fn scattered() -> ProbeSnap {
    let mut triples = Vec::new();
    for i in 0..2048 {
        let key = if i < 1856 { i % 64 } else { 32 + i % 32 };
        triples.push((term(&format!("a{i}")), term("p"), int(key)));
    }
    for i in 0..2080 {
        triples.push((term(&format!("b{i}")), term("q"), int(i % 32)));
    }
    let mut view = ProbeSnap::new(0, Read::Batches(257, None));
    view.snap = MemSnap::new(&triples);
    view
}

fn check(
    view: &ProbeSnap,
    text: &str,
    full: &IdSolutions,
    offset: usize,
    limit: usize,
    cap: u64,
) -> String {
    let budget = MemoryBudget::new(cap).with_accounting();
    let options = Options {
        raw_ids: true,
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let page = format!("{text} OFFSET {offset} LIMIT {limit}");
    let (result, trace) = plan_trace::capture(|| query_with(view, &page, &options).unwrap());
    let QueryResult::Ids(ids) = result else {
        unreachable!()
    };
    let lo = offset.min(full.rows);
    let hi = (lo + limit).min(full.rows);
    assert_eq!(ids.rows, hi - lo);
    assert_eq!(ids.ids, full.ids[lo * full.width()..hi * full.width()]);
    assert_eq!(budget.used(), 0);
    let report = budget.report().unwrap();
    assert_eq!(report.refusals, 0);
    assert!(report.peak_reserved_bytes <= cap);
    trace
        .into_iter()
        .find(|t| t.contains("page_mode=profile") || t.contains("page_mode=suffix"))
        .unwrap()
}

pub(super) fn cases() {
    partial_path();
    let mut view = scattered();
    let full = raw(&view.snap, MIXED, false);
    assert_eq!(full.rows, 29 * 32 * 65);
    let budget = 4 << 20;
    let fast = check(&view, MIXED, &full, 1, 7, budget);
    assert!(
        fast.contains("page_profile_bytes=0 ") && fast.contains("page_profile_points=1 "),
        "{fast}"
    );

    // Residual tail, all later mismatches, exactly empty and beyond-end.
    for offset in [full.rows - 70, full.rows, full.rows + 19] {
        let t = check(&view, MIXED, &full, offset, 127, budget);
        assert!(
            t.contains(
                "page_profile_points=64 page_profile_build_reads=96 page_profile_complete=1"
            ) && t.contains("page_profile_total=60320"),
            "{t}"
        );
        if offset < full.rows {
            assert!(
                t.contains("page_runs=1824 ") && t.contains("page_profile_hits=1760 "),
                "{t}"
            );
        } else {
            assert!(
                t.contains("page_runs=65 ") && t.contains("page_skipped=60320 "),
                "{t}"
            );
        }
    }
    // A tight cap bypasses the table, exact room for 1024 slots leaves
    // no probe headroom. Both must still return the very same slice.
    let output = 127 * 4 * 8;
    let t = check(&view, MIXED, &full, full.rows - 127, 127, output);
    assert!(t.contains("page_profile_bytes=0 "), "{t}");
    let t = check(&view, MIXED, &full, full.rows - 127, 127, output + 8192);
    assert!(
        t.contains("page_profile_bytes=8192 ")
            && t.contains("page_profile_build_reads=0 ")
            && t.contains("page_profile_complete=0")
            && !t.contains("page_profile_hits=0 "),
        "{t}"
    );
    let t = check(&view, MIXED, &full, full.rows / 2 - 2, 127, budget);
    assert!(
        t.contains("page_profile_build_reads=0 ") && !t.contains("page_profile_hits=0 "),
        "{t}"
    );

    let same = raw(&view.snap, SAME, false);
    assert_eq!(same.rows, 32 * (29 * 29 + 35 * 35));
    let t = check(&view, SAME, &same, same.rows + 1, 10, budget);
    assert!(
        t.contains("page_profile_build_reads=128 page_profile_complete=1")
            && t.contains("page_runs=65 "),
        "{t}"
    );

    // The degree table certifies one remaining row even if the outer
    // scan stops early and never attempts a suffix restart.
    view.read = Read::ShortOuter(257);
    let memory = MemoryBudget::new(budget).with_accounting();
    let options = Options {
        raw_ids: true,
        memory_budget: Some(&memory),
        ..Options::default()
    };
    let result = query_with(&view, &format!("{MIXED} OFFSET 60319 LIMIT 1"), &options);
    assert!(matches!(result,Err(e) if e.kind == QueryErrorKind::Storage));
    assert_eq!(memory.used(), 0);

    for (read, kind) in [
        (
            Read::BadSeek(Some(QueryErrorKind::Cancelled)),
            QueryErrorKind::Cancelled,
        ),
        (
            Read::BadSeek(Some(QueryErrorKind::Storage)),
            QueryErrorKind::Storage,
        ),
        (Read::BadSeek(None), QueryErrorKind::Storage),
        (Read::CancelCount(67), QueryErrorKind::Cancelled),
    ] {
        view.read = read;
        view.counts.store(0, Ordering::Relaxed);
        view.stop = Interrupt::new();
        let memory = MemoryBudget::new(budget).with_accounting();
        let options = Options {
            raw_ids: true,
            interrupt: Some(&view.stop),
            memory_budget: Some(&memory),
            ..Options::default()
        };
        let result = query_with(&view, &format!("{MIXED} OFFSET 60320 LIMIT 1"), &options);
        assert!(matches!(result,Err(e) if e.kind == kind));
        assert_eq!(memory.used(), 0);
        assert!(memory.report().unwrap().unwound_bytes > 0);
    }
}

fn partial_path() {
    let mut edges = Vec::new();
    for i in 0..2048 {
        let key = term(&format!("c{i}"));
        edges.push((term(&format!("l{i}")), term("p"), key.clone()));
        edges.push((key, term("q"), int(i)));
    }
    let mut view = ProbeSnap::new(0, Read::Batches(257, None));
    view.snap = MemSnap::new(&edges);
    let text = "PREFIX : <urn:> SELECT ?a ?k ?b WHERE { ?a :p ?k . ?k :q ?b }";
    let full = raw(&view.snap, text, false);
    // The selected key is beyond the affordable support prefix. Missing
    // entries in a partial profile have no authority to suppress matches.
    let t = check(&view, text, &full, 2047, 2, 4 << 20);
    assert!(
        t.contains("page_profile_build_reads=246 page_profile_complete=0")
            && t.contains("page_rank_reads=1 "),
        "{t}"
    );
}

// A 64-key alternating support followed by misses. The first estimate
// lies inside the gap. A wider trial either certifies a complete suffix
// or declines, and both paths must keep the original ordered bag.
fn with_gap(trailing: i64) -> ProbeSnap {
    let mut edges = Vec::new();
    for i in 0..4096 {
        let key = if i < 4096 - trailing {
            i % 128
        } else {
            64 + i % 64
        };
        edges.push((term(&format!("a{i}")), term("p"), int(key)));
    }
    for i in 0..4160 {
        edges.push((term(&format!("b{i}")), term("q"), int(i % 64)));
    }
    let mut view = ProbeSnap::new(0, Read::Positioned(None));
    view.snap = MemSnap::new(&edges);
    view
}

pub(super) fn suffixes() {
    let mut view = with_gap(128);
    let full = raw(&view.snap, MIXED, false);
    let cap = 4 << 20;
    assert_eq!(full.rows, 31 * 64 * 65);
    for (residual, limit) in [(127, 127), (17, 127), (130, 11), (1, 9)] {
        let t = check(&view, MIXED, &full, full.rows - residual, limit, cap);
        assert!(
            t.contains("page_suffix_used=1 page_suffix_weight=")
                && t.contains("page_profile_points=64 "),
            "{t}"
        );
    }
    // Both a past-end page and a non-tail page avoid every suffix probe.
    for offset in [full.rows, full.rows - 4097] {
        let t = check(&view, MIXED, &full, offset, 7, cap);
        assert!(
            t.contains("page_suffix_seeks=0 page_suffix_rows=0 page_suffix_used=0"),
            "{t}"
        );
    }
    let same = raw(&view.snap, SAME, false);
    let t = check(&view, SAME, &same, same.rows - 5, 7, cap);
    assert!(t.contains("page_suffix_used=1 "), "{t}");
    let t = check(&view, MIXED, &full, full.rows - 127, 127, 32768);
    assert!(
        t.contains("page_profile_complete=1 ") && t.contains("page_suffix_seeks=0 "),
        "{t}"
    );
    view.read = Read::Batches(257, None);
    let t = check(&view, MIXED, &full, full.rows - 127, 127, cap);
    assert!(t.contains("page_suffix_seeks=0 "), "{t}");
    for kind in [QueryErrorKind::Storage, QueryErrorKind::Cancelled] {
        view.read = Read::Positioned(Some(kind));
        view.stop = Interrupt::new();
        let memory = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            raw_ids: true,
            interrupt: Some(&view.stop),
            memory_budget: Some(&memory),
            ..Options::default()
        };
        let result = query_with(
            &view,
            &format!("{MIXED} OFFSET {} LIMIT 9", full.rows - 7),
            &options,
        );
        assert!(matches!(result, Err(e) if e.kind == kind));
        assert_eq!(memory.used(), 0);
        assert!(memory.report().unwrap().unwound_bytes > 0);
    }
    let sparse = with_gap(512);
    let full = raw(&sparse.snap, MIXED, false);
    let t = check(&sparse, MIXED, &full, full.rows - 3, 7, cap);
    assert!(
        t.contains("page_suffix_used=0") && !t.contains("page_suffix_rows=0 "),
        "{t}"
    );

    // A dense terminal subject alone exceeds the suffix allowance.
    // Rejecting its batch cannot erase the cost of fetching it.
    let mut edges = Vec::new();
    for i in 0..3096 {
        edges.push((term(&format!("a{i}")), term("p"), int(i % 128)));
    }
    for i in 0..1000 {
        edges.push((term("last"), term("p"), int(i)));
    }
    for i in 0..4160 {
        edges.push((term(&format!("b{i}")), term("q"), int(i % 64)));
    }
    let mut dense = ProbeSnap::new(0, Read::Positioned(None));
    dense.snap = MemSnap::new(&edges);
    let full = raw(&dense.snap, MIXED, false);
    let t = check(&dense, MIXED, &full, full.rows - 3, 7, cap);
    let fetched: u64 = t
        .split_once("page_suffix_fetched=")
        .unwrap()
        .1
        .split_whitespace()
        .next()
        .unwrap()
        .parse()
        .unwrap();
    assert!(
        fetched >= 1000
            && t.contains("page_suffix_rows=0 page_suffix_used=0")
            && t.contains("page_suffix_examined=0"),
        "{t}"
    );
}
