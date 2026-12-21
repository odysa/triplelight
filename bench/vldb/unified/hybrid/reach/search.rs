//! Each class owns a resumable FIFO cursor. The arrival and queue keys
//! have different types of evidence, even when their numeric IDs coincide.
use super::{
    axis::Endpoint, row::Row, Budget, Failure, Key, Navigator, Order, Schedule, Stats, Support,
    FORWARD, REVERSE,
};
use std::collections::{hash_map::Entry, HashMap, HashSet, VecDeque};

struct Cursor {
    order: Order,
    todo: VecDeque<Key>,
    current: Option<Row>,
    discovered: HashSet<Key>,
    reached: HashSet<Key>,
    literals: HashSet<u64>,
}

impl Cursor {
    fn acquire<'a>(
        by_root: &'a mut HashMap<Key, Self>,
        root: Key,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<&'a mut Self, Failure> {
        match by_root.entry(root) {
            Entry::Occupied(cursor) => Ok(cursor.into_mut()),
            Entry::Vacant(slot) => {
                budget.add(3, stats)?;
                stats.starts[order[0] / 2] += 1;
                Ok(slot.insert(Self {
                    order,
                    todo: VecDeque::from([root]),
                    current: None,
                    discovered: HashSet::from([root]),
                    reached: HashSet::new(),
                    literals: HashSet::new(),
                }))
            }
        }
    }

    fn records(&self) -> usize {
        1 + self.todo.len()
            + self.current.as_ref().map_or(0, Row::records)
            + self.discovered.len()
            + self.reached.len()
            + self.literals.len()
    }

    fn expire(&mut self, key: Key, budget: &mut Budget, stats: &mut Stats) {
        if self.reached.remove(&key) {
            stats.expired_hits += 1;
            budget.used -= 1;
        }
    }

    fn decision(&self, target: Key) -> Option<bool> {
        if self.reached.contains(&target) {
            Some(true)
        } else {
            self.exhausted().then_some(false)
        }
    }

    fn exhausted(&self) -> bool {
        self.current.is_none() && self.todo.is_empty()
    }

    fn advance<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        predicate: u64,
        keep_ids: bool,
        endpoint: Endpoint<'_>,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<Option<u64>, Failure> {
        let row = self.current.get_or_insert_with(|| {
            let root = self.todo.pop_front().expect("live FIFO");
            Row::open(nav, self.order, root, predicate, stats)
        });
        let event = row.step(nav, self.order, budget, stats)?;
        stats.events[self.order[0] / 2] += 1;
        let Some(hit) = event else {
            stats.ends += 1;
            budget.used -= 1;
            self.current = None;
            return Ok(None);
        };
        // Only terminal credit expires. Literal bridge certificates and
        // discovery keys can still prove paths to unrelated future targets.
        if nav.support.trims() && !endpoint.pending(hit.reached) {
            stats.skipped_hits += 1;
        } else if !self.reached.contains(&hit.reached) {
            budget.add(1, stats)?;
            self.reached.insert(hit.reached);
        }
        if keep_ids && !self.literals.contains(&hit.id) {
            budget.add(1, stats)?;
            self.literals.insert(hit.id);
        }
        if (hit.continuation.is_some() || !nav.mode.live_only())
            && !self.discovered.contains(&hit.continuation)
        {
            budget.add(2, stats)?;
            self.discovered.insert(hit.continuation);
            self.todo.push_back(hit.continuation);
        }
        Ok(Some(hit.id))
    }

    fn one_way<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        predicate: u64,
        endpoint: Endpoint<'_>,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        let target = endpoint.key();
        while !self.reached.contains(&target) && !self.exhausted() {
            stats.steps += 1;
            self.advance(nav, predicate, false, endpoint, budget, stats)?;
        }
        Ok(self.reached.contains(&target))
    }
}

fn overlap(a: &HashSet<u64>, b: &HashSet<u64>) -> bool {
    a.intersection(b).next().is_some()
}

pub(super) struct Searches {
    predicate: u64,
    schedule: Schedule,
    forward: HashMap<Key, Cursor>,
    reverse: HashMap<Key, Cursor>,
}

