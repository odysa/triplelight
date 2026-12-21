//! Share immutable adjacency cells, never another root's reachability.
//! The local key is (vertex, previous neighbor). Graph, predicate and
//! orientation are constant in a Side. UNBOUND means list start in
//! the key, or end of list in the value. Every real term remains valid.
use super::{Front, Meter, Mode, Pair, Proof, Record, Searches, Side, Space, TermId, UNBOUND};

pub(super) struct Item {
    key: Pair,
    value: TermId,
}

impl Record for Item {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.key
    }
}

/// Only partially funded and prepaid misses require additional state.
/// An entry is superseded by the immutable posting as soon as it is read.
pub(super) struct Credit {
    key: Pair,
    // A saturated item stays funded even as the price rises.
    paid: u32,
}

impl Record for Credit {
    type Key = Pair;
    fn key(&self) -> Pair {
        self.key
    }
}

impl Side<'_> {
    // The private delivery token costs one. With integral dual increments
    // it cannot be partly funded, so only shared credits survive a round.
    fn price(&self, root: u32, known: bool, alpha: u32) -> u32 {
        if known { return 1 }
        let Some(i) = self.credits.find(self.cell(root)) else { return alpha + 1 };
        let paid = self.credits.get(i).paid;
        if paid == u32::MAX { 1 } else { 1 + alpha - paid }
    }

    pub(super) fn hold(&mut self, root: u32, alpha: u32, remaining: u32, space: &mut Space<'_>) -> Option<()> {
        let key = self.cell(root);
        let paid = if remaining == 0 { u32::MAX } else { alpha - remaining };
        let (index, fresh) = self.credits.intern(Credit { key, paid }, space)?;
        if !fresh {
            debug_assert!(self.credits.get(index).paid < paid);
            self.credits.edit(index).paid = paid;
        }
        Some(())
    }

    /// Quote only the shared part of a scheduled event. A snapshot
    /// covers all roles in a component before any of them can move.
    pub(super) fn posting_quote(&self, root: u32, alpha: u32) -> (Pair, u32) {
        let key = self.cell(root);
        (key, self.price(root, self.postings.find(key).is_some(), alpha) - 1)
    }

    pub(super) fn buy_seed(&mut self, root: u32, (p, width): (TermId, usize), pair: Pair, reverse: bool,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<()> {
        // A preceding buyer in this round can have filled the cell.
        let front = self.front(root, false, space)?;
        let item = self.acquire(root, p, front, false, meter, space)?;
        self.deliver_seed(root, (item, width), pair, reverse, meter, space)?;
        if matches!(front, Front::Stored(_)) {
            meter.reuse(item.is_some(), space);
        }
        Some(())
    }

    fn cell(&self, root: u32) -> Pair {
        let cursor = self.roots.get(root);
        (cursor.node, cursor.last)
    }

    fn front(&mut self, root: u32, arena: bool, space: &mut Space<'_>) -> Option<Front> {
        if arena {
            return self.arena.front(root, self.roots.get(root).node, space);
        }
        let Some(slot) = self.postings.find(self.cell(root)) else { return Some(Front::Missing) };
        let value = self.postings.get(slot).value;
        Some(Front::Stored((value != UNBOUND).then_some(value)))
    }

    /// Claim a scheduled event. Only the owning side knows how the
    /// prefix is represented and when its resume position must move.
    /// A cache hit still belongs to the requesting root's own BFS.
    fn acquire(
        &mut self,
        root: u32,
        predicate: TermId,
        front: Front,
        arena: bool,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let value = match front {
            Front::Stored(v) => v,
            Front::Missing => self.read(root, predicate, meter),
        };
        if arena {
            self.arena.advance(root, value, space)?;
        } else if matches!(front, Front::Missing) {
            let item = Item { key: self.cell(root), value: value.unwrap_or(UNBOUND) };
            let (_, fresh) = self.postings.intern(item, space)?;
            debug_assert!(fresh);
        }
        Some(value)
    }
}

impl Searches<'_> {
    pub(super) fn shared(
        &mut self,
        pair: Pair,
        predicate: TermId,
        (f, r): (u32, u32),
        mode: Mode,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Proof> {
        let arena = matches!(mode, Mode::Arena { .. });
        let (meeting, advance, seal, alpha) = match mode {
            Mode::Arena { meeting, seal } => (meeting, true, seal, 0),
            Mode::Shared { meeting, advance } => (meeting, advance, false, 0),
            Mode::Seal { meeting } => (meeting, true, true, 0),
            Mode::Weighted { meeting, price } => (meeting, false, false, price.current(self.counts())),
            _ => unreachable!(),
        };
        if meeting && self.forward.intersects(f, &self.reverse, r, space) {
            return Some(Proof::Meet);
        }
        let mut changed = seal;
        loop {
            if changed && (self.forward.excludes(f, pair.1) || self.reverse.excludes(r, pair.0)) {
                return Some(Proof::Seal);
            }
            changed = false;
            let left = self.forward.front(f, arena, space)?;
            let right = self.reverse.front(r, arena, space)?;
            // The control keeps the original logical round boundaries.
            // The union policy first advances any prefix available for
            // free. A billed round begins only when both next items are
            // missing, then buys both, even after a decisive first step.
            let billed = !advance || (matches!(left, Front::Missing) && matches!(right, Front::Missing));
            if billed {
                meter.round(space);
            }
            let mut costs = [0; 2];
            let mut delta = 0;
            if alpha != 0 {
                costs = [self.forward.price(f, matches!(left, Front::Stored(_)), alpha),
                         self.reverse.price(r, matches!(right, Front::Stored(_)), alpha)];
                delta = costs[0].min(costs[1]);
                meter.raise(alpha, delta);
            }
            let mut arrival = [None; 2];
            for (i, (side, root, cached)) in
                [(&mut self.forward, f, left), (&mut self.reverse, r, right)]
                    .into_iter()
                    .enumerate()
            {
                if alpha != 0 {
                    // Fund the missing shared cell before its private
                    // delivery. A fully funded cell can await a later pivot.
                    if costs[i] > 1 && delta >= costs[i] - 1 {
                        meter.fund();
                    }
                    if costs[i] > delta {
                        side.hold(root, alpha, costs[i] - 1 - delta, space)?;
                        continue;
                    }
                }
                if !billed && matches!(cached, Front::Missing) { continue }
                let value = side.acquire(root, predicate, cached, arena, meter, space)?;
                arrival[i] = side.deliver(root, value, pair, i == 1, meter, space)?;
                if seal && value.is_none() {
                    side.remember(root);
                    changed = true;
                }
                if matches!(cached, Front::Stored(_)) {
                    meter.reuse(value.is_some(), space);
                }
            }
            if let Some(proof) = self.known(pair, (f, r), meter.direct(arrival), &mut None, space) {
                return Some(proof);
            }
            if meeting
                && (arrival[0].is_some_and(|v| self.reverse.reached(r, predicate, v, meter))
                    || arrival[1].is_some_and(|v| self.forward.reached(f, predicate, v, meter)))
            {
                return Some(Proof::Meet);
            }
        }
    }
}
