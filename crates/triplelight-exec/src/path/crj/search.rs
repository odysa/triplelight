//! All searches in one direction share a visited directory. A discovered
//! vertex is also its queue entry. Each root owns a linked subsequence in
//! discovery order, independently of how other searches are interleaved.
mod arena;
mod assist;
mod balance;
mod composite;
mod contact;
pub(super) use contact::{Plan as ContactPlan, Product as Contact, Shore};
mod cover;
mod deferred;
mod harmonic;
mod postings;
mod spokes;
mod sink;
mod watermark;

use super::Earlier;
use super::labels::Labels;
use super::index::{Discoveries, END, Record, Space, Table};
use super::protocol::{FRINGE_K, Mode, Pair, Proof, Race};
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

    /// Move to the next posting after a paid end or a certified skip.
    /// A nonempty return to the root is never a second expansion.
    fn advance(&mut self, seen: &Discoveries<Arrival>) {
        self.last = UNBOUND;
        if self.next != END && seen.get(self.next).value == self.root {
            self.next = seen.get(self.next).next;
        }
        if self.next == END {
            self.node = UNBOUND;
        } else {
            let next = seen.get(self.next);
            self.node = next.value;
            self.next = next.next;
        }
    }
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

/// The first successful publication covering a vertex is its permanent
/// witness. It may depend on earlier publications, never on a future one.
struct Certified {
    vertex: TermId,
    owner: TermId,
}

impl Record for Certified {
    type Key = TermId;
    fn key(&self) -> TermId { self.vertex }
}

#[derive(Clone, Copy)]
enum Front {
    Missing,
    Stored(Option<TermId>),
}

/// Provenance stays with the reply through the commit to a private FIFO.
/// Both a cached edge and a cached end are deliveries without a new read.
enum Reply {
    Read(Option<TermId>),
    Cached(Option<TermId>),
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

    /// Only the posting and its predecessor identify the next delivery.
    /// The scheduler receives no access to the mutable frontier.
    fn next_cell(&self, id: u32) -> (TermId, TermId) {
        let c = self.roots.get(id);
        debug_assert!(!c.done());
        (c.node, c.last)
    }

