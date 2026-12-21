//! Cycle shortcuts for inverse permutation queries, following Munro et al.
//! A shortcut goes back to the previous marked position on the same cycle.
use super::packed::{invalid, Column};
use crate::contract::Work;
use std::io;

const STRIDE: usize = 16;

fn bit(i: usize) -> u64 {
    1_u64 << (i % 64)
}

fn rank(before: u64, word: u64, i: usize) -> usize {
    (before + u64::from((word & (bit(i) - 1)).count_ones())) as usize
}

#[derive(PartialEq)]
pub(super) struct Shortcuts {
    marked: Column,
    prefix: Column,
    previous: Column,
}

impl Shortcuts {
    /// Validate bijectivity while marking. Every newly reached node must
    /// close a cycle at its own start or lead to another unseen node.
    pub fn build(permutation: &Column) -> io::Result<Self> {
        let n = permutation.len();
        if n > 1 && permutation.bytes() == 0 {
            return Err(invalid());
        }
        let mut seen = vec![0_u64; n.div_ceil(64)];
        let mut marked = vec![0_u64; seen.len()];
        let mut work = Work::default();
        for first in 0..n {
            if seen[first / 64] & bit(first) != 0 {
                continue;
            }
            let mut slot = first;
            let mut steps = 0;
            loop {
                if slot >= n || seen[slot / 64] & bit(slot) != 0 {
                    return Err(invalid());
                }
                seen[slot / 64] |= bit(slot);
                if steps % STRIDE == 0 {
                    marked[slot / 64] |= bit(slot);
                }
                steps += 1;
                slot = permutation.get(slot, &mut work) as usize;
                if slot == first {
                    break;
                }
            }
            if steps <= STRIDE {
                marked[first / 64] &= !bit(first);
            }
        }
        drop(seen);
        let mut total = 0;
        let mut prefix = Vec::with_capacity(marked.len());
        for word in &marked {
            prefix.push(total);
            total += u64::from(word.count_ones());
        }
        // Walk each marked gap once. This avoids sorting the sampled links
        // or constructing a full inverse map even transiently.
        let mut previous = vec![0; total as usize];
        for (index, &word) in marked.iter().enumerate() {
            let mut pending = word;
            while pending != 0 {
                let start = 64 * index + pending.trailing_zeros() as usize;
                pending &= pending - 1;
                let mut at = permutation.get(start, &mut work) as usize;
                while marked[at / 64] & bit(at) == 0 {
                    at = permutation.get(at, &mut work) as usize;
                }
                previous[rank(prefix[at / 64], marked[at / 64], at)] = start as u64;
            }
        }
        Ok(Self {
            marked: Column::new(&marked),
            prefix: Column::new(&prefix),
            previous: Column::new(&previous),
        })
    }

    /// Walk to the next mark, jump back one gap and resume toward the
    /// target. The two traversed pieces together fit in one marked gap.
    pub fn inverse(&self, perm: &Column, target: usize, w: &mut Work) -> usize {
        let mut slot = target;
        let mut may_jump = self.previous.len() != 0;
        for _ in 0..STRIDE {
            if may_jump {
                let word = self.marked.get(slot / 64, w);
                if word & bit(slot) != 0 {
                    let r = rank(self.prefix.get(slot / 64, w), word, slot);
                    slot = self.previous.get(r, w) as usize;
                    may_jump = false;
                }
            }
            let next = perm.get(slot, w) as usize;
            if next == target {
                return slot;
            }
            slot = next;
        }
        unreachable!("validated permutation has no gap larger than the stride")
    }

    pub fn columns(&self) -> [&Column; 3] {
        [&self.marked, &self.prefix, &self.previous]
    }

    pub fn read(input: &mut &[u8], perm: &Column) -> io::Result<Self> {
        let result = Self {
            marked: Column::read(input)?,
            prefix: Column::read(input)?,
            previous: Column::read(input)?,
        };
        if result != Self::build(perm)? {
            return Err(invalid());
        }
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn check(links: &[u64]) {
        let perm = Column::new(links);
        let table = Shortcuts::build(&perm).unwrap();
        for (id, &target) in links.iter().enumerate() {
            let mut w = Work::default();
            assert_eq!(table.inverse(&perm, target as usize, &mut w), id);
            assert!(w.read_bytes <= 24 * (2 * STRIDE + 2) as u64);
        }
    }

    fn enumerate(prefix: usize, values: &mut [u64]) {
        if prefix == values.len() {
            check(values);
            return;
        }
        for i in prefix..values.len() {
            values.swap(i, prefix);
            enumerate(prefix + 1, values);
            values.swap(i, prefix);
        }
    }

    #[test]
    fn all_permutations_through_eight() {
        for n in 0..=8 {
            enumerate(0, &mut (0..n).collect::<Vec<_>>());
        }
    }

    #[test]
    fn overlapping_words_and_wraparound_gaps() {
        for n in 1..=321 {
            for step in [1, 2, 3, 7, 16, 19, 63, 64, 65, 101] {
                check(&(0..n).map(|v| (v + step) % n).collect::<Vec<_>>());
            }
        }
        let n = 4096;
        check(&(0..n).map(|v| (v * 5 + 97) % n).collect::<Vec<_>>());
    }

    #[test]
    fn reject_missing_or_invalid_cycles() {
        for edges in [vec![1, 1], vec![0, 1, 3], vec![1, 2, 1], vec![1, 0, 0]] {
            assert!(Shortcuts::build(&Column::new(&edges)).is_err())
        }
        let perm = Column::new(&(0..411).map(|i| (i + 1) % 411).collect::<Vec<_>>());
        let table = Shortcuts::build(&perm).unwrap();
        let mut image = Vec::new();
        for c in table.columns() {
            c.write(&mut image).unwrap()
        }
        assert!(Shortcuts::read(&mut image.as_slice(), &perm).is_ok());
        image[8] ^= 1;
        assert!(Shortcuts::read(&mut image.as_slice(), &perm).is_err());
    }
}
