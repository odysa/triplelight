//! Experimental Competitive Reachability Joins. Each distinct demand
//! receives one boolean verdict. Retention is committed only after the
//! whole batch is decided. Failure drops the complete speculation.
mod frames;
mod fan;
pub(super) use fan::Plan as FanPlan;
mod index;
mod labels;
mod masks;
pub(super) use masks::Reuse;
mod protocol;
pub(super) mod rectangle;
mod returns;
mod replay;
mod slot;
mod search;
mod telemetry;

use super::{Ctx, Endpoint, P, Ppe, Row, Snapshot, TermId, UNBOUND, Walk};
use crate::{Interrupt, MemoryBudget};
use index::{Record, Space, Table};
use protocol::{Config, Counts, Layout, Mode, Pair, config};
use search::{Hub, Mark, Searches};
use telemetry::Meter;

pub(super) fn adaptive() -> bool {
    config().is_some_and(|cfg| cfg.mode == Mode::Auto)
}

pub(super) fn skipped(rows: usize, reason: &str) {
    if let Some(cfg) = config() { Meter::default().report((cfg, cfg.mode), None, rows, Counts::default(), reason, 0) }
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

struct Verdict {
    pair: Pair,
    yes: Option<bool>,
}

impl Record for Verdict {
    type Key = Pair;
    fn key(&self) -> Pair { self.pair }
}

/// All policies use a distinct unresolved state. A pending demand can
/// influence which cursor to advance, but it can never justify a proof.
impl Table<Verdict> {
    fn demand(&self, id: u32) -> Pair { self.get(id).pair }

    fn answer(&self, id: u32) -> Option<bool> { self.get(id).yes }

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

    fn commit(&mut self, id: u32, yes: bool) {
        debug_assert!(self.answer(id).is_none());
        self.edit(id).yes = Some(yes);
    }
}

/// The streaming policy can use only committed facts from its prefix.
#[derive(Clone, Copy)]
struct Earlier<'a> {
    table: &'a Table<Verdict>,
    before: u32,
}

impl Earlier<'_> {
    fn lookup(self, node: TermId, goal: TermId, reverse: bool) -> Option<bool> {
        let pair = if reverse { (goal, node) } else { (node, goal) };
        let position = self.table.find(pair)?;
        if position < self.before { self.table.answer(position) } else { None }
    }
}

/// One snapshot and closure. A speculative producer can issue demands in
/// any order and replay its witnesses after every distinct test succeeds.
/// A failed test invalidates the batch, never just the selected pair.
pub(crate) struct Crj<'g> {
    cfg: &'g Config,
    mode: Mode,
    walk: Walk,
    searches: Searches<'g>,
    verdicts: Table<Verdict>,
    space: Space<'g>,
    meter: Meter,
    calls: usize,
    failure: Option<&'static str>,
}

impl<'g> Crj<'g> {
    fn new<S: Snapshot + ?Sized>(
        g: &'g S, walk: Walk, cfg: &'g Config, budget: Option<&'g MemoryBudget>,
        input: u64, interrupt: Option<&'g Interrupt>,
    ) -> Option<Self> {
        let mut space = Space::new(budget, input, interrupt)?;
        let searches = Searches::new(g, walk.predicate, walk.reverse, walk.zero, &mut space);
        // The adaptive policy keeps full meeting state for row filters.
        // A global count can specialize this before its first event.
        let mode = if cfg.mode == Mode::Auto { Mode::Meeting } else { cfg.mode };
        Some(Self { cfg, mode, walk, searches, verdicts: Table::new(), space, meter: Meter::new(cfg), calls: 0, failure: None })
    }

    /// Retirement requires exact positive-length arrivals on each side.
    /// An ordinary row plan handles zero-length identities separately.
    fn start_product(&mut self) -> bool {
        if self.calls != 0 || self.walk.zero || self.walk.predicate.is_none() { return false }
        if self.cfg.mode == Mode::Auto { self.mode = Mode::Paired }
        self.mode == Mode::Paired
    }

    fn check(&self) { self.space.check() }

