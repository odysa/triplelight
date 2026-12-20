//! A deterministic one-hop relay. Every principal prefix selects its
//! first non-seed discovery, even after the queue has passed that vertex.
//! Its own cursor is shared with every other use of that root and role.
use super::super::protocol::Assistance;
use super::{END, Meter, Pair, Proof, Searches, Side, Space, TermId};

/// Exposures belong to the helper, not to a pivot. Restarting the wait
/// at each pair could starve a shared helper on many short demands.
#[derive(Default)]
pub(super) struct Pace(Vec<u8>);

impl Pace {
    fn due(&mut self, id: u32, interval: u8, space: &mut Space<'_>) -> Option<bool> {
        if interval == 1 { return Some(true) }
        let n = id as usize + 1;
        if n > self.0.capacity() {
            space.grow(&mut self.0, n.checked_next_power_of_two()?.max(4))?;
        }
        while n > self.0.len() {
            space.check();
            self.0.resize(n.min(self.0.len() + 4096), 0);
        }
        let tick = &mut self.0[n - 1];
        *tick += 1;
        if *tick == interval {
            *tick = 0;
            return Some(true)
        }
        Some(false)
    }
}

impl Side<'_> {
    /// At most one arrival can be an edge back to the seed.
    fn first_neighbor(&self, id: u32) -> Option<TermId> {
        let root = self.roots.get(id);
        let mut first = root.first;
        if first == END { return None }
        let head = self.seen.get(first);
        if head.value != root.root { return Some(head.value) }
        first = head.next;
        (first != END).then(|| self.seen.get(first).value)
    }

    fn indirect_hit(&self, id: u32, goal: TermId) -> bool {
        self.first_neighbor(id).and_then(|v| self.lookup(v)).is_some_and(|h| self.has(h, goal))
    }

    /// Sample the exposed prefix before advancing the principal. A new
    /// neighbor is eligible at the next round, never retroactively.
    fn assist(&mut self, (id, reverse): (u32, bool), p: TermId, pair: Pair, interval: u8,
        meter: &mut Meter, space: &mut Space<'_>) -> Option<()> {
        let Some(neighbor) = self.first_neighbor(id) else { return Some(()) };
        let helper = self.open(neighbor, false, space)?;
        debug_assert_ne!(id, helper);
        if !self.exhausted(helper) {
            let advance = self.pace.due(helper, interval, space)?;
            meter.assistance(advance);
            if advance {
                self.step(helper, p, pair, reverse, meter, space)?;
                self.remember(helper);
            }
        }
        Some(())
    }
}

impl Searches<'_> {
    /// Each unresolved round advances both principal prefixes. There
    /// are at most two additional, different cursor tokens. Checking
    /// all four positive proofs before a round is essential when an
    /// auxiliary root previously served as a principal or vice versa.
    pub(super) fn assisted(
        &mut self, pair: Pair, p: TermId, (f, r): (u32, u32), (policy, earlier): (Assistance, Option<super::Earlier<'_>>),
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        let meeting = policy != Assistance::Paired;
        if meeting && self.forward.intersects(f, &self.reverse, r, space) {
            return Some(Proof::Meet)
        }
        let mut boundary = [true, true];
        loop {
            if policy.guarded() {
                if boundary[0] && let Some(proof) = self.forward.frontier(f, pair.1, 4, false, earlier, meter) {
                    return Some(proof);
                }
                if boundary[1] && let Some(proof) = self.reverse.frontier(r, pair.0, 4, true, earlier, meter) {
                    return Some(proof);
                }
            }
            if self.forward.indirect_hit(f, pair.1) || self.reverse.indirect_hit(r, pair.0) {
                return Some(Proof::Relay)
            }
            meter.round(space);
            let interval = policy.interval();
            self.forward.assist((f, false), p, pair, interval, meter, space)?;
            self.reverse.assist((r, true), p, pair, interval, meter, space)?;
            let x = self.forward.step(f, p, pair, false, meter, space)?;
            let y = self.reverse.step(r, p, pair, true, meter, space)?;
            if policy.guarded() {
                boundary = [x.is_none(), y.is_none()];
                if boundary[0] { self.forward.remember(f) }
                if boundary[1] { self.reverse.remember(r) }
            }
            if let Some(proof) = self.known(pair, f, r, &mut None, space) {
                return Some(proof)
            }
            if meeting && (x.is_some_and(|v| self.reverse.has(r, v))
                || y.is_some_and(|v| self.forward.has(f, v))) {
                return Some(Proof::Meet)
            }
        }
    }
}
