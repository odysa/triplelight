mod robin;

use super::*;
use std::collections::BTreeMap;

#[derive(Clone, Copy)]
struct Pair(u32, u64);

impl Record for Pair {
    type Key = (u32, u64);
    fn key(&self) -> Self::Key {
        (self.0, self.1)
    }
}

#[test]
fn sorted_prefix_and_unordered_tail_share_stable_ordinals() {
    for sorted in [true, false] {
        let mut values = Discoveries::new(if sorted {
            Layout::Ordered
        } else {
            Layout::Hash
        });
        let mut space = Space::new(None, 0, None).unwrap();
        for length in [13120, 1, 63, 4096, 0, 257, 17] {
            let mut ids = BTreeMap::new();
            let mut append = |key: Pair, values: &mut Discoveries<Pair>| {
                let next = ids.len() as u32;
                let expected = *ids.entry(key.key()).or_insert(next);
                assert_eq!(
                    values.intern(key, &mut space),
                    Some((expected, next == expected))
                );
                assert_eq!(values.find(key.key()), Some(expected));
                assert_eq!(values.get(expected).key(), key.key());
            };
            for i in 0..length {
                append(Pair(1 + i / 99, (i % 99) as u64 * 7), &mut values);
                append(Pair(1, 0), &mut values);
            }
            if sorted {
                assert_eq!(values.residency()[..2], [u64::from(length), 0]);
            }
            if length > 0 {
                append(Pair(0, u64::MAX), &mut values);
            }
            for i in 0..length {
                append(Pair(1 + i % 31, (i % 997) as u64 * 17), &mut values);
            }
            for (key, index) in &ids {
                assert_eq!(values.find(*key), Some(*index));
                assert_eq!(values.get(*index).key(), *key);
            }
            values.clear(&space);
            assert_eq!(values.find((1, 0)), None);
            assert_eq!(values.find((0, u64::MAX)), None);
        }
        values.recycle(&mut space);
        assert_eq!(values.residency(), [0, 0, 0, 0]);
        assert_eq!(space.bytes, 0);
    }
}

#[test]
fn no_slots_for_a_strict_run_even_across_empty_and_duplicate_roots() {
    let mut space = Space::new(None, 0, None).unwrap();
    let mut values = Discoveries::new(Layout::Ordered);
    for i in 0..16_384 {
        assert_eq!(values.intern(Pair(i, 1), &mut space), Some((i, true)));
        assert_eq!(values.intern(Pair(0, 1), &mut space), Some((0, false)));
    }
    assert_eq!(values.residency(), [16_384, 0, 0, 16_384]);
    values.recycle(&mut space);
    assert_eq!(space.bytes, 0);
}

#[test]
fn refusing_first_hash_slots_leaves_the_ordered_records_unchanged() {
    let limit = 4 * size_of::<Pair>() as u64;
    let budget = MemoryBudget::new(limit);
    let mut space = Space::new(Some(&budget), 0, None).unwrap();
    let mut values = Discoveries::new(Layout::Ordered);
    for i in 0..3 {
        assert_eq!(
            values.intern(Pair(2, u64::from(i)), &mut space),
            Some((i, true))
        );
    }
    assert_eq!(values.intern(Pair(1, 9), &mut space), None);
    assert_eq!(values.residency(), [3, 0, 0, 4]);
    assert_eq!(values.intern(Pair(2, 2), &mut space), Some((2, false)));
    drop(values);
    drop(space);
    assert!(budget.try_charge(limit).is_ok());
}

#[test]
fn reserve_the_old_and_new_vectors_even_when_doubling_would_fail() {
    let size = size_of::<Pair>() as u64;
    for (layout, limit, admitted) in [
        (Layout::Ordered, 11, false),
        (Layout::Limited, 9, false),
        (Layout::Limited, 10, true),
        (Layout::Limited, 12, true),
    ] {
        let budget = MemoryBudget::new(limit * size);
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut values = Discoveries::new(layout);
        for i in 0..4 {
            assert_eq!(
                values.intern(Pair(1, u64::from(i)), &mut space),
                Some((i, true))
            );
        }
        assert_eq!(
            values.intern(Pair(1, 4), &mut space),
            admitted.then_some((4, true))
        );
        if admitted {
            assert_eq!(values.residency(), [5, 0, 0, limit - 4]);
            assert_eq!(space.peak(), limit * size);
        } else {
            assert_eq!(values.residency(), [4, 0, 0, 4]);
            assert_eq!(space.peak(), 4 * size);
        }
        drop(values);
        drop(space);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn chronological_growth_predicts_every_prefix_break_without_charging_prefix_slots() {
    for layout in [Layout::Hash, Layout::Ordered, Layout::Limited] {
        let mut space = Space::new(None, 0, None).unwrap();
        let mut seen = Discoveries::new(layout);
        for i in 0..512u32 {
            let (serial, growth) = seen.checkpoint();
            assert_eq!(serial, i);
            let before = space.bytes;
            let peak = space.peak();
            let key = if i < 131 {
                Pair(i + 1, 0)
            } else {
                Pair(0, i as u64)
            };
            assert_eq!(seen.intern(key, &mut space), Some((i, true)));
            assert!(space.peak() <= peak.max(before + growth));
            assert_eq!(seen.bytes(), space.bytes);
            assert_eq!(seen.find(key.key()), Some(i));
            if i == 131 && layout != Layout::Hash {
                assert_eq!(seen.residency()[..2], [131, 1]);
                assert_eq!(seen.checkpoint(), (132, 0));
            }
        }
        assert_eq!(seen.intern(Pair(1, 0), &mut space), Some((0, false)));
        assert_eq!(seen.checkpoint().0, 512);
        seen.recycle(&mut space);
        assert_eq!(seen.checkpoint().0, 0);
        assert_eq!(space.bytes, 0);
    }
}
