//! The factor map already owns one record per distinct class. Its stable
//! insertion rank is the deadline of that class in each opposite search.
//! The aggregate can settle a whole reverse column in the same record.
use super::{Budget, Failure, Key, Stats};
use std::collections::{hash_map::Entry, HashMap};

struct Member {
    rank: usize,
    mass: u128,
    settled: bool,
}

#[derive(Default)]
pub(super) struct Factor {
    order: Vec<Key>,
    by_class: HashMap<Key, Member>,
}

#[derive(Clone, Copy)]
pub(super) struct Endpoint<'a> {
    axis: &'a Factor,
    rank: usize,
}

impl Endpoint<'_> {
    pub(super) fn key(self) -> Key {
        self.axis.order[self.rank]
    }

    pub(super) fn remaining(self) -> usize {
        self.axis.len() - self.rank - 1
    }

    pub(super) fn pending(self, key: Key) -> bool {
        self.axis
            .by_class
            .get(&key)
            .is_some_and(|m| m.rank >= self.rank)
    }

    pub(super) fn settled(self) -> bool {
        self.axis.by_class[&self.key()].settled
    }
}

impl Factor {
    pub(super) fn add(
        &mut self,
        key: Key,
        weight: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<(), Failure> {
        let member = match self.by_class.entry(key) {
            Entry::Vacant(slot) => {
                budget.add(2, stats)?;
                let rank = self.order.len();
                self.order.push(key);
                slot.insert(Member {
                    rank,
                    mass: 0,
                    settled: false,
                })
            }
            Entry::Occupied(slot) => slot.into_mut(),
        };
        member.mass = member
            .mass
            .checked_add(weight.into())
            .ok_or(Failure::Overflow)?;
        Ok(())
    }

    pub(super) fn settle(&mut self, key: Key) {
        let member = self.by_class.get_mut(&key).expect("key in factor");
        debug_assert!(!member.settled);
        member.settled = true;
    }

    pub(super) fn len(&self) -> usize {
        self.order.len()
    }

    pub(super) fn at(&self, rank: usize) -> Endpoint<'_> {
        Endpoint { axis: self, rank }
    }

    pub(super) fn mass(&self, key: Key) -> u128 {
        self.by_class[&key].mass
    }
}
