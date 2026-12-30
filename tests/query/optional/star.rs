//! Isolate each opt-in mode so this test cannot change another query's plan.
use std::sync::atomic::{AtomicUsize, Ordering};

use triplelight::exec::{
    Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with,
};
use triplelight::model::{Perm, TermId, TripleBatch};
use triplelight::storage::{Dictionary, MemorySnapshot, Snapshot, StorageError};
use triplelight_rdf::{Term, TermRef};

const QUERY: &str = "SELECT ?s ?d ?e WHERE {
    ?s <urn:p> ?u .
    OPTIONAL { ?s <urn:q> ?d . ?s <urn:r> ?f . }
    OPTIONAL { ?s <urn:q> ?e . }
}";

struct Gate<'a> {
    db: &'a MemorySnapshot,
    interrupt: Interrupt,
    calls: AtomicUsize,
    stop: usize,
    fail_read: bool,
}

impl Gate<'_> {
    fn begin_read(&self) -> Result<(), StorageError> {
        if self.calls.fetch_add(1, Ordering::Relaxed) + 1 == self.stop {
            if self.fail_read {
                return Err(StorageError::other("injected OPTIONAL read failure"));
            }
            self.interrupt.cancel();
        }
        Ok(())
    }
}

impl Dictionary for Gate<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.db.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.db.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.db.with_term(id, f)
    }
}

impl Snapshot for Gate<'_> {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        if let Err(error) = self.begin_read() {
            return Box::new(std::iter::once(Err(error)));
        }
        self.db.scan(perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.begin_read()?;
        self.db.count(perm, prefix)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.begin_read()?;
        self.db.seek(perm, prefix, target)
    }
}

fn fixture() -> (MemorySnapshot, usize) {
    use std::fmt::Write;
    let mut text = String::new();
    let mut rows = 0;
    for i in 0..320 {
        let q = if i % 3 == 0 { 2 } else { 0 };
        let r = usize::from(i % 4 == 0);
        for (p, n) in [("p", 2), ("q", q), ("r", r)] {
            for j in 0..n {
                writeln!(text, "<urn:{i}> <urn:{p}> <urn:value:{j}> .").unwrap();
            }
        }
        rows += 2 * (q * r).max(1) * q.max(1);
    }
    (
        MemorySnapshot::from_ntriples(text.as_bytes()).unwrap(),
        rows,
    )
}

#[test]
fn interrupted_or_failed_reads_never_pad_a_missing_group() {
    const CHILD: &str = "TL_TEST_OPTIONAL_INTERRUPT";
    if std::env::var_os(CHILD).is_none() {
        for mode in ["direct", "gap", "alias", "share"] {
            let child = std::process::Command::new(std::env::current_exe().unwrap())
                .args([
                    "--exact",
                    "optional::star::interrupted_or_failed_reads_never_pad_a_missing_group",
                    "--nocapture",
                ])
                .env(CHILD, "1")
                .env("TL_OPTIONAL_BAG", mode)
                .env("TL_OPTIONAL_BAG_TRACE", "1")
                .output()
                .unwrap();
            let stderr = String::from_utf8_lossy(&child.stderr);
            let mark = format!("optional_bag\tmode={mode}\tstatus=ok\t");
            // Two representations, each with one baseline and four recovery queries.
            assert!(
                child.status.success() && stderr.matches(&mark).count() == 10,
                "{mode}: {}\n{stderr}",
                String::from_utf8_lossy(&child.stdout)
            );
        }
        return;
    }
    check_fallbacks();
    check_cancellation_before_resource_limit();
    let (db, expected) = fixture();
    for raw_ids in [true, false] {
        let budget = MemoryBudget::new(16 << 20);
        let run = |stop, fail_read| {
            let graph = Gate {
                db: &db,
                interrupt: Interrupt::new(),
                calls: AtomicUsize::new(0),
                stop,
                fail_read,
            };
            let opts = Options {
                raw_ids,
                interrupt: Some(&graph.interrupt),
                memory_budget: Some(&budget),
                ..Options::default()
            };
            {
                let result = query_with(&graph, QUERY, &opts);
                if stop == 0 {
                    match result.unwrap() {
                        QueryResult::Ids(ids) if raw_ids => assert_eq!(ids.len(), expected),
                        QueryResult::Solutions { rows, .. } if !raw_ids => {
                            assert_eq!(rows.len(), expected)
                        }
                        _ => panic!("wrong result representation"),
                    }
                } else {
                    let error = result.expect_err("interrupted query returned a bag");
                    assert_eq!(
                        error.kind,
                        if fail_read {
                            QueryErrorKind::Storage
                        } else {
                            QueryErrorKind::Cancelled
                        }
                    );
                }
            }
            assert_eq!(budget.used(), 0);
            graph.calls.load(Ordering::Relaxed)
        };
        let reads = run(0, false);
        assert!(reads >= 2);
        for at in [1, (reads / 2).max(1)] {
            for fail_read in [false, true] {
                assert!(run(at, fail_read) >= at);
                run(0, false);
            }
        }
    }
}

