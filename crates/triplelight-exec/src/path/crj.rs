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
        let Some(mut batch) = self.crj_pairs(path) else {
            report("capacity", Counts::default());
            return false
        };
        let completed = batch.space.input(input).is_some() && batch.filter(rows, slots).is_some();
        batch.failed = !completed;
        batch.finish(n);
        completed
    }
}

#[cfg(test)]
mod tests {
    use super::*;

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
