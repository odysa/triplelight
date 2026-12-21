//! Reuse only already-inspected words on a stable source walk.
//! Each cache miss purchases at most the original scalar operation.
//! This matters for short queries where an extra probe cannot amortize.
use super::{inspect, Bits, Matrix, Work};

const BANKS: usize = 16;
const LAYERS: usize = 16;

#[derive(Default, Clone, Copy)]
struct Forward {
    suffix: u64,
    next: u32,
    ones: u32,
}

impl Forward {
    /// next=0 and an empty suffix represent the known empty prefix. A
    /// collision is safe because a coordinate identifies its exact rank
    /// in this layer, irrespective of the caller's predicate history.
    #[inline]
    fn step(&mut self, bits: &Bits, i: usize, w: &mut Work) -> (usize, usize) {
        debug_assert!(bits.n <= u32::MAX as usize && i < bits.n);
        if self.next as usize != i {
            let word = inspect(&bits.words, i / 64, w);
            let below = (1u64 << (i % 64)) - 1;
            let before = bits.ones_before_word(i / 64, w);
            self.ones = before as u32 + (word & below).count_ones();
            self.suffix = word >> (i % 64);
        } else if i.is_multiple_of(64) {
            self.suffix = inspect(&bits.words, i / 64, w);
        }
        let one = (self.suffix & 1) as usize;
        let before = self.ones as usize;
        self.next = (i + 1) as u32;
        self.ones += one as u32;
        self.suffix >>= 1;
        let next = if one == 0 {
            i - before
        } else {
            bits.n - bits.ones + before
        };
        (one, next)
    }
}

#[derive(Default, Clone, Copy)]
struct Inverse {
    pending: u64,
    next: usize,
    base: usize,
    one: bool,
}

impl Inverse {
    /// A gap may be skipped only inside the current word. Even a short
    /// unsuccessful word scan would exceed the scalar cost on a miss.
    #[inline]
    fn step(&mut self, bits: &Bits, one: bool, rank: usize, w: &mut Work) -> usize {
        let skip = rank.wrapping_sub(self.next);
        let at = if self.one == one && skip < self.pending.count_ones() as usize {
            for _ in 0..skip {
                self.pending &= self.pending - 1;
            }
            let at = self.base + self.pending.trailing_zeros() as usize;
            self.pending &= self.pending - 1;
            at
        } else {
            let (at, word) = bits.selected(one, rank, w);
            self.base = at & !63;
            self.one = one;
            self.pending = (if one { word } else { !word }) & ((u64::MAX << 1) << (at % 64));
            at
        };
        self.next = rank + 1;
        at
    }
}

impl Bits {
    pub(in super::super) fn strict_cuts(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> usize + '_ {
        let mut cursor = Inverse::default();
        w.buffered += 1;
        move |s, w| {
            if s == self.ones {
                self.n
            } else if s == 0 || self.n == self.ones {
                s
            } else {
                cursor.step(self, true, s, w)
            }
        }
    }

    pub(in super::super) fn strict_owners(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> usize + '_ {
        let mut carry = self.owner_cursor(w);
        move |i, w| {
            if self.n == self.ones {
                i
            } else if i + 1 == self.n || (i + 1).is_multiple_of(64) {
                // Scalar rank at an endpoint can skip its payload word.
                self.owner(i, w)
            } else {
                carry(i, w)
            }
        }
    }
}

impl Matrix {
    /// Each of the first five layers has a distinct cursor per low-bit
    /// prefix. Subsequent layers multiplex their prefixes modulo BANKS.
    pub(in super::super) fn strict_route(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> (usize, usize) + '_ {
        debug_assert!(self.lsd && self.layers.len() <= LAYERS);
        let mut banks = [[Forward::default(); BANKS]; LAYERS];
        w.buffered += (LAYERS * BANKS) as u64;
        move |mut i, w| {
            let mut key = 0;
            for (d, layer) in self.layers.iter().enumerate() {
                let cursor = &mut banks[d][key % BANKS];
                let (bit, target) = cursor.step(layer, i, w);
                key |= bit << d;
                i = target;
            }
            (key, i)
        }
    }

    pub(in super::super) fn strict_back(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> (usize, usize) + '_ {
        debug_assert!(self.layers.len() <= 32);
        let mut cursors = [Inverse::default(); 32];
        w.buffered += cursors.len() as u64;
        move |mut i, w| {
            let mut key = 0;
            for (d, layer) in self.layers.iter().enumerate().rev() {
                let base = layer.n - layer.ones;
                let one = i >= base;
                let r = if one { i - base } else { i };
                i = cursors[d].step(layer, one, r, w);
                key |= (one as usize) << self.shift(d);
            }
            (key, i)
        }
    }
}

#[cfg(test)]
mod tests;
