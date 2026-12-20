//! Pay the second event only when a later pivot would need it.
//! Logical lengths agree with eager pairing at every demand boundary.
//! The one-bit policies catch up before each round. Sorted postings
//! can also prove that a physical gap contains no deciding event.
use super::super::protocol::Opening;
use super::{HighWater, Meter, Pair, Proof, Side, Space, TermId};

/// Keep the ordinary cursor layout unchanged. The bitmap is allocated
/// on the first deferral, with one bit per opened root of this role.
#[derive(Default)]
struct Owed(Vec<u64>);

impl Owed {
    fn postpone(&mut self, id: u32, space: &mut Space<'_>) -> Option<()> {
        let word = id as usize / 64;
        if word >= self.0.capacity() {
            let capacity = (word + 1).checked_next_power_of_two()?;
            space.grow(&mut self.0, capacity)?;
        }
        if word >= self.0.len() {
            self.0.resize(word + 1, 0);
        }
        let bit = 1 << (id % 64);
        debug_assert_eq!(self.0[word] & bit, 0);
        self.0[word] |= bit;
        Some(())
    }

    fn take(&mut self, id: u32) -> bool {
        let Some(word) = self.0.get_mut(id as usize / 64) else {
            return false;
        };
        let bit = 1 << (id % 64);
        let owed = *word & bit != 0;
        *word &= !bit;
        owed
    }
}

/// The scheduler owns all virtual progress. A Side knows only paid events.
#[derive(Default)]
pub(super) struct Ledger {
    one: [Owed; 2],
    delayed: Vec<Lag>,
}

/// A fixed opening direction needs state only on the other side.
/// Zero degree denotes an unqueried bound. We count only after a
/// positive arrival, so a real bound is always nonzero.
#[derive(Clone, Copy, Default)]
struct Lag {
    pending: u32,
    degree: u32,
}

pub(super) struct Pivot {
    opening: Opening,
    pair: Pair,
    predicate: TermId,
    ids: [u32; 2],
    meet: bool,
}

impl Pivot {
    pub(super) fn new(pair: Pair, predicate: TermId, (f, r): (u32, u32), opening: Opening) -> Self {
        Self { pair, predicate, ids: [f, r], meet: opening != Opening::Direct, opening }
    }

