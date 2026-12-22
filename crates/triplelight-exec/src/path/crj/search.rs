//! All searches in one direction share a visited directory. A discovered
//! vertex is also its queue entry. Each root owns a linked subsequence in
//! discovery order, independently of how other searches are interleaved.
mod arena;
mod assist;
mod contact;
pub(super) use contact::{Plan as ContactPlan, Product as Contact, Shore};
mod cover;
mod deferred;
mod postings;
mod spokes;
mod sink;

use super::Earlier;
use super::labels::Labels;
use super::index::{Discoveries, END, Record, Space, Table};
use super::protocol::{Mode, Pair, Proof};
use super::telemetry::Meter;
use crate::{UNBOUND, model::{Perm, TermId}, storage::{Probe, Snapshot}, storage_failure};
use std::num::NonZeroU32;

/// Each mark records the last interior arrival, or None before the
/// first. Never advance past a label, so later pivots recover the same
/// first exterior in constant time. Ordinals remain stable across growth.
pub(super) type Mark = Option<NonZeroU32>;

/// Local to one pivot. If the opener has left its initial posting, scan
/// its retained discoveries once and then inspect only new arrivals.
#[derive(Default)]
struct HighWater {
    through: Mark,
    max: u64,
}

pub(super) enum Hub<'a> {
    First {
        source: &'a mut Mark,
        target: &'a mut Mark,
        outside: &'a dyn Fn(TermId) -> bool,
        left: Option<TermId>,
        right: Option<TermId>,
    },
    Two {
        left: &'a mut Labels,
        right: &'a mut Labels,
        outside: &'a dyn Fn(TermId) -> bool,
    },
}

impl<'a> Hub<'a> {
    pub(super) fn new(source: &'a mut Mark, target: &'a mut Mark, outside: &'a dyn Fn(TermId) -> bool) -> Self {
        Self::First { source, target, outside, left: None, right: None }
    }

    fn advance(&mut self, x: Option<TermId>, y: Option<TermId>) {
        // A direct proof or simultaneous exhaustion may decide the
        // pivot, but these arrivals also belong to later witnesses.
        if let Self::Two { left, right, outside } = self {
            left.observe(x, *outside);
            right.observe(y, *outside);
        }
    }

    fn proves(&mut self, searches: &Searches<'_>, f: u32, r: u32, space: &Space<'_>) -> bool {
        match self {
            Self::Two { left, right, .. } => left.hits(**right),
            Self::First { source, target, outside, left, right } => {
                if left.is_none() { *left = searches.forward.first_outside(f, source, *outside, space) }
                if right.is_none() { *right = searches.reverse.first_outside(r, target, *outside, space) }
                left.is_some() && left == right
            }
        }
    }
}

struct Cursor {
    root: TermId,
    node: TermId,
    last: TermId,
    first: u32,
    next: u32,
    tail: u32,
    len: u32,
    work: u64,
}

impl Cursor {
    fn start(root: TermId) -> Self {
        Self { root, node: root, last: UNBOUND, first: END, next: END, tail: END, len: 0, work: 0 }
    }

    fn done(&self) -> bool { self.node == UNBOUND }
}

impl Record for Cursor {
    type Key = TermId;
    fn key(&self) -> TermId { self.root }
}

struct Arrival {
    origin: u32,
    value: TermId,
    next: u32,
}

impl Record for Arrival {
    type Key = (u32, TermId);
    fn key(&self) -> Self::Key { (self.origin, self.value) }
}

#[derive(Clone, Copy)]
enum Front {
    Missing,
    Stored(Option<TermId>),
}

/// A batch has one scheduling policy. Its optional byte per role
/// records either an exposure count or the frozen seed prefix length.
/// Keeping this separate avoids padding every cursor or arrival.
#[derive(Default)]
struct RootBytes(Vec<u8>);

