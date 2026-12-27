//! Materialized solution mappings. Choose the path filter, reserve the
//! already-owned rows and expose no borrowed cell outside the batch.
//! Streaming and factorized producers own their own replay contracts.
mod replay;
mod returns;
mod slot;

use super::super::{Endpoint, P};
use super::{
    Counts, Crj, Ctx, MemoryBudget, Meter, Mode, Pair, Ppe, Record, Row, Searches, Snapshot,
    Space, Table, TermId, UNBOUND, Verdict, Walk, config, index, protocol, rectangle,
};
use protocol::Layout;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(in crate::path) fn try_crj(&self, s: Endpoint, path: &Ppe, p: &P, o: Endpoint, rows: &mut Vec<Row>) -> bool {
        let Some(cfg) = config() else { return false };
        let n = rows.len();
        let walk = Walk::from_path(p, false);
        let report = |reason, counts| Meter::default().report((cfg, cfg.mode), walk.as_ref(), n, counts, reason, None);
        let diagonal = if rectangle::strip_slots().is_none()
            && matches!((s, o), (Endpoint::Column(a), Endpoint::Column(b)) if a == b) {
            match cfg.mode {
                Mode::Meeting => returns::policy(),
                Mode::Auto => Some(returns::Sharing::Prune),
                _ => None,
            }
        } else { None };
        let slots = match columns(s, o, walk.as_ref(), rows, diagonal.is_some(), || self.check()) {
            Ok(slots) => slots,
            Err(reason) => { report(reason, Counts::default()); return false }
        };
        // Keep the materialized input guard for the online clock, using
        // the required reservation pass. No distinct-pair census or tape.
        let online_goal = cfg.mode.certificate_direction().filter(|_| cfg.mode.online_ceiling() || cfg.mode.composite().is_some())
            .map(|reverse| if reverse { slots.0 } else { slots.1 });
        let mut same_goal = true;
        let mut input = (rows.capacity() as u64).saturating_mul(size_of::<Row>() as u64);
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if let Some(goal) = online_goal { same_goal &= row[goal] == rows[0][goal] }
            input = input.saturating_add((row.capacity() * size_of::<TermId>()) as u64);
        }
        if let Some(sharing) = diagonal && let Some(w) = walk.as_ref()
            && !w.zero && let Some(predicate) = w.predicate
        {
            let Some(mut space) = Space::new(self.budget, input, self.interrupt) else {
                report("capacity", Counts::default());
                return false
            };
            let mut meter = Meter::new(cfg);
            let started = meter.begin();
            let result = on_data!(self, |g| returns::retain(g, predicate, (rows, slots.0), sharing, &mut meter, &mut space));
            meter.end(started);
            let ok = result.is_some();
            let why = if ok { "eligible" } else { "capacity" };
            meter.report((cfg, cfg.mode), Some(w), n, result.unwrap_or_default(), why, Some(&mut space));
            return ok
        }
        if matches!(cfg.mode, Mode::Observe | Mode::ObserveOrder) {
            let mut meter = Meter::default();
            let order = (cfg.mode == Mode::ObserveOrder).then_some(&mut meter);
            let counts = count(rows, slots, input, self.budget, order, || self.check());
            let reason = if counts.is_some() { "eligible" } else { "observe_capacity" };
            meter.report((cfg, cfg.mode), walk.as_ref(), n, counts.unwrap_or_default(), reason, None);
            return false
        }
        // A declined strip plan must not retry with unlimited root retention.
        if rectangle::strip_slots().is_some() {
            report("strip_only", Counts::default());
            return false
        }
        // Skip only for one common goal. Reject the entire experiment
        // before opening a cursor or touching a binding on mismatch.
        if let Some(reverse) = cfg.mode.certificate_direction()
            && (!same_goal || online_goal.is_none() && !common_goal(rows, slots, reverse, || self.check())) {
            report("mixed_goal", Counts::default());
            return false
        }
        let Some(batch) = self.crj_batch(path, cfg, input) else {
            report("capacity", Counts::default());
            return false
        };
        batch.replay(rows, slots)
    }
}

pub(super) fn common_goal(rows: &[Row], (s, t): (usize, usize), reverse: bool, check: impl Fn()) -> bool {
    let slot = if reverse { s } else { t };
    rows.iter().enumerate().all(|(i, row)| {
        if i.is_multiple_of(4096) { check() }
        row[slot] == rows[0][slot]
    })
}

fn columns(
    s: Endpoint, o: Endpoint, walk: Option<&Walk>, rows: &[Row], allow_same: bool, check: impl Fn(),
) -> Result<(usize, usize), &'static str> {
    let (Endpoint::Column(a), Endpoint::Column(b)) = (s, o) else { return Err("fixed") };
    if a == b && !allow_same { return Err("same") }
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
    rows: &[Row], (a, b): (usize, usize), input: u64, budget: Option<&MemoryBudget>,
    observe_order: Option<&mut Meter>, check: impl Fn(),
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
    let mut counts = Counts::default();
    order.sort_unstable_by_key(|&i| { poll(); key(i).1 });
    let mut last = UNBOUND;
    for &i in &order {
        poll();
        let y = key(i).1;
        counts.targets += usize::from(y != last);
        last = y;
    }
    order.sort_unstable_by_key(|&i| { poll(); key(i) });
    let mut previous = (UNBOUND, UNBOUND);
    for &i in &order {
        poll();
        let pair = key(i);
        counts.sources += usize::from(pair.0 != previous.0);
        counts.pairs += usize::from(pair != previous);
        previous = pair;
    }
    if let Some(meter) = observe_order { meter.observe_order(&mut order, key, poll) }
    Some(counts)
}

