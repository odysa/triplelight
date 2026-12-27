//! Each class owns a resumable FIFO cursor. The arrival and queue keys
//! have different types of evidence, even when their numeric IDs coincide.
use super::{
    axis::Endpoint,
    direct::{Direct, Evidence, Lifetime},
    row::Row,
    witness::{Discovery, Witness},
    Budget, Failure, Key, Navigator, Order, Schedule, Stats, Support, FORWARD, REVERSE,
};
use std::collections::{hash_map::Entry, HashMap, VecDeque};

mod space;
pub use space::Residency;

impl Stats {
    // Called after acquiring a register, changing a table or retiring
    // the corresponding cursor. No cursor can grow between these cuts.
    fn swap_payload(&mut self, old: [usize; 4], new: [usize; 4]) {
        let tables = self.tables.replace(old, new);
        self.selection.observe(tables);
        if self.residency.enabled() {
            self.residency.observe(
                self.selection.occupied + tables[0],
                self.selection.capacity + tables[1],
            );
        }
    }
}

struct Body<P> {
    todo: VecDeque<Key>,
    current: Option<Row<P>>,
    discovered: Discovery,
}

impl<P: super::row::Pause> Body<P> {
    fn records(&self) -> usize {
        self.todo.len() + self.current.as_ref().map_or(0, Row::records) + self.discovered.records()
    }

    fn exhausted(&self) -> bool {
        self.current.is_none() && self.todo.is_empty()
    }
}

/// The positive mask survives closure. Until closure the directed cursor
/// holds all state needed to resume the current list and discover more rows.
struct Cursor<D: Evidence, const BACK: bool> {
    flight: <D::Retention as Lifetime>::Slot<Body<D::State>>,
    reached: D,
}

impl<D: Evidence, const BACK: bool> Cursor<D, BACK> {
    const ORDER: Order = if BACK { REVERSE } else { FORWARD };

