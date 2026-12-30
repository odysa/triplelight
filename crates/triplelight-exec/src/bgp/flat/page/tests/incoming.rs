//! Exercise the optional page callback through public SELECT. A nested
//! scan on a tiny graph stands in for the storage address algorithm.
use super::*;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Reply {
    Exact,
    Late,
    Request(usize, bool),
    Fault,
    RefuseLate,
    RefuseAfterReserve,
    RepeatReservation,
    WrongIndex,
    WrongRows,
    WrongSkip,
    WrongScratch,
    BadId,
    RepeatTriple,
    CancelCheck,
    CancelAtReturn,
}

impl ProbeSnap {
    pub(super) fn visit_incoming(
        &self,
        [p, q]: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        check: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<storage::WeightedPage>, StorageError> {
        let Read::Weighted(reply) = self.read else {
            return Ok(None);
        };
        self.rank_reads.fetch_add(1, Ordering::Relaxed);
        let (bytes, late) = match reply {
            Reply::Request(bytes, late) => (bytes, late),
            _ => (128, reply == Reply::Late),
        };
        let initial = (!late).then(|| reserve(bytes));
        let mut page = storage::WeightedPage {
            scratch: if initial == Some(true) { bytes } else { 0 },
            scratch_denied: initial == Some(false),
            ..Default::default()
        };
        match reply {
            Reply::RefuseAfterReserve => return Ok(None),
            Reply::RepeatReservation => {
                reserve(128);
            }
            Reply::CancelCheck => {
                self.stop.cancel();
                check();
                panic!("missed weighted cancellation")
            }
            _ => {}
        }
        let outer = self.snap.scan(Perm::Pso, &[p]).next().unwrap()?;
        'scan: for i in 0..outer.len() {
            page.outer += 1;
            let key = outer.cols[2][i];
            let inner = self.snap.scan(Perm::Pos, &[q, key]).next().unwrap()?;
            for &leaf in &inner.cols[2] {
                if page.skipped < offset {
                    page.skipped += 1;
                    continue;
                }
                if page.rows == limit {
                    break 'scan;
                }
                let mut triple = [outer.cols[1][i], key, leaf];
                if reply == Reply::BadId {
                    triple[1] = UNBOUND;
                }
                emit(page.rows + usize::from(reply == Reply::WrongIndex), triple);
                page.rows += 1;
                if late && page.rows == 1 {
                    page.scratch_denied = !reserve(bytes);
                    page.scratch = if page.scratch_denied { 0 } else { bytes };
                }
                match reply {
                    Reply::RepeatTriple => emit(page.rows, triple),
                    Reply::RefuseLate => return Ok(None),
                    Reply::Fault => return Err(StorageError::other("weighted read")),
                    _ => {}
                }
            }
        }
        match reply {
            Reply::WrongRows => page.rows -= 1,
            Reply::WrongSkip => page.skipped -= 1,
            Reply::WrongScratch => page.scratch += 1,
            Reply::CancelAtReturn => self.stop.cancel(),
            _ => {}
        }
        Ok(Some(page))
    }
}

fn fixture(reply: Reply) -> ProbeSnap {
    let mut view = ProbeSnap::new(0, Read::Weighted(reply));
    view.snap = MemSnap::new(&[
        (term("a"), term("p"), term("x")),
        (term("a"), term("p"), term("y")),
        (term("b"), term("p"), term("x")),
        (term("c"), term("q"), term("x")),
        (term("d"), term("q"), term("x")),
        (term("e"), term("q"), term("y")),
        (term("f"), term("q"), term("z")),
    ]);
    view
}

const TEXT: &str = "PREFIX : <urn:> SELECT ?b ?a WHERE { ?a :p ?k . ?b :q ?k }";

fn slices() {
    let view = fixture(Reply::Exact);
    for body in [
        "?a :p ?k . ?b :q ?k",
        "?a :q ?k . ?b :p ?k",
        "?a :p ?k . ?b :p ?k",
    ] {
        for projection in ["?b ?k ?missing ?a", "?a", "?b", "?missing", "?k ?missing"] {
            let query = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }}");
            let full = raw(&view.snap, &query, false);
            for offset in 0..=full.rows + 1 {
                let before = view.rank_reads.load(Ordering::Relaxed);
                let page = raw(&view, &format!("{query} OFFSET {offset} LIMIT 3"), true);
                let lo = offset.min(full.rows);
                let hi = (offset + 3).min(full.rows);
                assert_eq!(page.rows, hi - lo);
                assert_eq!(page.ids, full.ids[lo * full.width()..hi * full.width()]);
                assert_eq!(view.rank_reads.load(Ordering::Relaxed), before + 1);
            }
        }
    }
    assert_eq!(view.inner_scans.load(Ordering::Relaxed), 0);
    let before = view.rank_reads.load(Ordering::Relaxed);
    for query in [
        "SELECT ?k WHERE { ?a :p ?k . ?b :q ?k }",
        "SELECT ?a ?b WHERE { ?a :p ?k . ?k :q ?b }",
        "SELECT ?a ?b WHERE { ?k :p ?a . ?b :q ?k }",
        "SELECT ?a ?b WHERE { ?k :p ?a . ?k :q ?b }",
    ] {
        raw(&view, &format!("PREFIX : <urn:> {query} LIMIT 1"), true);
    }
    raw(&view, &format!("{TEXT} LIMIT 0"), true);
    assert_eq!(view.rank_reads.load(Ordering::Relaxed), before);

    // The default snapshot declines before admission. The rectangle
    // route must then project exactly the same three rows.
    let page = format!("{TEXT} OFFSET 1 LIMIT 3");
    let (result, trace) =
        plan_trace::capture(|| query_with(&view.snap, &page, &Options::default()));
    assert!(matches!(result, Ok(QueryResult::Solutions {rows, ..}) if rows.len() == 3));
    assert!(
        trace
            .iter()
            .any(|s| s.contains("page_weighted=unsupported"))
    );
    assert_eq!(
        raw(&view.snap, &page, true).ids,
        raw(&view, &page, true).ids
    );
}

