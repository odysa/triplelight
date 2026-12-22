use super::*;
use crate::{
    Interrupt,
    model::{Perm, TripleBatch},
    storage::{Dictionary, StorageError},
};
use std::{
    panic::{AssertUnwindSafe, catch_unwind},
    sync::atomic::{AtomicUsize, Ordering},
};
use triplelight_rdf::{Term, TermRef};

#[derive(Clone, Copy)]
enum Last {
    Absent,
    Present,
    Later,
    Failure,
    Cancel,
}

struct Alternating {
    calls: AtomicUsize,
    last: Last,
    interrupt: Interrupt,
}

impl Dictionary for Alternating {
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

impl Snapshot for Alternating {
    fn count(&self, _: Perm, _: &[TermId]) -> Result<u64, StorageError> {
        unreachable!()
    }
    fn scan<'a>(
        &'a self,
        _: Perm,
        _: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        unreachable!()
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        let prior = self.calls.fetch_add(1, Ordering::Relaxed);
        assert!(prior < LIMIT);
        assert_eq!(target, TermId(prior as u64));
        assert_eq!(
            (perm, prefix),
            (
                Perm::Pos,
                &[TermId(4 + ((prior % 2) as u64)), TermId(1)][..]
            )
        );
        if prior + 1 == LIMIT {
            match self.last {
                Last::Absent => return Ok(None),
                Last::Present => return Ok(Some(target)),
                Last::Later => {}
                Last::Failure => return Err(StorageError::other("last paid seek failed")),
                Last::Cancel => {
                    self.interrupt.cancel();
                    return Ok(None);
                }
            }
        }
        Ok(Some(TermId(target.0 + 1)))
    }
}

#[test]
fn the_last_paid_operation_can_prove_absence_but_cancellation_wins() {
    let pats = [[X, P, A], [X, Q, A]];
    for last in [
        Last::Absent,
        Last::Present,
        Last::Later,
        Last::Failure,
        Last::Cancel,
    ] {
        let snap = Alternating {
            last,
            calls: AtomicUsize::new(0),
            interrupt: Interrupt::new(),
        };
        let bgp = Bgp {
            interrupt: Some(&snap.interrupt),
            ..plan(&snap)
        };
        let result = catch_unwind(AssertUnwindSafe(|| bgp.mandatory_empty(&pats, &ROW, false)));
        match last {
            Last::Absent => assert!(result.unwrap()),
            Last::Present | Last::Later => assert!(!result.unwrap()),
            Last::Failure => assert!(result.unwrap_err().is::<crate::StorageFailure>()),
            Last::Cancel => assert!(result.unwrap_err().is::<crate::limits::Interrupted>()),
        }
        assert_eq!(snap.calls.load(Ordering::Relaxed), LIMIT);
    }
}

#[test]
fn a_late_pair_resets_the_second_axis_and_needs_the_last_paid_seek() {
    // The first 1,022 trials each raise the second lower bound to MAX,
    // then fail the second guard. The next trial can still succeed at 2.
    // Two isolated probes + four initial projections + 1,022 rounds of
    // four probes + the final two probes = 4,096.
    let two = Slot::Const(Some(TermId(2)));
    let pats = [[X, P, Y], [X, Q, A], [Y, Q, B], [two, Q, A], [B, P, two]];
    let mut graph: Vec<_> = (1..=1023).flat_map(|x| [[x, 4, MAX], [x, 5, 1]]).collect();
    graph.extend([[MAX, 4, 2], [2, 5, MAX]]);
    let snap = Triples::new(&graph);
    // Rejecting the last eligible x does not settle the suffix until
    // we also check the remaining projection at MAX.
    assert_eq!(
        evaluate(&plan(&snap), &pats, LIMIT),
        (Err(Stop::Budget), LIMIT, 1023)
    );
    assert_eq!(
        evaluate(&plan(&snap), &pats, LIMIT + 2),
        (Err(Stop::Empty), LIMIT + 2, 1023)
    );
    graph.push([1023, 4, 2]);
    let snap = Triples::new(&graph);
    assert_eq!(
        evaluate(&plan(&snap), &pats, LIMIT - 1),
        (Err(Stop::Budget), LIMIT - 1, 1023)
    );
    assert_eq!(evaluate(&plan(&snap), &pats, LIMIT), (Ok(()), LIMIT, 1023));
}
