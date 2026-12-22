use super::*;
use crate::{
    Interrupt, MemoryBudget, bgp::sorted_probe_tests::Triples, model::TripleBatch,
    storage::Dictionary,
};
use Slot::{Const, Var};
use std::panic::{AssertUnwindSafe, catch_unwind};
use triplelight_rdf::{Term, TermRef};

mod bags;

const SEED: [TermId; 3] = [UNBOUND; 3];
const HOLD: u64 = BATCH_BYTES + size_of_val(&SEED) as u64;
const LOOP: [Slot; 3] = [Var(0), Const(Some(TermId(4))), Var(0)];
const OUT: [Slot; 3] = [Var(0), Const(Some(TermId(5))), Var(1)];

fn plan<'a, S: Snapshot>(snap: &'a S, budget: &'a MemoryBudget) -> Bgp<'a, S> {
    Bgp {
        snap,
        w: SEED.len(),
        ranges: None,
        sorted_probe: false,
        interrupt: None,
        budget: Some(budget),
    }
}

fn run<S: Snapshot>(bgp: &Bgp<'_, S>, patterns: &[[Slot; 3]]) -> (Outcome, Work) {
    let mut work = Work::default();
    let lead = bgp.shortest_loop(patterns, &mut work).unwrap();
    let outcome = bgp.loop_support(&lead, patterns, &SEED, &mut work);
    (outcome, work)
}

#[test]
fn every_binary_two_key_relation_and_both_directions() {
    // The shared root and every companion have private leaves. The support
    // product below is exact on this family, even with duplicate guards.
    let keys = [1, u64::MAX];
    for mask in 0..256 {
        let graph: Vec<_> = (0..8)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| [keys[(i / 2) % 2], 4 + (i / 4) as u64, keys[i % 2]])
            .collect();
        let snap = Triples::new(&graph);
        let limit = MemoryBudget::new(HOLD);
        let bgp = plan(&snap, &limit);
        for target in [
            Var(1),
            Const(Some(TermId(1))),
            Const(Some(TermId(u64::MAX))),
        ] {
            for incoming in [false, true] {
                let mut arm = [Var(0), OUT[1], target];
                if incoming {
                    arm.swap(0, 2);
                }
                let live = keys.iter().any(|&s| {
                    graph.contains(&[s, 4, s])
                        && graph.iter().any(|r| {
                            let (a, b) = if incoming { (2, 0) } else { (0, 2) };
                            r[1] == 5
                                && r[a] == s
                                && (target == Var(1) || target == Const(Some(TermId(r[b]))))
                        })
                });
                for patterns in [[LOOP, arm, arm], [arm, LOOP, arm], [arm, arm, LOOP]] {
                    let (answer, work) = run(&bgp, &patterns);
                    assert_eq!(answer.empty(), !live, "{mask} {patterns:?}");
                    assert!(work.seeks <= 2 * work.loops);
                    assert_eq!(work.counts, 1);
                    assert_eq!(limit.used(), 0);
                }
            }
        }
    }
}

#[test]
fn late_high_key_is_a_candidate_even_after_a_long_gap() {
    let mut rows = (1..=1024).map(|s| [s, 4, s]).collect::<Vec<_>>();
    rows.extend([[u64::MAX, 4, u64::MAX], [u64::MAX, 5, 7]]);
    let snap = Triples::new(&rows);
    let budget = MemoryBudget::new(HOLD);
    let (answer, work) = run(&plan(&snap, &budget), &[LOOP, OUT]);
    assert_eq!(answer, Outcome::Candidate);
    assert_eq!((work.seeks, work.skipped, work.loops), (2, 1023, 1025));
    let smaller = [Var(2), Const(Some(TermId(5))), Var(2)];
    let (answer, work) = run(&plan(&snap, &budget), &[LOOP, OUT, smaller]);
    assert_eq!(answer, Outcome::Exhausted);
    assert_eq!((work.counts, work.loaded, work.seeks), (2, 1, 0));
    assert_eq!(budget.used(), 0);
}

#[test]
fn one_byte_short_and_late_capacity_refusal_leave_no_live_charge() {
    for (n, bytes, expected) in [(4, HOLD - 1, 0), (4097, HOLD, HOLD)] {
        let rows = (1..=n).map(|s| [s, 4, s + 1]).collect::<Vec<_>>();
        let snap = Triples::new(&rows);
        let budget = MemoryBudget::new(bytes).with_accounting();
        let (answer, work) = run(&plan(&snap, &budget), &[LOOP, OUT]);
        assert_eq!(answer, Outcome::Budget);
        assert_eq!(work.examined, 0);
        let report = budget.report().unwrap();
        assert_eq!(report.peak_reserved_bytes, expected);
        assert_eq!(report.refusals, 1);
        assert_eq!(report.reserved_bytes, 0);
        drop(budget.try_charge(bytes).unwrap());
    }
}

