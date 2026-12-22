//! Inject storage failures and interruptions at scheduler boundaries.
//! A held sibling is allowed to be empty. The other side must still run.
use super::{Fixture, ORDERS, Order, ordered};
use std::sync::Mutex;
use std::time::Duration;
use triplelight::exec::{Interrupt, MemoryBudget, Options, QueryErrorKind as Error, query_with};
use triplelight::model::{Perm, TermId, TripleBatch};
use triplelight::rdf::{NamedNode, Term, TermRef};
use triplelight::storage::{Dictionary, MemorySnapshot, Snapshot, StorageError};

#[derive(Clone, Copy)]
enum Fault<'a> {
    None,
    Lookup,
    Count,
    Scan,
    InterruptCount(&'a Interrupt),
    InterruptScan(&'a Interrupt),
}

struct Probe<'a> {
    source: &'a MemorySnapshot,
    fault: Fault<'a>,
    scanned: Mutex<Vec<TermId>>,
}

impl<'a> Probe<'a> {
    fn new(f: &'a Fixture, fault: Fault<'a>) -> Self {
        Self {
            source: &f.db,
            fault,
            scanned: Mutex::new(Vec::new()),
        }
    }
}

impl Dictionary for Probe<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        if matches!(self.fault, Fault::Lookup) {
            Err(StorageError::other("query dictionary failed"))
        } else {
            self.source.lookup(term)
        }
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.source.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.source.with_term(id, f)
    }
}

impl Snapshot for Probe<'_> {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        key: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        assert_eq!(perm, Perm::Pos);
        self.scanned.lock().unwrap().push(key[0]);
        match self.fault {
            Fault::Scan => {
                return Box::new(std::iter::once(Err(StorageError::other("scan failed"))));
            }
            Fault::InterruptScan(i) => i.cancel(),
            _ => {}
        }
        self.source.scan(perm, key)
    }
    fn count(&self, perm: Perm, key: &[TermId]) -> Result<u64, StorageError> {
        match self.fault {
            Fault::Count => return Err(StorageError::other("count failed")),
            Fault::InterruptCount(i) => i.cancel(),
            _ => {}
        }
        self.source.count(perm, key)
    }
    fn seek(
        &self,
        perm: Perm,
        key: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.source.seek(perm, key, target)
    }
}

#[test]
fn arrival_order_is_independent_of_the_result_order() {
    let f = Fixture::new(&[(0, 12), (8, 32), (0, 99), (10, 15)]);
    for (order, _) in ORDERS {
        let runtime = ordered(MemoryBudget::new(1 << 20), order);
        let options = Options {
            memory_budget: Some(&runtime),
            raw_ids: true,
            ..Options::default()
        };
        let snap = Probe::new(&f, Fault::None);
        let mut rows = f.subjects(query_with(&snap, &f.query, &options).unwrap());
        rows.sort_unstable();
        assert_eq!(rows, f.expected);
        let arrival = match order {
            None | Some(Order::OuterFirst) => [0, 1, 2, 3],
            Some(Order::InnerFirst) => [2, 3, 1, 0],
            Some(Order::SmallerBottom) => [3, 2, 1, 0],
        };
        let predicates = arrival.map(|i| {
            let term = Term::NamedNode(NamedNode::new(format!("urn:p:{i}")).unwrap());
            f.db.lookup(&term).unwrap().unwrap()
        });
        assert_eq!(snap.scanned.into_inner().unwrap(), predicates);
    }
}

#[test]
fn cancellation_and_failed_counts_stop_before_scanning() {
    let f = Fixture::new(&[(0, 12), (8, 15)]);
    for point in ["lookup", "count", "stop", "deadline", "cancelled"] {
        let token = if point == "deadline" {
            Interrupt::with_timeout(Duration::ZERO)
        } else {
            Interrupt::new()
        };
        let (fault, expected, counts) = match point {
            "lookup" => (Fault::Lookup, Error::Storage, 0),
            "count" => (Fault::Count, Error::Storage, 1),
            "stop" => (Fault::InterruptCount(&token), Error::Cancelled, 1),
            "deadline" => (Fault::None, Error::Timeout, 0),
            _ => {
                token.cancel();
                (Fault::None, Error::Cancelled, 0)
            }
        };
        let snap = Probe::new(&f, fault);
        let runtime = MemoryBudget::new(1 << 20)
            .with_projection_order(Order::SmallerBottom)
            .with_accounting();
        let options = Options {
            memory_budget: Some(&runtime),
            interrupt: Some(&token),
            ..Options::default()
        };
        let error = query_with(&snap, &f.query, &options).unwrap_err();
        assert_eq!(error.kind, expected, "{point}");
        assert!(snap.scanned.into_inner().unwrap().is_empty());
        let r = runtime.report().unwrap();
        assert_eq!(
            (r.projection_counts, r.projection_joins),
            (counts, 0),
            "{point}"
        );
        assert_eq!((r.reserved_bytes, r.live_spill_bytes), (0, 0));
    }
}

#[test]
fn an_empty_operand_never_masks_the_other_scan() {
    for ranges in [[(0, 0), (3, 8)], [(3, 8), (0, 0)]] {
        let f = Fixture::new(&ranges);
        for (order, _) in ORDERS {
            let token = Interrupt::new();
            for (fault, expected) in [
                (Fault::Scan, Error::Storage),
                (Fault::InterruptScan(&token), Error::Cancelled),
            ] {
                let runtime = ordered(MemoryBudget::new(1 << 20), order).with_accounting();
                let options = Options {
                    memory_budget: Some(&runtime),
                    interrupt: Some(&token),
                    ..Options::default()
                };
                let snap = Probe::new(&f, fault);
                let error = query_with(&snap, &f.query, &options).unwrap_err();
                assert_eq!(error.kind, expected, "{order:?}");
                assert_eq!(snap.scanned.into_inner().unwrap().len(), 1);
                let r = runtime.report().unwrap();
                assert_eq!((r.reserved_bytes, r.live_spill_bytes), (0, 0));
            }
        }
    }
}
