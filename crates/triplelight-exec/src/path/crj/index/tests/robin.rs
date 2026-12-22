use super::super::*;
use crate::MemoryBudget;
use std::collections::VecDeque;
use std::hash::{Hash, Hasher};

/// The toy key exposes only its bucket tag to the hasher. Its
/// identity remains exact even if every tag is identical.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
struct Item(u64, u64);

impl Hash for Item {
    fn hash<H: Hasher>(&self, h: &mut H) {
        self.1.hash(h);
    }
}

impl Record for Item {
    type Key = Self;
    fn key(&self) -> Self {
        *self
    }
}

fn account(r: &Robin) {
    assert_eq!(
        r.insert.displaced + r.rebuild.displaced,
        r.current + r.reset + r.located + r.shifted
    );
    assert!(r.insert.swapped <= r.insert.displaced);
    assert!(r.rebuild.swapped <= r.rebuild.displaced);
    assert!(r.removed >= r.reused);
}

impl Table<Item> {
    /// Recompute displacements and every reachability entry without
    /// relying on the policy's cumulative accounting.
    fn validated_debt(&self, present: &[Option<Item>]) -> u64 {
        let mut sum = 0;
        let mut seen = vec![false; present.len()];
        for (at, &id) in self.slots.iter().enumerate() {
            if id == END {
                continue;
            }
            assert!(!seen[id as usize]);
            seen[id as usize] = true;
            let key = present[id as usize].unwrap();
            let distance = at.wrapping_sub(self.home(key)) & (self.slots.len() - 1);
            sum += distance as u64;
            assert_eq!(self.find(key), Some(id));
        }
        for (available, key) in seen.into_iter().zip(present) {
            assert_eq!(available, key.is_some());
        }
        sum
    }
}

impl Discoveries<Item> {
    fn verify(&self, r: &Robin, present: &[Option<Item>]) {
        assert_eq!(self.entries.validated_debt(present), r.current);
        for (ordinal, key) in present.iter().enumerate() {
            if let Some(key) = key {
                assert_eq!(self.find(*key), Some(ordinal as u32));
            }
        }
        account(r);
    }
}

#[test]
fn every_erasure_order_charges_motion_to_an_earlier_insertion() {
    for n in [1u64, 2, 8, 63, 128] {
        for descending in [false, true] {
            let mut space = Space::new(None, 0, None).unwrap();
            let mut d = Discoveries::<Item>::new(Layout::Hash);
            let mut r = d.erasable().unwrap().start(true).unwrap();
            let mut present: Vec<Option<Item>> = Vec::new();
            for i in 0..n {
                let item = Item(i, 0);
                assert_eq!(
                    d.erasable().unwrap().enroll(&mut r, item, None, &mut space),
                    Some((i as u32, true))
                );
                present.push(Some(item));
                assert_eq!(r.current, i * (i + 1) / 2);
            }
            d.erasable().unwrap().finish(&mut r, &space);
            assert_eq!(r.cluster, n);
            assert_eq!(r.insert.displaced, n * (n - 1) / 2);
            for i in 0..n {
                let k = if descending { n - 1 - i } else { i };
                d.erasable()
                    .unwrap()
                    .unlink(&mut r, k as u32, &space)
                    .unwrap();
                present[k as usize] = None;
                assert_eq!(d.find(Item(k, 0)), None);
                d.verify(&r, &present);
            }
            assert_eq!(r.current, 0);
            assert_eq!(r.removed, n);
            assert_eq!(r.longest, n + 1);
            assert_eq!(r.shifted, if descending { 0 } else { n * (n - 1) / 2 });
            assert_eq!(r.located, if descending { n * (n - 1) / 2 } else { 0 });
        }
    }
}

