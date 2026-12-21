//! A late cancellation or storage failure must discard the proof and
//! release all live tiers before the user-facing error is delivered.
use super::{BODY, chain, guarded, query, report, store};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};
use std::time::Duration;
use triplelight::exec::{ComponentOutcome, Interrupt, Options, QueryErrorKind, query_with};
use triplelight::model::{Perm, TermId, TripleBatch};
use triplelight::rdf::{Term, TermRef};
use triplelight::storage::{Dictionary, MemorySnapshot, Snapshot, StorageError};

enum Fault<'a> {
    Cancel(&'a Interrupt),
    Storage,
    Regression,
    Maximum,
}

struct Probe<'a> {
    graph: &'a MemorySnapshot,
    selected: &'static str,
    point: usize,
    fault: Fault<'a>,
    counter: AtomicUsize,
}

impl Probe<'_> {
    fn hit(&self, operation: &str) -> Result<bool, StorageError> {
        if self.selected != operation || self.counter.fetch_add(1, Relaxed) + 1 != self.point {
            return Ok(false);
        }
        match self.fault {
            Fault::Cancel(token) => token.cancel(),
            Fault::Storage => return Err(StorageError::other("failed support operation")),
            _ => return Ok(true),
        }
        Ok(false)
    }
}

impl Dictionary for Probe<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        if self.hit("lookup")? {
            return Ok(Some(TermId(0)));
        }
        self.graph.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.graph.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.graph.with_term(id, f)
    }
}

impl Snapshot for Probe<'_> {
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        panic!("must never reach an ordinary scan")
    }

    fn count(&self, p: Perm, key: &[TermId]) -> Result<u64, StorageError> {
        self.hit("count")?;
        if matches!(self.fault, Fault::Maximum) {
            return Ok(0);
        }
        self.graph.count(p, key)
    }
    fn seek(
        &self,
        p: Perm,
        key: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        if self.hit("seek")? {
            return Ok(Some(TermId(if matches!(self.fault, Fault::Maximum) {
                u64::MAX
            } else {
                target.0.saturating_sub(1)
            })));
        }
        self.graph.seek(p, key, target)
    }
}

#[test]
fn failed_late_seek_lookup_or_count_never_returns_empty() {
    let mut input = chain(3, false);
    input.push_str("<urn:w> <urn:p> <urn:v2> .\n");
    let graph = store(&input);
    let text = query(BODY);
    // Seek 4 is the terminal seek after the self-loop and first distinct predecessor.
    // The final free-spoke count occurs only after a tier is live.
    for (op, n, live) in [
        ("lookup", 2, false),
        ("seek", 1, false),
        ("seek", 4, true),
        ("count", 1, true),
    ] {
        for mode in ["cancel", "storage", "bad-id"] {
            if mode == "bad-id" && op == "count" {
                continue;
            }
            let token = Interrupt::new();
            let (fault, reason) = match mode {
                "cancel" => (Fault::Cancel(&token), QueryErrorKind::Cancelled),
                "storage" => (Fault::Storage, QueryErrorKind::Storage),
                _ => (Fault::Regression, QueryErrorKind::Storage),
            };
            let db = Probe {
                graph: &graph,
                selected: op,
                point: n,
                fault,
                counter: AtomicUsize::new(0),
            };
            let b = guarded(1 << 20, 32, 1000, true);
            let options = Options {
                memory_budget: Some(&b),
                interrupt: Some(&token),
                raw_ids: true,
                range_pushdown: false,
                ..Options::default()
            };
            assert_eq!(query_with(&db, &text, &options).unwrap_err().kind, reason);
            let r = report(&b);
            assert_eq!(r.outcome, ComponentOutcome::Aborted);
            assert_eq!(b.used(), 0);
            if live {
                assert!(r.frontier_bytes > 0);
                assert_eq!(b.report().unwrap().unwound_bytes, r.frontier_bytes);
            }
        }
    }
}

#[test]
fn cancellation_at_the_last_negative_seek_precedes_publication() {
    let graph = store(&chain(2, false));
    let text = query(BODY);
    let b = guarded(1 << 20, 32, 1000, false);
    let opts = Options {
        memory_budget: Some(&b),
        ..Options::default()
    };
    query_with(&graph, &text, &opts).unwrap();
    let r = report(&b);
    assert_eq!(r.outcome, ComponentOutcome::Empty);
    let point = (r.closure_seeks + r.leading_seeks) as usize;
    let token = Interrupt::new();
    let db = Probe {
        graph: &graph,
        selected: "seek",
        point,
        fault: Fault::Cancel(&token),
        counter: AtomicUsize::new(0),
    };
    let b = guarded(1 << 20, 32, 1000, false);
    let opts = Options {
        memory_budget: Some(&b),
        interrupt: Some(&token),
        ..Options::default()
    };
    assert_eq!(
        query_with(&db, &text, &opts).unwrap_err().kind,
        QueryErrorKind::Cancelled
    );
    assert_eq!(report(&b).outcome, ComponentOutcome::Aborted);
    assert_eq!(b.used(), 0);

    let expired = Interrupt::with_timeout(Duration::ZERO);
    let b = guarded(1 << 20, 32, 1000, false);
    let opts = Options {
        memory_budget: Some(&b),
        interrupt: Some(&expired),
        ..Options::default()
    };
    assert_eq!(
        query_with(&graph, &text, &opts).unwrap_err().kind,
        QueryErrorKind::Timeout
    );
    assert!(b.component_report().is_none());
}

#[test]
fn maximum_id_does_not_restart_a_seek_at_zero() {
    let graph = store(&chain(1, false));
    for point in [1, 2] {
        let db = Probe {
            graph: &graph,
            selected: "seek",
            point,
            fault: Fault::Maximum,
            counter: AtomicUsize::new(0),
        };
        let b = guarded(1 << 20, usize::MAX, u64::MAX, false);
        let opts = Options {
            memory_budget: Some(&b),
            raw_ids: true,
            ..Options::default()
        };
        query_with(&db, &query(BODY), &opts).unwrap();
        let r = report(&b);
        assert_eq!(r.outcome, ComponentOutcome::Empty);
        assert_eq!(r.leading_seeks, if point == 1 { 1 } else { 2 });
        assert_eq!(b.used(), 0);
    }
}
