//! Synthetic adjacency boundaries and operation counts. The oracle
//! consumes the same query unsliced through the ordinary BGP executor.
use super::*;

const PAIR_QUERY: &str = "PREFIX : <urn:> SELECT ?a ?k ?b WHERE { ?k :p ?a . ?k :q ?b }";

fn graph(
    groups: impl IntoIterator<Item = (usize, usize)>,
    gap: usize,
    incoming: bool,
) -> ProbeSnap {
    let mut triples = Vec::new();
    let p = term("p");
    let q = term("q");
    for i in 0..gap {
        triples.push((term(&format!("gap{i}")), q.clone(), int(-1)));
    }
    for (i, (left, right)) in groups.into_iter().enumerate() {
        let center = term(&format!("c{i}"));
        for j in 0..left {
            triples.push((center.clone(), p.clone(), int(j as i64)));
        }
        for j in 0..right {
            let leaf = term(&format!("v{j}"));
            triples.push(if incoming {
                (leaf, q.clone(), center.clone())
            } else {
                (center.clone(), q.clone(), leaf)
            });
        }
    }
    ProbeSnap {
        snap: MemSnap::new(&triples),
        read: Read::Batches(257, None),
        counts: AtomicUsize::new(0),
        inner_scans: AtomicUsize::new(0),
        rank_reads: AtomicUsize::new(0),
        stop: Interrupt::new(),
    }
}

fn compare(snap: &ProbeSnap, text: &str, start: usize, limit: usize, bytes: u64) -> String {
    let full = raw(&snap.snap, text, false);
    let page = format!("{text} OFFSET {start} LIMIT {limit}");
    let budget = MemoryBudget::new(bytes).with_accounting();
    let options = Options {
        memory_budget: Some(&budget),
        raw_ids: true,
        ..Default::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(snap, &page, &options).unwrap());
    let QueryResult::Ids(got) = answer else {
        unreachable!()
    };
    let lo = start.min(full.rows);
    let hi = (lo + limit).min(full.rows);
    assert_eq!(got.rows, hi - lo);
    assert_eq!(got.ids, full.ids[lo * full.width()..hi * full.width()]);
    assert_eq!(budget.used(), 0);
    assert_eq!(budget.report().unwrap().refusals, 0);
    trace
        .into_iter()
        .find(|s| s.contains("page_mode=adaptive"))
        .unwrap()
}

pub(super) fn cases() {
    let snap = graph([(1, 1); 4096], 0, false);
    let trace = compare(&snap, PAIR_QUERY, 3969, 127, 4 << 20);
    // Two predicate cardinalities and the first degree. No per-key
    // seeks or repeated inner scans, including across batch boundaries.
    assert_eq!(snap.counts.load(Ordering::Relaxed), 3);
    assert_eq!(snap.inner_scans.load(Ordering::Relaxed), 0);
    assert_eq!(snap.rank_reads.load(Ordering::Relaxed), 0);
    assert!(
        trace.contains("page_merge_runs=4096 page_merge_rows=4096 page_merge_retired=0"),
        "{trace}"
    );
    let trace = compare(&snap, PAIR_QUERY, 304, 2, 48);
    assert!(
        trace.contains("page_merge_runs=0 page_merge_rows=0")
            && trace.contains("page_rank_reads=2"),
        "{trace}"
    );

    // Center 256 crosses both snapshot batch boundaries. The slice wraps
    // around an inner cycle and projects an unbound variable. Some later
    // outer keys are absent. Exercise PSO and POS inner scans.
    for incoming in [false, true] {
        let groups = (0..512).map(|i| match i {
            0..256 => (1, 1),
            256 => (3, 5),
            _ if i % 3 == 0 => (1, 0),
            _ => (1, 2),
        });
        let snap = graph(groups, 0, incoming);
        let rhs = if incoming { "?b :q ?k" } else { "?k :q ?b" };
        for projection in ["?b ?k ?missing ?a", "?k", "?a", "?b"] {
            let text = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ ?k :p ?a . {rhs} }}");
            let trace = compare(&snap, &text, 259, 127, 1 << 20);
            assert!(
                !trace.contains("page_merge_runs=0") && trace.contains("page_merge_retired=0"),
                "{trace}"
            );
        }
        let trace = compare(
            &snap,
            &format!("PREFIX : <urn:> SELECT * WHERE {{ ?k :p ?a . {rhs} }}"),
            2000,
            7,
            1 << 20,
        );
        assert!(
            trace.contains("out=0 ") && trace.contains("page_merge_retired=0"),
            "{trace}"
        );
    }
    retire_and_bypass();
    interruptions();
}

fn retire_and_bypass() {
    let groups = (0..512).map(|i| if i == 256 { (1, 127) } else { (1, 1) });
    let late_hub = graph(groups, 0, false);
    let trace = compare(&late_hub, PAIR_QUERY, 379, 7, 1 << 20);
    assert!(
        trace.contains("page_merge_runs=256 ")
            && trace.contains("page_merge_retired=1")
            && trace.contains("page_rank_reads=4 "),
        "{trace}"
    );

    let first_hub = graph(std::iter::once((1, 127)).chain([(1, 1); 511]), 0, false);
    let trace = compare(&first_hub, PAIR_QUERY, 340, 3, 1 << 20);
    assert!(
        trace.contains("page_merge_runs=0 page_merge_rows=0 page_merge_retired=0")
            && trace.contains("page_rank_reads=3 "),
        "{trace}"
    );

    let sparse = graph([(1, 1); 512], 4608, false);
    let trace = compare(&sparse, PAIR_QUERY, 340, 3, 1 << 20);
    assert!(
        trace.contains("page_merge_retired=1") && trace.contains("page_rank_reads=3 "),
        "{trace}"
    );

    // PSO leading on the leaf cannot be replaced by an object-key scan.
    let mut mixed = ProbeSnap::new(0, Read::Batches(257, None));
    // Intern all centers before the leaves, then visit them in reverse.
    let mut edges: Vec<_> = (0..512)
        .map(|i| (term("right"), term("q"), term(&format!("k{i}"))))
        .collect();
    edges.extend((0..512).map(|i| {
        (
            term(&format!("left{i}")),
            term("p"),
            term(&format!("k{}", 511 - i)),
        )
    }));
    mixed.snap = MemSnap::new(&edges);
    let text = "PREFIX : <urn:> SELECT ?a ?k ?b WHERE { ?a :p ?k . ?b :q ?k }";
    let trace = compare(&mixed, text, 255, 5, 1 << 20);
    assert!(
        trace.contains("page_merge_runs=0 page_merge_rows=0 page_merge_retired=0"),
        "{trace}"
    );
}

fn interruptions() {
    for kind in [QueryErrorKind::Cancelled, QueryErrorKind::Storage] {
        let mut snap = graph([(1, 1); 512], 0, false);
        snap.read = Read::Batches(257, Some(kind));
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let options = Options {
            raw_ids: true,
            memory_budget: Some(&budget),
            interrupt: Some(&snap.stop),
            ..Options::default()
        };
        let result = query_with(&snap, &format!("{PAIR_QUERY} LIMIT 320"), &options);
        assert!(matches!(result,Err(e) if e.kind==kind));
        assert_eq!(snap.rank_reads.load(Ordering::Relaxed), 0);
        assert_eq!(budget.used(), 0);
        assert!(budget.report().unwrap().unwound_bytes > 0);
    }
}
