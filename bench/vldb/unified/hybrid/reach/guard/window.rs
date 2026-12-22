//! Ordered probes for a monotone list of arrivals. Seen owners stay
//! covered when the next list begins. A list-local lower bound does not.
use super::super::axis::Roster;
use super::{Factor, Guard};
use std::cmp::Ordering::{Equal, Greater, Less};

mod decision;

#[derive(Default, Debug, Eq, PartialEq)]
pub struct Lookup {
    visits: decision::Visits,
    pub setup_comparisons: u64,
    pub setup_moves: u64,
    pub slot_bytes: usize,
    pub owner_slots: usize,
    pub empty: u64,
    pub exterior: u64,
    pub boundary: u64,
    pub gap: u64,
    pub interior: u64,
    pub comparisons: u64,
    pub probes: u64,
    pub exact: u64,
    pub issued: u64,
}

impl Lookup {
    pub(in super::super) fn prepare(&mut self, axis: &mut Factor) {
        self.slot_bytes = Factor::slot_bytes();
        self.owner_slots += axis.len();
        let (comparisons, moves) = axis.prepare_roster();
        self.setup_comparisons += comparisons;
        self.setup_moves += moves;
    }

    /// Return a new rank and the first still-possible lower bound for
    /// the next strictly larger literal. An exact interior comparison
    /// may locate a key that already has a certificate.
    pub(super) fn probe(
        &mut self,
        roster: Roster<'_>,
        live: u128,
        id: u64,
    ) -> (Option<usize>, usize) {
        self.search(roster, live, live, id)
    }

    // Keep boundary comparisons on the live suffix. The interior
    // search can retain the original unseen hull. Its low pivots may
    // then be excluded without loading a literal or probing an ID.
    fn search(
        &mut self,
        roster: Roster<'_>,
        hull: u128,
        live: u128,
        id: u64,
    ) -> (Option<usize>, usize) {
        let end = roster.len();
        if live == 0 {
            self.empty += 1;
            return (None, end);
        }
        let lo = live.trailing_zeros() as usize;
        self.comparisons += 1;
        match id.cmp(&roster.id(lo)) {
            Less => {
                self.exterior += 1;
                return (None, lo);
            }
            Equal => {
                self.boundary += 1;
                return (Some(lo), lo + 1);
            }
            Greater => {}
        }
        let hi = (127 - live.leading_zeros()) as usize;
        if lo == hi {
            self.exterior += 1;
            return (None, end);
        }
        self.comparisons += 1;
        match id.cmp(&roster.id(hi)) {
            Greater => {
                self.exterior += 1;
                return (None, end);
            }
            Equal => {
                self.boundary += 1;
                return (Some(hi), end);
            }
            Less => {}
        }
        if live.count_ones() == 2 {
            self.gap += 1;
            return (None, hi);
        }
        self.interior += 1;
        let (mut low, mut high) = (hull.trailing_zeros() as usize + 1, hi);
        while low < high {
            let mid = low + (high - low) / 2;
            if mid <= lo {
                // The boundary check already established id > roster[lo].
                low = mid + 1;
                continue;
            }
            self.probes += 1;
            match id.cmp(&roster.id(mid)) {
                Less => high = mid,
                Greater => low = mid + 1,
                Equal => {
                    self.exact += 1;
                    return ((live & (1u128 << mid) != 0).then_some(mid), mid + 1);
                }
            }
        }
        (None, low)
    }
}

pub(super) struct Window {
    policy: Guard,
    next: u8,
}

impl Window {
    pub(super) fn new(policy: Option<Guard>) -> Option<Self> {
        let policy = policy?;
        match policy {
            Guard::Dynamic
            | Guard::Finger
            | Guard::Small
            | Guard::Clipped
            | Guard::Safe
            | Guard::Aligned
            | Guard::Dense => Some(Self { policy, next: 0 }),
            _ => None,
        }
    }

    pub(super) fn find(
        &mut self,
        roster: Roster<'_>,
        seen: u128,
        id: u64,
        lookup: &mut Lookup,
    ) -> Option<usize> {
        let all = u128::MAX
            .checked_shr(128 - roster.len() as u32)
            .unwrap_or(0);
        let suffix = u128::MAX.checked_shl(self.next.into()).unwrap_or(0);
        let unseen = all & !seen;
        let live = unseen & suffix;
        let hull = if self.policy == Guard::Clipped {
            unseen
        } else {
            live
        };
        let (rank, next) = if matches!(self.policy, Guard::Safe | Guard::Aligned | Guard::Dense)
            && live.count_ones() >= 3
        {
            lookup.scheduled(self.policy, roster, unseen, live, id)
        } else {
            lookup.search(roster, hull, live, id)
        };
        if self.policy != Guard::Dynamic {
            debug_assert!(next >= usize::from(self.next) && next <= roster.len());
            self.next = next as u8;
        }
        rank
    }

    pub(super) fn end(&mut self) {
        self.next = 0;
    }
}

#[cfg(test)]
mod tests {
    mod clipped;

    use super::super::{Budget, Mask, Stats};
    use super::*;

