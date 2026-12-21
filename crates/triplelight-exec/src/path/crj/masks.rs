//! A repeated center neighborhood requests the same directed square.
//! Store only its ordered term IDs and a bit matrix, never a binding.
//! Exact hits and restrictions of a larger square replay in nested
//! scan order. A collision always requires a fresh identity check.
use crate::{MemoryBudget, Reservation, UNBOUND, id_hash::IdState, model::TermId};
use std::hash::BuildHasher;

const WIDTH: usize = 8;
const SLOTS: usize = 4096;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in crate::path) enum Reuse { Singleton, Exact, Restrict }

#[derive(Clone, Copy)]
struct Square {
    members: [TermId; WIDTH],
    mask: u64,
}

const EMPTY: Square = Square { members: [UNBOUND; WIDTH], mask: 0 };

impl Square {
    fn lookup(&self, group: &[TermId], restrict: bool) -> Option<(u64, bool)> {
        let n = group.len();
        if self.members[..n] == *group && (n == WIDTH || self.members[n] == UNBOUND) {
            return Some((self.mask, false));
        }
        if !restrict || n == WIDTH || self.members[0] != group[0] || self.members[n] == UNBOUND {
            return None;
        }
        // Both vectors are strictly increasing in the same term order.
        // A selected submatrix retains the two independent endpoint roles.
        let mut rank = [0; WIDTH];
        let mut j = 0;
        for (i, &term) in group.iter().enumerate() {
            while j < WIDTH && self.members[j] != UNBOUND && self.members[j] < term {
                j += 1;
            }
            if j == WIDTH || self.members[j] != term { return None }
            rank[i] = j;
            j += 1;
        }
        let mut out = 0;
        for (i, &r) in rank[..n].iter().enumerate() {
            for (j, &c) in rank[..n].iter().enumerate() {
                let bit = (self.mask >> (r * WIDTH + c)) & 1;
                out |= bit << (i * WIDTH + j);
            }
        }
        Some((out, true))
    }
}

/// One directory belongs to one fan, closure, projection and snapshot.
/// Discarding an entry loses no traversal evidence. Those certificates
/// and all first pair decisions remain in CRJ.
pub(super) struct Masks<'a> {
    mode: Reuse,
    hash: IdState,
    slots: Vec<Square>,
    _held: Option<Reservation<'a>>,
    hits: u64,
    projections: u64,
    skipped: u64,
    fills: u64,
}

impl<'a> Masks<'a> {
    pub(super) fn new(mode: Reuse, budget: Option<&'a MemoryBudget>) -> Option<Self> {
        // Leave at least 63/64 of the remaining budget for verdicts,
        // traversal, group scratch and results. Refusal only skips reuse.
        let available = budget.map_or(u64::MAX, |b| b.available() / 64);
        let limit = (available / size_of::<Square>() as u64).min(SLOTS as u64) as usize;
        if limit == 0 { return None }
        let n = 1usize << limit.ilog2();
        let held = match budget {
            None => None,
            Some(b) => Some(b.try_charge((n * size_of::<Square>()) as u64).ok()?),
        };
        let mut slots = Vec::new();
        slots.try_reserve_exact(n).ok()?;
        slots.resize(n, EMPTY);
        Some(Self { mode, slots, hash: IdState::default(), _held: held,
                    hits: 0, projections: 0, skipped: 0, fills: 0 })
    }

    fn accepts(&self, n: usize) -> bool {
        n == 1 || (self.mode != Reuse::Singleton && (2..=WIDTH).contains(&n))
    }

    fn resolve(
        &mut self, group: &[TermId], mut answer: impl FnMut(TermId, TermId) -> Option<bool>,
    ) -> Option<Matches> {
        debug_assert!(self.accepts(group.len()));
        let restrict = self.mode == Reuse::Restrict;
        let tag = if restrict { self.hash.hash_one(group[0]) } else { self.hash.hash_one(group) };
        let idx = tag as usize & (self.slots.len() - 1);
        let entry = &mut self.slots[idx];
        if let Some((mask, restricted)) = entry.lookup(group, restrict) {
            self.hits += 1;
            self.projections += u64::from(restricted);
            self.skipped += (group.len() * group.len()) as u64;
            return Some(Matches(mask));
        }
        let mut mask = 0;
        for (i, &x) in group.iter().enumerate() {
            for (j, &y) in group.iter().enumerate() {
                if answer(x, y)? { mask |= 1 << (i * WIDTH + j); }
            }
        }
        *entry = EMPTY;
        entry.members[..group.len()].copy_from_slice(group);
        entry.mask = mask;
        self.fills += 1;
        Some(Matches(mask))
    }