fn budgets(reply: Reply) {
    let view = fixture(reply);
    // Reserve optional scratch only when the entire page could still
    // fit. At EOF even a budget of zero permits an empty page.
    for (offset, cap, rows, scratch) in [
        (1, 176, 3, 128),
        (1, 175, 3, 0),
        (4, 16, 1, 0),
        (6, 0, 0, 0),
    ] {
        let budget = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            raw_ids: true,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let page = format!("{TEXT} OFFSET {offset} LIMIT 3");
        let (answer, trace) = plan_trace::capture(|| query_with(&view, &page, &options).unwrap());
        assert!(matches!(answer, QueryResult::Ids(ids) if ids.rows == rows));
        assert!(
            trace.iter().any(|s| s.contains("page_mode=weighted")
                && s.contains("page_weighted=used")
                && s.contains(&format!("page_weighted_scratch={scratch}"))
                && s.contains(&format!("page_skipped={}", offset.min(5)))),
            "{trace:?}"
        );
        let report = budget.report().unwrap();
        assert_eq!(report.peak_reserved_bytes, (rows * 16) as u64 + scratch);
        assert_eq!(report.refusals, 0);
        assert_eq!(budget.used(), 0);
    }
}

fn workspace_ceiling(late: bool) {
    let cap = 8 << 20;
    let page = format!("{TEXT} OFFSET 1 LIMIT 3");
    // The probe asks for space without allocating it. Explicit budgets
    // continue to govern admission, including larger intentional grants.
    let explicit = MemoryBudget::new(cap + 16 + 3 * 16);
    for (request, budget, granted) in [
        (cap, None, cap),
        (cap + 16, None, 0),
        (cap + 16, Some(&explicit), cap + 16),
    ] {
        let view = fixture(Reply::Request(request as usize, late));
        let expected = raw(&view.snap, TEXT, false);
        let opts = Options {
            raw_ids: true,
            memory_budget: budget,
            ..Default::default()
        };
        let (out, trace) = plan_trace::capture(|| query_with(&view, &page, &opts).unwrap());
        let QueryResult::Ids(ids) = out else {
            unreachable!()
        };
        assert_eq!(ids.ids, expected.ids[2..8]);
        assert!(
            trace
                .iter()
                .any(|s| s.contains(&format!("page_weighted_scratch={granted} "))),
            "{trace:?}"
        );
        assert_eq!(view.rank_reads.load(Ordering::Relaxed), 1);
        assert_eq!(explicit.used(), 0);
    }
}

fn failures() {
    let page = format!("{TEXT} OFFSET 1 LIMIT 3");
    for reply in [
        Reply::Exact,
        Reply::Fault,
        Reply::RefuseLate,
        Reply::RefuseAfterReserve,
        Reply::RepeatReservation,
        Reply::WrongIndex,
        Reply::WrongRows,
        Reply::WrongSkip,
        Reply::WrongScratch,
        Reply::BadId,
        Reply::RepeatTriple,
        Reply::CancelCheck,
        Reply::CancelAtReturn,
    ] {
        let view = fixture(reply);
        let budget = MemoryBudget::new(if reply == Reply::Exact { 47 } else { 176 });
        let options = Options {
            raw_ids: true,
            memory_budget: Some(&budget),
            interrupt: Some(&view.stop),
            ..Options::default()
        };
        let expected = match reply {
            Reply::Exact => QueryErrorKind::ResourceLimit,
            Reply::CancelCheck | Reply::CancelAtReturn => QueryErrorKind::Cancelled,
            _ => QueryErrorKind::Storage,
        };
        let result = query_with(&view, &page, &options);
        assert!(matches!(result, Err(e) if e.kind == expected), "{reply:?}");
        assert_eq!(view.rank_reads.load(Ordering::Relaxed), 1);
        assert_eq!(view.inner_scans.load(Ordering::Relaxed), 0);
        assert_eq!(budget.used(), 0);
    }
}

pub(super) fn cases(sparse: bool) {
    slices();
    budgets(Reply::Exact);
    workspace_ceiling(false);
    failures();
    if sparse {
        budgets(Reply::Late);
        workspace_ceiling(true);
    } else {
        let view = fixture(Reply::Late);
        let result = query_with(&view, &format!("{TEXT} LIMIT 3"), &Options::default());
        assert!(matches!(result, Err(e) if e.kind == QueryErrorKind::Storage));
    }
}
