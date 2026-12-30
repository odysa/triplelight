//! Exercise the public SELECT entry point, including the environment gate,
//! without mutating the environment of concurrently running tests.
mod adaptive;
mod incoming;
mod scattered;
use super::*;
use crate::model::TripleBatch;
use crate::views::fixture::{MemSnap, int, iri};
use std::sync::atomic::{AtomicUsize, Ordering};
use triplelight_rdf::TermRef;

fn term(s: &str) -> Term {
    iri(&format!("urn:{s}"))
}

fn raw<S: Snapshot>(snap: &S, text: &str, active: bool) -> IdSolutions {
    let options = Options {
        raw_ids: true,
        ..Options::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(snap, text, &options).unwrap());
    assert_eq!(
        trace.iter().any(|s| s.contains("strategy=factor-page ")),
        active,
        "{text} {trace:?}"
    );
    let QueryResult::Ids(ids) = answer else {
        unreachable!()
    };
    ids
}

/// Scalar oracle independent of the executor: all pairs of two binary
/// relations on two nodes, all four endpoint orientations, both first
/// choices, loops, ties, empty sides, hidden leaves and UNBOUND columns.
fn exhaustive() {
    for mask in 0..256 {
        let mut triples = vec![
            (term("x"), term("seed"), term("y")),
            (term("p"), term("seed"), term("q")),
        ];
        let nodes = [term("x"), term("y")];
        let mut edges = [vec![], vec![]];
        for (p, name) in ["p", "q"].iter().enumerate() {
            for s in 0..2 {
                for o in 0..2 {
                    if mask & (1 << (4 * p + 2 * s + o)) != 0 {
                        triples.push((nodes[s].clone(), term(name), nodes[o].clone()));
                        edges[p].push([s, o]);
                    }
                }
            }
        }
        let snap = MemSnap::new(&triples);
        let ids = nodes.map(|n| snap.lookup(&n).unwrap().unwrap());
        let first = usize::from(edges[1].len() < edges[0].len());
        for (p, lhs) in ["?k :p ?a", "?a :p ?k"].iter().enumerate() {
            for (q, rhs) in ["?k :q ?b", "?b :q ?k"].iter().enumerate() {
                let mut rows = Vec::new();
                for a in &edges[first] {
                    for b in &edges[1 - first] {
                        let (l, r) = if first == 0 { (a, b) } else { (b, a) };
                        if l[p] == r[q] {
                            rows.push([ids[r[1 - q]], ids[l[p]], ids[l[1 - p]], UNBOUND]);
                        }
                    }
                }
                let offset = (mask + p + q) % 5;
                let text = format!(
                    "PREFIX : <urn:> SELECT ?b ?k ?a ?missing WHERE {{ {lhs} . {rhs} }} LIMIT 3 OFFSET {offset}"
                );
                let got = raw(&snap, &text, true);
                let expected: Vec<_> = rows
                    .iter()
                    .skip(offset)
                    .take(3)
                    .flatten()
                    .copied()
                    .collect();
                assert_eq!(got.ids, expected, "mask={mask} {text}");
                assert_eq!(got.rows * 4, expected.len());
                rows.sort_by_key(|r| r[1]);
                let text = format!(
                    "PREFIX : <urn:> SELECT ?k WHERE {{ {lhs} . {rhs} }} LIMIT 2 OFFSET {offset}"
                );
                let expected: Vec<_> = rows.iter().skip(offset).take(2).map(|r| r[1]).collect();
                assert_eq!(raw(&snap, &text, true).ids, expected, "mask={mask} {text}");
            }
        }
    }
}

