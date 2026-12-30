// Use the private entry to avoid process-wide environment changes in parallel tests.
use super::super::{IdSolutions, Mode};
use super::{MODES, graph, id};
use crate::{
    Ctx, Interrupt, MemoryBudget, Options, QueryError, QueryErrorKind,
    model::{Perm, TermId, TripleBatch},
    path,
    sparql::{GraphPattern, Query, parse_query},
    storage::{Dictionary, Probe, Snapshot, StorageError},
    views::{Views, fixture::MemSnap},
};
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering::Relaxed};
use triplelight_rdf::{Term, TermRef, Variable};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Fault {
    Clean,
    Open,
    Prepare,
    Count,
    LowSeek,
    Short,
    Reversed,
    Duplicate,
    Overlong,
    Zero,
    PartialIo,
    Shrink,
    Grow,
    CancelLookup,
    CancelReserve,
    CancelCount,
    CancelFinish,
}

struct Fixture {
    db: MemSnap,
    fault: Fault,
    fired: AtomicBool,
    interrupt: Interrupt,
    budget: MemoryBudget,
    requests: AtomicUsize,
    opened: AtomicUsize,
    dropped: AtomicUsize,
    free_at_drop: AtomicU64,
    bad_charge: AtomicBool,
    early_release: AtomicBool,
    counts: AtomicUsize,
    visits: AtomicUsize,
}

const AMPLE: u64 = 1 << 20;

impl Fixture {
    fn new(fault: Fault, limit: u64) -> Self {
        Self {
            db: graph(&[
                ("s", "p", "x"),
                ("s", "q", "a"),
                ("s", "q", "b"),
                ("other", "r", "c"),
            ]),
            fault,
            fired: AtomicBool::new(false),
            interrupt: Interrupt::new(),
            budget: MemoryBudget::new(limit).with_accounting(),
            requests: AtomicUsize::new(0),
            opened: AtomicUsize::new(0),
            dropped: AtomicUsize::new(0),
            free_at_drop: AtomicU64::new(u64::MAX),
            bad_charge: AtomicBool::new(false),
            early_release: AtomicBool::new(false),
            counts: AtomicUsize::new(0),
            visits: AtomicUsize::new(0),
        }
    }

    fn trigger(&self, fault: Fault) -> bool {
        fault == self.fault && !self.fired.swap(true, Relaxed)
    }

    fn peak(&self) -> u64 {
        self.budget.report().unwrap().peak_reserved_bytes
    }

    fn run(&self, mode: Mode, name: &str) -> Result<IdSolutions, QueryError> {
        let text =
            format!("PREFIX : <urn:> SELECT ?{name} {{ ?s :p ?x OPTIONAL {{ ?s :q ?{name} }} }}");
        let parsed = parse_query(&text, None).unwrap();
        let Query::Select { pattern, .. } = &parsed else {
            panic!("expected SELECT")
        };
        let GraphPattern::Project { inner, variables } = pattern else {
            panic!("expected a plain projection")
        };
        let opts = Options {
            raw_ids: true,
            range_pushdown: false,
            memory_budget: Some(&self.budget),
            interrupt: Some(&self.interrupt),
            ..Default::default()
        };
        let views = Views::new(None, self as &dyn Snapshot, None, None, &[]).unwrap();
        let mut ctx = Ctx::for_query(
            self,
            None,
            &views,
            Vec::new(),
            &parsed,
            &opts,
            Default::default(),
            path::CsrLimits::default(),
        );
        ctx.register_all(pattern);
        let answer = crate::catching_query_failure(|| {
            ctx.project_star(inner, variables, mode).ok_or_else(|| {
                QueryError::new(QueryErrorKind::Unsupported, "expected plan activation")
            })
        });
        assert_eq!(self.budget.used(), 0, "{:?}", self.fault);
        assert_eq!(self.opened.load(Relaxed), self.dropped.load(Relaxed));
        assert!(!self.bad_charge.load(Relaxed));
        answer
    }

    fn success(&self, mode: Mode, name: &str) {
        let before = self.opened.load(Relaxed);
        let out = self.run(mode, name).unwrap();
        assert_eq!(out.rows, 2);
        assert_eq!(out.vars.len(), 1);
        assert_eq!(out.vars[0].as_str(), name);
        assert_eq!(out.ids, [id(&self.db, "a"), id(&self.db, "b")]);
        assert_eq!(self.opened.load(Relaxed) - before, 2);
    }
}