// One key with two independent choices from the same posting. The first
// block exceeds the budget before any output is allocated. Interrupt its
// last counting read, when no subsequent probe will poll for cancellation.
fn check_cancellation_before_resource_limit() {
    use std::fmt::Write;
    let mut text = String::new();
    for i in 0..320 {
        writeln!(text, "<urn:s> <urn:p> <urn:{i}> .").unwrap();
    }
    let db = MemorySnapshot::from_ntriples(text.as_bytes()).unwrap();
    let query = "SELECT ?s ?x ?y { ?s <urn:p> ?x OPTIONAL { ?s <urn:p> ?y } }";
    let run = |stop, expected| {
        let budget = MemoryBudget::new(64 << 10);
        let graph = Gate {
            db: &db,
            interrupt: Interrupt::new(),
            calls: AtomicUsize::new(0),
            stop,
            fail_read: false,
        };
        let opts = Options {
            raw_ids: true,
            interrupt: Some(&graph.interrupt),
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let error = query_with(&graph, query, &opts).expect_err("unexpected bag");
        assert_eq!(error.kind, expected);
        assert_eq!(budget.used(), 0);
        graph.calls.load(Ordering::Relaxed)
    };
    let last = run(0, QueryErrorKind::ResourceLimit);
    assert!(last >= 3);
    assert_eq!(run(last, QueryErrorKind::Cancelled), last);
}

// The parent also verifies the exact number of admission traces. Every
// invocation here must succeed without adding an OPTIONAL fast-path trace.
fn check_fallbacks() {
    let db = MemorySnapshot::from_ntriples(
        &b"<urn:s> <urn:p> <urn:x> .\n<urn:s> <urn:p> <urn:y> .\n<urn:a> <urn:r> <urn:u> .\n<urn:b> <urn:r> <urn:v> .\n"[..],
    )
    .unwrap();
    let budget = MemoryBudget::new(16 << 20);
    let ordinary = Options {
        raw_ids: true,
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let rows = |text: &str, opts: Options<'_>, expected: usize| {
        let query = format!("PREFIX : <urn:> {text}");
        let QueryResult::Ids(ids) = query_with(&db, &query, &opts).unwrap() else {
            panic!("expected ID fallback for {text}")
        };
        assert_eq!(ids.len(), expected, "{text}");
        assert_eq!(budget.used(), 0);
        ids
    };
    // The first arm binds nothing. Each of the two mandatory bindings
    // may acquire either of the two values of ?a in the second arm.
    let linked = rows(
        "SELECT ?s ?a ?b { ?s :p ?x OPTIONAL { ?s :q ?a } OPTIONAL { ?a :r ?b } }",
        ordinary,
        4,
    );
    assert!(linked.ids.iter().all(|&id| id != TermId(0)));
    for (text, expected) in [
        ("SELECT ?s ?x { ?s :p ?x OPTIONAL { ?s :p ?x } }", 2),
        ("SELECT ?s ?x ?v { ?s :p ?x OPTIONAL { ?s ?k ?v } }", 4),
        (
            "SELECT ?s ?x ?v { ?s :p ?x OPTIONAL { ?s :p ?v FILTER(?x = ?v) } }",
            2,
        ),
        ("SELECT DISTINCT ?s { ?s :p ?x OPTIONAL { ?s :p ?v } }", 1),
        ("SELECT ?s { ?s :p ?x OPTIONAL { ?s :p ?v } } LIMIT 3", 3),
        (
            "SELECT ?s { ?s :p ?x OPTIONAL { ?s :p ?v } } ORDER BY ?s",
            4,
        ),
    ] {
        rows(text, ordinary, expected);
    }
    for opts in [
        Options {
            memory_budget: None,
            ..ordinary
        },
        Options {
            force_wide_tables: true,
            ..ordinary
        },
        Options {
            auto_wide_tables: true,
            ..ordinary
        },
    ] {
        rows("SELECT ?s { ?s :p ?x OPTIONAL { ?s :p ?v } }", opts, 4);
    }
}