fn boundaries() {
    let snap = MemSnap::new(&[
        (term("x"), term("p"), term("x")),
        (term("x"), term("p"), term("y")),
        (term("x"), term("p"), int(1)),
        (term("y"), term("p"), term("x")),
        (term("x"), term("q"), term("y")),
    ]);
    impure_filter(&snap);
    let body = "?k :p ?a . ?k :p ?b";
    for projection in ["?a ?b", "?k ?b", "?a", "?missing", "?k"] {
        let t = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }}");
        let full = raw(&snap, &t, false);
        for (offset, limit) in [(0, 0), (0, 12), (2, 7), (3, 1), (8, 5), (10, 3), (123, 4)] {
            let got = raw(&snap, &format!("{t} LIMIT {limit} OFFSET {offset}"), true);
            let start = offset.min(full.rows);
            let end = (start + limit).min(full.rows);
            assert_eq!(got.ids, full.ids[start * full.width()..end * full.width()]);
            assert_eq!(got.rows, end - start);
        }
    }
    for t in [
        "SELECT * WHERE { ?k :p ?a . ?k :q ?b } OFFSET 2",
        "SELECT * WHERE { ?k :p ?a . ?k :q ?b } ORDER BY ?a LIMIT 1",
        "SELECT DISTINCT ?k WHERE { ?k :p ?a . ?k :q ?b } LIMIT 1",
        "SELECT REDUCED ?k WHERE { ?k :p ?a . ?k :q ?b } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k :q ?b FILTER(?b = ?a) } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k :q ?a } LIMIT 1",
        "SELECT * WHERE { ?k :p ?k . ?k :q ?b } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?x :q ?b } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k ?pred ?b } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k :q :x } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k :absent ?b } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a OPTIONAL { ?k :q ?b } } LIMIT 1",
        "SELECT * WHERE { ?k :p ?a . ?k :q ?b } LIMIT 9999999",
    ] {
        raw(&snap, &format!("PREFIX : <urn:> {t}"), false);
    }
}

fn impure_filter(snap: &MemSnap) {
    use std::sync::{
        Arc,
        atomic::{AtomicUsize, Ordering},
    };
    struct Registry(udf::RegisteredFunction);
    impl udf::FunctionLookup for Registry {
        fn scalar(&self, iri: &str) -> Option<&udf::RegisteredFunction> {
            (iri == "urn:udf").then_some(&self.0)
        }
    }
    let calls = Arc::new(AtomicUsize::new(0));
    let counter = Arc::clone(&calls);
    let registry = Registry(udf::RegisteredFunction::new(
        udf::FunctionOptions::default(),
        move |_: &[Term]| {
            counter.fetch_add(1, Ordering::Relaxed);
            Some(int(1))
        },
    ));
    let extensions = udf::QueryExtensions {
        functions: Some(&registry),
        ..Default::default()
    };
    let text =
        "PREFIX : <urn:> SELECT * WHERE { ?k :p ?a . ?k :q ?b FILTER(<urn:udf>(?a, ?b)) } LIMIT 1";
    let (answer, trace) = plan_trace::capture(|| {
        query_with_extensions(snap, None, text, &Options::default(), extensions).unwrap()
    });
    assert!(matches!(answer, QueryResult::Solutions {rows,..} if rows.len() == 1));
    assert!(
        trace
            .iter()
            .all(|line| !line.contains("strategy=factor-page "))
    );
    assert_eq!(calls.load(Ordering::Relaxed), 3);
}

fn deep_offset() {
    let triples: Vec<_> = (0..4096).map(|i| (term("x"), term("p"), int(i))).collect();
    let snap = MemSnap::new(&triples);
    let text = "PREFIX : <urn:> SELECT ?a ?b WHERE { ?k :p ?a . ?k :p ?b } OFFSET 16777213 LIMIT 9";
    for (cap, succeeds) in [(48, true), (47, false)] {
        let budget = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, trace) = plan_trace::capture(|| query_with(&snap, text, &options));
        if succeeds {
            let QueryResult::Solutions { rows, .. } = answer.unwrap() else {
                unreachable!()
            };
            let expected: Vec<_> = (4093..4096)
                .map(|i| vec![Some(int(4095)), Some(int(i))])
                .collect();
            assert_eq!(rows, expected);
            assert!(
                trace
                    .iter()
                    .any(|s| s.contains("page_skipped=16777213")
                        && s.contains("page_inner_ranges=1")),
                "{trace:?}"
            );
        } else {
            assert!(matches!(answer, Err(e) if e.kind == QueryErrorKind::ResourceLimit));
        }
        assert_eq!(budget.used(), 0);
    }
}

