//! A rank can be recent only after it has been reached. Reuse the
//! other flag positions for unseen ranks excluded by the current list.
use super::super::axis::Roster;
use super::{
    Budget, Discovery, Endpoint, Evidence, Factor, Failure, Hit, Navigator, Stats, Terminal,
};
use std::mem::size_of;

/// Use two eight-byte lanes to keep the full cursor at 40 bytes on
/// platforms where a native u128 would round it up to 48.
#[derive(Default, Copy, Clone)]
pub(in super::super) struct Lanes([u64; 2]);

impl From<u128> for Lanes {
    fn from(value: u128) -> Self {
        Self([value as u64, (value >> 64) as u64])
    }
}

impl From<Lanes> for u128 {
    fn from(value: Lanes) -> u128 {
        u128::from(value.0[0]) | (u128::from(value.0[1]) << 64)
    }
}

use super::super::direct::{Detachable, Inline, Lifetime};
use super::super::row::{Pause, Separate, Shared};

pub(in super::super) trait Deadline: Default {
    type State: Pause;
    type Retention: Lifetime;
    fn save(&mut self, id: u64);
    fn last(&self, cut: Option<u64>) -> u64;
}

impl Deadline for u64 {
    type State = Separate;
    type Retention = Inline;
    fn save(&mut self, id: u64) {
        *self = id;
    }
    fn last(&self, _: Option<u64>) -> u64 {
        *self
    }
}

/// The row is live while any recent flag is set. A terminal alias
/// can provide the cut even with no following interval to resume.
#[derive(Default)]
pub(in super::super) struct Borrowed<L = Inline>(std::marker::PhantomData<L>);

pub(in super::super) type Sealed = Borrowed<Detachable>;

impl<L: Lifetime> Deadline for Borrowed<L> {
    type State = Shared;
    type Retention = L;
    fn save(&mut self, _: u64) {}
    fn last(&self, cut: Option<u64>) -> u64 {
        cut.expect("recent certificate requires a live row")
    }
}

#[derive(Default)]
pub(in super::super) struct Implicit<W, C = u64> {
    seen: W,
    flags: W,
    deadline: C,
}

fn prefix(length: usize) -> u128 {
    u128::MAX
        .checked_shr((128 - length) as u32)
        .unwrap_or_default()
}

impl<C: Deadline, W: Default + Copy + Into<u128> + TryFrom<u128>> Implicit<W, C> {
    fn word(value: u128) -> W {
        W::try_from(value).unwrap_or_else(|_| unreachable!("rank width checked before dispatch"))
    }

    fn arrive(
        &mut self,
        roster: Roster<'_>,
        id: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let seen = self.seen.into();
        let flags = self.flags.into();
        let live = prefix(roster.len()) & !(seen | flags);
        let (rank, cut) = stats.selection.lookup.probe(roster, live, id);
        // Use the previous seen set. A newly issued rank is below cut
        // and so gains the recent flag without a separate write.
        let next_flags = (flags & seen) | (prefix(cut) & !seen);
        if let Some(rank) = rank {
            debug_assert!(rank < cut && live & (1u128 << rank) != 0);
            budget.add(1, stats)?;
            self.seen = Self::word(seen | (1u128 << rank));
            stats.selection.lookup.issued += 1;
        } else {
            stats.selection.fold.rejected += 1;
        }
        self.flags = Self::word(next_flags);
        self.deadline.save(id);
        Ok(())
    }
}

impl<C: Deadline, W: Default + Copy + Into<u128> + TryFrom<u128>> Evidence for Implicit<W, C> {
    type State = C::State;
    type Retention = C::Retention;
    fn closed(&self, goal: Endpoint<'_>) -> bool {
        debug_assert_eq!(self.flags.into(), 0);
        self.seen.into() & goal.sorted_bit() != 0
    }
    fn open<const J: bool>(_: &Navigator<J>, _: bool, _: Option<usize>, stats: &mut Stats) -> Self {
        stats.selection.open(size_of::<Self>());
        Self::default()
    }

    fn release(&self, stats: &mut Stats) {
        stats.selection.live -= 1;
    }

    fn slots(&self) -> usize {
        self.seen.into().count_ones() as usize
    }

    fn bytes(&self, discovery: &Discovery) -> [usize; 4] {
        discovery.bytes([0, 0])
    }

    fn has(&self, goal: Endpoint<'_>, _: &Discovery, cut: Option<u64>, stats: &mut Stats) -> bool {
        let bit = goal.sorted_bit();
        if self.seen.into() & bit == 0 {
            false
        } else if self.flags.into() & bit != 0 {
            stats.selection.comparisons += 1;
            self.deadline.last(cut) >= goal.literal
        } else {
            true
        }
    }

    fn register(
        &mut self,
        hit: &Hit,
        goal: Endpoint<'_>,
        _: &Discovery,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        stats.selection.fold.tested += 1;
        if hit.reached == Some(hit.id) {
            self.arrive(goal.roster(), hit.id, budget, stats)
        } else {
            // An alias can cross a literal deadline. It does not probe
            // the roster and must not move the implicit search cut.
            self.deadline.save(hit.id);
            stats.selection.aliases += 1;
            Ok(())
        }
    }

    fn end(&mut self) {
        self.flags = W::default();
    }
}

impl<C: Deadline, W: Default + Copy + Into<u128> + TryFrom<u128>> Terminal for Implicit<W, C> {
    fn cost(&self) -> usize {
        self.slots()
    }

    fn ranks<'a>(&'a self, axis: &'a Factor) -> impl Iterator<Item = Option<usize>> + 'a {
        debug_assert_eq!(self.flags.into(), 0);
        let mut bits = self.seen.into();
        std::iter::from_fn(move || {
            if bits == 0 {
                return None;
            }
            let rank = bits.trailing_zeros() as usize;
            bits &= bits - 1;
            Some(Some(axis.roster().encounter(rank)))
        })
    }
}

#[cfg(test)]
mod tests;