impl Table<Verdict> {
    /// Both immutable and borrowed layouts record the original pair before
    /// interning, including duplicates later answered by a shared proof.
    fn register(&mut self, pair: Pair, space: &mut Space<'_>, meter: &mut Meter) -> Option<u32> {
        meter.demand(pair);
        let (id, _) = self.intern(Verdict { pair, yes: None }, space)?;
        Some(id)
    }

    /// A compact acceptance mask doubles as a completion check. A missing
    /// proof refuses replay before the first binding can be changed.
    fn accepted(&self, space: &mut Space<'_>) -> Option<Vec<u64>> {
        let mut bits = Vec::new();
        space.grow(&mut bits, self.len().div_ceil(64))?;
        for i in 0..self.len() {
            if i.is_multiple_of(4096) { space.check() }
            if i.is_multiple_of(64) { bits.push(0) }
            if self.answer(i as u32)? { bits[i / 64] |= 1 << (i % 64) }
        }
        Some(bits)
    }
}

impl Crj<'_> {
    /// Keep the original input available until a complete proof can commit.
    pub(super) fn replay(mut self, rows: &mut Vec<Row>, slots: (usize, usize)) -> bool {
        let n = rows.len();
        let started = self.meter.begin();
        let complete = self.filter(rows, slots).is_some();
        if !complete { self.failure.get_or_insert("capacity"); }
        self.meter.finish_filter(started, complete.then_some(rows.len()));
        self.finish(n);
        complete
    }

    /// Enumerate only demands present in the current bag. Commit answers
    /// in proof order. Replay the immutable bag in its original order.
    fn group(&mut self, rows: &[Row], (a,b): (usize,usize), mut index: Option<&mut replay::Replay>) -> Option<()> {
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            let pair = (row[a], row[b]);
            let id = self.verdicts.register(pair, &mut self.space, &mut self.meter)?;
            if let Some(tape) = &mut index { tape.append(id, &mut self.space)? }
        }
        Some(())
    }

    fn indexed(&mut self, rows: &mut Vec<Row>, slots: (usize, usize), layout: Layout) -> Option<()> {
        let started = self.meter.begin();
        if let Layout::Slot(kind) = layout {
            let loan = slot::Loan::group(rows, slots, &mut self.verdicts, &mut self.space, &mut self.meter, kind)?;
            self.meter.indexed(started, 0);
            let result = loan.finish(&mut self.searches, self.mode, &mut self.meter, &mut self.space);
            return self.accept_schedule(result)
        }
        let mut index = replay::Replay::new(rows.len(), layout, &mut self.space)?;
        self.group(rows, slots, Some(&mut index))?;
        self.meter.indexed(started, index.bytes());
        self.schedule()?;
        let started = self.meter.begin();
        let accept = self.verdicts.accepted(&mut self.space)?;
        self.meter.replayed(started);
        index.retain(rows, &accept, &self.space);
        Some(())
    }

    pub(super) fn filter(&mut self, rows: &mut Vec<Row>, (a, b): (usize, usize)) -> Option<()> {
        if let Some(layout) = self.cfg.replay {
            return self.indexed(rows, (a,b), layout)
        }
        let n = rows.len().div_ceil(64);
        let mut accept = Vec::new();
        self.space.grow(&mut accept, n)?;
        accept.resize(n, 0u64);
        // Census clocks require the complete first-occurrence order.
        // Leave indexed, factorized and streaming control sets unchanged.
        if self.mode.staged() || self.mode.needs_census() {
            let started = self.meter.begin();
            self.group(rows, (a,b), None)?;
            self.meter.grouped(started);
            self.schedule()?;
            let started = self.meter.begin();
            for (i, row) in rows.iter().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                let id = self.verdicts.find((row[a], row[b]))?;
                if self.verdicts.answer(id)? { accept[i / 64] |= 1 << (i % 64) }
            }
            self.meter.replayed(started);
        } else {
            for (i, row) in rows.iter().enumerate() {
                if self.test(row[a], row[b])? { accept[i / 64] |= 1 << (i % 64) }
            }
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
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actual_columns_and_bag_cardinalities_do_not_depend_on_order() {
        let mut rows: Vec<Row> = [[3, 1], [4, 2], [3, 1], [2, 1], [4, 1]].map(|v| v.map(TermId).to_vec()).into();
        let path = P::Rev(Box::new(P::Plus(Box::new(P::Link(None)))));
        let walk = Walk::from_path(&path, false);
        let classify = |input: &[Row]| columns(Endpoint::Column(0), Endpoint::Column(1), walk.as_ref(), input, false, || {});
        let slots = classify(&rows).unwrap();
        let budget = MemoryBudget::new(220);
        let c = count(&rows, slots, 200, Some(&budget), Some(&mut Meter::default()), || {}).unwrap();
        assert_eq!((c.sources, c.targets, c.pairs), (3, 2, 4));
        assert_eq!(rows[0], rows[2]);
        assert!(count(&rows, slots, 201, Some(&budget), None, || {}).is_none());
        assert_eq!(budget.used(), 0);
        rows.last_mut().unwrap()[1] = UNBOUND;
        assert_eq!(classify(&rows), Err("unbound"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(0), walk.as_ref(), &rows, false, || {}), Err("same"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Term(TermId(9)), walk.as_ref(), &rows, false, || {}), Err("fixed"));
        assert_eq!(columns(Endpoint::Column(0), Endpoint::Column(1), None, &rows, false, || {}), Err("unsupported"));
    }
}
