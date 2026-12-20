//! Experimental Competitive Reachability Joins. Each distinct demand
//! receives one boolean verdict. Retention is committed only after the
//! whole batch is decided. Failure drops the complete speculation.
mod index;
mod protocol;
mod search;
mod telemetry;

use super::{Ctx, Endpoint, P, Ppe, Row, Snapshot, TermId, UNBOUND, Walk};
use crate::{Interrupt, MemoryBudget};
use index::{Record, Space, Table};
use protocol::{Config, Counts, Mode, Pair, config};
use search::Searches;
use telemetry::Meter;

pub(super) fn skipped(rows: usize, reason: &str) {
    if let Some(cfg) = config() { Meter::default().report(cfg, None, rows, Counts::default(), reason, 0) }
}

fn columns(
    s: Endpoint, o: Endpoint, walk: Option<&Walk>, rows: &[Row], check: impl Fn(),
) -> Result<(usize, usize), &'static str> {
    let (Endpoint::Column(a), Endpoint::Column(b)) = (s, o) else { return Err("fixed") };
    if a == b { return Err("same") }
    if walk.is_none_or(|w| w.once) { return Err("unsupported") }
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(4096) { check() }
        if row[a] == UNBOUND || row[b] == UNBOUND { return Err("unbound") }
    }
    Ok((a, b))
}

/// Sort only row indices. Even for duplicate-heavy input this uses four
/// extra bytes per binding. No mutable reference to an input row is held.
fn count(
    rows: &[Row], (a, b): (usize, usize), input: u64, budget: Option<&MemoryBudget>, check: impl Fn(),
) -> Option<Counts> {
    let n = u32::try_from(rows.len()).ok()?;
    let charge = input.checked_add(4 * u64::from(n))?;
    let _held = match budget { Some(b) => Some(b.try_charge(charge).ok()?), None => None };
    let mut order = Vec::new();
    order.try_reserve_exact(n as usize).ok()?;
    for i in 0..n {
        if i.is_multiple_of(4096) { check() }
        order.push(i);
    }
    let mut calls = 0usize;
    let mut poll = || {
        if calls.is_multiple_of(4096) { check() }
        calls += 1;
    };
    let key = |i: u32| {
        let r = &rows[i as usize];
        (r[a], r[b])
    };
    order.sort_unstable_by_key(|&i| { poll(); key(i) });
    let mut counts = Counts::default();
    let mut previous = (UNBOUND, UNBOUND);
    for &i in &order {
        poll();
        let pair = key(i);
        counts.sources += usize::from(pair.0 != previous.0);
        counts.pairs += usize::from(pair != previous);
        previous = pair;
    }
    order.sort_unstable_by_key(|&i| { poll(); key(i).1 });
    let mut last = UNBOUND;
    for &i in &order {
        poll();
        let y = key(i).1;
        counts.targets += usize::from(y != last);
        last = y;
    }
    Some(counts)
}

struct Verdict {
    pair: Pair,
    yes: bool,
}

impl Record for Verdict {
    type Key = Pair;
    fn key(&self) -> Pair { self.pair }
}

/// One snapshot and closure. A speculative producer can issue demands in
/// any order and replay its witnesses after every distinct test succeeds.
/// A failed test invalidates the batch, never just the selected pair.
pub(crate) struct Crj<'g> {
    cfg: &'g Config,
    walk: Walk,
    searches: Searches<'g>,
    verdicts: Table<Verdict>,
    space: Space<'g>,
    meter: Meter,
    calls: usize,
    failed: bool,
}

impl<'g> Crj<'g> {
    fn new<S: Snapshot + ?Sized>(
        g: &'g S, walk: Walk, cfg: &'g Config, budget: Option<&'g MemoryBudget>,
        input: u64, interrupt: Option<&'g Interrupt>,
    ) -> Option<Self> {
        let space = Space::new(budget, input, interrupt)?;
        let searches = Searches::new(g, walk.predicate, walk.reverse, walk.zero);
        Some(Self { cfg, walk, searches, verdicts: Table::new(), space, meter: Meter::new(cfg), calls: 0, failed: false })
    }

