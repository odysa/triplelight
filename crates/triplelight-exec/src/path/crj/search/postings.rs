//! Share immutable adjacency cells, never another root's reachability.
//! The local key is (vertex, previous neighbor). Graph, predicate and
//! orientation are constant in a Side. UNBOUND means list start in
//! the key, or end of list in the value. Every real term remains valid.
use super::{Meter, Mode, Pair, Proof, Record, Searches, Side, Space, TermId, UNBOUND};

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

impl Side<'_> {
    fn cell(&self, root: u32) -> Pair {
        let cursor = self.roots.get(root);
        (cursor.node, cursor.last)
    }

    fn cached(&self, root: u32) -> Option<Option<TermId>> {
        let slot = self.postings.find(self.cell(root))?;
        let value = self.postings.get(slot).value;
        Some((value != UNBOUND).then_some(value))
    }

    fn purchase(
        &mut self,
        root: u32,
        predicate: TermId,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let key = self.cell(root);
        let value = self.read(root, predicate, meter);
        let (_, fresh) = self.postings.intern(
            Item {
                key,
                value: value.unwrap_or(UNBOUND),
            },
            space,
        )?;
        debug_assert!(fresh);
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
        let (meeting, advance, seal) = match mode {
            Mode::Shared { meeting, advance } => (meeting, advance, false),
            Mode::Seal { meeting } => (meeting, true, true),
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
            let left = self.forward.cached(f);
            let right = self.reverse.cached(r);
            // The control keeps the original logical round boundaries.
            // The union policy first advances any prefix available for
            // free. A billed round begins only when both next items are
            // missing, then buys both, even after a decisive first step.
            let billed = !advance || (left.is_none() && right.is_none());
            if billed {
                meter.round(space);
            }
            let mut arrival = [None; 2];
            for (i, (side, root, cached)) in
                [(&mut self.forward, f, left), (&mut self.reverse, r, right)]
                    .into_iter()
                    .enumerate()
            {
                let value = match cached {
                    Some(v) => v,
                    None if billed => side.purchase(root, predicate, meter, space)?,
                    None => continue,
                };
                arrival[i] = side.deliver(root, value, pair, i == 1, meter, space)?;
                if seal && value.is_none() {
                    side.remember(root);
                    changed = true;
                }
                if cached.is_some() {
                    meter.reuse(value.is_some(), space);
                }
            }
            if let Some(proof) = self.known(pair, f, r, &mut None, space) {
                return Some(proof);
            }
            if meeting
                && (arrival[0].is_some_and(|v| self.reverse.has(r, v))
                    || arrival[1].is_some_and(|v| self.forward.has(f, v)))
            {
                return Some(Proof::Meet);
            }
        }
    }
}