impl RootBytes {
    fn slot(&mut self, id: u32, space: &mut Space<'_>) -> Option<&mut u8> {
        let n = id as usize + 1;
        if n > self.0.capacity() {
            space.grow(&mut self.0, n.checked_next_power_of_two()?.max(4))?;
        }
        while n > self.0.len() {
            space.check();
            self.0.resize(n.min(self.0.len() + 4096), 0);
        }
        Some(&mut self.0[n - 1])
    }
}

struct Side<'g> {
    probe: Box<dyn Probe + 'g>,
    roots: Table<Cursor>,
    seen: Discoveries<Arrival>,
    metadata: RootBytes,
    arena: arena::Directory,
    postings: Table<postings::Item>,
    credits: Table<postings::Credit>,
    seal: Option<u32>,
}

impl<'g> Side<'g> {
    fn new(probe: Box<dyn Probe + 'g>) -> Self { Self { probe, metadata: RootBytes::default(), roots: Table::new(), seen: Discoveries::new(super::frames::layout()), arena: arena::Directory::new(), postings: Table::new(), credits: Table::new(), seal: None } }

    fn open(&mut self, root: TermId, independent: bool, space: &mut Space<'_>) -> Option<u32> {
        let (id, _) = self.roots.intern(Cursor::start(root), space)?;
        if independent {
            *self.roots.edit(id) = Cursor::start(root);
            self.seen.clear(space);
        }
        Some(id)
    }

    /// Reading a certificate never starts a cursor. A skipped root may
    /// belong to the factor without having consumed any search state.
    fn lookup(&self, root: TermId) -> Option<u32> { self.roots.find(root) }

    fn count(&self) -> usize { self.roots.len() }

    fn finish(&self, meter: &mut Meter) -> usize {
        meter.close_probe(&*self.probe, self.seen.residency());
        self.count()
    }

    fn recycle(&mut self, space: &mut Space<'_>) {
        self.roots.recycle(space);
        self.seen.recycle(space);
    }

    fn exhausted(&self, id: u32) -> bool { self.roots.get(id).done() }

    fn has(&self, root: u32, endpoint: TermId) -> bool {
        self.seen.find((root, endpoint)).is_some()
    }

    fn reached(&self, id: u32, p: TermId, key: TermId, meter: &mut Meter) -> bool {
        meter.posting_member(&*self.probe, p, key, || {
            let c = self.roots.get(id);
            (c.node == c.root).then_some((c.root, c.last))
        }, || self.bracket(id, key), || self.rank(id, key)).unwrap_or_else(|| self.has(id, key))
    }

    /// Only the root posting is sorted. Its minimum, cardinality and
    /// adjacent final two arrivals can certify a point without a search.
    /// Adjacent global ordinals are usable only for the same root.
    fn bracket(&self, id: u32, key: TermId) -> Option<bool> {
        let c = self.roots.get(id);
        debug_assert!(c.node == c.root && key < c.last && c.len > 0);
        let first = self.seen.get(c.first).value;
        if key <= first { return Some(key == first) }
        if c.last.0 - first.0 == u64::from(c.len - 1) { return Some(true) }
        let penultimate = self.seen.get(c.tail - 1);
        (penultimate.origin == id && key >= penultimate.value).then_some(key == penultimate.value)
    }

    /// Use endpoint interpolation only as a prediction on an uninterrupted
    /// root run. Two adjacent records must prove a gap or a match. No
    /// distribution assumption enters the verdict, even for sparse IDs.
    fn rank(&self, id: u32, key: TermId) -> Option<bool> {
        let c = self.roots.get(id);
        if c.tail - c.first != c.len - 1 { return None }
        let first = self.seen.get(c.first).value;
        debug_assert!(c.node == c.root && first < key && key < c.last);
        let num = (key.0 - first.0).checked_mul(u64::from(c.len - 1))?;
        let index = c.first + (num / (c.last.0 - first.0)) as u32;
        let guess = self.seen.get(index).value;
        if key == guess { return Some(true) }
        let adjacent = if key < guess { index - 1 } else { index + 1 };
        let value = self.seen.get(adjacent).value;
        if key == value { return Some(true) }
        ((key < guess) != (key < value)).then_some(false)
    }

    /// One logical event is a returned edge or an end-of-list, including
    /// the end of an empty posting. Maximal TermId implies an end without
    /// a further physical seek. The root itself is never expanded twice.
    fn step(
        &mut self, id: u32, p: TermId, pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let y = self.read(id, p, meter);
        self.deliver(id, y, pair, reverse, meter, space)
    }

    fn read(&mut self, id: u32, p: TermId, meter: &mut Meter) -> Option<TermId> {
        let c = self.roots.get(id);
        debug_assert!(!c.done());
        c.last.0.checked_add(1).and_then(|from| {
            meter.neighbor(&mut *self.probe, &[p, c.node], c.last, TermId(from))
        })
    }

    /// Every delivered posting belongs to this root's own frontier,
    /// whether obtained directly or replayed from a different root.
    fn deliver(
        &mut self, id: u32, y: Option<TermId>, pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        self.deliver_with(id, y, pair, reverse, meter, space, |table, arrival, budget| table.intern(arrival, budget))
    }

    // Keep event delivery and FIFO maintenance identical across
    // directory policies. Only the private contact experiment
    // supplies a different arrival assignment.
    fn deliver_with(
        &mut self, id: u32, y: Option<TermId>, pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>,
        insert: impl FnOnce(&mut Discoveries<Arrival>, Arrival, &mut Space<'_>) -> Option<(u32, bool)>,
    ) -> Option<Option<TermId>> {
        let c = self.roots.edit(id);
        c.work += 1;
        if let Some(value) = y {
            c.last = value;
            meter.event(pair, reverse, c.work, y, false, space)?;
            Self::append_arrival(&mut self.seen, c, id, value, space, insert)?;
        } else {
            c.last = UNBOUND;
            // A return is a valid witness but never a second expansion.
            if c.next != END && self.seen.get(c.next).value == c.root {
                c.next = self.seen.get(c.next).next;
            }
            if c.next == END { c.node = UNBOUND }
            else {
                let next = self.seen.get(c.next);
                c.node = next.value;
                c.next = next.next;
            }
            meter.event(pair, reverse, c.work, None, c.done(), space)?;
        }
        Some(y)
    }

    fn append_arrival(
        seen: &mut Discoveries<Arrival>, c: &mut Cursor, id: u32, value: TermId, space: &mut Space<'_>,
        insert: impl FnOnce(&mut Discoveries<Arrival>, Arrival, &mut Space<'_>) -> Option<(u32, bool)>,
    ) -> Option<()> {
        let (ix, new) = insert(seen, Arrival { origin: id, value, next: END }, space)?;
        // Include a real nonempty return to the root in discovery
        // order. The root seed alone is never an arrival.
        if new {
            if c.first == END { c.first = ix }
            if c.next == END { c.next = ix }
            if c.tail != END { seen.edit(c.tail).next = ix }
            c.tail = ix;
            c.len += 1;
        }
        Some(())
    }

    /// A matched or extra row has paid exactly once before the
    /// exception scan. Only a nonempty first answer needs resuming.
    fn suspend_first(&self, root: TermId) -> Option<TermId> {
        let Some(id) = self.lookup(root) else { return Some(UNBOUND) };
        let c = self.roots.get(id);
        if c.work != 1 { return None }
        if c.done() { return (c.len == 0).then_some(UNBOUND) }
        (c.len == 1 && c.node == root && c.last != UNBOUND).then_some(c.last)
    }

    /// Restore the cursor without purchasing its first edge again. Discovery order and the self-loop rule are the
    /// same as for a normal paid arrival.
    fn resume_first(&mut self, root: TermId, first: TermId, space: &mut Space<'_>) -> Option<()> {
        self.recycle(space);
        let id = self.open(root, false, space)?;
        let c = self.roots.edit(id);
        c.work = 1;
        if first == UNBOUND {
            // The unindexed fallback revisits even paid empty rows.
            // Reconstruct their exhausted cursor with no new read.
            c.node = UNBOUND;
            return Some(());
        }
        c.last = first;
        Self::append_arrival(&mut self.seen, c, id, first, space, |table, arrival, budget| table.intern(arrival, budget))
    }

    fn directory_size(&self) -> u64 {
        self.seen.bytes() + self.roots.bytes()
    }

    fn degree(&mut self, p: TermId, root: TermId, meter: &mut Meter) -> u64 {
        meter.probe(false, || self.probe.count(&[p, root])).unwrap_or_else(|e| storage_failure(e))
    }

    fn arrivals<'a>(
        &'a self, id: Option<u32>, mark: Mark, space: &'a Space<'_>,
    ) -> impl Iterator<Item = (NonZeroU32, TermId)> + 'a {
        let mut i = match (id, mark) {
            (None, _) => END,
            (Some(_), Some(m)) => self.seen.get(m.get() - 1).next,
            (Some(root), None) => self.roots.get(root).first,
        };
        let mut n = 0usize;
        std::iter::from_fn(move || {
            if i == END { return None }
            if n.is_multiple_of(4096) { space.check() }
            n += 1;
            let ix = NonZeroU32::new(i + 1)?;
            let node = self.seen.get(i);
            debug_assert_eq!(Some(node.origin), id);
            i = node.next;
            Some((ix, node.value))
        })
    }

    fn first_outside(&self, id: u32, mark: &mut Mark, outside: &dyn Fn(TermId) -> bool, space: &Space<'_>) -> Option<TermId> {
        for (ix, v) in self.arrivals(Some(id), *mark, space) {
            if outside(v) { return Some(v) }
            *mark = Some(ix);
        }
        None
    }

    /// A fully expanded root defines a closed set of vertices and
    /// postings. Retain only the largest such set by stable root ID.
    fn remember(&mut self, root: u32) {
        let done = self.roots.get(root);
        if done.done() && done.len > 0
            && self.seal.is_none_or(|old| self.roots.get(old).len < done.len)
        {
            self.seal = Some(root);
        }
    }

    /// Known direct answers must be checked first. If the sole pending
    /// vertex belongs to a closed set that excludes the goal, no future
    /// expansion can reach it. Leave this cursor intact for other goals.
    fn excludes(&self, root: u32, goal: TermId) -> bool {
        let pending = self.roots.get(root);
        pending.next == END && !pending.done() && self.closed_against(pending.node, goal)
    }

    fn closed_against(&self, node: TermId, goal: TermId) -> bool {
        let Some(old) = self.seal else { return false };
        let contains = |v| self.roots.get(old).root == v || self.has(old, v);
        contains(node) && !contains(goal)
    }

    /// Compose two *nonempty* paths at a previously opened root.
    /// The pending node of an advanced cursor is a real discovery.
    /// A positive verdict may ignore other pending vertices. A negative
    /// one must exclude every remaining expansion and earlier positives.
    fn residual(&self, id: u32, goal: TermId, relay: bool) -> Option<Proof> {
        let pending = self.roots.get(id);
        if relay && pending.node != pending.root
            && let Some(v) = self.lookup(pending.node)
        {
            if self.has(v, goal) { return Some(Proof::Relay) }
            if pending.next == END && self.exhausted(v) { return Some(Proof::Seal) }
        }
        self.excludes(id, goal).then_some(Proof::Seal)
    }

    /// At a prefix boundary, every still-possible walk must leave
    /// through a queued vertex or the unfinished list. A positive
    /// witness needs only one of these vertices. A negative needs
    /// every exit covered, possibly by different complete searches.
    /// A truncated scan can never certify a miss.
    fn frontier(&self, id: u32, goal: TermId, limit: usize, reverse: bool,
        earlier: Option<Earlier<'_>>, meter: &mut Meter) -> Option<Proof> {
        let cursor = self.roots.get(id);
        debug_assert!(!cursor.done() && !self.has(id, goal));
        let mut node = cursor.node;
        let mut next = cursor.next;
        let mut covered = true;
        for _ in 0..limit {
            let opened = if node == cursor.root { None } else { self.lookup(node) };
            let mut closed = false;
            if let Some(v) = opened {
                if self.has(v, goal) { return Some(Proof::Relay) }
                closed = self.exhausted(v);
            }
            closed |= self.closed_against(node, goal);
            // Every committed demand opened both principals, even for
            // zero length and absent predicates. Citing policies keep
            // those directories for the entire batch. The existing probe
            // therefore rules out a verdict without a second hash lookup.
            if !closed && opened.is_some() && let Some(prior) = earlier {
                let answer = prior.lookup(node, goal, reverse);
                meter.citation(answer);
                match answer {
                    Some(true) => return Some(Proof::Relay),
                    Some(false) => closed = true,
                    None => (),
                }
            }
            covered &= closed;
            // A nonempty return to the principal is a discovery but
            // will never be expanded again.
            if next != END && self.seen.get(next).value == cursor.root {
                next = self.seen.get(next).next;
            }
            if next == END { return covered.then_some(Proof::Seal) }
            let entry = self.seen.get(next);
            node = entry.value;
            next = entry.next;
        }
        None
    }

    /// Compare progress without exposing either cursor to the scheduler.
    fn further(&self, id: u32, other: &Self, there: u32) -> bool {
        self.roots.get(id).work > other.roots.get(there).work
    }

    /// On the initial posting only, every next neighbor is strictly above
    /// last. Rule out both a direct hit and a meeting with the opener.
    /// Return the paid rank and whether an immediate end cannot exhaust.
    fn fence(
        &self, id: u32, opener: &Self, there: u32, high: &mut HighWater, space: &Space<'_>,
    ) -> Option<(u64, bool)> {
        let c = self.roots.get(id);
        if c.node != c.root || c.last == UNBOUND { return None }
        let other = opener.roots.get(there);
        if other.root > c.last || other.last > c.last { return None }
        if other.node != other.root {
            if high.max > c.last.0 { return None }
            for (ix, v) in opener.arrivals(Some(there), high.through, space) {
                high.through = Some(ix);
                high.max = high.max.max(v.0);
                if v > c.last { return None }
            }
        }
        // While still expanding the root, every distinct non-root
        // discovery awaits expansion. A self-loop alone is insufficient.
        Some((c.work, c.len > 1 || c.last != c.root))
    }

    fn intersects(&self, id: u32, other: &Self, there: u32, space: &Space<'_>) -> bool {
        if self.roots.get(id).len > other.roots.get(there).len {
            return other.intersects(there, self, id, space)
        }
        self.arrivals(Some(id), None, space).any(|(_, v)| other.has(there, v))
    }
}

pub(super) struct Searches<'g> {
    p: Option<TermId>,
    debts: deferred::Ledger,
    forward: Side<'g>,
    reverse: Side<'g>,
    domain: Option<(Box<dyn Probe + 'g>, Box<dyn Probe + 'g>)>,
}