    fn acquire<'a, const J: bool>(
        by_root: &'a mut HashMap<Key, Self>,
        root: Endpoint<'_>,
        schedule: Schedule,
        nav: &Navigator<J>,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<&'a mut Self, Failure> {
        match by_root.entry(root.key()) {
            Entry::Occupied(cursor) => Ok(cursor.into_mut()),
            Entry::Vacant(slot) => {
                let outer = BACK == (schedule == Schedule::Reverse);
                let meet = schedule == Schedule::Meeting;
                let unit_classes = J || nav.mode == super::Projection::Raw;
                let discovered = Discovery::open(
                    root.key(),
                    meet.then_some(if nav.mode.indexed() {
                        super::Reuse::Minimum
                    } else {
                        nav.reuse
                    }),
                    unit_classes,
                    budget,
                    stats,
                )?;
                stats.starts[usize::from(BACK)] += 1;
                let reached = D::open(nav, meet, outer.then(|| root.epoch()), stats);
                if stats.residency.enabled() {
                    stats.residency.open::<(Key, Self), Body<D::State>>(
                        usize::from(BACK),
                        D::Retention::DETACH,
                    );
                }
                stats.swap_payload([0; 4], reached.bytes(&discovered));
                Ok(slot.insert(Self {
                    flight: D::Retention::start(Body {
                        todo: VecDeque::from([root.key()]),
                        current: None,
                        discovered,
                    }),
                    reached,
                }))
            }
        }
    }

    fn body(&self) -> Option<&Body<D::State>> {
        D::Retention::read(&self.flight)
    }

    fn discovery(&self) -> &Discovery {
        &self
            .body()
            .expect("a meeting requires two open traversals")
            .discovered
    }

    fn release(&self, budget: &mut Budget, stats: &mut Stats) {
        if stats.residency.enabled() {
            stats.residency.retire(self.body().is_some());
        }
        self.reached.release(stats);
        budget.used -= 1 + self.reached.slots();
        if let Some(body) = self.body() {
            body.discovered.release(stats);
            budget.used -= body.records();
            stats.swap_payload(self.reached.bytes(&body.discovered), [0; 4]);
        }
    }

    fn arrived(&self, target: Endpoint<'_>, stats: &mut Stats) -> bool {
        let Some(body) = self.body() else {
            return self.reached.closed(target);
        };
        self.reached.has(
            target,
            &body.discovered,
            body.current.as_ref().and_then(Row::cut),
            stats,
        )
    }

    fn decision(&self, target: Endpoint<'_>, stats: &mut Stats) -> Option<bool> {
        if self.arrived(target, stats) {
            Some(true)
        } else {
            self.exhausted().then_some(false)
        }
    }

    fn exhausted(&self) -> bool {
        self.body().is_none_or(Body::exhausted)
    }

    fn advance<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        predicate: u64,
        keep_ids: bool,
        endpoint: Endpoint<'_>,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Option<Witness>, Failure> {
        let body = D::Retention::live(&mut self.flight);
        let before = self.reached.bytes(&body.discovered);
        if body.current.is_none() {
            let origin = body.todo.pop_front().expect("live FIFO");
            if let Some(extra) = self.reached.frontier() {
                extra.seed(nav, Self::ORDER, origin, predicate, budget, stats)?;
            }
            body.current = Some(Row::open(nav, Self::ORDER, origin, predicate, stats));
        }
        let row = body.current.as_mut().expect("active list");
        let (event, expand) = match nav.mode {
            super::Projection::First => (
                row.record(nav, Self::ORDER, budget, stats, &body.discovered, |head| {
                    self.reached.arrived(head)
                })?,
                true,
            ),
            super::Projection::Cover => row.cover(
                nav,
                (Self::ORDER, predicate),
                budget,
                stats,
                &body.discovered,
                &mut self.reached,
            )?,
            _ => (row.step(nav, Self::ORDER, budget, stats)?, true),
        };
        stats.events[usize::from(BACK)] += 1;
        let Some(hit) = event else {
            self.reached.end();
            if nav.mode == super::Projection::Cover {
                stats.swap_payload(before, self.reached.bytes(&body.discovered));
            }
            stats.ends += 1;
            budget.used -= 1;
            body.current = None;
            // The final End has been paid. The mask now decides every
            // opposite class. A sealed cursor never participates in a
            // meeting, but the other side still owes its paired step.
            if D::Retention::DETACH && body.todo.is_empty() {
                let records = body.discovered.records();
                body.discovered.release(stats);
                budget.used -= records;
                stats
                    .residency
                    .exhaust(Some((records, self.reached.bytes(&body.discovered))));
                stats.swap_payload(self.reached.bytes(&body.discovered), [0; 4]);
                D::Retention::close(&mut self.flight);
            } else if body.todo.is_empty() && stats.residency.enabled() {
                stats.residency.exhaust(None);
            }
            return Ok(None);
        };
        // Only terminal credit expires. Literal bridge certificates and
        // discovery keys can still prove paths to unrelated future targets.
        if nav.support.trims() && !endpoint.pending(hit.reached) {
            stats.skipped_hits += 1;
        } else {
            self.reached
                .register(&hit, endpoint, &body.discovered, budget, stats)?;
        }
        let delivery =
            body.discovered
                .arrive(&hit, !nav.mode.live_only(), keep_ids, expand, budget, stats);
        stats.swap_payload(before, self.reached.bytes(&body.discovered));
        let (enqueue, update) = delivery?;
        if enqueue {
            body.todo.push_back(hit.continuation);
        }
        Ok(update)
    }

    fn one_way<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        predicate: u64,
        endpoint: Endpoint<'_>,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        while !self.arrived(endpoint, stats) && !self.exhausted() {
            stats.steps += 1;
            self.advance(nav, predicate, false, endpoint, budget, stats)?;
        }
        Ok(self.arrived(endpoint, stats))
    }
}