#[derive(Clone, Copy)]
enum Event {
    Normal,
    LastSeek,
    Short,
    Corrupt,
    Cancel,
    SeekFailure,
}

/// Ascending odd diagonals, interleaved with even companion keys. The
/// storage result after the last payable seek can prove absence or leave
/// one unknown. No test allocates a predicate slice proportional to count.
struct Stream {
    total: u64,
    event: Event,
    interrupt: Interrupt,
}
impl Stream {
    fn new(total: u64, event: Event) -> Self {
        Self {
            total,
            event,
            interrupt: Interrupt::new(),
        }
    }
}
impl Dictionary for Stream {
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
impl Snapshot for Stream {
    fn count(&self, order: Perm, key: &[TermId]) -> Result<u64, StorageError> {
        assert_eq!((order, key), (Perm::Pso, &[TermId(4)][..]));
        Ok(self.total)
    }
    fn scan<'s>(
        &'s self,
        order: Perm,
        key: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 's> {
        assert_eq!((order, key), (Perm::Pso, &[TermId(4)][..]));
        assert!(self.total <= MAX_ROWS);
        let chunks = (0..self.total).step_by(64).map_while(move |first| {
            if first > 0 {
                match self.event {
                    Event::Short => return None,
                    Event::Corrupt => return Some(Err(StorageError::other("late read failure"))),
                    Event::Cancel => self.interrupt.cancel(),
                    _ => {}
                }
            }
            let mut batch = TripleBatch::default();
            for i in first..(first + 64).min(self.total) {
                let s = TermId(2 * i + 1);
                batch.cols[0].push(TermId(4));
                batch.cols[1].push(s);
                batch.cols[2].push(s);
            }
            Some(Ok(batch))
        });
        Box::new(std::iter::once(Ok(TripleBatch::default())).chain(chunks))
    }
    fn seek(
        &self,
        order: Perm,
        key: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        assert_eq!((order, key), (Perm::Pso, &[TermId(5)][..]));
        assert!(target.0 < 2 * MAX_SEEKS);
        if matches!(self.event, Event::SeekFailure) && target.0 > 128 {
            return Err(StorageError::other("late seek failure"));
        }
        Ok(
            (!matches!(self.event, Event::LastSeek) || target.0 != 2 * MAX_SEEKS - 1)
                .then_some(TermId(target.0 + 1)),
        )
    }
}

#[test]
fn cap_is_checked_before_each_scan_and_seek() {
    for (n, event, expected, seeks) in [
        (MAX_SEEKS, Event::Normal, Outcome::Exhausted, MAX_SEEKS),
        (MAX_SEEKS + 1, Event::Normal, Outcome::SeekLimit, MAX_SEEKS),
        (MAX_ROWS, Event::LastSeek, Outcome::NoSuccessor, MAX_SEEKS),
        (MAX_ROWS + 1, Event::LastSeek, Outcome::RowLimit, 0),
    ] {
        let source = Stream::new(n, event);
        let budget = MemoryBudget::new(HOLD);
        let (answer, work) = run(&plan(&source, &budget), &[LOOP, OUT]);
        assert_eq!(answer, expected);
        assert_eq!(work.seeks, seeks);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn failure_or_cancellation_cannot_certify_an_empty_tail() {
    let budget = MemoryBudget::new(HOLD);
    for event in [
        Event::Short,
        Event::Corrupt,
        Event::Cancel,
        Event::SeekFailure,
    ] {
        let source = Stream::new(128, event);
        let mut bgp = plan(&source, &budget);
        bgp.interrupt = Some(&source.interrupt);
        let failure = catch_unwind(AssertUnwindSafe(|| {
            bgp.diagonal_empty(&[LOOP, OUT], &SEED, None, Policy::Companions)
        }))
        .unwrap_err();
        if matches!(event, Event::Cancel) {
            assert!(failure.is::<crate::limits::Interrupted>());
        } else {
            assert!(failure.is::<crate::StorageFailure>());
        }
        assert_eq!(budget.used(), 0);
        let next = Stream::new(128, Event::Normal);
        assert_eq!(
            run(&plan(&next, &budget), &[LOOP, OUT]).0,
            Outcome::Exhausted
        );
        assert_eq!(budget.used(), 0);
    }
}