    pub(super) fn summary(&self) -> [u64; 5] {
        [(self.slots.capacity() * size_of::<Square>()) as u64, self.fills, self.hits, self.projections, self.skipped]
    }
}

struct Matches(u64);

impl Iterator for Matches {
    type Item = (usize, usize);
    fn next(&mut self) -> Option<Self::Item> {
        if self.0 == 0 { return None }
        let bit = self.0.trailing_zeros() as usize;
        self.0 &= self.0 - 1;
        Some((bit / WIDTH, bit % WIDTH))
    }
}

/// A cache miss asks the caller for a proof in the same row order as
/// ordinary expansion. The callback stays independent of both the
/// reachability algorithm and the binding producer.
impl Masks<'_> {
    pub(super) fn select(
        cache: Option<&mut Self>,
        group: &[TermId],
        mut ask: impl FnMut(TermId,TermId) -> Option<bool>,
        mut emit: impl FnMut(TermId,TermId),
    ) -> Option<()> {
        if let Some(cache) = cache.filter(|c| c.accepts(group.len())) {
            for (i, j) in cache.resolve(group, ask)? {
                emit(group[i], group[j])
            }
        } else {
            for &x in group {
                for &y in group {
                    if ask(x, y)? { emit(x, y) }
                }
            }
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn restrict_all_nonempty_anchored_subsets_in_scan_order() {
        let members = [1, 2, 3, 5, 9, 10, 1 << 54, u64::MAX].map(TermId);
        let mut cache = Masks::new(Reuse::Restrict, None).unwrap();
        let accepts = |x: TermId, y: TermId| x > y || x == TermId(u64::MAX);
        cache.resolve(&members, |x,y| Some(accepts(x,y))).unwrap().for_each(drop);
        for subset in (1..256).step_by(2) {
            let group: Vec<_> = (0..8).filter(|i| subset & (1 << i) != 0).map(|i| members[i]).collect();
            let pairs: Vec<_> = cache.resolve(&group, |_,_| panic!("fully certified")).unwrap().collect();
            let mut expected = Vec::new();
            for (i,&x) in group.iter().enumerate() {
                for (j,&y) in group.iter().enumerate() {
                    if accepts(x,y) { expected.push((i,j)) }
                }
            }
            assert_eq!(pairs, expected);
        }
        assert_eq!(cache.summary()[3], 127);
    }

    #[test]
    fn a_collision_or_failed_build_never_licenses_a_different_query() {
        let bytes = size_of::<Square>() as u64;
        assert!(Masks::new(Reuse::Exact, Some(&MemoryBudget::new(bytes*64-1))).is_none());
        let budget = MemoryBudget::new(bytes*64);
        let mut cache = Masks::new(Reuse::Exact, Some(&budget)).unwrap();
        assert_eq!(budget.used(), bytes);
        let a = [TermId(1),TermId(2)];
        let b = [TermId(1),TermId(3)];
        assert_eq!(cache.resolve(&a, |x,y| Some(x != y)).unwrap().count(), 2);
        assert!(cache.resolve(&b, |x,y| (x < y).then_some(true)).is_none());
        assert_eq!(cache.resolve(&a, |_,_| unreachable!()).unwrap().count(), 2);
        assert_eq!(cache.resolve(&b, |_,_| Some(false)).unwrap().count(), 0);
        assert_eq!(cache.resolve(&b[..1], |_,_| Some(true)).unwrap().count(), 1);
        assert_eq!(cache.resolve(&b, |_,_| Some(false)).unwrap().count(), 0);
        drop(cache);
        assert_eq!(budget.used(), 0);
    }
}