impl<const BACK: bool> Cursor<Direct, BACK> {
    fn expire(&mut self, goal: Endpoint<'_>, budget: &mut Budget, stats: &mut Stats) {
        let before = self.reached.bytes(&self.flight.discovered);
        self.reached
            .expire(goal, &self.flight.discovered, budget, stats);
        stats.swap_payload(before, self.reached.bytes(&self.flight.discovered));
    }
}

pub(super) struct Searches<D: Evidence = Direct> {
    predicate: u64,
    schedule: Schedule,
    forward: HashMap<Key, Cursor<D, false>>,
    reverse: HashMap<Key, Cursor<D, true>>,
}

impl<D: Evidence> Searches<D> {
    pub(super) fn new(predicate: u64, schedule: Schedule) -> Self {
        Self {
            predicate,
            schedule,
            forward: HashMap::new(),
            reverse: HashMap::new(),
        }
    }

    /// Once the queue and the active row are empty no suffix pivot
    /// can open or update a reverse cursor under a forward-first schedule.
    pub(super) fn closed_row(&self, key: Key) -> Option<&D> {
        self.forward
            .get(&key)
            .filter(|f| f.exhausted())
            .map(|f| &f.reached)
    }

    /// Call only on the last occurrence of the selected root.
    pub(super) fn retire(&mut self, root: Key, budget: &mut Budget, stats: &mut Stats) {
        if self.schedule == Schedule::Reverse {
            if let Some(cursor) = self.reverse.remove(&root) {
                cursor.release(budget, stats);
            }
        } else if let Some(cursor) = self.forward.remove(&root) {
            cursor.release(budget, stats);
        }
        self.sample(stats);
    }

    fn sample(&self, stats: &mut Stats) {
        if stats.residency.enabled() {
            stats
                .residency
                .sample([self.forward.capacity(), self.reverse.capacity()]);
        }
    }

    pub(super) fn positive<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        endpoints: [Endpoint<'_>; 2],
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        let result = self.pivot(nav, endpoints, budget, stats);
        self.sample(stats);
        result
    }

    fn pivot<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        [source, target]: [Endpoint<'_>; 2],
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        let p = self.predicate;
        let t = target.key();
        if self.schedule == Schedule::Reverse {
            return Cursor::acquire(&mut self.reverse, target, self.schedule, nav, budget, stats)?
                .one_way(nav, p, source, budget, stats);
        }
        if target.settled() {
            // The scalar already includes this cell. The original scan opens
            // the forward cursor before testing reverse evidence unless deferred.
            if !nav.defer {
                Cursor::acquire(&mut self.forward, source, self.schedule, nav, budget, stats)?;
            }
            return Ok(false);
        }
        if nav.defer && self.schedule != Schedule::Forward {
            if let Some(result) = self.reverse.get(&t).and_then(|r| r.decision(source, stats)) {
                return Ok(result);
            }
        }
        let f = Cursor::acquire(&mut self.forward, source, self.schedule, nav, budget, stats)?;
        if self.schedule == Schedule::Forward {
            return f.one_way(nav, p, target, budget, stats);
        }
        if let Some(result) = f.decision(target, stats) {
            return Ok(result);
        }
        let r = Cursor::acquire(&mut self.reverse, target, self.schedule, nav, budget, stats)?;
        if !nav.defer {
            if let Some(result) = r.decision(source, stats) {
                return Ok(result);
            }
        }
        let meet = self.schedule == Schedule::Meeting;
        if meet && f.discovery().overlaps(r.discovery(), stats) {
            stats.meetings += 1;
            return Ok(true);
        }
        loop {
            stats.steps += 1;
            let x = f.advance(nav, p, meet, target, budget, stats)?;
            let forward_hit = f.arrived(target, stats);
            if self.schedule == Schedule::Early && (forward_hit || f.exhausted()) {
                return Ok(forward_hit);
            }
            // The competitive argument charges a full pair. Early exit here
            // can starve a reverse cursor shared by every subsequent pivot.
            let y = r.advance(nav, p, meet, source, budget, stats)?;
            if forward_hit || r.arrived(source, stats) {
                return Ok(true);
            }
            if f.exhausted() || r.exhausted() {
                return Ok(false);
            }
            if meet
                && (x.is_some_and(|id| r.discovery().matches(id, stats))
                    || y.is_some_and(|id| f.discovery().matches(id, stats)))
            {
                stats.meetings += 1;
                return Ok(true);
            }
        }
    }
}