#[test]
fn arbitrary_holes_preserve_live_ordinals_through_duplicates_and_growth() {
    for tags in [1u64, 3, 31, 257] {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut d = Discoveries::<Item>::new(Layout::Hash);
        let mut r = d.erasable().unwrap().start(true).unwrap();
        let mut holes = VecDeque::new();
        let mut present: Vec<Option<Item>> = Vec::new();
        let mut k = 0u64;
        for cycle in 0..80 {
            for _ in 0..8 {
                let item = Item(k, (k * 137 + 9) % tags);
                k += 1;
                let slot = holes.pop_front();
                let (id, fresh) = d
                    .erasable()
                    .unwrap()
                    .enroll(&mut r, item, slot, &mut space)
                    .unwrap();
                assert!(fresh);
                if let Some(j) = slot {
                    assert_eq!(j, id);
                    assert!(present[id as usize].replace(item).is_none());
                } else {
                    assert_eq!(id as usize, present.len());
                    present.push(Some(item));
                }
                assert_eq!(
                    d.erasable()
                        .unwrap()
                        .enroll(&mut r, item, holes.front().copied(), &mut space),
                    Some((id, false))
                );
            }
            let mut remaining = 7;
            let n = present.len();
            for i in 0..n {
                let j = (i + cycle * 29) % n;
                if let Some(key) = present[j].take() {
                    d.erasable()
                        .unwrap()
                        .unlink(&mut r, j as u32, &space)
                        .unwrap();
                    holes.push_back(j as u32);
                    assert_eq!(d.find(key), None);
                    remaining -= 1;
                    if remaining == 0 {
                        break;
                    }
                }
            }
            assert_eq!(remaining, 0);
            d.verify(&r, &present);
        }
        assert_eq!(r.reused, 7 * 79);
        assert_eq!(r.duplicates, 8 * 80);
    }
}

#[test]
fn exact_record_and_slot_overlap_limits_precede_any_displacement() {
    for layout in [Layout::Ordered, Layout::Limited] {
        assert!(Discoveries::<Item>::new(layout).erasable().is_none());
    }
    for cap in [223, 224] {
        let budget = MemoryBudget::new(cap);
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut d = Discoveries::<Item>::new(Layout::Hash);
        let mut r = d.erasable().unwrap().start(true).unwrap();
        let count = if cap == 223 { 4 } else { 8 };
        for i in 0..count {
            assert_eq!(
                d.erasable()
                    .unwrap()
                    .enroll(&mut r, Item(i, 0), None, &mut space),
                Some((i as u32, true))
            );
        }
        assert_eq!(
            d.erasable()
                .unwrap()
                .enroll(&mut r, Item(count, 0), None, &mut space),
            None
        );
        assert_eq!(space.peak(), if count == 4 { 96 } else { 224 });
        for i in 0..count {
            assert_eq!(d.find(Item(i, 0)), Some(i as u32));
        }
        d.erasable().unwrap().unlink(&mut r, 0, &space).unwrap();
        assert_eq!(
            d.erasable()
                .unwrap()
                .enroll(&mut r, Item(1, 0), Some(0), &mut space),
            Some((1, false))
        );
        assert_eq!(
            d.erasable()
                .unwrap()
                .enroll(&mut r, Item(count, 0), Some(0), &mut space),
            Some((0, true))
        );
        assert_eq!(r.removed, 1);
        assert_eq!(r.reused, 1);
        account(&r);
        drop(d);
        drop(space);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn denied_rehash_leaves_every_prior_slot_readable() {
    let budget = MemoryBudget::new(224);
    let mut space = Space::new(Some(&budget), 0, None).unwrap();
    let mut d = Discoveries::<Item>::new(Layout::Hash);
    let mut r = d.erasable().unwrap().start(true).unwrap();
    for i in 0..6 {
        assert_eq!(
            d.erasable()
                .unwrap()
                .enroll(&mut r, Item(i, 0), None, &mut space),
            Some((i as u32, true))
        );
    }
    let old = d.residency();
    let old_balance = r.current;
    let hold = budget.try_charge(1).unwrap();
    assert_eq!(
        d.erasable()
            .unwrap()
            .enroll(&mut r, Item(6, 0), None, &mut space),
        None
    );
    assert_eq!(d.residency(), old);
    assert_eq!(r.current, old_balance);
    d.verify(&r, &(0..6).map(|i| Some(Item(i, 0))).collect::<Vec<_>>());
    assert_eq!(
        d.erasable()
            .unwrap()
            .enroll(&mut r, Item(4, 0), None, &mut space),
        Some((4, false))
    );
    drop(hold);
    assert_eq!(
        d.erasable()
            .unwrap()
            .enroll(&mut r, Item(6, 0), None, &mut space),
        Some((6, true))
    );
    for i in 0..7 {
        assert_eq!(d.find(Item(i, 0)), Some(i as u32));
    }
    account(&r);
}
