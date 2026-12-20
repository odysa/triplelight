//! A chronological certificate through the original seed posting.
//! Every previous verdict is final. A positive can bridge a partial
//! posting, but only complete, untruncated cuts can prove a negative.
use super::super::protocol::Contacts;
use super::{Earlier, Meter, Pair, Proof, Searches, Side, Space, TermId, UNBOUND};

const WIDTH: usize = 4;

pub(super) struct Plan<'a> {
    pair: Pair,
    predicate: TermId,
    roots: (u32, u32),
    width: usize,
    contacts: Contacts,
    earlier: Earlier<'a>,
}

impl<'a> Plan<'a> {
    pub(super) fn new(pair: Pair, predicate: TermId, roots: (u32, u32), wide: bool, contacts: Contacts, earlier: Earlier<'a>) -> Self {
        Self { pair, predicate, roots, contacts, width: if wide { WIDTH } else { 1 }, earlier }
    }
}

/// The seed's first non-self neighbors live in the ordinary discovery
/// list. Freeze only their count (saturating at width+1) when its list
/// ends. A deeper discovery must never enter a later pivot's cut.
struct Window {
    seed: TermId,
    id: u32,
    values: [TermId; WIDTH],
    opened: [bool; WIDTH],
    len: usize,
    truncated: bool,
    closed: bool,
    excluded: bool,
}

impl Window {
    fn load(side: &Side<'_>, id: u32, width: usize, space: &Space<'_>) -> Self {
        let cursor = side.roots.get(id);
        let closed = cursor.node != cursor.root;
        let count = if closed { side.metadata.0[id as usize] as usize } else { width + 1 };
        let mut out = Self {
            seed: cursor.root, id, values: [UNBOUND; WIDTH], opened: [false; WIDTH],
            len: 0, truncated: false, closed, excluded: true,
        };
        for (_, v) in side.arrivals(Some(id), None, space).filter(|x| x.1 != cursor.root).take(count) {
            out.add(side, v, width);
        }
        out
    }

    fn add(&mut self, side: &Side<'_>, node: TermId, width: usize) {
        if self.len == width {
            self.truncated = true;
        } else {
            self.values[self.len] = node;
            // This role directory grows only at demand boundaries.
            self.opened[self.len] = side.lookup(node).is_some();
            self.len += 1;
        }
    }

    fn advance(&mut self, side: &mut Side<'_>, next: Option<TermId>, width: usize,
        space: &mut Space<'_>) -> Option<()> {
        if self.closed { return Some(()) }
        if let Some(v) = next {
            if v != self.seed && !self.truncated { self.add(side, v, width) }
        } else {
            self.closed = true;
            *side.metadata.slot(self.id, space)? = self.len as u8 + u8::from(self.truncated);
        }
        Some(())
    }

    fn complete(&self) -> bool { self.closed && !self.truncated && self.len != 0 }

    fn extend(&mut self, start: usize, goal: TermId, reverse: bool, earlier: Earlier<'_>, meter: &mut Meter) -> bool {
        for i in start..self.len {
            let node = self.values[i];
            let answer = if self.opened[i] && node != goal {
                let value = earlier.lookup(node, goal, reverse);
                meter.citation(value);
                value
            } else { None };
            if answer == Some(true) { return true }
            self.excluded &= answer == Some(false);
        }
        false
    }
}

struct Cut {
    contacts: Contacts,
    left: Window,
    right: Window,
    crossed: bool,
}

impl Cut {
    /// A one-edge path has already triggered a direct hit. A two-edge
    /// path would be a meeting, even when that middle vertex has no
    /// nonempty cycle. All remaining paths need a nonempty middle.
    fn proof(&mut self, (old_l, old_r): (usize, usize), earlier: Earlier<'_>, meter: &mut Meter) -> Option<Proof> {
        let (l, r) = (&mut self.left, &mut self.right);
        let axes = self.contacts != Contacts::Cross;
        if axes && (l.extend(old_l, r.seed, false, earlier, meter) || r.extend(old_r, l.seed, true, earlier, meter)) {
            return Some(Proof::Relay)
        }
        // Check each pair of spokes at most once. Keeping just a
        // conjunction means no rectangle of pairs is materialized.
        let cross = self.contacts != Contacts::Axis;
        for i in 0..if cross { l.len } else { 0 } {
            let start = if i < old_l { old_r } else { 0 };
            for j in start..r.len {
                let (u, v) = (l.values[i], r.values[j]);
                if !l.opened[i] || !r.opened[j] || u == v {
                    self.crossed = false;
                    continue
                }
                let answer = earlier.lookup(u, v, false);
                meter.citation(answer);
                if answer == Some(true) {
                    meter.rectangle(true);
                    return Some(Proof::Relay)
                }
                self.crossed &= answer == Some(false);
            }
        }
        if axes && ((l.complete() && l.excluded) || (r.complete() && r.excluded)) { return Some(Proof::Seal) }
        if cross && l.complete() && r.complete() && self.crossed {
            meter.rectangle(false);
            return Some(Proof::Seal)
        }
        None
    }
}

impl Searches<'_> {
    pub(super) fn spokes(&mut self, plan: Plan<'_>, meter: &mut Meter, space: &mut Space<'_>) -> Option<Proof> {
        let Plan { pair, predicate, roots: (f, r), width, contacts, earlier } = plan;
        if self.forward.intersects(f, &self.reverse, r, space) { return Some(Proof::Meet) }
        let mut cut = Cut {
            contacts,
            left: Window::load(&self.forward, f, width, space),
            right: Window::load(&self.reverse, r, width, space),
            crossed: true,
        };
        if let Some(proof) = cut.proof((0, 0), earlier, meter) { return Some(proof) }
        loop {
            meter.round(space);
            let x = self.forward.step(f, predicate, pair, false, meter, space)?;
            let y = self.reverse.step(r, predicate, pair, true, meter, space)?;
            let live = !cut.left.closed || !cut.right.closed;
            let old = (cut.left.len, cut.right.len);
            if live {
                // Record EOL even on a deciding round for later pivots.
                cut.left.advance(&mut self.forward, x, width, space)?;
                cut.right.advance(&mut self.reverse, y, width, space)?;
            }
            if let Some(proof) = self.known(pair, f, r, &mut None, space) { return Some(proof) }
            if x.is_some_and(|v| self.reverse.has(r, v)) || y.is_some_and(|v| self.forward.has(f, v)) {
                return Some(Proof::Meet)
            }
            if live && let Some(proof) = cut.proof(old, earlier, meter) { return Some(proof) }
        }
    }
}