    fn factor(keys: &[Option<u64>]) -> (Factor, Lookup) {
        let mut f = Factor::default();
        let mut budget = Budget {
            used: 0,
            limit: usize::MAX,
        };
        let mut stats = Stats::default();
        for (i, &key) in keys.iter().enumerate() {
            assert_eq!(
                f.add(key, (i + 1) as u64, &mut budget, &mut stats).unwrap(),
                i
            );
        }
        let mut bill = Lookup::default();
        bill.prepare(&mut f);
        assert_eq!(bill.slot_bytes, std::mem::size_of::<Option<u64>>());
        let mut ordered: Vec<u64> = keys.iter().flatten().copied().collect();
        let mut inversions = 0;
        for (i, &key) in ordered.iter().enumerate() {
            inversions += ordered[..i].iter().filter(|&&old| old > key).count();
        }
        assert_eq!(bill.setup_moves as usize, inversions + 2 * ordered.len());
        ordered.sort_unstable();
        assert_eq!(ordered.len(), f.roster().len());
        for (i, &key) in keys.iter().enumerate() {
            let endpoint = f.at(i);
            assert_eq!(endpoint.key(), key);
            assert_eq!(f.mass(key), (i + 1) as u128);
            let Some(id) = key else {
                assert_eq!(endpoint.sorted_bit(), 0);
                continue;
            };
            let index = ordered.binary_search(&id).unwrap();
            assert_eq!(f.roster().id(index), id);
            assert_eq!(f.roster().encounter(index), i);
            assert_eq!(endpoint.sorted_bit(), 1u128 << index);
        }
        (f, bill)
    }

    #[test]
    fn bounded_permutations_preserve_every_deadline() {
        fn visit(keys: &mut [Option<u64>], i: usize) {
            if i == keys.len() {
                factor(keys);
                return;
            }
            for next in i..keys.len() {
                keys.swap(i, next);
                visit(keys, i + 1);
                keys.swap(i, next);
            }
        }
        visit(
            &mut [Some(4), None, Some(u64::MAX), Some(0), Some(6), Some(1)],
            0,
        );
    }

    #[test]
    fn resuming_can_displace_a_favorable_midpoint() {
        let (factor, _) = factor(&[Some(1), Some(3), Some(5), Some(7), Some(9)]);
        let charge = |policy| {
            let mut window = Window::new(Some(policy)).unwrap();
            let mut lookup = Lookup::default();
            assert_eq!(window.find(factor.roster(), 0, 2, &mut lookup), None);
            let first = lookup.comparisons + lookup.probes;
            // Rank zero is no longer possible in this row. Clipping
            // it moves the midpoint from 5 to 7 before 5 can match.
            assert_eq!(window.find(factor.roster(), 0, 5, &mut lookup), Some(2));
            (first, lookup.comparisons + lookup.probes - first)
        };
        assert_eq!(charge(Guard::Dynamic), (4, 3));
        assert_eq!(charge(Guard::Finger), (4, 4));
    }

    #[test]
    fn every_initial_mask_and_first_list_agree_with_naive_registration() {
        let (f, mut bill) = factor(&[Some(8), Some(6), Some(1), None, Some(2), Some(3), Some(5)]);
        let keys = [1, 2, 3, 5, 6, 8];
        let mut probes = 0;
        for mode in [
            Guard::Dynamic,
            Guard::Finger,
            Guard::Clipped,
            Guard::Safe,
            Guard::Aligned,
            Guard::Dense,
        ] {
            for initial in 0u128..64 {
                for arrivals in 0u32..1024 {
                    let mut w = Window::new(Some(mode)).unwrap();
                    let mut seen = initial;
                    for take in [arrivals, 1023] {
                        for x in 0..10u64 {
                            if take & (1 << x) == 0 {
                                continue;
                            }
                            let expected = keys
                                .iter()
                                .position(|&k| k == x)
                                .filter(|&i| seen & (1u128 << i) == 0);
                            let actual = w.find(f.roster(), seen, x, &mut bill);
                            assert_eq!(actual, expected);
                            if let Some(rank) = expected {
                                seen |= 1 << rank;
                            }
                            probes += 1;
                        }
                        w.end();
                        assert_eq!(w.next, 0);
                    }
                    assert_eq!(seen, 63);
                }
            }
        }
        assert_eq!(
            probes,
            bill.empty + bill.boundary + bill.exterior + bill.interior + bill.gap
        );
        assert!(bill.gap > 0 && bill.probes > bill.exact && bill.exact > 0);
    }

    #[test]
    fn width_128_empty_suffix_resets_only_at_list_end() {
        let keys = (0..128).rev().map(Some).collect::<Vec<_>>();
        let (f, mut bill) = factor(&keys);
        let mut w = Window::new(Some(Guard::Finger)).unwrap();
        assert_eq!(w.find(f.roster(), 0, 127, &mut bill), Some(127));
        assert_eq!(w.next, 128);
        let seen = 1u128 << 127;
        assert_eq!(w.find(f.roster(), seen, u64::MAX, &mut bill), None);
        assert_eq!(bill.empty, 1);
        w.end();
        assert_eq!(w.find(f.roster(), seen, 0, &mut bill), Some(0));
        w.end();
        let (missing, _) = factor(&[None]);
        assert_eq!(w.find(missing.roster(), 0, 0, &mut bill), None);
        if cfg!(target_pointer_width = "64") {
            assert_eq!(std::mem::size_of::<Mask<true>>(), 48);
            assert_eq!(std::mem::size_of::<Mask<true, u16>>(), 16);
        }
    }
}
