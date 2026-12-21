//! One separator follows each cell's tokens. Row and column directories
//! encode the same cell populations in opposite traversal orders.
use super::super::super::packed::{invalid, Body, Column, Image, Writer};
use crate::contract::Work;
use std::io;

const SAMPLE: usize = 8;
const BITS: usize = SAMPLE * 64;

#[derive(Clone, Copy)]
pub(super) struct Shape {
    n: usize,
    width: usize,
    blocks: usize,
}

impl Shape {
    pub fn new(n: usize) -> io::Result<Self> {
        let digits = usize::BITS - n.saturating_sub(1).leading_zeros();
        let width = 1usize << digits.div_ceil(2).max(6);
        let blocks = n.div_ceil(width);
        let cells = blocks.checked_mul(blocks).ok_or_else(invalid)?;
        n.checked_add(cells).ok_or_else(invalid)?;
        Ok(Self { n, width, blocks })
    }
    pub fn width(self) -> usize {
        self.width
    }
    pub fn blocks(self) -> usize {
        self.blocks
    }
    pub fn len(self) -> usize {
        self.n
    }
    fn size(self, b: usize) -> usize {
        (self.n - b * self.width).min(self.width)
    }
    fn start(self, b: usize) -> usize {
        b * (self.width + self.blocks)
    }
    fn bits(self) -> usize {
        self.n + self.blocks * self.blocks
    }
}

/// The producer writes exactly one distinct mark per cell, including
/// empty cells, with positions given by streaming cumulative counts.
pub(super) struct Marks {
    shape: Shape,
    words: Vec<u64>,
}
impl Marks {
    pub fn new(shape: Shape) -> Self {
        Self {
            shape,
            words: vec![0; shape.bits().div_ceil(64)],
        }
    }
    pub fn close(&mut self, b: usize, cell: usize, total: usize) {
        let i = self.shape.start(b) + total + cell;
        self.words[i / 64] |= 1 << (i % 64);
    }
    pub fn finish(self) -> Directory {
        let n = self.shape.blocks;
        let mut prefix = Writer::new(0, (n * n) as u64);
        let mut total = 0;
        for group in self.words.chunks(SAMPLE) {
            prefix.push(total);
            for word in group {
                total += u64::from(word.count_ones());
            }
        }
        assert_eq!(total, (n * n) as u64);
        Directory {
            shape: self.shape,
            words: Column::words(self.words),
            prefix: prefix.finish(),
        }
    }
}

pub(super) struct Directory {
    shape: Shape,
    words: Column,
    prefix: Column,
}

fn select_word(mut word: u64, mut skip: usize) -> usize {
    debug_assert!(skip < word.count_ones() as usize);
    let mut at = 0;
    for half in [32, 16, 8, 4, 2, 1] {
        let count = (word & ((1u64 << half) - 1)).count_ones() as usize;
        if count <= skip {
            skip -= count;
            word >>= half;
            at += half;
        }
    }
    at
}

