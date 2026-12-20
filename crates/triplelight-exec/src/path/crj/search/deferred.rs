//! Pay the second event only when a later pivot would need it.
//! Logical lengths agree with eager pairing at every demand boundary.
//! Each physical prefix trails its logical length by at most one event.
use super::super::protocol::Opening;
use super::{Meter, Pair, Proof, Side, Space, TermId};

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
pub(super) struct Ledger([Owed; 2]);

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
        // Never start a round with a pivot still behind its logical
        // prefixes. Each payment belongs to a previously charged round.
        for reverse in [false, true] {
            let i = usize::from(reverse);
            if self.0[i].take(pivot.ids[i]) {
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
        };
        loop {
            meter.round(space);
            if let Some(proof) = pivot.pay(first_reverse, &mut sides, meter, space)? {
                let i = usize::from(!first_reverse);
                self.0[i].postpone(pivot.ids[i], space)?;
                meter.defer();
                return Some(proof);
            }
            if let Some(proof) = pivot.pay(!first_reverse, &mut sides, meter, space)? {
                return Some(proof);
            }
        }
    }
}