impl Dictionary for Fixture {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        let key = self.db.lookup(term)?;
        if self.fault == Fault::CancelLookup
            && term == &super::term("q")
            && self.trigger(Fault::CancelLookup)
        {
            self.interrupt.cancel();
        }
        Ok(key)
    }

    fn resolve(&self, key: TermId) -> Result<Term, StorageError> {
        self.db.resolve(key)
    }

    fn with_term(
        &self,
        key: TermId,
        emit: &mut dyn FnMut(TermRef<'_>),
    ) -> Result<(), StorageError> {
        self.db.with_term(key, emit)
    }
}

impl Snapshot for Fixture {
    fn scan<'a>(
        &'a self,
        order: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.db.scan(order, prefix)
    }

    fn count(&self, order: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.db.count(order, prefix)
    }

    fn seek(
        &self,
        order: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.db.seek(order, prefix, target)
    }

    fn prepare_predicate(&self, predicate: TermId, check: &dyn Fn()) -> Result<(), StorageError> {
        check();
        if predicate == id(&self.db, "q") && self.trigger(Fault::Prepare) {
            return Err(StorageError::other("injected prepare"));
        }
        Ok(())
    }

    fn try_probe(
        &self,
        order: Perm,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Option<Box<dyn Probe + '_>> {
        let ordinal = self.requests.fetch_add(1, Relaxed);
        let before = self.budget.used();
        if ordinal == 1 && self.trigger(Fault::CancelReserve) {
            self.interrupt.cancel();
        }
        if !reserve(size_of::<Reader<'_>>()) {
            return None;
        }
        if self.budget.used() != before + reader_bytes() {
            self.bad_charge.store(true, Relaxed);
        }
        // Deliberately violate the approved-open contract on the second probe.
        if ordinal == 1 && self.trigger(Fault::Open) {
            return None;
        }
        self.opened.fetch_add(1, Relaxed);
        Some(Box::new(Reader {
            db: self,
            order,
            // Only the first admission is under test here. No reservation
            // for a later reader may be required to survive this drop.
            first_floor: (ordinal == 0).then_some(before + reader_bytes()),
        }))
    }
}

struct Reader<'a> {
    db: &'a Fixture,
    order: Perm,
    first_floor: Option<u64>,
}

fn reader_bytes() -> u64 {
    (size_of::<Reader<'_>>() + size_of::<Box<dyn Probe>>()) as u64
}

impl Drop for Reader<'_> {
    fn drop(&mut self) {
        // Never panic inside Drop, especially on the failed-open unwind.
        if self
            .first_floor
            .is_some_and(|floor| self.db.budget.used() < floor)
        {
            self.db.early_release.store(true, Relaxed);
        }
        if self.db.dropped.fetch_add(1, Relaxed) == 0 {
            self.db
                .free_at_drop
                .store(self.db.budget.available(), Relaxed);
        }
    }
}