impl<'g> Searches<'g> {
    pub(super) fn new<S: Snapshot + ?Sized>(g: &'g S, p: Option<TermId>, inverse: bool, zero: bool, space: &mut Space<'_>) -> Self {
        let (f, r) = if inverse { (Perm::Pos, Perm::Pso) } else { (Perm::Pso, Perm::Pos) };
        let mut side = |order| {
            let probe = if let Some(access) = super::frames::compressed() {
                g.frame_probe(order, access, &mut |bytes| space.input(bytes as u64).is_some())
            } else {
                g.probe(order)
            };
            Side::new(probe)
        };
        Self {
            debts: deferred::Ledger::default(),
            p, forward: side(f), reverse: side(r),
            domain: zero.then(|| (g.probe(Perm::Spo), g.probe(Perm::Osp))),
        }
    }

    pub(super) fn finish(&self, meter: &mut Meter) -> (usize, usize) {
        (self.forward.finish(meter), self.reverse.finish(meter))
    }

    pub(super) fn counts(&self) -> (usize, usize) { (self.forward.count(), self.reverse.count()) }

    /// A transposed product tests the opposite walk on swapped endpoints.
    /// Transfer the actual probes before any root has been opened.
    pub(super) fn transpose(&mut self) {
        debug_assert_eq!(self.counts(), (0, 0));
        std::mem::swap(&mut self.forward, &mut self.reverse);
    }

