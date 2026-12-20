//! All searches in one direction share a visited directory. A discovered
//! vertex is also its queue entry. Each root owns a linked subsequence in
//! discovery order, independently of how other searches are interleaved.
use super::index::{END, Record, Space, Table};
use super::protocol::{Mode, Pair, Proof};
use super::telemetry::Meter;
use crate::{UNBOUND, model::{Perm, TermId}, storage::{Probe, Snapshot}, storage_failure};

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

struct Side<'g> {
    probe: Box<dyn Probe + 'g>,
    roots: Table<Cursor>,
    seen: Table<Arrival>,
}

impl<'g> Side<'g> {
    fn new(probe: Box<dyn Probe + 'g>) -> Self { Self { probe, roots: Table::new(), seen: Table::new() } }

    fn open(&mut self, root: TermId, independent: bool, space: &mut Space<'_>) -> Option<u32> {
        let (id, _) = self.roots.intern(Cursor::start(root), space)?;
        if independent {
            *self.roots.edit(id) = Cursor::start(root);
            self.seen.clear(space);
        }
        Some(id)
    }

    fn count(&self) -> usize { self.roots.len() }

    fn exhausted(&self, id: u32) -> bool { self.roots.get(id).done() }

    fn has(&self, root: u32, endpoint: TermId) -> bool {
        self.seen.find((root, endpoint)).is_some()
    }

    /// One logical event is a returned edge or an end-of-list, including
    /// the end of an empty posting. Maximal TermId implies an end without
    /// a further physical seek. The root itself is never expanded twice.
    fn step(
        &mut self, id: u32, p: TermId, pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let c = self.roots.edit(id);
        debug_assert!(!c.done());
        let y = c.last.0.checked_add(1).and_then(|from| {
            meter.probe(true, || self.probe.seek(&[p, c.node], TermId(from))).unwrap_or_else(|e| storage_failure(e))
        });
        c.work += 1;
        if let Some(value) = y {
            c.last = value;
            meter.event(pair, reverse, c.work, y, false, space)?;
            let (ix, new) = self.seen.intern(Arrival { origin: id, value, next: END }, space)?;
            if new && value != c.root {
                if c.first == END { c.first = ix }
                if c.next == END { c.next = ix }
                if c.tail != END { self.seen.edit(c.tail).next = ix }
                c.tail = ix;
                c.len += 1;
            }
        } else {
            c.last = UNBOUND;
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

    fn degree(&mut self, p: TermId, root: TermId, meter: &mut Meter) -> u64 {
        meter.probe(false, || self.probe.count(&[p, root])).unwrap_or_else(|e| storage_failure(e))
    }

    fn intersects(&self, id: u32, other: &Self, there: u32, space: &Space<'_>) -> bool {
        if self.roots.get(id).len > other.roots.get(there).len {
            return other.intersects(there, self, id, space)
        }
        let mut i = self.roots.get(id).first;
        let mut n = 0usize;
        while i != END {
            if n.is_multiple_of(4096) { space.check() }
            n += 1;
            let node = self.seen.get(i);
            if other.has(there, node.value) { return true }
            i = node.next;
        }
        false
    }
}

pub(super) struct Searches<'g> {
    p: Option<TermId>,
    forward: Side<'g>,
    reverse: Side<'g>,
    domain: Option<(Box<dyn Probe + 'g>, Box<dyn Probe + 'g>)>,
}

impl<'g> Searches<'g> {
    pub(super) fn new<S: Snapshot + ?Sized>(g: &'g S, p: Option<TermId>, inverse: bool, zero: bool) -> Self {
        let (f, r) = if inverse { (Perm::Pos, Perm::Pso) } else { (Perm::Pso, Perm::Pos) };
        Self {
            p, forward: Side::new(g.probe(f)), reverse: Side::new(g.probe(r)),
            domain: zero.then(|| (g.probe(Perm::Spo), g.probe(Perm::Osp))),
        }
    }

    pub(super) fn counts(&self) -> (usize, usize) { (self.forward.count(), self.reverse.count()) }

    fn known(&self, pair: Pair, f: u32, r: u32) -> Option<Proof> {
        if self.forward.has(f, pair.1) { return Some(Proof::Forward) }
        if self.reverse.has(r, pair.0) { return Some(Proof::Reverse) }
        if self.forward.exhausted(f) || self.reverse.exhausted(r) { return Some(Proof::Exhaust) }
        None
    }

    pub(super) fn resolve(
        &mut self, pair: Pair, mode: Mode, meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        let (s, t) = pair;
        let f = self.forward.open(s, mode == Mode::Independent, space)?;
        let r = self.reverse.open(t, mode == Mode::Independent, space)?;
        if s == t && let Some((out, incoming)) = &mut self.domain {
            let mut incident = |probe: &mut dyn Probe| {
                meter.probe(false, || probe.count(&[s])).unwrap_or_else(|e| storage_failure(e)) > 0
            };
            return Some(Proof::Zero(incident(&mut **out) || incident(&mut **incoming)))
        }
        let Some(p) = self.p else { return Some(Proof::Zero(false)) };
        if let Some(proof) = self.known(pair, f, r) { return Some(proof) }
        // The initial intersection accounts for all progress made on
        // other demands. Later rounds need check only newly seen vertices.
        if mode == Mode::Meeting && self.forward.intersects(f, &self.reverse, r, space) {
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
        loop {
            meter.round(space);
            let mut x = None;
            let mut y = None;
            // Both steps of a paired round are mandatory, even when the
            // first one settles this pair by discovery or exhaustion.
            if directions.0 { x = self.forward.step(f, p, pair, false, meter, space)? }
            if directions.1 { y = self.reverse.step(r, p, pair, true, meter, space)? }
            if let Some(proof) = self.known(pair, f, r) { return Some(proof) }
            if mode == Mode::Meeting && (x.is_some_and(|v| self.reverse.has(r, v))
                || y.is_some_and(|v| self.forward.has(f, v)))
            {
                return Some(Proof::Meet)
            }
        }
    }
}
