//! The query owns its budget. An immutable reader either observes refills
//! and callbacks or shortens one scan column at a chosen prefix depth.
use super::*;
use crate::model::TripleBatch;
use crate::views::fixture::{MemSnap, iri};
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use triplelight_rdf::TermRef;

const N: usize = 256;
const OUT: u64 = (N * size_of::<TermId>()) as u64;
const MERGE: u64 = (4096 * size_of::<[TermId; 3]>()) as u64;
const OUTGOING: &str = "?k :p ?a . ?k :q ?b";
const INCOMING: &str = "?a :p ?k . ?b :q ?k";

fn bijections() -> MemSnap {
    let triples: Vec<_> = (0..N)
        .flat_map(|i| {
            ["urn:p", "urn:q"]
                .map(|p| (iri(&format!("urn:s{i}")), iri(p), iri(&format!("urn:o{i}"))))
        })
        .collect();
    MemSnap::new(&triples)
}

// Use normal SELECT setup and variable registration. Override only the
// physical choice so concurrent tests never share a process-wide switch.
fn page(
    snap: &impl Snapshot,
    body: &str,
    access: Access,
    budget: &MemoryBudget,
) -> Result<Vec<TermId>, QueryError> {
    let text = format!("PREFIX : <urn:> SELECT ?b WHERE {{ {body} }} LIMIT {N}");
    let opts = Options {
        raw_ids: true,
        memory_budget: Some(budget),
        ..Default::default()
    };
    let result = crate::catching_query_failure(|| {
        let extensions = Default::default();
        let query = crate::parse_query(&text, extensions)?;
        crate::run_with_select(
            snap,
            None,
            &query,
            &opts,
            extensions,
            |ctx, _, pattern, _| {
                let GraphPattern::Slice {
                    inner,
                    start,
                    length: Some(limit),
                } = pattern
                else {
                    unreachable!()
                };
                let GraphPattern::Project { inner, variables } = inner.as_ref() else {
                    unreachable!()
                };
                let GraphPattern::Bgp { patterns } = inner.as_ref() else {
                    unreachable!()
                };
                let projection = [ctx.var(&variables[0])];
                let (ids, rows) = ctx
                    .factor_page(patterns, &projection, *start, *limit, access)
                    .expect("the fixture must exercise the page operator");
                Ok(QueryResult::Ids(IdSolutions {
                    vars: variables.to_vec(),
                    ids,
                    scratch: Default::default(),
                    rows,
                }))
            },
        )
    });
    // Check cleanup after the executor has caught any storage failure.
    assert_eq!(budget.used(), 0);
    let QueryResult::Ids(answer) = result? else {
        unreachable!()
    };
    assert_eq!(answer.len(), N);
    assert_eq!(answer.ids.len(), N);
    Ok(answer.ids)
}

#[derive(Clone, Copy)]
enum Challenge<'a> {
    Probe(&'a (dyn Fn() + Sync)),
    Truncate { depth: usize, column: usize },
}

struct Guarded<'a> {
    graph: &'a MemSnap,
    challenge: Challenge<'a>,
}

impl<'a> Guarded<'a> {
    fn probing(graph: &'a MemSnap, probe: &'a (dyn Fn() + Sync)) -> Self {
        Self {
            graph,
            challenge: Challenge::Probe(probe),
        }
    }

    fn shortened(graph: &'a MemSnap, depth: usize, column: usize) -> Self {
        Self {
            graph,
            challenge: Challenge::Truncate { depth, column },
        }
    }
}

impl Dictionary for Guarded<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.graph.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.graph.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.graph.with_term(id, f)
    }
}

impl Snapshot for Guarded<'_> {
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.graph.count(perm, prefix)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.graph.seek(perm, prefix, target)
    }
    fn scan<'b>(
        &'b self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        let mut batch = self.graph.scan(perm, prefix).next().unwrap().unwrap();
        match self.challenge {
            Challenge::Truncate { depth, column } if prefix.len() == depth => {
                batch.cols[column].pop().unwrap();
            }
            Challenge::Probe(probe)
                if prefix.len() == 1 && self.lookup(&iri("urn:q")).unwrap() == Some(prefix[0]) =>
            {
                // The second refill follows the first one-cell page allocation.
                let rest = TripleBatch {
                    cols: std::array::from_fn(|i| batch.cols[i].split_off(2)),
                };
                return Box::new([batch, rest].into_iter().map(move |b| {
                    probe();
                    Ok(b)
                }));
            }
            _ => {}
        }
        Box::new(std::iter::once(Ok(batch)))
    }
    fn visit_weighted_pso(
        &self,
        [p, _]: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        _: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> Result<Option<storage::WeightedPage>, StorageError> {
        let Challenge::Probe(probe) = self.challenge else {
            unreachable!("short-column tests use the scan operator")
        };
        assert_eq!((offset, limit), (0, N));
        assert!(reserve(128));
        let outer = self.graph.scan(Perm::Pso, &[p]).next().unwrap()?;
        for i in 0..N {
            probe();
            // The two fixture relations have exactly the same bijection.
            let s = outer.cols[1][i];
            emit(i, [s, outer.cols[2][i], s]);
        }
        Ok(Some(storage::WeightedPage {
            rows: N,
            scratch: 128,
            ..Default::default()
        }))
    }
}

#[test]
fn optional_workspace_preserves_output_through_growth() {
    let graph = bijections();
    for (mode, body, scratch, checks) in [
        (Access::Adaptive, OUTGOING, MERGE, 2),
        (Access::Weighted, INCOMING, 128, N),
    ] {
        let cap = OUT + scratch;
        let expected = page(&graph, body, Access::Scan, &MemoryBudget::new(cap)).unwrap();
        let budget = MemoryBudget::new(cap).with_accounting();
        let visits = AtomicUsize::new(0);
        let max_free = AtomicU64::new(0);
        let probe = || {
            visits.fetch_add(1, Ordering::Relaxed);
            max_free.fetch_max(budget.available(), Ordering::Relaxed);
        };
        let snap = Guarded::probing(&graph, &probe);
        assert_eq!(page(&snap, body, mode, &budget).unwrap(), expected);
        assert_eq!(visits.load(Ordering::Relaxed), checks);
        assert_eq!(
            max_free.load(Ordering::Relaxed),
            0,
            "unprotected page headroom"
        );
        let report = budget.report().unwrap();
        assert_eq!(report.peak_reserved_bytes, cap);
        assert_eq!(report.refusals, 0);
    }
}

#[test]
fn short_columns_abort_outer_and_streaming_inner_scans() {
    let graph = bijections();
    for body in [OUTGOING, INCOMING] {
        for depth in [1, 2] {
            for column in 0..3 {
                let snap = Guarded::shortened(&graph, depth, column);
                let budget = MemoryBudget::new(OUT).with_accounting();
                let err = page(&snap, body, Access::Scan, &budget).unwrap_err();
                assert_eq!(err.kind, QueryErrorKind::Storage);
                assert!(
                    err.to_string()
                        .contains("inconsistent page scan column lengths")
                );
            }
        }
    }
}