impl Probe for Reader<'_> {
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> {
        let db = self.db;
        let normal = db.count(self.order, prefix)?;
        if prefix == [id(&db.db, "q"), id(&db.db, "s")] {
            let pass = db.counts.fetch_add(1, Relaxed) + 1;
            if db.trigger(Fault::CancelCount) {
                db.interrupt.cancel();
            }
            if db.trigger(Fault::Count) {
                return Err(StorageError::other("injected count"));
            }
            if pass == 2 {
                if db.trigger(Fault::Shrink) {
                    return Ok(1);
                }
                if db.trigger(Fault::Grow) {
                    return Ok(3);
                }
            }
        }
        Ok(normal)
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
        let db = self.db;
        if db.trigger(Fault::LowSeek) {
            return Ok(Some(TermId(target.0.saturating_sub(1))));
        }
        let next = db.seek(self.order, prefix, target)?;
        if next.is_none()
            && prefix == [id(&db.db, "p")]
            && db.counts.load(Relaxed) == 2
            && db.trigger(Fault::CancelFinish)
        {
            db.interrupt.cancel();
        }
        Ok(next)
    }

    fn visit(
        &mut self,
        prefix: &[TermId; 2],
        emit: &mut dyn FnMut(TermId),
    ) -> Result<(), StorageError> {
        let db = self.db;
        if self.order != Perm::Pso || *prefix != [id(&db.db, "q"), id(&db.db, "s")] {
            return Err(StorageError::other("unexpected projected leaf"));
        }
        db.visits.fetch_add(1, Relaxed);
        let [a, b, c] = ["a", "b", "c"].map(|name| id(&db.db, name));
        if db.trigger(Fault::Short) || (db.fault == Fault::Shrink && db.counts.load(Relaxed) == 2) {
            emit(a);
        } else if db.trigger(Fault::Reversed) {
            emit(b);
            emit(a);
        } else if db.trigger(Fault::Duplicate) {
            emit(a);
            emit(a);
        } else if db.trigger(Fault::Overlong) {
            emit(a);
            emit(b);
            emit(c);
        } else if db.trigger(Fault::Zero) {
            emit(TermId(0));
            emit(b);
        } else if db.trigger(Fault::PartialIo) {
            emit(a);
            return Err(StorageError::other("injected partial visit"));
        } else {
            emit(a);
            emit(b);
        }
        Ok(())
    }
}

fn require_error(result: Result<IdSolutions, QueryError>) -> QueryError {
    result.expect_err("expected failure without any delivered result")
}

#[test]
fn malformed_or_failed_reads_abort_and_release_every_probe_before_retry() {
    for mode in MODES {
        for fault in [
            Fault::Open,
            Fault::Prepare,
            Fault::Count,
            Fault::LowSeek,
            Fault::Short,
            Fault::Reversed,
            Fault::Duplicate,
            Fault::Overlong,
            Fault::Zero,
            Fault::PartialIo,
            Fault::Shrink,
            Fault::Grow,
        ] {
            let db = Fixture::new(fault, AMPLE);
            let error = require_error(db.run(mode, "v"));
            assert!(db.fired.load(Relaxed), "unreached {fault:?}");
            assert_eq!(error.kind, QueryErrorKind::Storage, "{fault:?}");
            let detail = match fault {
                Fault::Prepare => "injected prepare",
                Fault::Count => "injected count",
                Fault::PartialIo => "injected partial visit",
                _ => "inconsistent OPTIONAL posting",
            };
            assert!(error.message.contains(detail), "{fault:?}: {error}");
            assert_eq!(
                db.opened.load(Relaxed),
                if fault == Fault::Open { 1 } else { 2 }
            );
            db.success(mode, "v");
        }
    }
}

#[test]
fn cancellation_during_dictionary_lookup_precedes_name_refusal() {
    for mode in MODES {
        let db = Fixture::new(Fault::CancelLookup, 0);
        let error = require_error(db.run(mode, "v"));
        assert!(db.fired.load(Relaxed));
        assert_eq!(error.kind, QueryErrorKind::Cancelled);
        assert_eq!(db.requests.load(Relaxed), 0);
        let control = Fixture::new(Fault::Clean, 0);
        assert_eq!(
            require_error(control.run(mode, "v")).kind,
            QueryErrorKind::ResourceLimit
        );
    }
}

#[test]
fn cancellation_before_the_second_reservation_drops_the_first_reader() {
    // Pay for the projected name and one complete cursor.
    let room = size_of::<Variable>() as u64 + 1 + reader_bytes();
    for mode in MODES {
        let db = Fixture::new(Fault::CancelReserve, room);
        let error = require_error(db.run(mode, "v"));
        assert!(db.fired.load(Relaxed));
        assert_eq!(error.kind, QueryErrorKind::Cancelled);
        assert_eq!(db.requests.load(Relaxed), 2);
        assert_eq!(db.dropped.load(Relaxed), 1);
        assert!(!db.early_release.load(Relaxed));
        assert_eq!(db.visits.load(Relaxed), 0);
        let control = Fixture::new(Fault::Clean, room);
        assert_eq!(
            require_error(control.run(mode, "v")).kind,
            QueryErrorKind::ResourceLimit
        );
    }
}

