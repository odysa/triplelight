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

#[test]
fn every_flow_lookup_seek_and_count_remains_a_checked_boundary() {
    use triplelight::exec::{ComponentFlow as Flow, MemoryBudget};
    // Support only the two high keys individually, never both at once.
    let (graph, text) =
        super::flow::fixture(&[vec![1, 7], vec![2, 4]], &[vec![3, 4, 8], vec![1, 6, 7]]);
    for mode in [
        Flow::Scalar { width: 2 },
        Flow::Aligned { width: 2 },
        Flow::Omit,
        Flow::Calibrated { seed: 0 },
    ] {
        let make = || {
            MemoryBudget::new(1 << 20)
                .with_accounting()
                .with_component_flow(32, 1000, 2, mode)
        };
        let b = make();
        let opts = Options {
            memory_budget: Some(&b),
            range_pushdown: false,
            ..Options::default()
        };
        query_with(&graph, &text, &opts).unwrap();
        let full = report(&b);
        assert_eq!(full.outcome, ComponentOutcome::Empty);
        for (op, count) in [
            ("lookup", full.lookups),
            (
                "seek",
                full.closure_seeks + full.leading_seeks + full.spoke_seeks,
            ),
            ("count", full.counts),
        ] {
            for point in 1..=count as usize {
                for failure in ["cancel", "storage", "invalid"] {
                    if failure == "invalid" && op == "count" {
                        continue;
                    }
                    let token = Interrupt::new();
                    let (fault, reason) = match failure {
                        "cancel" => (Fault::Cancel(&token), QueryErrorKind::Cancelled),
                        "storage" => (Fault::Storage, QueryErrorKind::Storage),
                        _ => (Fault::Regression, QueryErrorKind::Storage),
                    };
                    let db = Probe {
                        graph: &graph,
                        selected: op,
                        point,
                        fault,
                        counter: AtomicUsize::new(0),
                    };
                    let limit = make();
                    let opts = Options {
                        memory_budget: Some(&limit),
                        interrupt: Some(&token),
                        raw_ids: point % 2 == 0,
                        range_pushdown: false,
                        ..Options::default()
                    };
                    assert_eq!(query_with(&db, &text, &opts).unwrap_err().kind, reason);
                    let r = report(&limit);
                    assert_eq!(r.outcome, ComponentOutcome::Aborted);
                    let ledger = limit.report().unwrap();
                    assert_eq!(limit.used(), 0);
                    assert_eq!(ledger.reserved_bytes, 0);
                    if op != "lookup" {
                        assert_eq!(r.flow_bytes, 32);
                        assert_eq!(ledger.unwound_bytes, r.flow_bytes + r.frontier_bytes);
                    }
                }
            }
        }
    }
}

#[test]
fn exhausted_primary_maximum_is_not_confused_with_the_empty_lane() {
    use triplelight::exec::{ComponentFlow, MemoryBudget};
    let graph = store(&chain(1, false));
    let db = Probe {
        graph: &graph,
        selected: "seek",
        point: 1,
        fault: Fault::Maximum,
        counter: AtomicUsize::new(0),
    };
    let b = MemoryBudget::new(1 << 20).with_component_flow(1, 1000, 16, ComponentFlow::Omit);
    let opts = Options {
        memory_budget: Some(&b),
        range_pushdown: false,
        ..Options::default()
    };
    query_with(&db, &query(BODY), &opts).unwrap();
    let r = report(&b);
    assert_eq!(
        (r.outcome, r.flow_bytes, r.leading_seeks, r.counts),
        (ComponentOutcome::Empty, 16, 1, 1)
    );
    assert_eq!(b.used(), 0);
}

#[test]
fn late_linear_cancellation_and_storage_error_release_the_overlapping_grants() {
    for window in [false, true] {
        late_grants(window);
    }
}

fn late_grants(window: bool) {
    use triplelight::exec::{ComponentFlow, MemoryBudget};
    let graph = store(&chain(17, false));
    let text = query(BODY);
    let configured = || {
        let b = MemoryBudget::new(1 << 20)
            .with_accounting()
            .with_component_flow(17, 65536, 2, ComponentFlow::Omit)
            .with_component_linear_frontier();
        if window { b.with_component_window() } else { b }
    };
    let b = configured();
    let opts = Options {
        memory_budget: Some(&b),
        range_pushdown: false,
        ..Options::default()
    };
    query_with(&graph, &text, &opts).unwrap();
    let full = report(&b);
    assert_eq!(full.outcome, ComponentOutcome::Empty);
    let point = (full.leading_seeks + full.spoke_seeks + full.closure_seeks) as usize;
    for cancel in [false, true] {
        let token = Interrupt::new();
        let (fault, reason) = if cancel {
            (Fault::Cancel(&token), QueryErrorKind::Cancelled)
        } else {
            (Fault::Storage, QueryErrorKind::Storage)
        };
        let db = Probe {
            graph: &graph,
            selected: "seek",
            point,
            fault,
            counter: AtomicUsize::new(0),
        };
        let b = configured();
        let opts = Options {
            memory_budget: Some(&b),
            interrupt: Some(&token),
            range_pushdown: false,
            ..Options::default()
        };
        assert_eq!(query_with(&db, &text, &opts).unwrap_err().kind, reason);
        assert_eq!(report(&b).outcome, ComponentOutcome::Aborted);
        let ledger = b.report().unwrap();
        assert_eq!(
            (ledger.unwound_bytes, ledger.reserved_bytes),
            (if window { 272 } else { 288 }, 0)
        );
        assert_eq!(b.used(), 0);
    }
}
