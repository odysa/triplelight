//! A chronological certificate through the original seed posting.
//! Every previous verdict is final. A positive can bridge a partial
//! posting, but only complete, untruncated cuts can prove a negative.
use super::super::protocol::Contacts;
use super::{Earlier, Meter, Pair, Proof, Reply, Searches, Side, Space, TermId, UNBOUND};

pub(super) const WIDTH: usize = 4;
pub(super) const MAX_CONTACTS: usize = WIDTH * (WIDTH + 2);

/// A streaming pivot may rule a pair out using the opened-root
/// directory. An offline demand table must look up even unopened roles.
pub(super) trait Facts {
    fn probe(&mut self, pair: Pair, opened: bool, meter: &mut Meter) -> Fact;
    fn linked(&self) -> bool { false }
    fn singleton(&self, _meter: &mut Meter) {}
}

impl Facts for Earlier<'_> {
    fn probe(&mut self, (s, t): Pair, opened: bool, meter: &mut Meter) -> Fact {
        if !opened { return Fact::Absent }
        let answer = self.lookup(s, t, false);
        meter.citation(answer);
        answer.map_or(Fact::Absent, Fact::Known)
    }
}

pub(super) enum Fact {
    Known(bool),
    Pending,
    Absent,
}

/// Pending arcs can only justify a collective exclusion, never a
/// standalone verdict. Missing rows cannot participate in either.
#[derive(Clone, Copy, PartialEq)]
enum Cover { Final, Conditional, Missing }

impl Cover {
    fn positive(&mut self, fact: Fact) -> bool {
        match fact {
            Fact::Known(true) => return true,
            Fact::Known(false) => {}
            Fact::Absent => *self = Self::Missing,
            Fact::Pending if *self == Self::Final => *self = Self::Conditional,
            Fact::Pending => {}
        }
        false
    }
}

pub(super) enum Outcome {
    Proven(Proof),
    Pending { covered: bool },
    Restart,
}

pub(super) struct Plan {
    pair: Pair,
    predicate: TermId,
    roots: (u32, u32),
    width: usize,
    contacts: Contacts,
}

impl Plan {
    pub(super) fn new(pair: Pair, predicate: TermId, roots: (u32, u32), wide: bool, contacts: Contacts) -> Self {
        Self { pair, predicate, roots, contacts, width: if wide { WIDTH } else { 1 } }
    }
}

/// The seed's first non-self neighbors live in the ordinary discovery
/// list. Freeze only their count (saturating at width+1) when its list
/// ends. A deeper discovery must never enter a later pivot's cut.
struct Window {
    seed: TermId,
    neighbors: [(TermId, bool); WIDTH],
    len: usize,
    truncated: bool,
    closed: bool,
    excluded: Cover,
}

