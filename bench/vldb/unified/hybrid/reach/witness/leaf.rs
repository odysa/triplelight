//! A fixed-width buffer that grows in two directions. The left run is a
//! sorted list of exact keys. The right run holds sorted exception triples.
//! Membership in either run is fixed by the first arrival, including when
//! a later decrease would make a triple representable as a single word.
use super::{Tables, Witness};
use std::mem::size_of;

#[derive(Default)]
pub(super) struct Leaf {
    words: Vec<u64>,
    left: usize,
    right: usize,
}

impl Leaf {
    fn units(&self) -> &[u64] {
        &self.words[..self.left]
    }

    fn exceptions(&self) -> &[[u64; 3]] {
        self.words[self.start()..].as_chunks::<3>().0
    }

    fn start(&self) -> usize {
        self.words.len() - 3 * self.right
    }

    pub(super) fn len(&self) -> usize {
        self.left + self.right
    }

    pub(super) fn bytes(&self) -> [usize; 2] {
        [self.left + 3 * self.right, self.words.capacity()].map(|n| n * size_of::<u64>())
    }

    fn locate(&self, k: u64) -> Result<usize, usize> {
        self.exceptions().binary_search_by_key(&k, |entry| entry[0])
    }

    pub(super) fn get(&self, key: u64) -> Option<Witness> {
        if self.units().binary_search(&key).is_ok() {
            return Some(Witness::unit(key));
        }
        let [_, id, opposite] = self.exceptions()[self.locate(key).ok()?];
        Some(Witness { id, opposite })
    }

    pub(super) fn arrivals(&self) -> impl Iterator<Item = (u64, Witness)> + '_ {
        let thin = self.units().iter().map(|&k| (k, Witness::unit(k)));
        let wide = self
            .exceptions()
            .iter()
            .map(|&[key, id, opposite]| (key, Witness { id, opposite }));
        thin.chain(wide)
    }

    pub(super) fn decrease(&mut self, k: u64, w: Witness) -> bool {
        let Ok(i) = self.locate(k) else {
            debug_assert!(self.units().binary_search(&k).is_ok());
            return false;
        };
        let j = self.start() + 3 * i;
        if w.id >= self.words[j + 1] {
            return false;
        }
        self.words[j + 1..j + 3].copy_from_slice(&[w.id, w.opposite]);
        true
    }

    fn reserve(&mut self, additional: usize, tables: &mut Tables) {
        let used = self.left + 3 * self.right;
        let demand = used + additional;
        if demand <= self.words.len() {
            return;
        }
        // Bound the rounded-up allocation by the reference append-only
        // wide table on the pinned toolchain. Its first capacities are
        // 3, 7, 14, 28, ... for 1, 4, 8, 15, ... distinct keys.
        let slots = match self.len() + 1 {
            1..=3 => 3,
            4..=7 => 7,
            n => 7 * n.div_ceil(7).next_power_of_two(),
        };
        let size = demand.next_power_of_two().min(3 * slots);
        tables.grow(self.words.capacity(), used);
        let mut words = vec![0; size];
        words[..self.left].copy_from_slice(self.units());
        words[size - 3 * self.right..].copy_from_slice(&self.words[self.start()..]);
        self.words = words;
    }

    pub(super) fn insert(&mut self, key: u64, w: Witness, tables: &mut Tables) {
        if w.is_unit(key) {
            self.reserve(1, tables);
            let i = self.units().binary_search(&key).unwrap_err();
            tables.shifted_words += (self.left - i) as u64;
            self.words.copy_within(i..self.left, i + 1);
            self.words[i] = key;
            self.left += 1;
        } else {
            self.reserve(3, tables);
            let below = self.locate(key).unwrap_err() * 3;
            let start = self.start();
            tables.shifted_words += below as u64;
            self.words.copy_within(start..start + below, start - 3);
            self.words[start + below - 3..start + below].copy_from_slice(&[key, w.id, w.opposite]);
            self.right += 1;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_ends_stay_sorted_and_exception_slot_survives_a_decrease() {
        let mut leaf = Leaf::default();
        let mut tables = Tables::default();
        for (k, w) in [
            (6, Witness::unit(6)),
            (8, Witness::unit(8)),
            (4, Witness::unit(4)),
            (1, Witness { id: 5, opposite: 1 }),
            (
                10,
                Witness {
                    id: 10,
                    opposite: 3,
                },
            ),
            (2, Witness { id: 3, opposite: 2 }),
        ] {
            leaf.insert(k, w, &mut tables);
            tables.replace([0; 4], [0; 4]);
        }
        assert_eq!(leaf.units(), [4, 6, 8]);
        assert_eq!(leaf.exceptions(), [[1, 5, 1], [2, 3, 2], [10, 10, 3]]);
        assert_eq!(
            (tables.grows, tables.copied_words, tables.shifted_words),
            (5, 12, 8)
        );
        assert!(leaf.decrease(1, Witness::unit(1)));
        assert!(!leaf.decrease(4, Witness::unit(4)));
        assert_eq!(leaf.exceptions()[0], [1, 1, 1]);
        assert_eq!(leaf.get(10).unwrap().opposite, 3);
        assert_eq!(leaf.bytes(), [96, 128]);
        assert_eq!(leaf.arrivals().count(), 6);
    }
}