    pub(crate) fn test(&mut self, source: TermId, target: TermId) -> Option<bool> {
        if self.failed { return None }
        if source == UNBOUND || target == UNBOUND { self.failed = true; return None }
        if self.calls.is_multiple_of(4096) { self.space.check() }
        self.calls += 1;
        let result = self.decide((source, target));
        self.failed = result.is_none();
        result
    }

    fn decide(&mut self, pair: Pair) -> Option<bool> {
        let (id, fresh) = self.verdicts.intern(Verdict { pair, yes: false }, &mut self.space)?;
        if fresh {
            let started = self.meter.begin();
            let proof = self.searches.resolve(pair, self.cfg.mode, &mut self.meter, &mut self.space);
            self.meter.end(started);
            let proof = proof?;
            self.meter.decide(pair, proof, &mut self.space)?;
            self.verdicts.edit(id).yes = proof.yes();
        }
        Some(self.verdicts.get(id).yes)
    }

    /// One bit per original row avoids a second hash lookup on replay.
    fn replay(mut self, rows: &mut Vec<Row>, slots: (usize, usize), input: u64) -> bool {
        let n = rows.len();
        let complete = self.space.input(input).is_some() && self.filter(rows, slots).is_some();
        self.failed = !complete;
        self.finish(n);
        complete
    }

    fn filter(&mut self, rows: &mut Vec<Row>, (a, b): (usize, usize)) -> Option<()> {
        let n = rows.len().div_ceil(64);
        let mut accept = Vec::new();
        self.space.grow(&mut accept, n)?;
        accept.resize(n, 0u64);
        for (i, row) in rows.iter().enumerate() {
            if self.test(row[a], row[b])? { accept[i / 64] |= 1 << (i % 64) }
        }
        let mut i = 0usize;
        rows.retain(|_| {
            if i.is_multiple_of(4096) { self.space.check() }
            let keep = accept[i / 64] & (1 << (i % 64)) != 0;
            i += 1;
            keep
        });
        self.space.check();
        Some(())
    }

    pub(crate) fn finish(self, rows: usize) {
        self.space.check();
        let (sources, targets) = self.searches.counts();
        let counts = Counts { sources, targets, pairs: self.verdicts.len() };
        let reason = if self.failed { "capacity" } else { "eligible" };
        self.meter.report(self.cfg, Some(&self.walk), rows, counts, reason, self.space.peak());
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The caller owns and charges its factorized representation. A
    /// producer must discard any partial output if a test returns None.
    pub(crate) fn crj_pairs(&self, path: &Ppe) -> Option<super::Crj<'_>> {
        let cfg = config()?;
        if matches!(cfg.mode, Mode::Observe | Mode::Auto) { return None }
        let walk = Walk::from_path(&self.resolve_path(path), false)?;
        if walk.once { return None }
        on_data!(self, |g| Crj::new(g, walk, cfg, self.budget, 0, self.interrupt))
    }

    pub(super) fn try_crj(&self, s: Endpoint, path: &Ppe, p: &P, o: Endpoint, rows: &mut Vec<Row>) -> bool {
        let Some(cfg) = config() else { return false };
        let n = rows.len();
        let walk = Walk::from_path(p, false);
        let report = |reason, counts| Meter::default().report(cfg, walk.as_ref(), n, counts, reason, 0);
        let slots = match columns(s, o, walk.as_ref(), rows, || self.check()) {
            Ok(slots) => slots,
            Err(reason) => { report(reason, Counts::default()); return false }
        };
        let mut input = (rows.capacity() as u64).saturating_mul(size_of::<Row>() as u64);
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            input = input.saturating_add((row.capacity() * size_of::<TermId>()) as u64);
        }
        if cfg.mode == Mode::Observe {
            let counts = count(rows, slots, input, self.budget, || self.check());
            let reason = if counts.is_some() { "eligible" } else { "observe_capacity" };
            report(reason, counts.unwrap_or_default());
            return false
        }
        if cfg.mode == Mode::Auto {
            report("auto_hold", Counts::default());
            return false
        }
        let Some(batch) = self.crj_pairs(path) else {
            report("capacity", Counts::default());
            return false
        };
        batch.replay(rows, slots, input)
    }
}