#[test]
fn interrupt_during_the_last_degree_wins_even_when_only_one_row_fits() {
    for mode in MODES {
        let full = Fixture::new(Fault::Clean, AMPLE);
        full.success(mode, "v");
        let tight = full.peak() - 1;
        for (fault, room) in [(Fault::CancelCount, tight), (Fault::CancelFinish, AMPLE)] {
            let db = Fixture::new(fault, room);
            let error = require_error(db.run(mode, "v"));
            assert!(db.fired.load(Relaxed), "unreached {fault:?}");
            assert_eq!(error.kind, QueryErrorKind::Cancelled, "{fault:?}: {error}");
            assert_eq!(
                db.visits.load(Relaxed),
                usize::from(fault == Fault::CancelFinish)
            );
        }
        let uncapped = Fixture::new(Fault::Clean, tight);
        assert_eq!(
            require_error(uncapped.run(mode, "v")).kind,
            QueryErrorKind::ResourceLimit
        );
    }
}

#[test]
fn a_refused_second_probe_drops_the_first_without_visiting_any_leaf() {
    for mode in MODES {
        let full = Fixture::new(Fault::Clean, AMPLE);
        full.success(mode, "v");
        let room = full.peak() - (2 * size_of::<TermId>()) as u64 - 1;
        let db = Fixture::new(Fault::Clean, room);
        let failure = require_error(db.run(mode, "v"));
        assert_eq!(failure.kind, QueryErrorKind::ResourceLimit);
        assert_eq!(db.requests.load(Relaxed), 2);
        assert_eq!(db.opened.load(Relaxed), 1);
        assert_eq!(db.dropped.load(Relaxed), 1);
        assert_eq!(db.visits.load(Relaxed), 0);
    }
}

#[test]
fn peak_holds_utf8_name_payload_both_readers_and_output_cells() {
    let long = format!("v{}", "é".repeat(2048));
    for mode in MODES {
        let short = Fixture::new(Fault::Clean, AMPLE);
        short.success(mode, "v");
        let expected = size_of::<Variable>() as u64
            + long.len() as u64
            + 2 * reader_bytes()
            + (2 * size_of::<TermId>()) as u64;
        let exact = Fixture::new(Fault::Clean, expected);
        exact.success(mode, &long);
        assert_eq!(exact.peak(), expected);
        assert_eq!(exact.peak() - short.peak(), (long.len() - 1) as u64);
        let tight = Fixture::new(Fault::Clean, expected - 1);
        let failure = require_error(tight.run(mode, &long));
        assert_eq!(failure.kind, QueryErrorKind::ResourceLimit);
        assert_eq!(tight.visits.load(Relaxed), 0);
    }
}

#[test]
fn output_charge_survives_cursor_destruction_on_return_and_unwind() {
    for mode in MODES {
        let full = Fixture::new(Fault::Clean, AMPLE);
        full.success(mode, "v");
        let exact = Fixture::new(Fault::Clean, full.peak());
        exact.success(mode, "v");
        assert_eq!(exact.free_at_drop.load(Relaxed), 0);

        let failed = Fixture::new(Fault::PartialIo, full.peak());
        let error = require_error(failed.run(mode, "v"));
        assert!(failed.fired.load(Relaxed));
        assert_eq!(error.kind, QueryErrorKind::Storage);
        assert_eq!(failed.free_at_drop.load(Relaxed), 0);
    }
}

#[test]
fn prepaid_cursor_lives_inside_its_reservation_even_on_partial_open() {
    for mode in MODES {
        let full = Fixture::new(Fault::Clean, AMPLE);
        full.success(mode, "v");
        assert!(!full.early_release.load(Relaxed));
        let room = full.peak() - (2 * size_of::<TermId>()) as u64 - 1;
        for (fault, budget, kind) in [
            (Fault::Clean, room, QueryErrorKind::ResourceLimit),
            (Fault::Open, AMPLE, QueryErrorKind::Storage),
        ] {
            let db = Fixture::new(fault, budget);
            let failure = require_error(db.run(mode, "v"));
            assert_eq!(failure.kind, kind);
            assert_eq!(db.dropped.load(Relaxed), 1);
            assert!(
                !db.early_release.load(Relaxed),
                "lost charge before cursor drop, {fault:?}"
            );
        }
    }
}