    pub(super) fn recycle(&mut self, reverse: bool, space: &mut Space<'_>) {
        self.side_mut(reverse).recycle(space)
    }

    fn side(&self, reverse: bool) -> &Side<'g> {
        if reverse { &self.reverse } else { &self.forward }
    }

    fn side_mut(&mut self, reverse: bool) -> &mut Side<'g> {
        if reverse { &mut self.reverse } else { &mut self.forward }
    }

    pub(super) fn exhausted(&self, s: TermId, t: TermId) -> (bool, bool) {
        let done = |side: &Side<'_>, root| side.lookup(root).is_some_and(|i| side.exhausted(i));
        (done(&self.forward, s), done(&self.reverse, t))
    }

    pub(super) fn arrivals<'a>(
        &'a self, root: Option<TermId>, reverse: bool, space: &'a Space<'_>,
    ) -> impl Iterator<Item = TermId> + 'a {
        let side = self.side(reverse);
        side.arrivals(root.and_then(|v| side.lookup(v)), None, space).map(|(_, v)| v)
    }

    pub(super) fn first_outside(
        &self, root: TermId, reverse: bool, mark: &mut Mark, outside: &dyn Fn(TermId) -> bool, space: &Space<'_>,
    ) -> Option<TermId> {
        let side = self.side(reverse);
        side.first_outside(side.lookup(root)?, mark, outside, space)
    }

    fn known(&self, pair: Pair, (f, r): (u32, u32), changed: Option<[Option<TermId>; 2]>, hub: &mut Option<Hub<'_>>, space: &Space<'_>) -> Option<Proof> {
        if let Some([x, y]) = changed {
            if x == Some(pair.1) { return Some(Proof::Forward) }
            if y == Some(pair.0) { return Some(Proof::Reverse) }
        } else {
            if self.forward.has(f, pair.1) { return Some(Proof::Forward) }
            if self.reverse.has(r, pair.0) { return Some(Proof::Reverse) }
        }
        // Equal immutable exterior labels are more restrictive
        // than arbitrary meetings. Test them even on a warm pivot.
        if hub.as_mut().is_some_and(|h| h.proves(self, f, r, space)) { return Some(Proof::Hub) }
        if self.forward.exhausted(f) || self.reverse.exhausted(r) { return Some(Proof::Exhaust) }
        None
    }

    fn trivial(&mut self, (s, t): Pair, meter: &mut Meter) -> Option<Proof> {
        if s == t && let Some((out, incoming)) = &mut self.domain {
            let mut incident = |probe: &mut dyn Probe| {
                meter.probe(false, || probe.count(&[s])).unwrap_or_else(|e| storage_failure(e)) > 0
            };
            return Some(Proof::Zero(incident(&mut **out) || incident(&mut **incoming)))
        }
        self.p.is_none().then_some(Proof::Zero(false))
    }

    pub(super) fn schedule(
        &mut self, table: &mut Table<super::Verdict>, mode: Mode, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<()> {
        match mode {
            Mode::Cover { .. } | Mode::Matched => self.schedule_matching(table, mode, meter, space),
            _ => self.schedule_sink(table, mode, meter, space),
        }
    }

    pub(super) fn resolve(
        &mut self, pair: Pair, mode: Mode, mut hub: Option<Hub<'_>>, earlier: Option<Earlier<'_>>, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        let (s, t) = pair;
        let f = self.forward.open(s, mode == Mode::Independent, space)?;
        let r = self.reverse.open(t, mode == Mode::Independent, space)?;
        if let Some(proof) = self.trivial(pair, meter) { return Some(proof) }
        let p = self.p?;
        if let Some(proof) = self.known(pair, (f, r), None, &mut hub, space) { return Some(proof) }
        if let Mode::Spokes { wide, contacts } = mode {
            if self.forward.intersects(f, &self.reverse, r, space) { return Some(Proof::Meet) }
            let plan = spokes::Plan::new(pair, p, (f, r), wide, contacts);
            return match self.survey(plan, &mut earlier?, true, meter, space)? {
                spokes::Outcome::Proven(proof) => Some(proof),
                _ => None,
            };
        }
        if let Mode::Assist(policy) = mode {
            return self.assisted(pair, p, (f, r), (policy, earlier), meter, space);
        }
        if mode.posts() {
            return self.shared(pair, p, (f, r), mode, meter, space);
        }
        if let Mode::Deferred(opening) = mode {
            let pivot = deferred::Pivot::new(pair, p, (f, r), opening);
            return self.debts.resolve(pivot, [&mut self.forward, &mut self.reverse], meter, space);
        }
        // The initial intersection accounts for all progress made on
        // other demands. Later rounds need check only newly seen vertices.
        let meeting = mode.frontier().is_some() || matches!(mode, Mode::Meeting | Mode::Residual { meeting: true, .. });
        if meeting && self.forward.intersects(f, &self.reverse, r, space) {
            return Some(Proof::Meet)
        }
        let directions = match mode {
            Mode::Forward => (true, false),
            Mode::Reverse => (false, true),
            Mode::Heuristic => {
                let first = self.forward.degree(p, s, meter) <= self.reverse.degree(p, t, meter);
                (first, !first)
            }
            _ => (true, true),
        };
        let mut boundary = [true, true];
        loop {
            // A new pending vertex appears only at a list boundary.
            // A new pivot can instead change the goal of a paused list.
            if let Some(limit) = mode.frontier() {
                if boundary[0] && let Some(proof) = self.forward.frontier(f, t, limit, false, earlier, meter) {
                    return Some(proof);
                }
                if boundary[1] && let Some(proof) = self.reverse.frontier(r, s, limit, true, earlier, meter) {
                    return Some(proof);
                }
            } else if let Mode::Residual { relay, .. } = mode {
                if boundary[0] && let Some(answer) = self.forward.residual(f, t, relay) {
                    return Some(answer);
                }
                if boundary[1] && let Some(answer) = self.reverse.residual(r, s, relay) {
                    return Some(answer);
                }
            }
            meter.round(space);
            let mut x = None;
            let mut y = None;
            // Both steps of a paired round are mandatory, even when the
            // first one settles this pair by discovery or exhaustion.
            if directions.0 { x = self.forward.step(f, p, pair, false, meter, space)? }
            if directions.1 { y = self.reverse.step(r, p, pair, true, meter, space)? }
            if mode.frontier().is_some() || matches!(mode, Mode::Residual { .. }) {
                boundary = [x.is_none(), y.is_none()];
                if boundary[0] { self.forward.remember(f) }
                if boundary[1] { self.reverse.remember(r) }
            }
            if let Some(h) = &mut hub { h.advance(x,y) }
            if let Some(proof) = self.known(pair, (f, r), meter.direct([x, y]), &mut hub, space) { return Some(proof) }
            if meeting && (x.is_some_and(|v| self.reverse.reached(r, p, v, meter))
                || y.is_some_and(|v| self.forward.reached(f, p, v, meter)))
            {
                return Some(Proof::Meet)
            }
        }
    }
}

#[cfg(test)]
mod frontier_tests;