#[cfg(test)]
mod tests {
    use crate::bgp::sorted_probe_tests::Triples;
    use crate::model::Perm;
    use crate::storage::{Dictionary, StorageError};
    use triplelight_rdf::{Term, TermRef};
    use super::*;

    fn link(reverse: bool, zero: bool) -> Walk {
        Walk { predicate: Some(TermId(8)), reverse, zero, once: false }
    }

    fn options(mode: Mode) -> Config { Config { mode, log: None, trace: None } }

    #[test]
    fn all_three_node_graphs_and_six_schedulers_match_positive_and_nullable_closures() {
        let vertices = [1, 1 << 56, u64::MAX];
        for bits in 0..512 {
            let mut edges = Vec::new();
            let mut reach = [0u8; 3];
            for i in 0..3 {
                for j in 0..3 {
                    if bits & (1 << (3 * i + j)) != 0 {
                        edges.push([vertices[i], 8, vertices[j]]);
                        reach[i] |= 1 << j;
                    }
                }
            }
            for k in 0..3 {
                let next = reach[k];
                for row in &mut reach { if *row & (1 << k) != 0 { *row |= next } }
            }
            let graph = Triples::new(&edges);
            for inverse in [false, true] {
                for zero in [false, true] {
                    for mode in [Mode::Paired, Mode::Meeting, Mode::Forward, Mode::Reverse, Mode::Heuristic, Mode::Independent] {
                        let cfg = options(mode);
                        let budget = MemoryBudget::new(64 << 10);
                        let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, Some(&budget), 0, None).unwrap();
                        for k in [0, 1, 3, 5, 2, 2, 8, 6, 4, 7, 0, 5] {
                            let (i, j) = (k / 3, k % 3);
                            let (x, y) = if inverse { (j, i) } else { (i, j) };
                            let incident = edges.iter().any(|e| e[0] == vertices[i] || e[2] == vertices[i]);
                            let expected = (reach[x] & (1 << y) != 0) || (zero && i == j && incident);
                            let got = batch.test(TermId(vertices[i]), TermId(vertices[j]));
                            assert_eq!(got, Some(expected), "{bits} {k} {mode:?} {inverse} {zero}");
                        }
                        assert_eq!(batch.verdicts.len(), 9);
                        let (events, rounds, seeks, _) = batch.meter.work();
                        assert!(events >= seeks);
                        if matches!(mode, Mode::Paired | Mode::Meeting | Mode::Independent) {
                            assert_eq!(events, 2 * rounds)
                        }
                        batch.finish(12);
                        assert_eq!(budget.used(), 0);
                    }
                }
            }
        }
    }

    #[test]
    fn a_forward_failure_must_still_pay_the_first_reverse_step() {
        let edges: Vec<_> = (1..=1000).map(|x| [x, 9, 1001]).collect();
        let graph = Triples::new(&edges);
        for (mode, expected) in [(Mode::Paired, 2), (Mode::Meeting, 2), (Mode::Forward, 1000), (Mode::Reverse, 1)] {
            let cfg = options(mode);
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            for x in 1..=1000 { assert_eq!(batch.test(TermId(x), TermId(1001)), Some(false)) }
            let (events, _, seeks, edges) = batch.meter.work();
            assert_eq!((events, seeks, edges), (expected, expected, 0), "{mode:?}");
        }
    }

    #[test]
    fn a_resumed_hub_stops_at_each_goal_and_keeps_the_previous_answers() {
        let edges: Vec<_> = (1..=5000).map(|x| [6000, 8, x]).collect();
        let graph = Triples::new(&edges);
        let cfg = options(Mode::Paired);
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        for x in [1, 2, 1, 2] { assert_eq!(batch.test(TermId(6000), TermId(x)), Some(true)) }
        assert_eq!(batch.meter.work(), (4, 2, 4, 4));
    }

    #[test]
    fn losing_a_late_reservation_preserves_input_and_releases_all_state() {
        let edges: Vec<_> = (1..=1000).map(|x| [x, 8, x + 1]).collect();
        let graph = Triples::new(&edges);
        let cfg = options(Mode::Meeting);
        let input: Vec<Row> = [[1, 2, 93], [1, 1001, 25], [1, 2, 93]].map(|v| v.map(TermId).to_vec()).into();
        for bytes in [0, 150, 4096] {
            let budget = MemoryBudget::new(bytes);
            let mut rows = input.clone();
            let batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
            assert!(!batch.replay(&mut rows, (0, 1), 144));
            assert_eq!(rows, input);
            assert_eq!(budget.used(), 0);
        }
        let budget = MemoryBudget::new(4096);
        let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
        assert_eq!(batch.test(TermId(1), TermId(2)), Some(true));
        assert_eq!(batch.test(TermId(1), TermId(1001)), None);
        assert!(batch.meter.work().0 > 2);
        batch.finish(3);
        assert_eq!(budget.used(), 0);
        let mut next = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
        assert_eq!(next.test(TermId(1), TermId(2)), Some(true));
        next.finish(1);
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn cancelling_inside_a_wide_adjacency_drops_the_speculation() {
        use std::sync::atomic::{AtomicUsize, Ordering};
        struct Fanout { interrupt: Interrupt, seeks: AtomicUsize }
        impl Dictionary for Fanout {
            fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> { unreachable!() }
            fn resolve(&self, _: TermId) -> Result<Term, StorageError> { unreachable!() }
            fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { unreachable!() }
        }
        impl Snapshot for Fanout {
            fn count(&self, _: Perm, _: &[TermId]) -> Result<u64, StorageError> { unreachable!() }
            fn scan<'a>(&'a self, _: Perm, _: &[TermId]) -> Box<dyn Iterator<Item = Result<crate::model::TripleBatch, StorageError>> + 'a> {
                unreachable!()
            }
            fn seek(&self, _: Perm, _: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
                if self.seeks.fetch_add(1, Ordering::Relaxed) == 70 { self.interrupt.cancel() }
                Ok(Some(target))
            }
        }
        let graph = Fanout { interrupt: Interrupt::new(), seeks: 0.into() };
        let budget = MemoryBudget::new(1 << 20);
        let stopped = std::panic::catch_unwind(|| {
            let cfg = options(Mode::Forward);
            let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, Some(&graph.interrupt)).unwrap();
            batch.test(TermId(4), TermId(100000))
        }).unwrap_err();
        assert!(stopped.is::<crate::limits::Interrupted>());
        assert!((71..=256).contains(&graph.seeks.load(Ordering::Relaxed)));
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn actual_columns_and_bag_cardinalities_do_not_depend_on_order() {
        let mut rows: Vec<Row> = [[3, 1], [4, 2], [3, 1], [2, 1], [4, 1]].map(|v| v.map(TermId).to_vec()).into();
        let path = P::Rev(Box::new(P::Plus(Box::new(P::Link(None)))));
        let walk = Walk::from_path(&path, false);
        let classify = |input: &[Row]| columns(Endpoint::Column(0), Endpoint::Column(1), walk.as_ref(), input, || {});
        let slots = classify(&rows).unwrap();
        let budget = MemoryBudget::new(220);
        let c = count(&rows, slots, 200, Some(&budget), || {}).unwrap();
        assert_eq!((c.sources, c.targets, c.pairs), (3, 2, 4));
        assert_eq!(rows[0], rows[2]);
        assert!(count(&rows, slots, 201, Some(&budget), || {}).is_none());
        assert_eq!(budget.used(), 0);
        rows.last_mut().unwrap()[1] = UNBOUND;
        assert_eq!(classify(&rows), Err("unbound"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(0), walk.as_ref(), &rows, || {}), Err("same"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Term(TermId(9)), walk.as_ref(), &rows, || {}), Err("fixed"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(1), None, &rows, || {}), Err("unsupported"));
    }
}
