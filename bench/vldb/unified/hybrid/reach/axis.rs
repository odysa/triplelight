//! The factor map already owns one record per distinct class. Its stable
//! insertion rank is the deadline of that class in each opposite search.
//! The aggregate can settle a whole reverse column in the same record.
use super::{Budget, Failure, Key, Stats};
use std::cell::Cell;
use std::collections::{hash_map::Entry, HashMap};

// The presence bit remains independent of the identifier, including zero.
// Both rank maps fit next to it without inflating Option<u64> on our hosts.
// Only map bytes ever move. The factor and its deadlines keep encounter order.
const ABSENT: u8 = 128;
mod bytes;
struct Slot {
    id: u64,
    present: bool,
    sorted: u8,
    encounter: u8,
}

impl Slot {
    fn new(key: Key) -> Self {
        Self {
            id: key.unwrap_or_default(),
            present: key.is_some(),
            sorted: ABSENT,
            encounter: ABSENT,
        }
    }

    fn key(&self) -> Key {
        self.present.then_some(self.id)
    }
}

/// The name of a reached class is its minimum literal. A missing class
/// can never receive a positive edge and has no position on this tape.
#[derive(Clone, Copy)]
pub(super) struct Roster<'a>(&'a Factor);

impl Roster<'_> {
    pub(super) fn len(self) -> usize {
        self.0.order.len() - usize::from(self.0.order.last().is_some_and(|s| s.encounter == ABSENT))
    }

    pub(super) fn bounds(self, id: u64) -> (u128, usize, usize) {
        debug_assert!((1..=16).contains(&self.len()));
        self.0.filter.bounds(id)
    }

    pub(super) fn encounter(self, index: usize) -> usize {
        debug_assert!(index < self.len());
        usize::from(self.0.order[index].encounter)
    }

    pub(super) fn id(self, index: usize) -> u64 {
        self.0.order[self.encounter(index)].id
    }
}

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
    order: Vec<Slot>,
    filter: bytes::Codes,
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
        self.axis.order[self.rank].key()
    }

    pub(super) fn roster(self) -> Roster<'a> {
        self.axis.roster()
    }

    pub(super) fn sorted_bit(self) -> u128 {
        1u128
            .checked_shl(self.axis.order[self.rank].sorted.into())
            .unwrap_or(0)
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
        self.axis.order[self.rank + 1..].iter().map(Slot::key)
    }

    pub(super) fn settled(self) -> bool {
        self.axis.by_class[&self.key()].stamp.get() & SETTLED != 0
    }
}

impl Factor {
    pub(super) fn roster(&self) -> Roster<'_> {
        Roster(self)
    }

    pub(super) const FILTER_BYTES: usize = std::mem::size_of::<bytes::Codes>();

    pub(super) fn prepare_filter(&mut self) -> Option<usize> {
        let roster = self.roster();
        let n = roster.len();
        if !(1..=16).contains(&n) {
            return None;
        }
        self.filter = bytes::Codes::build(roster);
        Some(2 + n)
    }

    /// Binary insertion on at most 128 byte ordinals. Each shifted
    /// ordinal accounts for one inversion. Count all shifts, placements
    /// and inverse writes. There is no scratch allocation.
    pub(super) fn prepare_roster(&mut self) -> (u64, u64) {
        assert!(self.len() <= usize::from(ABSENT));
        let (mut used, mut comparisons, mut writes) = (0usize, 0, 0);
        for rank in 0..self.len() {
            let Some(id) = self.order[rank].key() else {
                continue;
            };
            let (mut l, mut r) = (0, used);
            while l < r {
                let mid = l + (r - l) / 2;
                let other = usize::from(self.order[mid].encounter);
                comparisons += 1;
                if self.order[other].id < id {
                    l = mid + 1;
                } else {
                    r = mid;
                }
            }
            for j in (l..used).rev() {
                self.order[j + 1].encounter = self.order[j].encounter;
            }
            self.order[l].encounter = rank as u8;
            writes += (used - l) as u64 + 2;
            used += 1;
        }
        for i in 0..used {
            let rank = usize::from(self.order[i].encounter);
            self.order[rank].sorted = i as u8;
        }
        (comparisons, writes)
    }

    pub(super) fn slot_bytes() -> usize {
        std::mem::size_of::<Slot>()
    }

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
                self.order.push(Slot::new(key));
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