// The first row occupies one cell. The next rectangle crosses 2^18
// cells with a non-power-of-two allowance. Subsequent singleton centers
// must reuse the rest of that allowance without one growth per center.
fn bounded_growth() {
    let mut triples = vec![(term("first"), term("p"), int(0))];
    triples.extend((0..513).map(|i| (term("dense"), term("p"), int(i))));
    triples.extend((0..64).map(|i| (term(&format!("s{i}")), term("p"), int(0))));
    let snap = MemSnap::new(&triples);
    let text = "PREFIX : <urn:> SELECT ?k WHERE { ?k :p ?a . ?k :p ?b } LIMIT 600000";
    let budget = MemoryBudget::new(4 * 1024 * 1024).with_accounting();
    let other = budget.try_charge(budget.limit() - 4_000_000).unwrap();
    let options = Options {
        memory_budget: Some(&budget),
        raw_ids: true,
        ..Options::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(&snap, text, &options).unwrap());
    let QueryResult::Ids(page) = answer else {
        unreachable!()
    };
    assert_eq!(page.rows, 1 + 513 * 513 + 64);
    assert_eq!(page.ids.len(), page.rows);
    assert!(
        trace
            .iter()
            .any(|t| t.contains("page_allocations=2") && t.contains("page_inner_ranges=0")),
        "{trace:?}"
    );
    let report = budget.report().unwrap();
    assert_eq!(report.peak_reserved_bytes, budget.limit());
    assert_eq!(report.refusals, 0);
    assert_eq!(budget.used(), other.bytes());
    drop(other);
    assert_eq!(budget.used(), 0);
}

// Greedy ties pick the first edge. Once the optimizer's work gate is
// crossed, index DP breaks the same tie by picking the first edge last.
fn stats_order() {
    let triples: Vec<_> = (0..384)
        .flat_map(|i| {
            [
                (term("x"), term("p"), int(i)),
                (term("x"), term("q"), int(1000 + i)),
            ]
        })
        .collect();
    let snap = MemSnap::new(&triples);
    let stats = Stats::from_snapshot(&snap).unwrap();
    let text = "PREFIX : <urn:> SELECT ?a ?b WHERE { ?k :p ?a . ?k :q ?b }";
    let paged = format!("{text} LIMIT 3 OFFSET 385");
    for (stats, first) in [(None, 0), (Some(&stats), 1)] {
        let options = Options {
            stats,
            raw_ids: true,
            ..Options::default()
        };
        let (answer, trace) = plan_trace::capture(|| query_with(&snap, &paged, &options).unwrap());
        let QueryResult::Ids(page) = answer else {
            unreachable!()
        };
        assert!(
            trace
                .iter()
                .any(|t| t.contains(&format!("page_first={first}"))),
            "{trace:?}"
        );
        if stats.is_some() {
            assert!(trace.iter().any(|t| t.contains("order=1,0")), "{trace:?}");
        }
        let QueryResult::Ids(full) = query_with(&snap, text, &options).unwrap() else {
            unreachable!()
        };
        assert_eq!(page.ids, full.ids[770..776]);
        let row: Vec<_> = page
            .ids
            .iter()
            .map(|id| snap.resolve(*id).unwrap())
            .collect();
        assert_eq!(
            row[2..4],
            if first == 0 {
                [int(1), int(1002)]
            } else {
                [int(2), int(1001)]
            }
        );
    }
}