impl Searches<Direct> {
    /// Commit a pivot only after delivering its last event to both searches.
    /// Transfer ownership of the existing hits. There is no copy and no
    /// materialized table of outstanding pairs.
    pub(super) fn finish(
        &mut self,
        policy: Support,
        [source, target]: [Endpoint<'_>; 2],
        budget: &mut Budget,
        stats: &mut Stats,
        credit: impl FnMut(Key) -> Result<(), Failure>,
    ) -> Result<bool, Failure> {
        let (s, t) = (source.key(), target.key());
        if let Some(cursor) = self.forward.get_mut(&s) {
            cursor.expire(target, budget, stats);
        }
        let Some(column) = self.reverse.get_mut(&t) else {
            return Ok(false);
        };
        column.expire(source, budget, stats);
        // Reverse-only uses column-major order and the ordinary retirement
        // at its outer boundary. There is nothing to prepay in that order.
        if self.schedule == Schedule::Reverse {
            return Ok(false);
        }
        let remaining = source.remaining();
        let done = column.exhausted();
        if !policy.release(remaining, column.reached.pending(), done) {
            return Ok(false);
        }
        let cursor = self.reverse.remove(&t).unwrap();
        stats.releases[if remaining == 0 {
            0
        } else if done {
            1
        } else {
            2
        }] += 1;
        cursor
            .reached
            .pay(source, &cursor.flight.discovered, stats, credit)?;
        cursor.release(budget, stats);
        Ok(true)
    }
}

#[cfg(all(test, target_pointer_width = "64"))]
#[test]
fn pause_and_register_layout_in_a_live_frontier() {
    use super::guard::{Borrowed, Horizon, Implicit, Lanes};
    use std::mem::size_of;
    fn sizes<D: Evidence>() -> [usize; 6] {
        assert_eq!(size_of::<Cursor<D, false>>(), size_of::<Cursor<D, true>>());
        [
            size_of::<D>(),
            size_of::<D::State>(),
            size_of::<Row<D::State>>(),
            size_of::<Option<Row<D::State>>>(),
            size_of::<Cursor<D, false>>(),
            size_of::<(Key, Cursor<D, false>)>(),
        ]
    }
    let stored = [
        sizes::<Implicit<u32>>(),
        sizes::<Implicit<u64>>(),
        sizes::<Implicit<Lanes>>(),
    ];
    let shared = [
        sizes::<Implicit<u32, Borrowed>>(),
        sizes::<Implicit<u64, Borrowed>>(),
        sizes::<Implicit<Lanes, Borrowed>>(),
    ];
    let wide = sizes::<Horizon<true>>();
    println!("direct, pause, row, optional row, cursor, map entry");
    println!("stored {stored:?} shared {shared:?} fallback {wide:?}");
    for ((a, b), bytes) in stored.into_iter().zip(shared).zip([8, 16, 32]) {
        assert_eq!((b[0], b[1]), (bytes, 40));
        assert_eq!(a[0], b[0] + 8);
        assert_eq!(a[1], 48);
        for i in 2..=3 {
            assert!(b[i] <= a[i]);
        }
        for i in 4..=5 {
            assert!(b[i] < a[i]);
        }
    }
    assert_eq!((wide[0], wide[1]), (64, 48));
}
