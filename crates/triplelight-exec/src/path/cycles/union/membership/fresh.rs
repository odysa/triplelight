//! A set of ranks. The next level has a bit per nonempty
//! word of the current level. All levels occupy one exact allocation.
use super::slots;

pub(super) struct Fresh {
    n: usize,
    words: Vec<u64>,
}

impl Fresh {
    fn count(mut n: usize) -> usize {
        let mut count = 0;
        while n != 0 {
            n = n.div_ceil(64);
            count += n;
            if n == 1 {
                break;
            }
        }
        count
    }

    pub(super) fn bytes(n: usize) -> u64 {
        Self::count(n) as u64 * size_of::<u64>() as u64
    }

    pub(super) fn new(n: usize, check: &impl Fn()) -> Option<Self> {
        let mut words = slots(Self::count(n))?;
        let mut bits = n;
        while bits != 0 {
            let width = bits.div_ceil(64);
            let end = words.len() + width;
            while words.len() < end {
                check();
                words.resize((words.len() + 4096).min(end), u64::MAX);
            }
            words[end - 1] >>= width * 64 - bits;
            if width == 1 {
                break;
            }
            bits = width;
        }
        Some(Self { n, words })
    }

    // A newly nonempty word needs its parent bit restored. If an
    // earlier insertion already did that, all ancestors are live.
    pub(super) fn insert(&mut self, mut i: usize) {
        let mut bits = self.n;
        let mut base = 0;
        loop {
            let word = &mut self.words[base + i / 64];
            let empty = *word == 0;
            *word |= 1 << (i % 64);
            if !empty || bits <= 64 {
                break;
            }
            bits = bits.div_ceil(64);
            base += bits;
            i /= 64;
        }
    }

    pub(super) fn contains(&self, i: usize) -> bool {
        debug_assert!(i < self.n);
        self.words[i / 64] & (1 << (i % 64)) != 0
    }

    pub(super) fn remove(&mut self, mut i: usize) {
        let mut bits = self.n;
        let mut base = 0;
        loop {
            let word = &mut self.words[base + i / 64];
            *word &= !(1 << (i % 64));
            if *word != 0 || bits <= 64 {
                break;
            }
            bits = bits.div_ceil(64);
            base += bits;
            i /= 64;
        }
    }

    /// The parent answers exactly which later word to descend into.
    /// At most six levels for u32 ranks, with no padding bits set.
    pub(super) fn next(&self, i: usize) -> usize {
        fn find(words: &[u64], bits: usize, i: usize) -> Option<usize> {
            if i >= bits {
                return None;
            }
            let (here, parent) = words.split_at(bits.div_ceil(64));
            let k = i / 64;
            let tail = here[k] & (u64::MAX << (i % 64));
            if tail != 0 {
                return Some(k * 64 + tail.trailing_zeros() as usize);
            }
            let j = find(parent, here.len(), k + 1)?;
            Some(j * 64 + here[j].trailing_zeros() as usize)
        }
        find(&self.words, self.n, i).unwrap_or(self.n)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deletion_successors_cross_word_and_level_boundaries() {
        for n in [0, 1, 63, 64, 65, 4095, 4096, 4097, 65_535, 65_536, 262_145] {
            let mut set = Fresh::new(n, &|| {}).unwrap();
            assert_eq!(set.words.capacity() as u64 * 8, Fresh::bytes(n));
            // Delete entire interior words and sparse singletons.
            for i in 0..n {
                if !i.is_multiple_of(131) {
                    set.remove(i);
                }
            }
            for i in 0..=n {
                assert_eq!(set.next(i), (i.div_ceil(131) * 131).min(n));
            }
            for i in (0..n).step_by(131) {
                set.remove(i);
                assert_eq!(set.next(0), (i + 131).min(n));
            }
            // Reuse the now empty hierarchy. Restoring two adjacent
            // ranks exercises the case where no parent changes.
            for i in (0..n).step_by(131).rev() {
                set.insert(i);
                if i + 1 < n {
                    set.insert(i + 1);
                    set.remove(i + 1);
                }
                assert_eq!(set.next(0), i);
            }
            for i in 0..=n {
                assert_eq!(set.next(i), (i.div_ceil(131) * 131).min(n));
            }
        }
    }
}