impl Directory {
    pub fn register<'a>(&'a self, body: &mut Body<'a>, replica: bool) {
        if replica {
            body.replicas([&self.words]);
        } else {
            body.navigation([&self.words]);
        }
        body.navigation([&self.prefix]);
    }

    fn select(&self, b: usize, index: usize, one: bool, w: &mut Work) -> usize {
        let count = |g: usize, w: &mut Work| {
            let marked = self.prefix.get(g, w) as usize;
            if one {
                marked
            } else {
                g * BITS - marked
            }
        };
        let begin = self.shape.start(b);
        let end = begin + self.shape.size(b) + self.shape.blocks;
        let (mut low, mut high) = (begin / BITS, end.div_ceil(BITS));
        while high - low > 1 {
            let mid = (low + high) / 2;
            if count(mid, w) <= index {
                low = mid;
            } else {
                high = mid;
            }
        }
        let mut skip = index - count(low, w);
        for i in low * SAMPLE..((low + 1) * SAMPLE).min(self.words.len()) {
            let word = self.words.get(i, w);
            let bits = if one { word } else { !word };
            let n = bits.count_ones() as usize;
            if skip < n {
                return i * 64 + select_word(bits, skip);
            }
            skip -= n;
        }
        unreachable!("validated separator rank")
    }

    fn base(&self, b: usize, cell: usize, w: &mut Work) -> usize {
        if cell == 0 {
            return b * self.shape.width;
        }
        let k = b * self.shape.blocks + cell - 1;
        self.select(b, k, true, w) - k
    }

    /// Map the stable within-cell occurrence from one orientation
    /// to the other without enumerating any other member of the cell.
    pub fn transfer(&self, other: &Self, item: usize, w: &mut Work) -> usize {
        let b = item / self.shape.width;
        let marker = self.select(b, item, false, w);
        let c = marker - item - b * self.shape.blocks;
        let inner = item - self.base(b, c, w);
        other.base(c, b, w) + inner
    }

    pub fn read(input: &mut Image<'_>, shape: Shape) -> io::Result<Self> {
        let words = Column::read(input)?;
        let prefix = Column::read(input)?;
        if words.len() != shape.bits().div_ceil(64) || prefix.len() != words.len().div_ceil(SAMPLE)
        {
            return Err(invalid());
        }
        let mut w = Work::default();
        let mut ones = 0u64;
        for i in 0..words.len() {
            if i % SAMPLE == 0 && prefix.get(i / SAMPLE, &mut w) != ones {
                return Err(invalid());
            }
            let word = words.get(i, &mut w);
            if i + 1 == words.len()
                && !shape.bits().is_multiple_of(64)
                && word >> (shape.bits() % 64) != 0
            {
                return Err(invalid());
            }
            ones += u64::from(word.count_ones());
        }
        if ones != (shape.blocks * shape.blocks) as u64 {
            return Err(invalid());
        }
        Ok(Self {
            shape,
            words,
            prefix,
        })
    }

    /// Check all row totals and their exact column transposition
    /// with one cursor per column. Both directories already have the
    /// prescribed total number of marks and valid rank samples.
    pub fn verify(&self, columns: &Self) -> io::Result<()> {
        let f = self.shape.blocks;
        let mut used = vec![0usize; f];
        let (mut next, mut k) = (0, 0);
        let mut w = Work::default();
        for i in 0..self.words.len() {
            let mut pending = self.words.get(i, &mut w);
            while pending != 0 {
                let pos = 64 * i + pending.trailing_zeros() as usize;
                pending &= pending - 1;
                let (r, c) = (k / f, k % f);
                used[c] += pos - next;
                next = pos + 1;
                if c + 1 == f && next != self.shape.start(r) + self.shape.size(r) + f {
                    return Err(invalid());
                }
                if used[c] > self.shape.size(c) {
                    return Err(invalid());
                }
                let mirror = self.shape.start(c) + used[c] + r;
                if columns.words.get(mirror / 64, &mut w) >> (mirror % 64) & 1 == 0 {
                    return Err(invalid());
                }
                k += 1;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_short_word_selects_both_low_and_high_bits() {
        for mask in 0..=u16::MAX {
            let word = u64::from(mask) * 0x0001_0000_0000_0001;
            let mut k = 0;
            for bit in 0..64 {
                if word >> bit & 1 != 0 {
                    assert_eq!(select_word(word, k), bit);
                    k += 1;
                }
            }
        }
    }

    #[test]
    fn matched_margins_do_not_suffice_for_transpose() {
        let shape = Shape::new(128).unwrap();
        let make = |x: usize| {
            let mut marks = Marks::new(shape);
            marks.close(0, 0, x);
            marks.close(0, 1, 64);
            marks.close(1, 0, 64 - x);
            marks.close(1, 1, 64);
            marks.finish()
        };
        for x in 0..=64 {
            let a = make(x);
            for y in 0..=64 {
                assert_eq!(a.verify(&make(y)).is_ok(), x == y);
            }
        }
    }
}