    /// One execution owns the full mask directory and its charge,
    /// from the first center to the last. Bindings stay with the producer.
    pub(super) fn masked_fan(
        &mut self, reuse: Reuse, budget: Option<&MemoryBudget>, normal: bool,
        scan: impl FnOnce(&mut dyn FnMut(TermId, &[TermId]) -> Option<()>) -> Option<()>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<usize> {
        let started = self.meter.begin();
        let mut cache = masks::Masks::new(reuse, budget);
        let mut rows = 0usize;
        let result = scan(&mut |center, group| {
            rows = rows.checked_add(group.len().checked_mul(group.len())?)?;
            masks::Masks::select(cache.as_mut(), group,
                |x, y| if normal { self.test(x, y) } else { self.test(y, x) },
                |x, y| emit(center, x, y))
        });
        self.meter.masked(started, cache.as_ref());
        result.map(|_| rows)
    }

    /// The producer owns a reusable, already charged scan buffer and
    /// all speculative bindings. CRJ owns the demand and replay phases.
    pub(super) fn prefixed_fan(
        &mut self, plan: FanPlan, normal: bool, scratch: &mut Vec<TermId>,
        scan: impl FnOnce(&mut Vec<TermId>, &mut dyn FnMut(TermId, &[TermId]) -> Option<()>) -> Option<()>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<usize> {
        let online = plan == FanPlan::Online;
        if online && self.mode.staged() { return None }
        let started = self.meter.begin();
        let mut bag = fan::Fan::new(plan);
        let orient = |x, y| if normal { (x, y) } else { (y, x) };
        scan(scratch, &mut |center, values| {
            let square = bag.insert(center, values, &mut self.space)?;
            if online {
                square.stream(center, |x, y, known| {
                    let pair = orient(x, y);
                    if known {
                        self.check();
                        self.verdicts.answer(self.verdicts.find(pair)?)
                    } else {
                        self.test(pair.0, pair.1)
                    }
                }, &mut emit)
            } else {
                square.defer(|x, y| self.register(orient(x, y)))
            }
        })?;
        self.meter.grouped(started);
        let (rows, stats) = bag.summary();
        let mut replay = None;
        if !online {
            if self.mode.staged() { self.schedule()? }
            replay = self.meter.begin();
            bag.replay(&self.space, scratch,
                |x, y| self.verdicts.answer(self.verdicts.find(orient(x, y))?), emit)?;
        }
        self.meter.fan(started, replay, stats);
        Some(rows)
    }

    /// A pair is registered exactly once before the staged scheduler.
    /// A streaming policy can decide it at the same point in the scan.
    fn register(&mut self, pair: Pair) -> Option<()> {
        if self.mode.staged() {
            if pair.0 == UNBOUND || pair.1 == UNBOUND { return None }
            if self.calls.is_multiple_of(4096) { self.check() }
            self.calls = self.calls.checked_add(1)?;
            self.verdicts.intern(Verdict { pair, yes: None }, &mut self.space)?;
        } else {
            self.test(pair.0, pair.1)?;
        }
        Some(())
    }

    /// Solve, retain only exceptions to the majority sign, then evaluate
    /// the same fixed input from the beginning. The second pass owns no
    /// cursors, frontiers, DFS scratch, demand directory or prefix nodes.
    pub(super) fn rescan_fan(
        mut self, share: bool, normal: bool,
        mut scan: impl FnMut(&mut dyn FnMut(TermId, &[TermId]) -> Option<()>) -> Option<()>,
        mut emit: impl FnMut(TermId, TermId, TermId),
    ) -> Option<usize> {
        let orient = |x, y| if normal { (x, y) } else { (y, x) };
        let started = self.meter.begin();
        let mut rows = 0usize;
        let mut stats = [0;4];
        let mut solve = || {
            if share {
                let mut bag = fan::Fan::new(FanPlan::Online);
                scan(&mut |center, group| {
                    bag.insert(center, group, &mut self.space)?
                        .defer(|x, y| self.register(orient(x, y)))
                })?;
                (rows, stats) = bag.retire(&mut self.space);
            } else {
                scan(&mut |_, group| {
                    stats[0] += 1;
                    rows = rows.checked_add(group.len().checked_mul(group.len())?)?;
                    for &x in group {
                        for &y in group { self.register(orient(x, y))? }
                    }
                    Some(())
                })?;
            }
            self.meter.grouped(started);
            if self.mode.staged() { self.schedule()? }
            let replay = self.meter.begin();
            let selection = fan::Selection::compile(self.verdicts.len(), |i| {
                let (a,b) = self.verdicts.demand(i);
                Some((orient(a,b), self.verdicts.answer(i)?))
            }, &mut self.space)?;
            Some((selection, replay))
        };
        let Some((selection, replay)) = solve() else {
            self.finish_producer(rows, false);
            return None
        };
        let (sources, targets) = self.searches.counts();
        let counts = Counts { sources, targets, pairs: self.verdicts.len() };
        drop((self.searches, self.verdicts));
        let keep = selection.admit(&mut self.space, self.cfg.trace.is_some());
        let mut visited = 0usize;
        let result = scan(&mut |center, group| {
            visited = visited.checked_add(group.len().checked_mul(group.len())?)?;
            selection.visit(group, &self.space, |x, y| emit(center, x, y));
            Some(())
        }).filter(|_| visited == rows);
        self.space.check();
        self.meter.rescanned(started, replay, stats, keep);
        let reason = if result.is_some() { "eligible" } else { "producer" };
        self.meter.report((self.cfg,self.mode), Some(&self.walk), rows, counts, reason, self.space.peak());
        result.map(|_| rows)
    }


    fn record_product(&self, keys: [&[TermId]; 2], mass: [&[u64]; 2], stats: [u64; 3]) {
        self.meter.factor(self.cfg, keys, mass, stats)
    }

    /// Keep staging and traversal under one charge. The closure gets
    /// immutable staged arrays and cannot publish any partial answer.
    /// Factor logging happens after this interval, on a complete result.
    fn staged<T>(
        &mut self, lengths: [u64; 2], charge: Result<u64, &'static str>, slots: Option<usize>,
        load: impl FnOnce() -> Option<[Vec<TermId>; 2]>,
        run: impl FnOnce(&mut Self, &[TermId], &[TermId]) -> Option<T>,
    ) -> Option<T> {
        let attempt = || {
            self.meter.reserve_factors(&mut self.space, charge?, slots).ok_or("capacity")?;
            let [left, right] = load().filter(|[a,b]| [a.len() as u64, b.len() as u64] == lengths).ok_or("staging")?;
            let started = self.meter.begin();
            let result = run(self, &left, &right);
            self.meter.product_elapsed(started);
            result.ok_or("capacity")
        };
        match attempt() {
            Ok(done) => Some(done),
            Err(reason) => { self.failure.get_or_insert(reason); None }
        }
    }

    /// Exchange probes once before the first strip. A finished row has
    /// no remaining keys in this strip. Its frontier and verdicts can
    /// expire together, while column prefixes live through the strip.
    fn begin_strips(&mut self, transposed: bool, strips: usize, retire: bool) {
        if transposed { self.searches.transpose() }
        self.meter.strip_layout(transposed, strips, retire);
    }

    fn begin_row(&mut self, ordinal: usize) {
        self.check();
        self.meter.begin_row(ordinal);
    }

    fn close_row(&mut self, retired: bool) {
        if self.meter.close_row(self.searches.counts(), self.verdicts.len(), retired) {
            self.searches.recycle(false, &mut self.space);
            self.verdicts.recycle(&mut self.space);
        }
    }

    fn close_strip(&mut self, count: Option<(u64,u64)>) -> Option<()> {
        if count.is_none() { self.close_row(false) }
        let columns = self.searches.counts().1;
        self.searches.recycle(true, &mut self.space);
        self.meter.close_strip(columns, count, &mut self.space)
    }

    pub(crate) fn test(&mut self, source: TermId, target: TermId) -> Option<bool> {
        self.pivot((source, target), None)
    }

    /// For one Cartesian factor only. All pivots in the batch must use
    /// the same exterior predicate, excluding *all* original endpoint IDs.
    /// Keep one mark per root and role, initially None. A label is the
    /// first real discovery outside those IDs. Equal labels prove a walk.
    pub(crate) fn test_hub(
        &mut self, source: TermId, target: TermId, left: &mut Mark, right: &mut Mark,
        outside: impl Fn(TermId) -> bool,
    ) -> Option<bool> {
        self.pivot((source, target), Some(Hub::new(left, right, &outside)))
    }

    fn test_two(&mut self, s: TermId, t: TermId,
        left: &mut labels::Labels, right: &mut labels::Labels, outside: impl Fn(TermId) -> bool,
    ) -> Option<bool> {
        self.pivot((s, t), Some(Hub::Two { left, right, outside: &outside }))
    }

    fn retained(&self) -> bool { self.failure.is_none() && self.mode != Mode::Independent }

    /// Missing roots are pending. None means that no retained evidence
    /// can be consumed (aborted batch or unshared traversal policy).
    pub(crate) fn exhausted(&self, source: TermId, target: TermId) -> Option<(bool, bool)> {
        self.retained().then(|| self.searches.exhausted(source, target))
    }

    /// Unique positive-length discoveries in traversal order. For star,
    /// the producer must check zero-length identities separately.
    pub(crate) fn arrivals(&self, root: TermId, reverse: bool) -> impl Iterator<Item = TermId> {
        self.searches.arrivals(self.retained().then_some(root), reverse, &self.space)
    }

    /// The mark belongs to this batch, root and direction. Each interior
    /// discovery is tested at most once when the mark is retained.
    pub(crate) fn first_outside(
        &self, root: TermId, reverse: bool, mark: &mut Mark, outside: impl Fn(TermId) -> bool,
    ) -> Option<TermId> {
        if !self.retained() { return None }
        self.searches.first_outside(root, reverse, mark, &outside, &self.space)
    }

    fn pivot(&mut self, pair: Pair, hub: Option<Hub<'_>>) -> Option<bool> {
        if self.failure.is_some() { return None }
        let policy = match &hub {
            Some(Hub::Two { .. }) => Mode::Two,
            Some(Hub::First { .. }) => Mode::Hub,
            None if self.cfg.mode == Mode::Auto => self.mode,
            None => self.cfg.mode,
        };
        if self.calls == 0 && self.mode == Mode::Paired { self.mode = policy }
        if policy.staged() || self.mode != policy || pair.0 == UNBOUND || pair.1 == UNBOUND {
            self.failure = Some("policy");
            return None
        }
        if self.calls.is_multiple_of(4096) { self.space.check() }
        self.calls += 1;
        let result = self.decide(pair, hub);
        if result.is_none() { self.failure = Some("capacity") }
        result
    }

    fn decide(&mut self, pair: Pair, hub: Option<Hub<'_>>) -> Option<bool> {
        self.meter.demand(pair);
        let (id, fresh) = self.verdicts.intern(Verdict { pair, yes: None }, &mut self.space)?;
        if fresh {
            let started = self.meter.begin();
            let earlier = self.mode.cites().then_some(Earlier { table: &self.verdicts, before: id });
            let proof = self.searches.resolve(pair, self.mode, hub, earlier, &mut self.meter, &mut self.space);
            self.meter.end(started);
            let proof = proof?;
            self.meter.decide(pair, proof, &mut self.space)?;
            self.verdicts.commit(id, proof.yes());
        }
        self.verdicts.answer(id)
    }

    /// Keep the original input available until a complete proof can commit.
    fn replay(mut self, rows: &mut Vec<Row>, slots: (usize, usize), input: u64) -> bool {
        let n = rows.len();
        let started = self.meter.begin();
        let complete = self.meter.reserve_rows(&mut self.space, input).is_some() && self.filter(rows, slots).is_some();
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

    fn schedule(&mut self) -> Option<()> {
        let started = self.meter.begin();
        let result = self.searches.schedule(&mut self.verdicts, self.mode, &mut self.meter, &mut self.space);
        self.meter.end(started);
        result
    }

    fn indexed(&mut self, rows: &mut Vec<Row>, slots: (usize, usize), layout: Layout) -> Option<()> {
        let started = self.meter.begin();
        if let Layout::Slot(kind) = layout {
            let loan = slot::Loan::group(rows, slots, &mut self.verdicts, &mut self.space, &mut self.meter, kind)?;
            self.meter.indexed(started, 0);
            return loan.finish(&mut self.searches, self.mode, &mut self.meter, &mut self.space)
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

    fn filter(&mut self, rows: &mut Vec<Row>, (a, b): (usize, usize)) -> Option<()> {
        if let Some(layout) = self.cfg.replay {
            return self.indexed(rows, (a,b), layout)
        }
        let n = rows.len().div_ceil(64);
        let mut accept = Vec::new();
        self.space.grow(&mut accept, n)?;
        accept.resize(n, 0u64);
        if self.mode.staged() {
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

    pub(super) fn finish_producer(mut self, rows: usize, complete: bool) {
        if !complete && self.failure.is_none() { self.failure = Some("producer"); }
        self.finish(rows)
    }

    pub(crate) fn finish(mut self, rows: usize) {
        self.space.check();
        let (sources, targets) = self.searches.finish(&mut self.meter);
        let counts = self.meter.strip_counts().unwrap_or_else(|| Counts { sources, targets, pairs: self.verdicts.len() });
        let reason = self.failure.unwrap_or("eligible");
        self.meter.report((self.cfg, self.mode), Some(&self.walk), rows, counts, reason, self.space.peak());
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The caller owns and charges its factorized representation. A
    /// producer must discard any partial output if a test returns None.
    pub(crate) fn crj_pairs(&self, path: &Ppe) -> Option<super::Crj<'_>> {
        let cfg = config()?;
        if matches!(cfg.mode, Mode::Observe | Mode::ObserveOrder) { return None }
        let walk = Walk::from_path(&self.resolve_path(path), false)?;
        if walk.once { return None }
        on_data!(self, |g| Crj::new(g, walk, cfg, self.budget, 0, self.interrupt))
    }

    pub(super) fn try_crj(&self, s: Endpoint, path: &Ppe, p: &P, o: Endpoint, rows: &mut Vec<Row>) -> bool {
        let Some(cfg) = config() else { return false };
        let n = rows.len();
        let walk = Walk::from_path(p, false);
        let report = |reason, counts| Meter::default().report((cfg, cfg.mode), walk.as_ref(), n, counts, reason, 0);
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
        let mut input = (rows.capacity() as u64).saturating_mul(size_of::<Row>() as u64);
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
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
            meter.report((cfg, cfg.mode), Some(w), n, result.unwrap_or_default(), why, space.peak());
            return ok
        }
        if matches!(cfg.mode, Mode::Observe | Mode::ObserveOrder) {
            let mut meter = Meter::default();
            let order = (cfg.mode == Mode::ObserveOrder).then_some(&mut meter);
            let counts = count(rows, slots, input, self.budget, order, || self.check());
            let reason = if counts.is_some() { "eligible" } else { "observe_capacity" };
            meter.report((cfg, cfg.mode), walk.as_ref(), n, counts.unwrap_or_default(), reason, 0);
            return false
        }
        // A declined strip plan must not retry with unlimited root retention.
        if rectangle::strip_slots().is_some() {
            report("strip_only", Counts::default());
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
    mod fences;

    use crate::bgp::sorted_probe_tests::Triples;
    use crate::model::Perm;
    use super::protocol::{Assistance, Contacts, Cycle, Tariff};
    use crate::storage::{Dictionary, StorageError};
    use triplelight_rdf::{Term, TermRef};
    use super::*;

    fn link(reverse: bool, zero: bool) -> Walk {
        Walk { predicate: Some(TermId(8)), reverse, zero, once: false }
    }

    fn options(mode: Mode) -> Config { Config::new(mode) }

    use super::protocol::SlotMode;
    const LAYOUTS: [Option<Layout>; 7] = [None, Some(Layout::Plain), Some(Layout::Suffix),
        Some(Layout::Slot(SlotMode::Direct)), Some(Layout::Slot(SlotMode::Bits)),
        Some(Layout::Slot(SlotMode::Linked)), Some(Layout::Slot(SlotMode::Minority))];

    #[test]
    fn all_three_node_graphs_and_schedulers_match_positive_and_nullable_closures() {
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
                    // Scheduling can expose proofs in a different order from
                    // the row stream. Carry an extra payload through duplicates.
                    let staged = [false, true].into_iter().flat_map(|wide| [
                        Mode::Sink { wide, solo: false }, Mode::Sink { wide, solo: true },
                        Mode::Bid { wide, tariff: Tariff::Events }, Mode::Bid { wide, tariff: Tariff::Items },
                        Mode::Bid { wide, tariff: Tariff::Equal }, Mode::Bid { wide, tariff: Tariff::Four },
                        Mode::Bid { wide, tariff: Tariff::Sixteen },
                        Mode::Cycle { wide, rule: Cycle::Transfer },
                        Mode::Cycle { wide, rule: Cycle::Descent },
                        Mode::Cycle { wide, rule: Cycle::Both },
                        Mode::Cycle { wide, rule: Cycle::Priced },
                        Mode::Cycle { wide, rule: Cycle::Anchor },
                        Mode::Cycle { wide, rule: Cycle::Reserve },
                    ]).chain([Mode::Cover { reverse: false }, Mode::Cover { reverse: true }, Mode::Matched]);
                    for (mode, replay) in staged.flat_map(|m| LAYOUTS.map(|r| (m,r))) {
                        let cfg = Config { replay, ..options(mode) };
                        let budget = MemoryBudget::new(64 << 10);
                        let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, Some(&budget), 0, None).unwrap();
                        let mut rows = Vec::new();
                        let mut filtered = Vec::new();
                        for (n, k) in [0, 1, 3, 5, 2, 2, 8, 6, 4, 7, 0, 5].into_iter().enumerate() {
                            let (i, j) = (k / 3, k % 3);
                            let (x, y) = if inverse { (j, i) } else { (i, j) };
                            let row = vec![TermId(vertices[i]), TermId(vertices[j]), TermId(n as u64)];
                            let incident = edges.iter().any(|e| e[0] == vertices[i] || e[2] == vertices[i]);
                            if reach[x] & (1 << y) != 0 || (zero && i == j && incident) {
                                filtered.push(row.clone());
                            }
                            rows.push(row);
                        }
                        assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
                        assert_eq!(rows, filtered, "{bits} {mode:?} {replay:?} {inverse} {zero}");
                        let (events, rounds, _, _) = batch.meter.work();
                        let (_, _, roles) = batch.meter.components();
                        if matches!(mode, Mode::Cycle { rule: Cycle::Reserve, .. }) {
                            let (anchors, streak) = batch.meter.representative_rounds();
                            assert!(streak <= 3 && events <= (rounds - anchors) * roles);
                        }
                        if let Some(tariff) = mode.tariff() {
                            let (alpha, beta) = tariff.prices();
                            let (dual, credit, discount, _, _) = batch.meter.bids();
                            let (items, _) = batch.meter.purchases();
                            let paid = u128::from(alpha) * u128::from(items) + u128::from(beta) * u128::from(events);
                            assert!(rounds <= events && events <= roles * rounds);
                            assert!(dual <= paid && paid <= credit && credit + discount <= u128::from(roles) * dual);
                            if alpha == 0 || beta == 0 { assert_eq!(paid, credit) }
                        } else if let Mode::Cover { reverse } = mode {
                            assert_eq!(events, rounds);
                            assert_eq!(batch.searches.counts(), if reverse { (0, 3) } else { (3, 0) });
                        } else if mode == Mode::Matched {
                            assert_eq!(events, 2 * rounds);
                        } else {
                            assert!(2 * rounds <= events && events <= roles * rounds);
                        }
                        drop(batch);
                        assert_eq!(budget.used(), 0);
                    }
                    use protocol::Opening::*;
                    let mut schedules = [[[(0,0,0,0); 12]; 2]; 2];
                    let mut purchased = [[(0,0,0); 12]; 2];
                    let mut reference = [[(0,0,0,0); 12]; 2];
                    let mut fixed = reference;
                    for mode in [
                        Mode::Assist(Assistance::Paired), Mode::Assist(Assistance::Meeting),
                        Mode::Assist(Assistance::Half), Mode::Assist(Assistance::Quarter),
                        Mode::Spokes { wide: false, contacts: Contacts::Both },
                        Mode::Spokes { wide: true, contacts: Contacts::Both },
                        Mode::Spokes { wide: false, contacts: Contacts::Axis },
                        Mode::Spokes { wide: true, contacts: Contacts::Axis },
                        Mode::Spokes { wide: false, contacts: Contacts::Cross },
                        Mode::Spokes { wide: true, contacts: Contacts::Cross },
                        Mode::Cited, Mode::WideCited, Mode::Assist(Assistance::Cited),
                        Mode::Frontier, Mode::WideFrontier, Mode::Assist(Assistance::Guarded),
                        Mode::Assist(Assistance::GuardedQuarter), Mode::Assist(Assistance::GuardedSparse),
                        Mode::Paired, Mode::Meeting, Mode::Forward, Mode::Reverse, Mode::Heuristic, Mode::Independent,
                        Mode::Residual { meeting: false, relay: false }, Mode::Residual { meeting: true, relay: false },
                        Mode::Residual { meeting: false, relay: true }, Mode::Residual { meeting: true, relay: true },
                        Mode::Deferred(Forward), Mode::Deferred(Reverse), Mode::Deferred(Degree),
                        Mode::Deferred(Reuse), Mode::Deferred(Direct),
                        Mode::Shared { meeting: false, advance: false },
                        Mode::Shared { meeting: true, advance: false },
                        Mode::Shared { meeting: false, advance: true },
                        Mode::Shared { meeting: true, advance: true },
                        Mode::Weighted { meeting: true, price: protocol::Price::Balanced },
                        Mode::Weighted { meeting: false, price: protocol::Price::Balanced },
                        Mode::Weighted { meeting: true, price: protocol::Price::One },
                        Mode::Weighted { meeting: false, price: protocol::Price::One },
                        Mode::Weighted { meeting: true, price: protocol::Price::Four },
                        Mode::Weighted { meeting: false, price: protocol::Price::Four },
                        Mode::Weighted { meeting: true, price: protocol::Price::Sixteen },
                        Mode::Weighted { meeting: false, price: protocol::Price::Sixteen },
                        Mode::Seal { meeting: false }, Mode::Seal { meeting: true },
                        Mode::Arena { meeting: false, seal: false }, Mode::Arena { meeting: true, seal: false },
                        Mode::Arena { meeting: false, seal: true }, Mode::Arena { meeting: true, seal: true },
                        Mode::Deferred(Fence { reverse: false, degree: false }),
                        Mode::Deferred(Fence { reverse: true, degree: false }),
                        Mode::Deferred(Fence { reverse: false, degree: true }),
                        Mode::Deferred(Fence { reverse: true, degree: true }),
                    ] {
                        let cfg = options(mode);
                        let budget = MemoryBudget::new(64 << 10);
                        let mut batch = Crj::new(&graph, link(inverse, zero), &cfg, Some(&budget), 0, None).unwrap();
                        for (step, k) in [0, 1, 3, 5, 2, 2, 8, 6, 4, 7, 0, 5].into_iter().enumerate() {
                            let (i, j) = (k / 3, k % 3);
                            let (x, y) = if inverse { (j, i) } else { (i, j) };
                            let incident = edges.iter().any(|e| e[0] == vertices[i] || e[2] == vertices[i]);
                            let expected = (reach[x] & (1 << y) != 0) || (zero && i == j && incident);
                            let got = batch.test(TermId(vertices[i]), TermId(vertices[j]));
                            assert_eq!(got, Some(expected), "{bits} {k} {mode:?} {inverse} {zero}");
                            let work = batch.meter.work();
                            match mode {
                                Mode::Paired => reference[0][step] = work,
                                Mode::Meeting => reference[1][step] = work,
                                Mode::Shared { meeting, advance } => {
                                    let (events, rounds, seeks, edges) = work;
                                    let (items, edge_items) = batch.meter.purchases();
                                    assert!(items <= events && edge_items <= edges && seeks <= items);
                                    if advance {
                                        assert_eq!(items, 2 * rounds);
                                        schedules[0][usize::from(meeting)][step] = work;
                                        purchased[usize::from(meeting)][step] = (items, seeks, edge_items);
                                    } else {
                                        let control = reference[usize::from(meeting)][step];
                                        assert_eq!((events, rounds, edges), (control.0, control.1, control.3));
                                    }
                                }
                                Mode::Weighted { price, .. } => {
                                    let (items, _) = batch.meter.purchases();
                                    let (dual, funded) = batch.meter.funding();
                                    let (events, rounds, seeks, _) = work;
                                    assert!(seeks <= items && items <= funded);
                                    assert!(rounds <= events && events <= 2 * rounds);
                                    assert!((price as u128).max(1) * u128::from(funded) + u128::from(events) <= 2 * dual);
                                }
                                Mode::Seal { meeting } => {
                                    schedules[1][usize::from(meeting)][step] = work;
                                    let (items, edge_items) = batch.meter.purchases();
                                    assert_eq!((items, work.2, edge_items), purchased[usize::from(meeting)][step]);
                                    assert_eq!(items, 2 * work.1);
                                }
                                Mode::Arena { meeting, seal } => {
                                    assert_eq!(schedules[usize::from(seal)][usize::from(meeting)][step], work);
                                    let (items, edge_items) = batch.meter.purchases();
                                    assert_eq!((items, work.2, edge_items), purchased[usize::from(meeting)][step]);
                                    assert_eq!(items, 2 * work.1);
                                }
                                Mode::Assist(policy) => {
                                    let (events, rounds, _, _) = work;
                                    assert!(2*rounds <= events);
                                    assert!((events-2*rounds)*u64::from(policy.interval()) <= 2*rounds);
                                }
                                Mode::Residual { .. } | Mode::Frontier | Mode::WideFrontier | Mode::Cited | Mode::WideCited | Mode::Spokes { .. } => {
                                    assert_eq!(work.0, 2 * work.1);
                                }
                                Mode::Deferred(policy) => {
                                    let (events, rounds, seeks, edges) = work;
                                    let control = reference[usize::from(policy != Direct)][step];
                                    let (deferred, repaid) = batch.meter.balance();
                                    assert!(repaid <= deferred);
                                    assert_eq!(events + (deferred - repaid), 2 * rounds);
                                    assert_eq!(rounds, control.1);
                                    assert!(seeks <= control.2 && edges <= control.3);
                                    match policy {
                                        Forward | Reverse => fixed[usize::from(policy == Reverse)][step] = work,
                                        Fence { reverse, degree } => {
                                            let prior = &mut fixed[usize::from(reverse)][step];
                                            assert!(events <= prior.0 && seeks <= prior.2 && edges <= prior.3);
                                            *prior = work;
                                            let ([_, counted], probes, lag) = batch.meter.fences();
                                            if !degree { assert!(counted == 0 && probes == 0 && lag <= 2) }
                                        }
                                        _ => {}
                                    }
                                }
                                _ => {}
                            }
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
    fn balanced_prices_follow_exact_integer_boundaries() {
        let price = protocol::Price::Balanced;
        for n in 1..=1024usize {
            let j = price.current((1, n)) as usize;
            assert_eq!(j as u32, price.current((n, 1)));
            assert!((j-1)*(j-1) < n && n <= j*j);
        }
        assert_eq!(price.current((u32::MAX as usize, 0)), 65536);
    }

    #[test]
    fn consuming_shared_prefixes_before_billing_avoids_quadratic_read_amplification() {
        let n = 40;
        let mut edges = Vec::new();
        for i in 1..=n {
            edges.push([i, 8, n + 1]);
            edges.push([n + 1, 8, n + 1 + i]);
            for source in 3*n+1..=6*n {
                edges.push([source, 8, 7*n+i]);
            }
        }
        let graph = Triples::new(&edges);
        for meeting in [false, true] {
            for (advance, seal) in [(false, false), (true, false), (true, true)] {
                let cfg = options(if seal { Mode::Seal { meeting } } else { Mode::Shared { meeting, advance } });
                let budget = MemoryBudget::new(4 << 20);
                let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
                for i in 1..=n {
                    assert_eq!(batch.test(TermId(i), TermId(7*n+i)), Some(false));
                }
                let (events, rounds, seeks, _) = batch.meter.work();
                let (items, _) = batch.meter.purchases();
                let forward = 4*n + 1;
                assert_eq!(items, seeks);
                if advance {
                    assert_eq!(rounds, forward);
                    assert_eq!(items, 2*forward);
                    if seal {
                        // Each later source stops at the first shared hub.
                        assert_eq!(events, items);
                        // A new goal inside the retained cone still resumes.
                        assert_eq!(batch.test(TermId(n), TermId(2*n+1)), Some(true));
                    }
                } else {
                    assert_eq!(rounds, n*(2*n+3));
                    assert_eq!(events, 2*rounds);
                    assert_eq!(items, forward+rounds);
                }
                drop(batch);
                assert_eq!(budget.used(), 0);
            }
        }
    }

    #[test]
    fn relay_accepts_a_partial_positive_but_keeps_other_pending_exits() {
        // The first pair discovers 4 at root 2. The second uses 1→2→4
        // while 3 is still pending. Reusing a non-hit to rule out 5
        // would be wrong, even after root 2 has been exhausted.
        let graph = Triples::new(&[
            [1,8,2], [1,8,3], [2,8,4], [3,8,5], [6,8,4], [7,8,4],
            [6,8,5], [7,8,5], [6,8,9], [7,8,9], [10,8,9],
        ]);
        let cfg = options(Mode::Residual { meeting: false, relay: true });
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        assert_eq!(batch.test(TermId(2), TermId(4)), Some(true));
        assert_eq!(batch.test(TermId(1), TermId(4)), Some(true));
        assert_eq!(batch.meter.residuals(), (0, 1));
        assert_eq!(batch.test(TermId(2), TermId(9)), Some(false));
        assert_eq!(batch.test(TermId(1), TermId(5)), Some(true));
    }

    // A denied doubling can be retried with 1.5x growth. An unlimited
    // peak minus one byte can therefore still admit the entire search.
    // Follow each strictly lower successful peak to an adjacent pair of
    // budgets with opposite outcomes. This needs no monotonicity assumption.
    fn replay_boundary(
        graph: &Triples, cfg: &Config, inverse: bool, input: &[Row], expected: &[Row], mut peak: u64,
    ) {
        loop {
            let limit = peak - 1;
            let budget = MemoryBudget::new(limit);
            let mut attempt = Crj::new(graph, link(inverse, false), cfg, Some(&budget), 0, None).unwrap();
            let mut rows = input.to_vec();
            let ok = attempt.filter(&mut rows, (0, 1)).is_some();
            let charged = attempt.space.peak();
            assert!(charged <= limit);
            drop(attempt);
            assert_eq!(budget.used(), 0);
            if !ok {
                assert_eq!(rows, input);
                break
            }
            assert!(!matches!(frames::layout(), index::Layout::Hash | index::Layout::Ordered));
            assert_eq!(rows, expected);
            peak = charged;
        }
        for bytes in [1, 64, peak - 1, peak] {
            let budget = MemoryBudget::new(bytes);
            let attempt = Crj::new(graph, link(inverse, false), cfg, Some(&budget), 0, None).unwrap();
            let mut rows = input.to_vec();
            let success = attempt.replay(&mut rows, (0, 1), 0);
            assert_eq!(success, bytes == peak);
            assert_eq!(rows, if success { expected } else { input });
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn matching_controls_release_planning_memory_and_rollback_partial_traversals() {
        let graph = Triples::new(&[[1,8,2],[2,8,3],[3,8,1],[4,8,5]]);
        let input: Vec<_> = [(1,2),(1,3),(1,4),(5,3),(4,3),(1,2)].into_iter()
            .map(|(s,t)| vec![TermId(s),TermId(t)]).collect();
        let expected = [&input[0], &input[1], &input[5]].map(Clone::clone);
        let modes = [Mode::Cover { reverse: false }, Mode::Cover { reverse: true }, Mode::Matched];
        for (mode, replay) in modes.into_iter().flat_map(|m| LAYOUTS.map(|r| (m, r))) {
            let cfg = Config { replay, ..options(mode) };
            let mut rows = input.clone();
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, expected);
            if mode != Mode::Matched { assert_eq!(batch.searches.counts(), (1, 1)) }
            let peak = batch.space.peak();
            for bytes in [1, peak / 2, peak - 1, peak] {
                let budget = MemoryBudget::new(bytes);
                let mut rows = input.clone();
                let attempt = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
                let complete = attempt.replay(&mut rows, (0,1), 0);
                assert_eq!(complete, bytes == peak);
                assert_eq!(rows, if complete { &expected[..] } else { &input[..] });
                assert_eq!(budget.used(), 0);
            }
            let mut missing = link(false, true);
            missing.predicate = None;
            let mut batch = Crj::new(&graph, missing, &cfg, None, 0, None).unwrap();
            let mut rows = vec![vec![TermId(1); 2], vec![TermId(9); 2], input[0].clone()];
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, [vec![TermId(1); 2]]);
            assert_eq!(batch.searches.counts(), (0, 0));
            assert_eq!(batch.meter.work().0, 0);
            let mut stream = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            assert_eq!(stream.test(TermId(1), TermId(2)), None);
            assert_eq!(stream.failure, Some("policy"));
        }
    }

    #[test]
    fn sink_cycle_steps_a_shared_role_once_per_round_or_rolls_back() {
        // The three sources form a cycle. Only source 11 has a final
        // edge to the shared target, after two unrelated discoveries.
        let mut edges: Vec<_> = (1..=9).map(|v| [v,8,16]).collect();
        edges.extend([[10,8,11],[10,8,13],[10,8,17], [11,8,12],[11,8,14],[11,8,16],
            [12,8,10],[12,8,15],[12,8,17]]);
        let graph = Triples::new(&edges);
        let plans = [(false,false),(true,false),(false,true),(true,true)];
        for (mode, replay) in plans.into_iter().flat_map(|(wide, solo)| {
            LAYOUTS.map(|r| (Mode::Sink { wide, solo }, r))
        }) {
            let cfg = Config { replay, ..options(mode) };
            let input: Vec<_> = [10,11,12,11].map(|v| vec![TermId(v), TermId(16)]).into();
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            let mut rows = input.clone();
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert_eq!(rows, input);
            assert_eq!(batch.meter.components(), (2, 3, 4));
            assert_eq!(batch.meter.work(), (14, 5, 14, 14));
            replay_boundary(&graph, &cfg, false, &input, &rows, batch.space.peak());
        }
    }

    #[test]
    fn a_fixed_representative_misses_a_cheap_exit_at_the_other_member() {
        for m in [4, 64, 1024] {
            let (s,q,t) = (m+1,m+2,m+3);
            let mut edges = vec![[s,8,q],[q,8,s],[q,8,t]];
            edges.extend((1..=m).flat_map(|i| [[i,8,t],[s,8,t+i]]));
            let graph = Triples::new(&edges);
            for rule in [Cycle::Both, Cycle::Reserve, Cycle::Anchor] {
                let cfg = options(Mode::Cycle { wide: false, rule });
                let input = vec![vec![TermId(s),TermId(t)],vec![TermId(q),TermId(t)]];
                let mut rows = input.clone();
                let mut batch = Crj::new(&graph, link(false,false), &cfg, None, 0, None).unwrap();
                assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
                assert_eq!(rows, input);
                let (events, rounds, _, _) = batch.meter.work();
                let (anchors, streak) = batch.meter.representative_rounds();
                if rule == Cycle::Anchor {
                    assert_eq!((events, anchors), (2*(m+1),m-1));
                } else {
                    assert_eq!((events, rounds, anchors, streak), (7,3,0,0));
                }
            }
        }
    }

    #[test]
    fn conditional_cuts_need_a_closed_witness_from_every_member() {
        for direct in [false, true] {
            let mut edges = vec![[1,8,2],[2,8,1]];
            if direct { edges.push([2,8,39]) }
            edges.extend((5..=38).map(|v| [v,8,39]));
            let graph = Triples::new(&edges);
            for rule in [Cycle::Transfer, Cycle::Descent, Cycle::Both, Cycle::Priced, Cycle::Anchor, Cycle::Reserve] {
                for wide in [false, true] {
                    for inverse in [false, true] {
                        let cfg = options(Mode::Cycle { wide, rule });
                        let input: Vec<_> = [1,2,2,1].map(|s| {
                            let (l, r) = if inverse { (39, s) } else { (s,39) };
                            vec![TermId(l), TermId(r)]
                        }).into();
                        let mut rows = input.clone();
                        let mut batch = Crj::new(&graph, link(inverse, false), &cfg, None, 0, None).unwrap();
                        assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
                        if direct { assert_eq!(rows, input) } else { assert!(rows.is_empty()) }
                        let (unions, [no, yes], groups, closed) = batch.meter.cycles();
                        if direct {
                            assert_eq!((no,groups,closed), (0,0,0));
                        } else if rule == Cycle::Descent {
                            assert_eq!((unions,no,yes,groups,closed), (0,0,0,1,2));
                        } else {
                            assert_eq!((unions,no,yes), (1,1,0));
                            if rule == Cycle::Both { assert_eq!((groups,closed), (1,1)) }
                        }
                        replay_boundary(&graph, &cfg, inverse, &input, &rows, batch.space.peak());
                    }
                }
            }
        }
    }

    #[test]
    fn shared_price_in_a_cyclic_sink_is_charged_once_even_on_zero_cost_rounds() {
        let mut edges = vec![[1,8,2],[2,8,1],[1,8,3],[2,8,3]];
        edges.extend((5..=38).map(|v| [v,8,39]));
        let graph = Triples::new(&edges);
        for (tariff, events, rounds, items, dual, discount, free) in [
            (Tariff::Four, 19, 9, 12, 28, 4, 0),
            (Tariff::Items, 19, 8, 12, 5, 1, 3),
            (Tariff::Events, 22, 8, 15, 8, 0, 0),
        ] {
            let cfg = options(Mode::Bid { wide: false, tariff });
            let input: Vec<_> = [1,2,2,1].map(|s| vec![TermId(s), TermId(39)]).into();
            let mut rows = input.clone();
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert!(rows.is_empty());
            let (n, r, seeks, _) = batch.meter.work();
            let (y, credit, saved, shared, zero) = batch.meter.bids();
            assert_eq!((n, r, seeks, y, saved, zero), (events, rounds, items, dual, discount, free));
            if tariff == Tariff::Four {
                assert_eq!((shared, credit), (2, 70));
                assert_eq!(batch.meter.components(), (7, 2, 3));
            }
            replay_boundary(&graph, &cfg, false, &input, &rows, batch.space.peak());
        }
    }

    #[test]
    fn sink_mutual_negative_dependencies_need_real_exhaustion() {
        let graph = Triples::new(&[[1,8,2],[2,8,1],[3,8,4],[4,8,3]]);
        for (wide, solo) in [(false,false),(true,false),(false,true),(true,true)] {
            let cfg = options(Mode::Sink { wide, solo });
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            let mut rows = vec![vec![TermId(1), TermId(3)], vec![TermId(2), TermId(4)]];
            assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
            assert!(rows.is_empty());
            assert_eq!(batch.meter.components(), (3, 2, 4));
            assert_eq!(batch.meter.work(), (16, 5, 16, 8));
        }
    }

    #[test]
    fn sink_never_consumes_a_missing_predicate_or_partially_streamed_demand() {
        let cfg = options(Mode::Sink { wide: false, solo: false });
        let graph = Triples::new(&[[1,3,2]]);
        let mut walk = link(false, true);
        walk.predicate = None;
        let mut batch = Crj::new(&graph, walk, &cfg, None, 0, None).unwrap();
        let mut rows: Vec<_> = [1,2,3].map(|i| vec![TermId(i),TermId(i)]).into();
        assert_eq!(batch.filter(&mut rows, (0,1)), Some(()));
        assert_eq!(rows, [vec![TermId(1); 2], vec![TermId(2); 2]]);
        assert_eq!(batch.meter.work().0, 0);
        let mut stream = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        assert_eq!(stream.test(TermId(1), TermId(2)), None);
        assert_eq!(stream.failure, Some("policy"));
    }

    #[test]
    fn wider_spokes_can_stop_too_early_to_prepay_later_demands() {
        // Shift the seven-vertex example by one to leave zero unbound.
        let g = Triples::new(&[[1,8,2], [1,8,3], [1,8,6], [3,8,4], [4,8,7], [5,8,7], [6,8,7]]);
        for (wide, expected) in [(false, [2,8,8,8]), (true, [2,6,8,10])] {
            let cfg = options(Mode::Spokes { wide, contacts: Contacts::Both });
            let mut b = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
            let cumulative = [(3,4), (1,7), (1,6), (6,7)].map(|(s,t)| {
                assert_eq!(b.test(TermId(s), TermId(t)), Some(true));
                b.meter.work().0
            });
            assert_eq!(cumulative, expected);
        }
    }

    #[test]
    fn spoke_cuts_do_not_confuse_a_meeting_with_a_nonempty_cycle() {
        let g = Triples::new(&[[1,8,2], [2,8,3]]);
        for wide in [false, true] {
            let cfg = options(Mode::Spokes { wide, contacts: Contacts::Both });
            let mut b = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
            assert_eq!(b.test(TermId(2), TermId(2)), Some(false));
            assert_eq!(b.test(TermId(1), TermId(3)), Some(true));
            assert_eq!(b.meter.rectangles(), [0, 0]);
        }
    }

    #[test]
    fn a_prior_verdict_can_certify_both_seed_postings() {
        for yes in [false, true] {
            let mut edges = vec![[1,8,2], [50,8,100], [3,8,2], [50,8,99]];
            edges.extend((5..=20).map(|v| [2,8,v]));
            edges.extend((25..=40).map(|v| [v,8,50]));
            if yes { edges.push([2,8,50]); }
            let g = Triples::new(&edges);
            for wide in [false, true] {
                let cfg = options(Mode::Spokes { wide, contacts: Contacts::Both });
                let mut b = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
                assert_eq!(b.test(TermId(2), TermId(50)), Some(yes));
                let paid = b.meter.work().0;
                for (s,t) in [(1,100), (3,99)] {
                    assert_eq!(b.test(TermId(s), TermId(t)), Some(yes));
                }
                assert_eq!(b.meter.work().0 - paid, if yes { 4 } else { 8 });
                assert_eq!(b.meter.rectangles(), if yes { [0, 2] } else { [2, 0] });
            }
        }
    }

    #[test]
    fn a_late_direct_neighbor_invalidates_the_negative_rectangle() {
        let mut edges = vec![[1,8,1], [1,8,42], [42,8,50], [50,8,100]];
        edges.extend((2..=5).map(|v| [1,8,v]));
        let g = Triples::new(&edges);
        for wide in [false, true] {
            let cfg = options(Mode::Spokes { wide, contacts: Contacts::Both });
            let mut b = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
            for u in 2..=5 { assert_eq!(b.test(TermId(u), TermId(50)), Some(false)); }
            assert_eq!(b.test(TermId(1), TermId(100)), Some(true));
            assert_eq!(b.meter.rectangles(), [0, 0]);
        }
    }

    #[test]
    fn a_shortcut_can_cite_an_earlier_meeting_in_either_orientation() {
        let mut edges = vec![[1,8,2], [2,8,4], [3,8,1], [4,8,99]];
        edges.extend((10..=30).map(|v| [v,8,99]));
        let g = Triples::new(&edges);
        for inverse in [false, true] {
            let cfg = options(Mode::Cited);
            let mut batch = Crj::new(&g, link(inverse, false), &cfg, None, 0, None).unwrap();
            // First meet inside the graph, then cite that verdict,
            // then cite the citation. No helper reached the far end.
            for start in [2,1,3] {
                let (s,t) = if inverse { (99,start) } else { (start,99) };
                assert_eq!(batch.test(TermId(s), TermId(t)), Some(true));
                assert_eq!(batch.test(TermId(s), TermId(t)), Some(true));
            }
            assert_eq!(batch.meter.residuals(), (0, 2));
            assert_eq!(batch.meter.work().0, 10);
        }
    }

    #[test]
    fn unfinished_verdict_is_invisible_even_after_the_table_rehashes() {
        let graph = Triples::new(&[[1,8,2], [2,8,3]]);
        let cfg = options(Mode::Cited);
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        for target in 3..256 {
            assert_eq!(batch.test(TermId(1), TermId(target)), Some(target == 3));
        }
        let book = Earlier { table: &batch.verdicts, before: 2 };
        assert_eq!(book.lookup(TermId(1), TermId(3), false), Some(true));
        assert_eq!(book.lookup(TermId(4), TermId(1), true), Some(false));
        assert_eq!(book.lookup(TermId(1), TermId(5), false), None);
    }

    #[test]
    fn four_empty_exits_seal_but_a_hidden_fifth_can_reach_the_goal() {
        let mut edges = vec![[1,8,500], [500,8,999]];
        for root in [1, 101] {
            edges.extend((2..=5).map(|v| [root,8,v]));
        }
        edges.extend((7..=95).map(|v| [v,8,999]));
        let g = Triples::new(&edges);
        for mode in [Mode::Frontier, Mode::WideFrontier, Mode::Assist(Assistance::GuardedQuarter)] {
            let cfg = options(mode);
            let mut batch = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
            for v in 2..=5 {
                assert_eq!(batch.test(TermId(v), TermId(999)), Some(false));
            }
            assert_eq!(batch.meter.residuals(), (0, 0));
            assert_eq!(batch.test(TermId(101), TermId(999)), Some(false));
            assert_eq!(batch.meter.residuals(), (1, 0));
            assert_eq!(batch.test(TermId(1), TermId(999)), Some(true));
            assert_eq!(batch.meter.residuals().0, 1);
        }
    }

    #[test]
    fn active_relay_tradeoff_has_simultaneous_finite_tight_examples() {
        // The first inactive round cannot charge an auxiliary event.
        // After that both roles can spend every tick at rate 1/d.
        for k in [1, 2, 9, 64] {
            for policy in [Assistance::Paired, Assistance::Meeting, Assistance::Half, Assistance::Quarter] {
                let d = u64::from(policy.interval());
                let n = d*k;
                let (s, h, t) = (n+1, n+2, 8*n+9);
                let mut edges = vec![[s,8,h], [s,8,t], [h,8,t]];
                edges.extend((1..=n).map(|v| [v,8,t]));
                edges.extend((1..n).map(|v| [s,8,2*n+v+1]));
                edges.extend((1..k).map(|v| [h,8,4*n+v]));
                edges.extend((1..=k).map(|v| [6*n+v,8,1]));
                let graph = Triples::new(&edges);
                let cfg = options(Mode::Assist(policy));
                let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
                assert_eq!(batch.test(TermId(s), TermId(t)), Some(true));
                let (events, rounds, seeks, edges) = batch.meter.work();
                assert_eq!(rounds, n + 1);
                assert_eq!(events, 2*(n+1) + 2*k);
                assert_eq!(events, (2*d+2)*(k+1)-2*d);
                assert_eq!((seeks, edges), (events, events));
            }
        }
    }

    #[test]
    fn an_active_helper_survives_its_queue_position_in_either_demand_order() {
        // The short pivot 2→p stops at u before advancing its outgoing
        // list. A passive relay can miss 2→u→t even when 2 was opened.
        for n in [4, 64, 1024] {
            let (u, t, p) = (n+4, n+5, n+6);
            let mut edges = vec![[1,8,2], [1,8,3], [2,8,u], [u,8,t], [u,8,p]];
            edges.extend((4..n+4).flat_map(|v| [[v,8,t], [3,8,n+v+16]]));
            let g = Triples::new(&edges);
            for pairs in [[(1,t), (2,p)], [(2,p), (1,t)]] {
                let work = |mode| {
                    let cfg = options(mode);
                    let mut batch = Crj::new(&g, link(false, false), &cfg, None, 0, None).unwrap();
                    for (s,t) in pairs {
                        assert_eq!(batch.test(TermId(s), TermId(t)), Some(true));
                    }
                    batch.meter.work().0
                };
                assert_eq!(work(Mode::Residual { meeting: true, relay: true }), 2*n+4);
                for policy in [Assistance::Meeting, Assistance::Half, Assistance::Quarter] {
                    assert!(work(Mode::Assist(policy)) <= 7 * (2+2*u64::from(policy.interval())));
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
    fn a_later_demand_must_collect_a_deferred_failure_before_the_next_round() {
        use protocol::Opening;
        let graph = Triples::new(&[]);
        for first in [Opening::Forward, Opening::Direct, Opening::Reverse, Opening::Reuse, Opening::Degree] {
            let cfg = options(Mode::Deferred(first));
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            for x in 1..=1025 {
                assert_eq!(batch.test(TermId(x), TermId(2000)), Some(false));
                let (events, rounds, _, _) = batch.meter.work();
                assert_eq!(rounds, 1);
                assert_eq!(events, if x == 1 || first == Opening::Reverse { 1 } else { 2 });
            }
        }
    }

    #[test]
    fn a_matching_can_leave_one_deferred_event_per_pivot_across_word_boundaries() {
        use protocol::Opening;
        let graph = Triples::new(&[]);
        for first in [Opening::Forward, Opening::Reverse] {
            let cfg = options(Mode::Deferred(first));
            let budget = MemoryBudget::new(8 << 20);
            let mut batch = Crj::new(&graph, link(false, false), &cfg, Some(&budget), 0, None).unwrap();
            for x in 1..=1025 {
                assert_eq!(batch.test(TermId(x), TermId(2000 + x)), Some(false));
            }
            assert_eq!(batch.meter.balance(), (1025, 0));
            assert_eq!(batch.meter.work(), (1025, 1025, 1025, 0));
            for x in (1..=1025).rev() {
                let (s, t) = if first == Opening::Forward { (4000 + x, 2000 + x) } else { (x, 4000 + x) };
                assert_eq!(batch.test(TermId(s), TermId(t)), Some(false));
            }
            assert_eq!(batch.meter.balance(), (1025, 1025));
            assert_eq!(batch.meter.work(), (2050, 1025, 2050, 0));
            batch.finish(2050);
            assert_eq!(budget.used(), 0);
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
    fn hub_checks_both_retained_prefixes_before_billing_a_new_round() {
        let graph = Triples::new(&[[1, 8, 5], [5, 8, 2]]);
        let cfg = options(Mode::Paired);
        let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
        let (mut left, mut right) = ([None; 2], [None; 2]);
        let outside = |v| v == TermId(5);
        assert_eq!(batch.exhausted(TermId(1), TermId(2)), Some((false, false)));
        for (i, j, expected) in [(0, 1, false), (1, 0, false), (0, 0, true), (0, 0, true)] {
            let s = TermId([1, 3][i]);
            let t = TermId([2, 4][j]);
            assert_eq!(batch.test_hub(s, t, &mut left[i], &mut right[j], outside), Some(expected));
        }
        assert_eq!(batch.meter.work(), (4, 2, 4, 2));
        assert_eq!(batch.exhausted(TermId(3), TermId(4)), Some((true, true)));
        assert_eq!(batch.first_outside(TermId(1), false, &mut left[0], outside), Some(TermId(5)));
        assert_eq!(batch.first_outside(TermId(2), true, &mut right[0], outside), Some(TermId(5)));
        // A policy change aborts this speculation and all its cursors.
        assert_eq!(batch.test(TermId(1), TermId(2)), None);
        assert_eq!(batch.exhausted(TermId(3), TermId(4)), None);
        assert_eq!(batch.arrivals(TermId(1), false).next(), None);
    }

    #[test]
    fn hub_uses_only_the_first_exterior_and_consumes_both_events_of_its_round() {
        let graph = Triples::new(&[[1, 8, 4], [1, 8, 5], [3, 8, 2], [5, 8, 2]]);
        let cfg = options(Mode::Paired);
        let run = |outside: fn(TermId) -> bool| {
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            let (mut left, mut right) = (None, None);
            assert_eq!(batch.test_hub(TermId(1), TermId(2), &mut left, &mut right, outside), Some(true));
            (batch.meter.work(), batch.first_outside(TermId(1), false, &mut left, outside),
                batch.first_outside(TermId(2), true, &mut right, outside))
        };
        // The second discoveries coincide. With different first labels
        // this is a general meeting and must not settle a hub pivot.
        assert_eq!(run(|v| v.0 > 2), ((10, 5, 10, 6), Some(TermId(4)), Some(TermId(3))));
        assert_eq!(run(|v| v.0 > 4), ((4, 2, 4, 4), Some(TermId(5)), Some(TermId(5))));
    }

    #[test]
    fn resumable_arrivals_include_a_real_cycle_and_ignore_the_zero_seed() {
        let graph = Triples::new(&[[1, 8, 2], [1, 8, 3], [2, 8, 1], [2, 8, 4], [3, 8, 4], [4, 8, 3]]);
        for inverse in [false, true] {
            let cfg = options(if inverse { Mode::Reverse } else { Mode::Forward });
            let mut batch = Crj::new(&graph, link(inverse, true), &cfg, None, 0, None).unwrap();
            let root = TermId(1);
            let mut mark = None;
            let inspected = std::cell::Cell::new(0);
            let outside = |v| { inspected.set(inspected.get() + 1); v == TermId(4) };
            for (id, expected) in [(1, 0), (2, 1), (3, 2), (9, 4)] {
                let (s, t) = if inverse { (TermId(id), root) } else { (root, TermId(id)) };
                assert_eq!(batch.test(s, t), Some(id != 9));
                let arrivals: Vec<_> = batch.arrivals(root, inverse).collect();
                assert_eq!(arrivals, [2, 3, 1, 4].map(TermId)[..expected]);
                assert_eq!(batch.first_outside(root, inverse, &mut mark, outside), (id == 9).then_some(TermId(4)));
                assert_eq!(inspected.get(), expected);
                assert_eq!(batch.exhausted(s, t), Some((!inverse && id == 9, inverse && id == 9)));
            }
            // Six edges and one list end per distinct expanded vertex.
            assert_eq!(batch.meter.work(), (10, 10, 10, 6));
        }
    }

    #[test]
    fn all_four_vertex_edge_subsets_agree_on_a_rectangular_hub_pivot() {
        // Source 1, target 2 and two possible first exterior labels.
        // Independent bitset transitive closure includes real cycles.
        let cfg = options(Mode::Paired);
        for bits in 0..65536u32 {
            let mut edges = Vec::new();
            let mut reach = [0u8; 4];
            for (i, row) in reach.iter_mut().enumerate() {
                *row = ((bits >> (4 * i)) & 15) as u8;
                for j in 0..4 {
                    if *row & (1 << j) != 0 { edges.push([i as u64 + 1, 8, j + 1]) }
                }
            }
            for k in 0..4 {
                let next = reach[k];
                for row in &mut reach { if *row & (1 << k) != 0 { *row |= next } }
            }
            let graph = Triples::new(&edges);
            let mut batch = Crj::new(&graph, link(false, false), &cfg, None, 0, None).unwrap();
            let (mut left, mut right) = ([None; 2], [None; 2]);
            for (s, t) in [(0, 1), (1, 0), (0, 0), (1, 1)] {
                let got = batch.test_hub(TermId(s as u64 + 1), TermId(t as u64 + 1),
                    &mut left[s], &mut right[t], |v| v.0 > 2);
                assert_eq!(got, Some(reach[s] & (1 << t) != 0), "{bits} {s} {t}");
            }
            let (events, rounds, _, _) = batch.meter.work();
            assert_eq!(events, 2 * rounds);
        }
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
        assert_eq!(batch.exhausted(TermId(1), TermId(2)), None);
        assert_eq!(batch.arrivals(TermId(1), false).next(), None);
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