fn explain_page() {
    let snap = ProbeSnap::new(4, Read::Stream);
    let report = plan_trace::explain(
        &snap,
        &format!("{PAIR} OFFSET 3 LIMIT 2"),
        &Options::default(),
    )
    .unwrap();
    assert!(
        report.contains("- Slice offset=3 limit=2 calls=1 bindings_in=1 rows_out=2"),
        "{report}"
    );
    assert!(
        !report.contains("- Project ") && !report.contains("- BGP "),
        "{report}"
    );
    assert!(
        report.contains("strategy=factor-page")
            && report.contains("fused=slice-project-bgp cardinality=page"),
        "{report}"
    );
}

const PAIR: &str = "PREFIX : <urn:> SELECT ?a ?b WHERE { ?k :p ?a . ?k :p ?b }";

#[derive(Clone, Copy)]
enum Delivery {
    Exact,
    Fault,
    LateRefusal,
    Short,
    WrongRank,
    Cancel,
}

enum Read {
    Batches(usize, Option<QueryErrorKind>),
    Rank(Delivery),
    Weighted(incoming::Reply),
    Stream,
    Split,
    Fault,
    Rows(Vec<[TermId; 3]>),
    Tail(Vec<[TermId; 2]>),
    CancelCount(usize),
    CancelEof,
    ShortOuter(usize),
    BadSeek(Option<QueryErrorKind>),
    Positioned(Option<QueryErrorKind>),
}

struct ProbeSnap {
    snap: MemSnap,
    read: Read,
    counts: AtomicUsize,
    inner_scans: AtomicUsize,
    rank_reads: AtomicUsize,
    stop: Interrupt,
}

