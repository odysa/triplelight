//! The factor map already owns one record per distinct class. Its stable
//! insertion rank is the deadline of that class in each opposite search.
//! The aggregate can settle a whole reverse column in the same record.
use super::{Budget, Failure, Key, Stats};
use std::cell::Cell;
use std::collections::{hash_map::Entry, HashMap};

struct Member {
    rank: usize,
    mass: u128,
    stamp: Cell<usize>,
}

// The nonempty Vec<Key> cannot contain more than isize::MAX elements.
// This leaves one independent bit for the prepaid-column flag.
const SETTLED: usize = 1usize << (usize::BITS - 1);

#[derive(Default)]
pub(super) struct Factor {
    order: Vec<Key>,
    by_class: HashMap<Key, Member>,
}

#[derive(Clone, Copy)]
pub(super) struct Endpoint<'a> {
    axis: &'a Factor,
    pub(super) literal: u64,
    rank: usize,
}

impl<'a> Endpoint<'a> {
    pub(super) fn key(self) -> Key {
        self.axis.order[self.rank]
    }

    pub(super) fn remaining(self) -> usize {
        self.axis.len() - self.rank - 1
    }

    pub(super) fn rank(self) -> usize {
        self.rank
    }

    pub(super) fn owner_rank(self, key: Key) -> Option<usize> {
        self.axis.lookup(key)
    }

    pub(super) fn demanded(&self, key: Key) -> bool {
        self.axis.by_class.contains_key(&key)
    }

    pub(super) fn pending(self, key: Key) -> bool {
        self.axis
            .by_class
            .get(&key)
            .is_some_and(|m| m.rank >= self.rank)
    }

    pub(super) fn epoch(self) -> usize {
        self.rank + 1
    }

    pub(super) fn mark(self, key: Key, epoch: usize) {
        let member = &self.axis.by_class[&key];
        member.stamp.set((member.stamp.get() & SETTLED) | epoch);
    }

    pub(super) fn marked(self, key: Key, epoch: usize) -> bool {
        self.axis.by_class[&key].stamp.get() & !SETTLED == epoch
    }

    pub(super) fn future(self) -> impl Iterator<Item = Key> + 'a {
        self.axis.order[self.rank + 1..].iter().copied()
    }

    pub(super) fn settled(self) -> bool {
        self.axis.by_class[&self.key()].stamp.get() & SETTLED != 0
    }
}

impl Factor {
    pub(super) fn add(
        &mut self,
        key: Key,
        weight: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<usize, Failure> {
        let member = match self.by_class.entry(key) {
            Entry::Vacant(slot) => {
                budget.add(2, stats)?;
                let rank = self.order.len();
                self.order.push(key);
                slot.insert(Member {
                    rank,
                    mass: 0,
                    stamp: Cell::new(0),
                })
            }
            Entry::Occupied(slot) => slot.into_mut(),
        };
        member.mass = member
            .mass
            .checked_add(weight.into())
            .ok_or(Failure::Overflow)?;
        Ok(member.rank)
    }

    pub(super) fn settle(&mut self, key: Key) {
        let member = self.by_class.get_mut(&key).expect("key in factor");
        debug_assert_eq!(member.stamp.get() & SETTLED, 0);
        member.stamp.set(member.stamp.get() | SETTLED);
    }

    pub(super) fn len(&self) -> usize {
        self.order.len()
    }

    pub(super) fn at(&self, rank: usize) -> Endpoint<'_> {
        Endpoint {
            axis: self,
            rank,
            literal: 0,
        }
    }

    pub(super) fn lookup(&self, key: Key) -> Option<usize> {
        self.by_class.get(&key).map(|m| m.rank)
    }

    pub(super) fn max_mass(&self) -> u128 {
        self.by_class.values().map(|m| m.mass).max().unwrap_or(0)
    }

    pub(super) fn rank(&self, key: Key) -> usize {
        self.by_class[&key].rank
    }

    pub(super) fn mass(&self, key: Key) -> u128 {
        self.by_class[&key].mass
    }
}