    fn unpaid(&self, id: u32) -> bool { self.roots.get(id).work == 0 }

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
        self.deliver(id, Reply::Read(y), pair, reverse, meter, space)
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
        &mut self, id: u32, reply: Reply, pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        // event counts the delivery even if trace growth or a discovery
        // subsequently fails. Classify the hit at the same boundary.
        let y = match reply {
            Reply::Read(value) => value,
            Reply::Cached(value) => {
                meter.reuse(value.is_some(), space);
                value
            }
        };
        let c = self.roots.edit(id);
        c.work += 1;
        if let Some(value) = y {
            c.last = value;
            meter.event(pair, reverse, c.work, y, false, space)?;
            Self::append_arrival(&mut self.seen, c, id, value, space)?;
        } else {
            c.advance(&self.seen);
            meter.event(pair, reverse, c.work, None, c.done(), space)?;
        }
        Some(y)
    }

    fn append_arrival(seen: &mut Discoveries<Arrival>, c: &mut Cursor, id: u32, value: TermId, space: &mut Space<'_>) -> Option<()> {
        let (ix, new) = seen.intern(Arrival { origin: id, value, next: END }, space)?;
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
        Self::append_arrival(&mut self.seen, c, id, first, space)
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

    /// Only the first *complete*, unpruned negative can witness a
    /// common goal. A failed cycle at the goal says nothing about
    /// reaching that vertex as the endpoint of a nonempty prefix.
    fn certify_first(&mut self, id: u32, goal: TermId, meter: &mut Meter, space: &Space<'_>) {
        if self.seal.is_some() { return }
        let cursor = self.roots.get(id);
        if cursor.root == goal || !cursor.done() || self.has(id, goal) { return }
        space.check();
        self.seal = Some(id);
        meter.certificate();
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

    /// Consult each posting only at its boundary. In a fringe search both
    /// a miss and a skip consume one position, even on consecutive skips.
    fn skip_negative<const FRINGE: bool>(
        &mut self, id: u32, pair: Pair, negatives: Option<&Table<Certified>>,
        remaining: &mut usize, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<bool> {
        let mut skipped = false;
        while !self.exhausted(id) {
            if FRINGE {
                if *remaining == 0 { break }
                *remaining -= 1;
                meter.fringe_lookup();
            }
            let cursor = self.roots.get(id);
            if FRINGE && cursor.last != UNBOUND { return None }
            let node = cursor.node;
            let owner = if let Some(table) = negatives {
                let Some(i) = table.find(node) else { break };
                table.get(i).owner
            } else {
                let Some(paid) = self.seal else { break };
                let root = self.roots.get(paid).root;
                if node != root && !self.has(paid, node) { break }
                root
            };
            let cursor = self.roots.edit(id);
            debug_assert_eq!(cursor.last, UNBOUND);
            cursor.advance(&self.seen);
            meter.skip_vertex(pair, node, owner, !cursor.done(), space)?;
            skipped = true;
        }
        Some(skipped)
    }

    /// All discoveries in a completed miss exclude the goal. Their exits
    /// were either exhausted here or certified by an earlier miss. The
    /// retained prefix need not itself be closed. A failed insertion
    /// abandons the batch before a later pivot can consult the table.
    fn publish<const FRINGE: bool>(
        &self, id: u32, negatives: &mut Table<Certified>, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<()> {
        let cursor = self.roots.get(id);
        debug_assert!(cursor.done());
        space.check();
        let owner = cursor.root;
        if FRINGE { meter.fringe_candidate() }
        negatives.intern(Certified { vertex: owner, owner }, space)?;
        let mut next = cursor.first;
        let mut remaining = FRINGE_K;
        for i in 0..cursor.len {
            if FRINGE && remaining == 0 { break }
            if i.is_multiple_of(256) { space.check() }
            let entry = self.seen.get(next);
            debug_assert_eq!(entry.origin, id);
            next = entry.next;
            if FRINGE {
                // Cursor::advance suppresses a nonempty return to the
                // origin. Retain exactly the same distinct vertex prefix.
                if entry.value == owner { continue }
                remaining -= 1;
                meter.fringe_candidate();
            }
            negatives.intern(Certified { vertex: entry.value, owner }, space)?;
        }
        debug_assert!(next == END || FRINGE && remaining == 0);
        space.check();
        Some(())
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

// Only one scheduling policy owns a batch. None of the policies
// changes a cursor or the layout of a retained discovery.
enum Scheduler {
    Deferred(deferred::Ledger),
    Watermark(watermark::Directory),
    Balance(watermark::Directory, balance::Clock),
    Composite(watermark::Directory, composite::Clock),
    Harmonic(watermark::Directory, harmonic::Clock),
}

pub(super) struct Searches<'g> {
    p: Option<TermId>,
    scheduler: Scheduler,
    // The union and fringe tables certify individual vertices for one
    // immutable direction and goal. Only the full union must be closed.
    negatives: Table<Certified>,
    forward: Side<'g>,
    reverse: Side<'g>,
    domain: Option<(Box<dyn Probe + 'g>, Box<dyn Probe + 'g>)>,
}

impl<'g> Searches<'g> {
    pub(super) fn new<S: Snapshot + ?Sized>(g: &'g S, p: Option<TermId>, inverse: bool, zero: bool, mode: Mode, space: &mut Space<'_>) -> Self {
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
            scheduler: if mode.composite().is_some() {
                let packed = mode.opposite_ties() && composite::packed_marks();
                Scheduler::Composite(watermark::Directory::with_marks(packed), composite::Clock::new(mode.rebates(), mode.opposite_ties()))
            } else if mode.rolling_census() || mode.online_ceiling() {
                let capped = mode.ceiling() || mode.online_ceiling();
                Scheduler::Balance(watermark::Directory::new(), balance::Clock::new(capped))
            } else if mode.harmonic() {
                Scheduler::Harmonic(watermark::Directory::new(), harmonic::Clock::default())
            } else if mode.watermarked() {
                Scheduler::Watermark(watermark::Directory::new())
            } else {
                Scheduler::Deferred(deferred::Ledger::default())
            },
            negatives: Table::new(),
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

    /// The selected role can discard a root after its verdict. Only
    /// posting boundaries can use the operator-local negative certificate.
    /// The opposite directory must contain exactly one goal throughout,
    /// since a pruned search cannot safely resume against a different goal.
    fn certified<const FRINGE: bool>(
        &mut self, pair: Pair, p: TermId, roots: (u32, u32), mode: Mode,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        let reverse = mode.certificate_direction()?;
        let compose = FRINGE || matches!(mode, Mode::Union { .. } | Mode::Rolling { .. });
        let schedule = match mode {
            Mode::Rolling { schedule, .. } => schedule,
            _ => Race::Solo,
        };
        let mut remaining = FRINGE_K + 1;
        let id = if reverse { roots.1 } else { roots.0 };
        let mut boundary = true;
        let mut skipped = false;
        let mut visit = watermark::Visit::default();
        loop {
            let side = if reverse { &mut self.reverse } else { &mut self.forward };
            if boundary {
                skipped |= side.skip_negative::<FRINGE>(
                    id, pair, compose.then_some(&self.negatives), &mut remaining, meter, space,
                )?;
                if side.exhausted(id) { break }
            }
            let (at_end, verdict) = if let Race::Composite { meeting, price } | Race::Rebate { meeting, price } | Race::OppositeTie { meeting, price } = schedule {
                self.composite_round(pair, p, roots, (reverse,meeting,price), &mut visit, meter, space)?
            } else {
                // Decide from the selected cursor before either side moves.
                // A repeat still pays its selected delivery. A funded pair
                // always pays forward then reverse, even on immediate success.
                let opposite = match schedule {
                    Race::Composite { .. } | Race::Rebate { .. } | Race::OppositeTie { .. } => return None,
                    Race::Solo => false,
                    Race::Paired | Race::Meeting => true,
                    Race::Watermark { .. } => {
                        let Scheduler::Watermark(table) = &mut self.scheduler else { return None };
                        table.first(side.next_cell(id), meter, space)?
                    }
                    Race::Harmonic { .. } => {
                        let Scheduler::Harmonic(table, clock) = &mut self.scheduler else { return None };
                        let fresh = table.first(side.next_cell(id), meter, space)?;
                        let paired = clock.advance(fresh)?;
                        meter.harmonic_step(fresh, paired);
                        paired
                    }
                    Race::Balance { .. } | Race::CeilingMeeting | Race::OnlineMeeting | Race::PostingMeeting => {
                        let Scheduler::Balance(table, clock) = &mut self.scheduler else { return None };
                        let (vertex, predecessor) = side.next_cell(id);
                        let fresh = if schedule == Race::PostingMeeting {
                            visit.classify(table, vertex, predecessor, meter, space)?
                        } else {
                            table.first((vertex, predecessor), meter, space)?
                        };
                        if mode.online_ceiling() {
                            clock.fund_online(fresh, side.unpaid(id))?
                        } else {
                            clock.fund(fresh)?
                        }
                    }
                };
                meter.round(space);
                let (f, r) = roots;
                let mut changed = [None; 2];
                if !reverse || opposite {
                    changed[0] = self.forward.step(f, p, pair, false, meter, space)?;
                }
                if reverse || opposite {
                    changed[1] = self.reverse.step(r, p, pair, true, meter, space)?;
                }
                let boundary = changed[usize::from(reverse)].is_none() && (!FRINGE || remaining != 0);
                let mut verdict = self.known(pair, roots, meter.direct(changed), &mut None, space);
                // A new arrival is required to establish the first meeting.
                // Direct and terminal proofs retain their ordinary priority.
                if verdict.is_none()
                    && matches!(schedule, Race::Meeting | Race::CeilingMeeting | Race::OnlineMeeting
                        | Race::PostingMeeting | Race::Watermark { meeting: true }
                        | Race::Harmonic { meeting: true } | Race::Balance { meeting: true })
                    && (changed[0].is_some_and(|v| self.reverse.has(r, v))
                        || changed[1].is_some_and(|v| self.forward.has(f, v)))
                {
                    verdict = Some(Proof::Meet);
                }
                if schedule == Race::PostingMeeting && (boundary || verdict.is_some()) {
                    let Scheduler::Balance(table, _) = &mut self.scheduler else { return None };
                    visit.finish(table, meter)?;
                }
                (boundary, verdict)
            };
            boundary = at_end;
            if let Some(proof) = verdict {
                if proof.yes() {
                    if skipped { meter.won_after_skip() }
                    return Some(proof)
                }
                // Opposite exhaustion proves the verdict, but cannot
                // certify the selected role's unfinished frontier.
                if !self.side(reverse).exhausted(id) { return Some(proof) }
                break
            }
        }
        // A failed '+' return rules out nonempty cycles at the goal,
        // but that vertex must never enter a certified negative set.
        if pair.0 != pair.1 {
            let side = if reverse { &mut self.reverse } else { &mut self.forward };
            if compose {
                side.publish::<FRINGE>(id, &mut self.negatives, meter, space)?;
                meter.published(self.negatives.len(), self.negatives.bytes(), skipped);
            } else if !skipped {
                let goal = if reverse { pair.0 } else { pair.1 };
                side.certify_first(id, goal, meter, space);
            }
        }
        Some(if skipped { Proof::Seal } else { Proof::Exhaust })
    }

    pub(super) fn schedule(
        &mut self, table: &mut Table<super::Verdict>, mode: Mode, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Result<(), &'static str> {
        match mode {
            Mode::Concave { meeting } => return self.schedule_concave(table, meeting, None, meter, space),
            Mode::Plateau { meeting, cutoff } => return self.schedule_concave(table, meeting, Some(cutoff), meter, space),
            Mode::Calibrated { meeting, rule } => return self.schedule_calibrated(table, meeting, rule, meter, space),
            mode if mode.rolling_census() => self.schedule_balance(table, mode, meter, space),
            Mode::Cover { .. } | Mode::Matched => self.schedule_matching(table, mode, meter, space),
            _ => self.schedule_sink(table, mode, meter, space),
        }.ok_or("capacity")
    }

    pub(super) fn resolve(
        &mut self, pair: Pair, mode: Mode, mut hub: Option<Hub<'_>>, earlier: Option<Earlier<'_>>, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        if mode.has_ledger() { return None }
        let (s, t) = pair;
        // Each distinct pair in a common-goal batch has a distinct
        // selected root. Retain its verdict and the independent table
        // of certified vertices. The opposite frontier stays live.
        let (reset_f,reset_r) = match mode {
            Mode::Independent => (true,true),
            Mode::Rolling { reverse, .. } => (!reverse,reverse),
            _ => (false,false),
        };
        let f = self.forward.open(s, reset_f, space)?;
        let r = self.reverse.open(t, reset_r, space)?;
        // Defend even a direct caller before consulting a pruned cursor.
        if let Some(reverse) = mode.certificate_direction()
            && self.side(!reverse).count() != 1 { return None }
        if let Some(proof) = self.trivial(pair, meter) { return Some(proof) }
        let p = self.p?;
        if let Some(proof) = self.known(pair, (f, r), None, &mut hub, space) { return Some(proof) }
        if mode.certificate_direction().is_some() {
            return if matches!(mode, Mode::Fringe { .. }) {
                self.certified::<true>(pair, p, (f, r), mode, meter, space)
            } else {
                let verdict = self.certified::<false>(pair, p, (f, r), mode, meter, space);
                if mode.online_ceiling() {
                    let Scheduler::Balance(_, clock) = &self.scheduler else { return None };
                    clock.close_online(meter)?;
                    if mode.posting_meeting() { meter.posting_closed()? }
                } else if let Some(price) = mode.composite() {
                    let Scheduler::Composite(_, clock) = &self.scheduler else { return None };
                    clock.close(price, meter)?;
                }
                verdict
            };
        }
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
            let Scheduler::Deferred(debts) = &mut self.scheduler else { return None };
            return debts.resolve(pivot, [&mut self.forward, &mut self.reverse], meter, space);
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