impl Side<'_> {
    /// The side owns both the append-only arrivals and the seed boundary.
    /// Later cursor movement can never extend a closed seed window.
    fn window(&self, id: u32, width: usize, space: &Space<'_>) -> Window {
        let cursor = self.roots.get(id);
        let closed = cursor.node != cursor.root;
        let count = if closed { self.metadata.0[id as usize] as usize } else { width + 1 };
        let mut window = Window::empty(cursor.root, closed);
        for (_, v) in self.arrivals(Some(id), None, space).filter(|x| x.1 != cursor.root).take(count) {
            window.add(v, self.lookup(v).is_some(), width);
        }
        window
    }

    /// The first posting is sorted and contains at most one seed return.
    /// Record its cut on EOL even when this event settles a demand.
    pub(super) fn step_seed(&mut self, id: u32, (predicate, width): (TermId, usize), pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<Option<TermId>> {
        let next = self.read(id, predicate, meter);
        self.deliver_seed(id, (Reply::Read(next), width), pair, reverse, meter, space)
    }

    /// Cut membership belongs to this root's discovery order even
    /// when a different root supplied the underlying adjacency item.
    pub(super) fn deliver_seed(&mut self, id: u32, (next, width): (Reply, usize), pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<Option<TermId>> {
        let c = self.roots.get(id);
        let initial = c.node == c.root;
        let next = self.deliver(id, next, pair, reverse, meter, space)?;
        if initial && next.is_none() {
            let c = self.roots.get(id);
            let count = c.len - u32::from(self.has(id, c.root));
            *self.metadata.slot(id, space)? = count.min(width as u32 + 1) as u8;
        }
        Some(next)
    }
}

impl Window {
    fn empty(seed: TermId, closed: bool) -> Self {
        Self {
            seed, neighbors: [(UNBOUND, false); WIDTH],
            len: 0, truncated: false, closed, excluded: Cover::Final,
        }
    }

    fn add(&mut self, node: TermId, opened: bool, width: usize) {
        if self.len == width {
            self.truncated = true;
        } else {
            // This role directory grows only at demand boundaries.
            self.neighbors[self.len] = (node, opened);
            self.len += 1;
        }
    }

    fn advance(&mut self, next: Option<(TermId, bool)>, width: usize) {
        if self.closed { return }
        if let Some((v, opened)) = next {
            if v != self.seed && !self.truncated { self.add(v, opened, width) }
        } else {
            self.closed = true;
        }
    }

    fn complete(&self) -> bool { self.closed && !self.truncated && self.len != 0 }

    fn extend(&mut self, start: usize, goal: TermId, reverse: bool, facts: &mut impl Facts, meter: &mut Meter) -> bool {
        for &(node, opened) in &self.neighbors[start..self.len] {
            let answer = if node != goal {
                let pair = if reverse { (goal, node) } else { (node, goal) };
                facts.probe(pair, opened, meter)
            } else { Fact::Absent };
            if self.excluded.positive(answer) { return true }
        }
        false
    }

    fn bridge(&self, right: &Self, (old_l, old_r): (usize, usize), facts: &mut impl Facts,
        meter: &mut Meter, covered: &mut Cover) -> bool {
        for (i, &(u, forward)) in self.neighbors[..self.len].iter().enumerate() {
            let start = if i < old_l { old_r } else { 0 };
            for &(v, reverse) in &right.neighbors[start..right.len] {
                if u == v {
                    *covered = Cover::Missing;
                    continue
                }
                let answer = facts.probe((u, v), forward && reverse, meter);
                if covered.positive(answer) { return true }
            }
        }
        false
    }
}

struct Cut {
    contacts: Contacts,
    left: Window,
    right: Window,
    crossed: Cover,
}

impl Cut {
    /// All remaining shorter demands for this cut are present in
    /// the live graph. The caller must still check closure of the
    /// entire component, including every pending dependency.
    fn conditional(&self) -> bool {
        let (l, r) = (&self.left, &self.right);
        (self.contacts != Contacts::Cross && ((l.complete() && l.excluded == Cover::Conditional)
            || (r.complete() && r.excluded == Cover::Conditional)))
            || (self.contacts != Contacts::Axis && l.complete() && r.complete() && self.crossed == Cover::Conditional)
    }

    /// A one-edge path has already triggered a direct hit. A two-edge
    /// path would be a meeting, even when that middle vertex has no
    /// nonempty cycle. All remaining paths need a nonempty middle.
    fn proof(&mut self, (old_l, old_r): (usize, usize), facts: &mut impl Facts, meter: &mut Meter) -> Option<Proof> {
        let (l, r) = (&mut self.left, &mut self.right);
        let axes = self.contacts != Contacts::Cross;
        if axes && (l.extend(old_l, r.seed, false, facts, meter) || r.extend(old_r, l.seed, true, facts, meter)) {
            return Some(Proof::Relay)
        }
        // Check each pair of spokes at most once. Keeping just a
        // conjunction means no rectangle of pairs is materialized.
        let cross = self.contacts != Contacts::Axis;
        if cross && l.bridge(r, (old_l, old_r), facts, meter, &mut self.crossed) {
            meter.rectangle(true);
            return Some(Proof::Relay)
        }
        if axes && ((l.complete() && l.excluded == Cover::Final) || (r.complete() && r.excluded == Cover::Final)) { return Some(Proof::Seal) }
        if cross && l.complete() && r.complete() && self.crossed == Cover::Final {
            meter.rectangle(false);
            return Some(Proof::Seal)
        }
        None
    }
}

impl Searches<'_> {
    fn cut(&self, (f, r): (u32, u32), width: usize, contacts: Contacts, space: &Space<'_>) -> Cut {
        Cut {
            contacts,
            left: self.forward.window(f, width, space),
            right: self.reverse.window(r, width, space),
            crossed: Cover::Final,
        }
    }

    /// A singleton with no pending contact remains a sink until a new
    /// neighbor introduces a dependency. No other root is opened or
    /// proved during the run. The incremental cut is valid throughout.
    pub(super) fn survey(&mut self, plan: Plan, facts: &mut impl Facts, run: bool,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<Outcome> {
        let Plan { pair, predicate, roots: (f, r), width, contacts } = plan;
        let mut cut = self.cut((f, r), width, contacts, space);
        if let Some(proof) = cut.proof((0, 0), facts, meter) { return Some(Outcome::Proven(proof)) }
        if !run || facts.linked() { return Some(Outcome::Pending { covered: cut.conditional() }) }
        loop {
            meter.round(space);
            facts.singleton(meter);
            let x = self.forward.step_seed(f, (predicate, width), pair, false, meter, space)?;
            let y = self.reverse.step_seed(r, (predicate, width), pair, true, meter, space)?;
            let live = !cut.left.closed || !cut.right.closed;
            let old = (cut.left.len, cut.right.len);
            if live {
                cut.left.advance(x.map(|v| (v, self.forward.lookup(v).is_some())), width);
                cut.right.advance(y.map(|v| (v, self.reverse.lookup(v).is_some())), width);
            }
            if let Some(proof) = self.known(pair, (f, r), None, &mut None, space) { return Some(Outcome::Proven(proof)) }
            if x.is_some_and(|v| self.reverse.has(r, v)) || y.is_some_and(|v| self.forward.has(f, v)) {
                return Some(Outcome::Proven(Proof::Meet))
            }
            if live && let Some(proof) = cut.proof(old, facts, meter) {
                return Some(Outcome::Proven(proof))
            }
            // The parent chain could now have a proof at the same
            // shared role. Rebuild it before looking for another sink.
            if facts.linked() { return Some(Outcome::Restart) }
        }
    }
}
