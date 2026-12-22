//! Observe actual snapshot calls independently of the operator's
//! counters, then interrupt or fail each possible paid prefix.
use super::*;
use crate::{
    Interrupt, QueryErrorKind,
    model::{Perm, TripleBatch},
    sparql::{NamedNodePattern, Query, TermPattern},
    storage::{Dictionary, StorageError},
};
use std::sync::atomic::{AtomicUsize, Ordering};
use triplelight_rdf::{Term, TermRef};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stream {
    Decline,
    Complete,
    RefuseLate,
    FailLate,
    Duplicate,
    WrongTotal,
}

struct Observed {
    graph: Triples,
    calls: AtomicUsize,
    fail: usize,
    stream: Stream,
    emitted: AtomicUsize,
}

impl Observed {
    fn new() -> Self {
        Self {
            graph: Triples::new(&[
                [1, K, 1],
                [2, K, 1],
                [3, K, 2],
                [1, P, 5],
                [1, P, 7],
                [2, P, 7],
                [4, P, 7],
                [5, Q, 9],
                [7, Q, 8],
                [7, Q, 9],
            ]),
            calls: AtomicUsize::new(0),
            fail: usize::MAX,
            stream: Stream::Decline,
            emitted: AtomicUsize::new(0),
        }
    }

    fn paid(&self) -> usize {
        self.calls.load(Ordering::Relaxed)
    }

    fn charge(&self) -> Result<(), StorageError> {
        if self.calls.fetch_add(1, Ordering::Relaxed) + 1 == self.fail {
            return Err(StorageError::other("late OPTIONAL read failure"));
        }
        Ok(())
    }
}

impl Dictionary for Observed {
    fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
        unreachable!()
    }
    fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
        unreachable!()
    }
    fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        unreachable!()
    }
}

impl Snapshot for Observed {
    fn scan<'b>(
        &'b self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        panic!("no Cartesian materialization")
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.charge()?;
        self.graph.count(perm, prefix)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.charge()?;
        self.graph.seek(perm, prefix, target)
    }
    fn intersect_tails(
        &self,
        lists: &[(Perm, [TermId; 2])],
        check: &dyn Fn(),
        emit: Option<&mut dyn FnMut(TermId)>,
    ) -> Result<Option<u64>, StorageError> {
        assert_eq!(lists, &[(Perm::Pos, [TermId(K), TermId(1)])]);
        if self.stream == Stream::Decline {
            return Ok(None);
        }
        let emit = emit.unwrap();
        for x in [1, 2] {
            check();
            self.emitted.fetch_add(1, Ordering::Relaxed);
            emit(TermId(x));
            match self.stream {
                Stream::RefuseLate => return Ok(None),
                Stream::FailLate => return Err(StorageError::other("after a nested callback")),
                Stream::Duplicate => emit(TermId(x)),
                _ => (),
            }
        }
        Ok(Some(if self.stream == Stream::WrongTotal {
            1
        } else {
            2
        }))
    }
}

fn column(v: &Variable) -> usize {
    match v.as_str() {
        "x" => 0,
        "y" => 1,
        "z" => 2,
        "m" => 3,
        _ => unreachable!(),
    }
}

fn slots(p: &TriplePattern) -> [Slot; 3] {
    let NamedNodePattern::NamedNode(iri) = &p.predicate else {
        unreachable!()
    };
    let id = iri
        .as_str()
        .strip_prefix("urn:")
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let endpoint = |t: &TermPattern| match t {
        TermPattern::Variable(v) => Slot::Var(column(v)),
        TermPattern::NamedNode(name) if name.as_str() == "urn:1" => Slot::Const(Some(TermId(1))),
        _ => unreachable!(),
    };
    [
        endpoint(&p.subject),
        Slot::Const(Some(TermId(id))),
        endpoint(&p.object),
    ]
}

#[test]
fn one_byte_short_preserves_the_input_before_any_dictionary_read() {
    let parsed = crate::parse_query(
        "SELECT * WHERE { ?x <urn:10> ?m OPTIONAL { ?x <urn:11> ?y } OPTIONAL { ?y <urn:12> ?z } }",
        Default::default(),
    )
    .unwrap();
    let Query::Select {
        pattern: GraphPattern::Project { inner, .. },
        ..
    } = parsed
    else {
        unreachable!()
    };
    let shape = Shape::recognize(&inner).unwrap();
    let graph = Observed::new();
    let bytes = size_of::<Spoke>() as u64;
    let budget = MemoryBudget::new(bytes).with_accounting();
    for plan in [Plan::Root, Plan::Reverse, Plan::Race] {
        graph.calls.store(0, Ordering::Relaxed);
        let hold = budget.try_charge(1).unwrap();
        let denied = execute(
            &shape,
            plan,
            false,
            &graph,
            Some(&budget),
            |_| panic!("premature column lookup"),
            |_| panic!("premature term lookup"),
            &|| {},
            &mut None,
        );
        assert!(denied.is_none());
        assert_eq!(graph.paid(), 0);
        assert_eq!(budget.used(), 1);
        drop(hold);
        let n = execute(
            &shape,
            plan,
            false,
            &graph,
            Some(&budget),
            column,
            slots,
            &|| {},
            &mut None,
        );
        assert_eq!(n.unwrap().exact(), 8);
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().unwrap().peak_reserved_bytes, bytes);
    }
}