    /// Previously delivered events have already been checked. Only
    /// this arrival, its direct endpoint or exhaustion can be new.
    fn pay(
        &self,
        reverse: bool,
        sides: &mut [&mut Side<'_>; 2],
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<Proof>> {
        let i = usize::from(reverse);
        let root = self.ids[i];
        let node = sides[i].step(root, self.predicate, self.pair, reverse, meter, space)?;
        if let Some(v) = node {
            if reverse && v == self.pair.0 {
                return Some(Some(Proof::Reverse));
            }
            if !reverse && v == self.pair.1 {
                return Some(Some(Proof::Forward));
            }
            if self.meet && sides[1 - i].has(self.ids[1 - i], v) {
                return Some(Some(Proof::Meet));
            }
        } else if sides[i].exhausted(root) {
            return Some(Some(Proof::Exhaust));
        }
        Some(None)
    }
}

impl Ledger {
    fn remember(&mut self, id: usize, lag: Lag, space: &mut Space<'_>) -> Option<()> {
        if id >= self.delayed.len() {
            if lag.pending == 0 && lag.degree == 0 { return Some(()) }
            if id >= self.delayed.capacity() {
                space.grow(&mut self.delayed, (id + 1).checked_next_power_of_two()?)?;
            }
            while id >= self.delayed.len() {
                space.check();
                self.delayed.resize((id + 1).min(self.delayed.len() + 4096), Lag::default());
            }
        }
        self.delayed[id] = lag;
        Some(())
    }

    pub(super) fn resolve(
        &mut self,
        pivot: Pivot,
        mut sides: [&mut Side<'_>; 2],
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Proof> {
        let [f, r] = pivot.ids;
        if pivot.meet && sides[0].intersects(f, sides[1], r, space) {
            return Some(Proof::Meet);
        }
        // These bits remain empty for the fixed-direction fence policies.
        // In every one-bit policy, catch up before a new round.
        for reverse in [false, true] {
            let i = usize::from(reverse);
            if self.one[i].take(pivot.ids[i]) {
                meter.repay();
                if let Some(proof) = pivot.pay(reverse, &mut sides, meter, space)? {
                    return Some(proof);
                }
            }
        }
        let first_reverse = match pivot.opening {
            Opening::Reverse => true,
            Opening::Forward | Opening::Direct => false,
            Opening::Reuse => sides[1].further(r, sides[0], f),
            Opening::Degree => {
                sides[1].degree(pivot.predicate, pivot.pair.1, meter)
                    < sides[0].degree(pivot.predicate, pivot.pair.0, meter)
            }
            Opening::Fence { reverse, degree } => {
                let id = pivot.ids[usize::from(!reverse)] as usize;
                let mut sweep = Sweep {
                    reverse, degree, high: HighWater::default(),
                    lag: self.delayed.get(id).copied().unwrap_or_default(),
                };
                let proof = sweep.resolve(&pivot, &mut sides, meter, space)?;
                self.remember(id, sweep.lag, space)?;
                return Some(proof)
            }
        };
        loop {
            meter.round(space);
            if let Some(proof) = pivot.pay(first_reverse, &mut sides, meter, space)? {
                let i = usize::from(!first_reverse);
                self.one[i].postpone(pivot.ids[i], space)?;
                meter.defer();
                return Some(proof);
            }
            if let Some(proof) = pivot.pay(!first_reverse, &mut sides, meter, space)? {
                return Some(proof);
            }
        }
    }
}

struct Sweep {
    reverse: bool,
    degree: bool,
    high: HighWater,
    lag: Lag,
}

impl Sweep {
    /// Some(false) uses only queued work. Some(true) uses a posting
    /// count as well. Neither proves the query, only that the pivot is
    /// unresolved even at its logical prefixes.
    fn excludes(
        &mut self, gap: u32, pivot: &Pivot, sides: &mut [&mut Side<'_>; 2],
        meter: &mut Meter, space: &Space<'_>,
    ) -> Option<bool> {
        if gap > 1 && !self.degree { return None }
        let i = usize::from(!self.reverse);
        let (paid, queued) = sides[i].fence(pivot.ids[i], sides[1 - i], pivot.ids[1 - i], &mut self.high, space)?;
        if gap == 1 && queued { return Some(false) }
        if !self.degree { return None }
        if self.lag.degree == 0 {
            let root = if self.reverse { pivot.pair.0 } else { pivot.pair.1 };
            let degree = sides[i].degree(pivot.predicate, root, meter);
            // Clamping only shortens the interval we can safely exclude.
            self.lag.degree = u32::try_from(degree).unwrap_or(u32::MAX);
            meter.fence_count();
        }
        (paid.checked_add(u64::from(gap))? <= u64::from(self.lag.degree)).then_some(true)
    }

    fn resolve(
        &mut self, pivot: &Pivot, sides: &mut [&mut Side<'_>; 2],
        meter: &mut Meter, space: &mut Space<'_>,
    ) -> Option<Proof> {
        loop {
            while self.lag.pending != 0 {
                if let Some(counted) = self.excludes(self.lag.pending, pivot, sides, meter, space) {
                    meter.exclude(counted);
                    break
                }
                self.lag.pending -= 1;
                if self.lag.pending.is_multiple_of(256) { space.check() }
                meter.repay();
                if let Some(proof) = pivot.pay(!self.reverse, sides, meter, space)? {
                    return Some(proof)
                }
            }
            meter.round(space);
            let result = pivot.pay(self.reverse, sides, meter, space)?;
            // A pending interval always precedes the new second event.
            // With no outstanding gap, pay immediately unless we can
            // stop or know that another round is already necessary.
            if result.is_some() || self.lag.pending != 0 || self.excludes(1, pivot, sides, meter, space).is_some() {
                self.lag.pending = self.lag.pending.checked_add(1)?;
                meter.defer_lag(self.lag.pending);
                if let Some(proof) = result { return Some(proof) }
            } else if let Some(proof) = pivot.pay(!self.reverse, sides, meter, space)? {
                return Some(proof)
            }
        }
    }
}