impl ProbeSnap {
    fn new(n: i64, read: Read) -> Self {
        let triples: Vec<_> = (0..n).map(|i| (term("x"), term("p"), int(i))).collect();
        Self {
            snap: MemSnap::new(&triples),
            read,
            counts: AtomicUsize::new(0),
            inner_scans: AtomicUsize::new(0),
            rank_reads: AtomicUsize::new(0),
            stop: Interrupt::new(),
        }
    }
}
impl Dictionary for ProbeSnap {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.snap.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.snap.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.snap.with_term(id, f)
    }
}
impl Snapshot for ProbeSnap {
    fn scan<'b>(
        &'b self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        if let Read::ShortOuter(n) = self.read
            && prefix.len() == 1
            && perm == Perm::Pso
        {
            let mut batch = self.snap.scan(perm, prefix).next().unwrap().unwrap();
            for column in &mut batch.cols {
                column.truncate(n);
            }
            return Box::new(std::iter::once(Ok(batch)));
        }
        if let Read::Batches(rows, fault) = self.read
            && prefix.len() == 1
        {
            let batch = self.snap.scan(perm, prefix).next().unwrap().unwrap();
            let inner = self.snap.lookup(&term("q")).unwrap() == Some(prefix[0]);
            return Box::new((0..batch.len()).step_by(rows).map(move |start| {
                if inner && start == rows {
                    match fault {
                        Some(QueryErrorKind::Storage) => {
                            return Err(StorageError::other("merge fault"));
                        }
                        Some(QueryErrorKind::Cancelled) => self.stop.cancel(),
                        _ => {}
                    }
                }
                let end = (start + rows).min(batch.len());
                Ok(TripleBatch {
                    cols: std::array::from_fn(|i| batch.cols[i][start..end].to_vec()),
                })
            }));
        }
        if prefix.len() == 1 && !matches!(self.read, Read::Split) {
            let outer = self.snap.scan(perm, prefix);
            if matches!(self.read, Read::CancelEof) {
                return Box::new(outer.chain(std::iter::from_fn(|| {
                    self.stop.cancel();
                    None
                })));
            }
            return outer;
        }
        if prefix.len() == 2 {
            self.inner_scans.fetch_add(1, Ordering::Relaxed);
        }
        // Return singleton batches to exercise boundaries inside a group.
        let fail = matches!(self.read, Read::Fault);
        let batch = self.snap.scan(perm, prefix).next().unwrap().unwrap();
        Box::new((0..batch.len()).map(move |i| {
            if fail && i == 1 {
                return Err(StorageError::other("page fault"));
            }
            Ok(TripleBatch {
                cols: std::array::from_fn(|j| vec![batch.cols[j][i]]),
            })
        }))
    }
    fn prefix_profile(&self, perm: Perm, prefix: &[TermId]) -> Option<storage::PrefixProfile> {
        if matches!(self.read, Read::Positioned(_)) && perm == Perm::Pso && prefix.len() == 1 {
            return Some(storage::PrefixProfile::new(
                storage::Encoding::Packed,
                (0, u64::MAX),
                1,
                4096,
                0,
                0,
                false,
                true,
            ));
        }
        None
    }
    fn scan_from<'b>(
        &'b self,
        perm: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        if let Read::Positioned(Some(kind)) = self.read {
            if kind == QueryErrorKind::Storage {
                return Box::new(std::iter::once(Err(StorageError::other("suffix read"))));
            }
            self.stop.cancel();
        }
        storage::scan_from_by_scan(self, perm, prefix, from)
    }
    fn visit_weighted_pso(
        &self,
        predicates: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        check: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<storage::WeightedPage>, StorageError> {
        self.visit_incoming(predicates, offset, limit, reserve, check, emit)
    }
    fn visit_sparse_pso(
        &self,
        predicates: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        check: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<storage::WeightedPage>, StorageError> {
        self.visit_incoming(predicates, offset, limit, reserve, check, emit)
    }
    fn visit_tail_ranks(
        &self,
        perm: Perm,
        prefix: &[TermId; 2],
        degree: u64,
        ranges: &[std::ops::Range<u64>],
        check: &dyn Fn(),
        emit: &mut dyn FnMut(u64, TermId),
    ) -> Result<bool, StorageError> {
        let delivery = match self.read {
            Read::Rank(d) => d,
            Read::Batches(..) | Read::Positioned(_) => Delivery::Exact,
            _ => return Ok(false),
        };
        self.rank_reads.fetch_add(1, Ordering::Relaxed);
        let batch = self.snap.scan(perm, prefix).next().unwrap()?;
        assert_eq!(degree, batch.len() as u64);
        for i in ranges.iter().cloned().flatten() {
            check();
            if matches!(delivery, Delivery::Short) {
                return Ok(true);
            }
            let rank = if matches!(delivery, Delivery::WrongRank) {
                i + 1
            } else {
                i
            };
            emit(rank, batch.cols[2][i as usize]);
            match delivery {
                Delivery::LateRefusal => return Ok(false),
                Delivery::Fault => return Err(StorageError::other("rank fault")),
                Delivery::Cancel => self.stop.cancel(),
                _ => {}
            }
        }
        check();
        Ok(true)
    }
    fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> {
        match &self.read {
            Read::Rows(rows) if perm == Perm::Pso && prefix.len() == 2 => Some(rows),
            _ => None,
        }
    }
    fn matching_tail(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> {
        match &self.read {
            Read::Tail(rows) if perm == Perm::Pso && prefix.len() == 2 => Some(rows),
            _ => None,
        }
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        let n = self.snap.count(perm, prefix)?;
        let calls = 1 + self.counts.fetch_add(1, Ordering::Relaxed);
        if matches!(self.read, Read::CancelCount(at) if at == calls) {
            self.stop.cancel();
        }
        Ok(n)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        if let Read::BadSeek(kind) = self.read {
            match kind {
                Some(QueryErrorKind::Storage) => return Err(StorageError::other("profile read")),
                Some(QueryErrorKind::Cancelled) => self.stop.cancel(),
                _ => return Ok(None),
            }
        }
        self.snap.seek(perm, prefix, target)
    }
}

fn single_pass() {
    let snap = ProbeSnap::new(4, Read::Stream);
    let full = raw(&snap.snap, PAIR, false);
    // Both a disjoint prefix/suffix and a repeated cycle must take
    // just one inner scan, including when the scan splits every row.
    for (i, (offset, limit)) in [(3, 2), (3, 8), (2, 1)].into_iter().enumerate() {
        let page = format!("{PAIR} LIMIT {limit} OFFSET {offset}");
        assert_eq!(
            raw(&snap, &page, true).ids,
            full.ids[2 * offset..2 * (offset + limit)]
        );
        assert_eq!(snap.inner_scans.load(Ordering::Relaxed), i + 1);
    }
    let split = ProbeSnap::new(4, Read::Split);
    let page = format!("{PAIR} LIMIT 8 OFFSET 3");
    assert_eq!(raw(&split, &page, true).ids, full.ids[6..22]);
    let broken = ProbeSnap::new(4, Read::Fault);
    let budget = MemoryBudget::new(2048);
    let options = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let answer = query_with(&broken, &page, &options);
    assert!(
        matches!(answer, Err(e) if e.kind==QueryErrorKind::Storage && e.to_string().contains("page fault"))
    );
    assert_eq!(budget.used(), 0);
}

fn borrowed_lengths() {
    let mut snap = ProbeSnap::new(4, Read::Stream);
    let id = |t: Term| snap.snap.lookup(&t).unwrap().unwrap();
    let key = id(term("x"));
    let p = id(term("p"));
    let values: Vec<_> = (0..4).map(|i| id(int(i))).collect();
    let full = raw(&snap.snap, PAIR, false);
    let budget = MemoryBudget::new(2048);
    let options = Options {
        memory_budget: Some(&budget),
        raw_ids: true,
        ..Options::default()
    };
    for n in [0, 1, 3, 4, 5] {
        let ids = values.iter().cycle().take(n);
        let tail = Read::Tail(ids.clone().map(|&v| [key, v]).collect());
        let rows = Read::Rows(ids.map(|&v| [p, key, v]).collect());
        for read in [tail, rows] {
            snap.read = read;
            // Validate the whole borrowed adjacency even when the
            // requested first rank alone would have been addressable.
            for (offset, limit) in [(0, 1), (3, 8)] {
                let page = format!("{PAIR} LIMIT {limit} OFFSET {offset}");
                let answer = query_with(&snap, &page, &options);
                if n == 4 {
                    let QueryResult::Ids(page) = answer.unwrap() else {
                        unreachable!()
                    };
                    assert_eq!(page.ids, full.ids[2 * offset..2 * (offset + limit)]);
                } else {
                    assert!(
                        matches!(answer, Err(e) if e.kind==QueryErrorKind::Storage && e.to_string().contains("adjacency length"))
                    );
                }
                assert_eq!(budget.used(), 0);
                assert_eq!(snap.inner_scans.load(Ordering::Relaxed), 0);
            }
        }
    }
}

fn cancelled_skip() {
    // OFFSET discards the only match. With raw IDs there is no later
    // decoding stop check to hide a missed cancellation in this operator.
    let page = format!("{PAIR} LIMIT 1 OFFSET 1");
    for (read, expected) in [
        (Read::CancelCount(1), 1),
        (Read::CancelCount(2), 2),
        (Read::CancelCount(3), 3),
        (Read::CancelEof, 3),
    ] {
        let snap = ProbeSnap::new(1, read);
        let budget = MemoryBudget::new(2048);
        let options = Options {
            memory_budget: Some(&budget),
            interrupt: Some(&snap.stop),
            raw_ids: true,
            ..Options::default()
        };
        let answer = query_with(&snap, &page, &options);
        assert!(matches!(answer, Err(e) if e.kind == QueryErrorKind::Cancelled));
        assert_eq!(snap.counts.load(Ordering::Relaxed), expected);
        assert_eq!(snap.inner_scans.load(Ordering::Relaxed), 0);
        assert_eq!(budget.used(), 0);
    }
}

fn ranked_delivery(rank_mode: bool) {
    let text = format!("{PAIR} LIMIT 3 OFFSET 3");
    let snap = ProbeSnap::new(4, Read::Rank(Delivery::Exact));
    let full = raw(&snap.snap, PAIR, false);
    assert_eq!(raw(&snap, &text, true).ids, full.ids[6..12]);
    assert_eq!(
        snap.rank_reads.load(Ordering::Relaxed),
        usize::from(rank_mode)
    );
    assert_eq!(
        snap.inner_scans.load(Ordering::Relaxed),
        usize::from(!rank_mode)
    );
    if !rank_mode {
        return;
    }

    // A refused output allocation must not open even a supported reader.
    // After admission, partial output can never be retried via scan().
    for (delivery, cap, error) in [
        (Delivery::Exact, 47, QueryErrorKind::ResourceLimit),
        (Delivery::Fault, 48, QueryErrorKind::Storage),
        (Delivery::LateRefusal, 48, QueryErrorKind::Storage),
        (Delivery::Short, 48, QueryErrorKind::Storage),
        (Delivery::WrongRank, 48, QueryErrorKind::Storage),
        (Delivery::Cancel, 48, QueryErrorKind::Cancelled),
    ] {
        let snap = ProbeSnap::new(4, Read::Rank(delivery));
        let budget = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            raw_ids: true,
            memory_budget: Some(&budget),
            interrupt: Some(&snap.stop),
            ..Options::default()
        };
        let result = query_with(&snap, &text, &options);
        assert!(matches!(result, Err(e) if e.kind == error));
        assert_eq!(
            snap.rank_reads.load(Ordering::Relaxed),
            usize::from(cap == 48)
        );
        assert_eq!(snap.inner_scans.load(Ordering::Relaxed), 0);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn factor_page_switch() {
    const CHILD: &str = "TL_TEST_FACTOR_PAGE_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        let enabled = matches!(
            mode.as_str(),
            "1" | "rank" | "adaptive" | "profile" | "suffix" | "weighted" | "weighted-sparse"
        );
        let snap = MemSnap::new(&[(term("x"), term("p"), term("y"))]);
        raw(
            &snap,
            "PREFIX : <urn:> SELECT * WHERE { ?k :p ?a . ?k :p ?b } LIMIT 1",
            enabled,
        );
        if enabled {
            exhaustive();
            boundaries();
            deep_offset();
            bounded_growth();
            stats_order();
            explain_page();
            single_pass();
            borrowed_lengths();
            cancelled_skip();
            ranked_delivery(mode != "1");
            if mode == "adaptive" {
                adaptive::cases();
            } else if mode == "profile" {
                scattered::cases();
            } else if mode == "suffix" {
                scattered::suffixes();
            } else if matches!(mode.as_str(), "weighted" | "weighted-sparse") {
                incoming::cases(mode == "weighted-sparse");
            }
        }
        return;
    }
    for mode in [
        "unset",
        "yes",
        "1",
        "rank",
        "adaptive",
        "profile",
        "suffix",
        "weighted",
        "weighted-sparse",
    ] {
        let mut command = std::process::Command::new(std::env::current_exe().unwrap());
        command
            .args([
                "--exact",
                "bgp::flat::page::tests::factor_page_switch",
                "--nocapture",
            ])
            .env(CHILD, mode)
            .env_remove("TL_FACTOR_PAGE");
        if mode != "unset" {
            command.env("TL_FACTOR_PAGE", mode);
        }
        let result = command.output().unwrap();
        let stdout = String::from_utf8_lossy(&result.stdout);
        assert!(
            result.status.success() && stdout.contains("1 passed"),
            "mode={mode} {stdout} {}",
            String::from_utf8_lossy(&result.stderr)
        );
    }
}
