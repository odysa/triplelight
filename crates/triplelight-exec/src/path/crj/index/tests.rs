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
        let mut values = Discoveries::new(sorted);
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
                assert!(values.has(key.key()));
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
                assert!(values.has(*key));
                assert_eq!(values.get(*index).key(), *key);
            }
            values.clear(&space);
            assert!(!values.has((1, 0)));
            assert!(!values.has((0, u64::MAX)));
        }
        values.recycle(&mut space);
        assert_eq!(values.residency(), [0, 0, 0]);
        assert_eq!(space.bytes, 0);
    }
}

#[test]
fn no_slots_for_a_strict_run_even_across_empty_and_duplicate_roots() {
    let mut space = Space::new(None, 0, None).unwrap();
    let mut values = Discoveries::new(true);
    for i in 0..16_384 {
        assert_eq!(values.intern(Pair(i, 1), &mut space), Some((i, true)));
        assert_eq!(values.intern(Pair(0, 1), &mut space), Some((0, false)));
    }
    assert_eq!(values.residency(), [16_384, 0, 0]);
    values.recycle(&mut space);
    assert_eq!(space.bytes, 0);
}

#[test]
fn refusing_first_hash_slots_leaves_the_ordered_records_unchanged() {
    let limit = 4 * size_of::<Pair>() as u64;
    let budget = MemoryBudget::new(limit);
    let mut space = Space::new(Some(&budget), 0, None).unwrap();
    let mut values = Discoveries::new(true);
    for i in 0..3 {
        assert_eq!(
            values.intern(Pair(2, u64::from(i)), &mut space),
            Some((i, true))
        );
    }
    assert_eq!(values.intern(Pair(1, 9), &mut space), None);
    assert_eq!(values.residency(), [3, 0, 0]);
    assert_eq!(values.intern(Pair(2, 2), &mut space), Some((2, false)));
    drop(values);
    drop(space);
    assert!(budget.try_charge(limit).is_ok());
}