#[test]
fn every_failed_or_cancelled_prefix_unwinds_the_full_reservation() {
    let parsed = crate::parse_query(
        "SELECT * WHERE { ?x <urn:10> ?m OPTIONAL { ?x <urn:11> ?y } OPTIONAL { ?y <urn:12> ?z } }",
        Default::default(),
    )
    .unwrap();
    let Query::Select {
        pattern: GraphPattern::Project { inner, .. },
        ..
    } = parsed
    else {
        unreachable!()
    };
    let shape = Shape::recognize(&inner).unwrap();
    for plan in [Plan::Root, Plan::Reverse, Plan::Race] {
        let mut graph = Observed::new();
        let base = [binary(K, false, 0)];
        let mut work = Work::default();
        let mut metrics = Metrics::default();
        let answer = plan.count(
            &example(&graph, &base, &[], false),
            false,
            &mut work,
            &mut metrics,
            &|| {},
        );
        let calls = graph.paid();
        assert_eq!(calls as u128, work.probes());
        assert_eq!(answer.exact(), 8);
        for stop in 1..=calls {
            for fault in [true, false] {
                graph.calls.store(0, Ordering::Relaxed);
                graph.fail = if fault { stop } else { usize::MAX };
                let budget = MemoryBudget::new(1024).with_accounting();
                let interrupt = Interrupt::new();
                let blocked = crate::catching_query_failure(|| {
                    let check = || {
                        if !fault && graph.paid() >= stop {
                            interrupt.cancel();
                        }
                        interrupt.check();
                    };
                    Ok(execute(
                        &shape,
                        plan,
                        false,
                        &graph,
                        Some(&budget),
                        column,
                        slots,
                        &check,
                        &mut None,
                    ))
                })
                .unwrap_err();
                let expected = if fault {
                    QueryErrorKind::Storage
                } else {
                    QueryErrorKind::Cancelled
                };
                assert_eq!(blocked.kind, expected);
                assert_eq!(budget.used(), 0);
                assert!(budget.report().unwrap().unwound_bytes > 0);
            }
        }
    }
}

#[test]
fn every_pause_keeps_the_inverse_prefix_private() {
    let graph = Observed::new();
    let base = [binary(K, false, 0)];
    let chain = example(&graph, &base, &[], false);
    let mut reverse = Reverse::new(3);
    let mut work = Work::default();
    let mut metrics = Metrics::default();
    // Two owners cost four probes. Three candidate parents cost
    // six more, then one last seek proves the end of that posting.
    for grant in 0..=11 {
        for _ in 0..2 {
            let result = reverse.run(&chain, grant, &mut work, &mut metrics, &|| {});
            assert_eq!(result.map(Mass::exact), (grant == 11).then_some(2));
            assert_eq!(
                (metrics.reverse, work.probes(), graph.paid() as u128),
                (grant, grant, grant)
            );
        }
    }
    assert_eq!((metrics.parents, metrics.qualifying), (3, 2));
}

#[test]
fn packed_callback_commit_requires_a_complete_stream() {
    let parsed = crate::parse_query(
        "SELECT * WHERE { ?x <urn:10> <urn:1> OPTIONAL { ?x <urn:11> ?y } OPTIONAL { ?y <urn:12> ?z } }",
        Default::default(),
    )
    .unwrap();
    let Query::Select {
        pattern: GraphPattern::Project { inner, .. },
        ..
    } = parsed
    else {
        unreachable!()
    };
    let shape = Shape::recognize(&inner).unwrap();
    let budget = MemoryBudget::new(1024).with_accounting();
    for plan in [Plan::Root, Plan::Reverse, Plan::Race] {
        for (stream, fail, cancel, expected) in [
            (Stream::Decline, false, false, None),
            (
                Stream::RefuseLate,
                false,
                false,
                Some(QueryErrorKind::Storage),
            ),
            (
                Stream::FailLate,
                false,
                false,
                Some(QueryErrorKind::Storage),
            ),
            (
                Stream::Duplicate,
                false,
                false,
                Some(QueryErrorKind::Storage),
            ),
            (
                Stream::WrongTotal,
                false,
                false,
                Some(QueryErrorKind::Storage),
            ),
            (Stream::Complete, true, false, Some(QueryErrorKind::Storage)),
            (
                Stream::Complete,
                false,
                true,
                Some(QueryErrorKind::Cancelled),
            ),
            (Stream::Complete, false, false, None),
        ] {
            let mut graph = Observed::new();
            graph.stream = stream;
            if fail {
                // Positive mandatory length, tail total, then a nested degree.
                graph.fail = 3;
            }
            let interrupt = Interrupt::new();
            let result = crate::catching_query_failure(|| {
                let check = || {
                    if cancel && graph.paid() >= 3 {
                        interrupt.cancel();
                    }
                    interrupt.check();
                };
                Ok(execute(
                    &shape,
                    plan,
                    true,
                    &graph,
                    Some(&budget),
                    column,
                    slots,
                    &check,
                    &mut None,
                ))
            });
            assert_eq!(
                graph.emitted.load(Ordering::Relaxed) == 0,
                stream == Stream::Decline
            );
            match expected {
                Some(kind) => assert_eq!(result.unwrap_err().kind, kind),
                None => assert_eq!(result.unwrap().unwrap().exact(), 5),
            }
            assert_eq!(budget.used(), 0);
        }
    }
}