impl Searches {
    pub(super) fn new(predicate: u64, schedule: Schedule) -> Self {
        Self {
            predicate,
            schedule,
            forward: HashMap::new(),
            reverse: HashMap::new(),
        }
    }

    /// The factor order is unique. This cursor cannot be addressed again.
    pub(super) fn retire(&mut self, root: Key, budget: &mut Budget) {
        let map = if self.schedule == Schedule::Reverse {
            &mut self.reverse
        } else {
            &mut self.forward
        };
        if let Some(cursor) = map.remove(&root) {
            budget.used -= cursor.records();
        }
    }

    /// Commit a pivot only after delivering its last event to both searches.
    /// Transfer ownership of the existing hits. There is no copy and no
    /// materialized table of outstanding pairs.
    pub(super) fn finish(
        &mut self,
        policy: Support,
        [source, target]: [Endpoint<'_>; 2],
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Option<HashSet<Key>> {
        let (s, t) = (source.key(), target.key());
        if let Some(cursor) = self.forward.get_mut(&s) {
            cursor.expire(t, budget, stats);
        }
        let column = self.reverse.get_mut(&t)?;
        column.expire(s, budget, stats);
        // Reverse-only uses column-major order and the ordinary retirement
        // at its outer boundary. There is nothing to prepay in that order.
        if self.schedule == Schedule::Reverse {
            return None;
        }
        let remaining = source.remaining();
        let done = column.exhausted();
        if !policy.release(remaining, column.reached.len(), done) {
            return None;
        }
        let cursor = self.reverse.remove(&t).unwrap();
        stats.releases[if remaining == 0 {
            0
        } else if done {
            1
        } else {
            2
        }] += 1;
        budget.used -= cursor.records();
        Some(cursor.reached)
    }

    pub(super) fn positive<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        [source, target]: [Endpoint<'_>; 2],
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        let p = self.predicate;
        let (s, t) = (source.key(), target.key());
        if self.schedule == Schedule::Reverse {
            return Cursor::acquire(&mut self.reverse, t, REVERSE, budget, stats)?
                .one_way(nav, p, source, budget, stats);
        }
        if target.settled() {
            // The scalar already includes this cell. The original scan opens
            // the forward cursor before testing reverse evidence unless deferred.
            if !nav.defer {
                Cursor::acquire(&mut self.forward, s, FORWARD, budget, stats)?;
            }
            return Ok(false);
        }
        if nav.defer && self.schedule != Schedule::Forward {
            if let Some(result) = self.reverse.get(&t).and_then(|r| r.decision(s)) {
                return Ok(result);
            }
        }
        let f = Cursor::acquire(&mut self.forward, s, FORWARD, budget, stats)?;
        if self.schedule == Schedule::Forward {
            return f.one_way(nav, p, target, budget, stats);
        }
        if let Some(result) = f.decision(t) {
            return Ok(result);
        }
        let r = Cursor::acquire(&mut self.reverse, t, REVERSE, budget, stats)?;
        if !nav.defer {
            if let Some(result) = r.decision(s) {
                return Ok(result);
            }
        }
        let meet = self.schedule == Schedule::Meeting;
        if meet && overlap(&f.literals, &r.literals) {
            stats.meetings += 1;
            return Ok(true);
        }
        loop {
            stats.steps += 1;
            let x = f.advance(nav, p, meet, target, budget, stats)?;
            let forward_hit = f.reached.contains(&t);
            if self.schedule == Schedule::Early && (forward_hit || f.exhausted()) {
                return Ok(forward_hit);
            }
            // The competitive argument charges a full pair. Early exit here
            // can starve a reverse cursor shared by every subsequent pivot.
            let y = r.advance(nav, p, meet, source, budget, stats)?;
            if forward_hit || r.reached.contains(&s) {
                return Ok(true);
            }
            if f.exhausted() || r.exhausted() {
                return Ok(false);
            }
            if meet
                && (x.is_some_and(|id| r.literals.contains(&id))
                    || y.is_some_and(|id| f.literals.contains(&id)))
            {
                stats.meetings += 1;
                return Ok(true);
            }
        }
    }
}
