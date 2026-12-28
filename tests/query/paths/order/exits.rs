//! The last storage read can publish cancellation as it returns a miss.
//! Check that even an empty raw-ID answer observes that signal.
use super::{edge, has, iri, select};
use std::sync::atomic::{AtomicUsize, Ordering};
use triplelight::{
    exec::{Interrupt, MemoryBudget, Options, QueryErrorKind, query_with},
    model::{Perm, TermId, TripleBatch},
    storage::{Dictionary, MemorySnapshot, Snapshot, StorageError},
};
use triplelight_rdf::{Term, TermRef};

const REQUEST: &str = "PREFIX : <urn:> SELECT ?x ?v WHERE { ?x :p ?v . ?x (:h|:h) :t }";

#[derive(PartialEq, Eq)]
enum Trigger {
    EmptySpoke,
    ReverseMiss,
    GroupLead,
}

struct LastRead {
    data: MemorySnapshot,
    key: TermId,
    trigger: Trigger,
    stop: Option<Interrupt>,
    calls: AtomicUsize,
}

impl LastRead {
    fn signal(&self) -> Result<(), StorageError> {
        self.calls.fetch_add(1, Ordering::Relaxed);
        match &self.stop {
            Some(stop) => {
                stop.cancel();
                Ok(())
            }
            None => Err(StorageError::other("last read failed")),
        }
    }
}

impl Dictionary for LastRead {
    fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> {
        assert_eq!(
            self.calls.load(Ordering::Relaxed),
            0,
            "dictionary access after cancellation"
        );
        self.data.lookup(t)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.data.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.data.with_term(id, f)
    }
}

impl Snapshot for LastRead {
    fn scan<'a>(
        &'a self,
        order: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.data.scan(order, prefix)
    }

    fn count(&self, order: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        assert_eq!(
            self.calls.load(Ordering::Relaxed),
            0,
            "count after cancellation"
        );
        let n = self.data.count(order, prefix)?;
        if self.trigger != Trigger::ReverseMiss
            && matches!(order, Perm::Pso)
            && prefix == [self.key]
        {
            assert_eq!(n, u64::from(self.trigger == Trigger::GroupLead));
            self.signal()?;
        }
        Ok(n)
    }

    fn seek(
        &self,
        order: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        let hit = self.data.seek(order, prefix, from)?;
        if self.trigger == Trigger::ReverseMiss
            && matches!(order, Perm::Pos)
            && prefix.len() == 2
            && prefix[0] == self.key
        {
            assert_eq!(hit, None);
            self.signal()?;
        }
        Ok(hit)
    }
}

pub(super) fn final_read() {
    for empty_spoke in [false, true] {
        for kind in [QueryErrorKind::Cancelled, QueryErrorKind::Storage] {
            let mut graph = vec![edge("s", "h", "other"), edge("t", "q", "p")];
            if !empty_spoke {
                graph.push(edge("s", "p", "v"));
            }
            let data = MemorySnapshot::from_triples(graph);
            let term = iri(if empty_spoke { "p" } else { "h" });
            let key = data.lookup(&Term::NamedNode(term)).unwrap().unwrap();
            let (rows, trace) = select(&data, REQUEST, Options::default());
            assert!(
                rows.is_empty() && has(&trace, "strategy=path-power"),
                "{trace}"
            );
            let source = LastRead {
                data,
                key,
                trigger: if empty_spoke {
                    Trigger::EmptySpoke
                } else {
                    Trigger::ReverseMiss
                },
                stop: (kind == QueryErrorKind::Cancelled).then(Interrupt::new),
                calls: 0.into(),
            };
            let memory = MemoryBudget::new(1 << 20);
            let opts = Options {
                raw_ids: true,
                memory_budget: Some(&memory),
                interrupt: source.stop.as_ref(),
                ..Default::default()
            };
            let failure = query_with(&source, REQUEST, &opts).unwrap_err();
            assert_eq!(source.calls.load(Ordering::Relaxed), 1);
            assert_eq!(failure.kind, kind, "empty spoke {empty_spoke}");
            assert_eq!(memory.used(), 0);
        }
    }
}

pub(super) fn refused_spoke() {
    // The 256-step allowance expires during the second spoke scan.
    // Any rows already produced by the first scan must be discarded.
    let mut data = vec![edge("a", "h", "t"), edge("b", "h", "t")];
    for s in ["a", "b"] {
        for i in 0..160 {
            data.push(edge(s, "p", &format!("v{i}")));
        }
    }
    let source = MemorySnapshot::from_triples(data);
    let (expected, _) = select(
        &source,
        REQUEST,
        Options {
            force_wide_tables: true,
            ..Default::default()
        },
    );
    assert_eq!(expected.len(), 640);
    let budget = MemoryBudget::new(4 << 20);
    let (actual, trace) = select(
        &source,
        REQUEST,
        Options {
            memory_budget: Some(&budget),
            ..Default::default()
        },
    );
    assert!(has(&trace, "strategy=path-power-decline"), "{trace}");
    assert!(!has(&trace, "strategy=path-power"), "{trace}");
    assert_eq!(actual, expected);
    assert_eq!(budget.used(), 0);
}

pub(super) fn last_planning_count() {
    // Two p rows, one q row. The grouped reducer declines after counting
    // q because the ordinary plan would start with the inner pattern.
    let data = MemorySnapshot::from_triples(vec![
        edge("x", "p", "y"),
        edge("other", "p", "away"),
        edge("y", "q", "z"),
        edge("z", "h", "t"),
    ]);
    let key = data.lookup(&Term::NamedNode(iri("q"))).unwrap().unwrap();
    let saved = LastRead {
        data,
        key,
        trigger: Trigger::GroupLead,
        stop: Some(Interrupt::new()),
        calls: 0.into(),
    };
    let memory = MemoryBudget::new(1 << 20);
    let opts = Options {
        raw_ids: true,
        memory_budget: Some(&memory),
        interrupt: saved.stop.as_ref(),
        ..Default::default()
    };
    let failure = query_with(
        &saved,
        "PREFIX : <urn:> SELECT * WHERE { ?x :p ?y . ?y :q ?z . ?z :h+ :t }",
        &opts,
    )
    .unwrap_err();
    assert_eq!(saved.calls.load(Ordering::Relaxed), 1);
    assert_eq!(failure.kind, QueryErrorKind::Cancelled);
    assert_eq!(memory.used(), 0);
}
