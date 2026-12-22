//! Select against increasing ranks in a stable wavelet prefix. Each
//! segment first buys an ordinary select. Bounded gaps advance a cached
//! candidate word. A reset, polarity change or large gap restarts.
use super::{inspect, Bits, Matrix, Work};

#[derive(Default, Clone, Copy)]
struct Selector {
    word: usize,
    pending: u64,
    next: usize,
    polarity: bool,
    anchored: bool,
}

impl Selector {
    fn anchor(&mut self, bits: &Bits, one: bool, rank: usize, w: &mut Work) -> usize {
        let at = bits.select(one, rank, w);
        self.anchored = true;
        self.polarity = one;
        self.next = rank + 1;
        self.word = at / 64;
        let raw = inspect(&bits.words, self.word, w);
        self.pending = (if one { raw } else { !raw }) & ((u64::MAX << 1) << (at % 64));
        at
    }

    #[inline]
    fn select(&mut self, bits: &Bits, one: bool, rank: usize, w: &mut Work) -> usize {
        if !self.anchored || one != self.polarity || rank < self.next || rank - self.next > 128 {
            return self.anchor(bits, one, rank, w);
        }
        let mut skip = rank - self.next;
        let limit = self.word + 8;
        while skip >= self.pending.count_ones() as usize {
            if self.word == limit {
                return self.anchor(bits, one, rank, w);
            }
            skip -= self.pending.count_ones() as usize;
            self.word += 1;
            let raw = inspect(&bits.words, self.word, w);
            self.pending = if one { raw } else { !raw };
        }
        for _ in 0..skip {
            self.pending &= self.pending - 1;
        }
        let at = self.word * 64 + self.pending.trailing_zeros() as usize;
        self.pending &= self.pending - 1;
        self.next = rank + 1;
        at
    }
}

impl Matrix {
    /// Starting at a position after the high prefix, recover its label
    /// bits and source ordinal. Correct for arbitrary jumps. Reuse only
    /// depends on the requested ranks within an individual polarity.
    pub(in super::super::super) fn back_cursor(
        &self,
        remaining: usize,
        reuse: bool,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> (usize, usize) + '_ {
        debug_assert!(!self.lsd || remaining == 0);
        let levels = &self.lower()[..self.lower().len() - remaining];
        debug_assert!(levels.len() <= 32);
        let mut cursors = [Selector::default(); 32];
        if reuse {
            w.buffered += levels.len() as u64;
        }
        move |i, w| {
            let (mut prefix, mut i) = self.inverse_start(i, w);
            for (d, layer) in levels.iter().enumerate().rev() {
                let base = layer.n - layer.ones;
                let one = i >= base;
                let rank = if one { i - base } else { i };
                i = if reuse {
                    cursors[d].select(layer, one, rank, w)
                } else {
                    layer.select(one, rank, w)
                };
                prefix |= (one as usize) << self.shift(d);
            }
            (self.label(prefix), i)
        }
    }
}

impl Bits {
    /// The word and its starting rank suffice for repeated hits,
    /// adjacent words, explicit jumps and a reset at a new predicate.
    pub(in super::super::super) fn owner_cursor(
        &self,
        w: &mut Work,
    ) -> impl FnMut(usize, &mut Work) -> usize + '_ {
        let mut active = None;
        let mut word = 0u64;
        let mut before = 0;
        w.buffered += 1;
        move |i, w| {
            if self.n == self.ones {
                return i;
            }
            let k = i / 64;
            if active != Some(k) {
                before = if active.is_some_and(|prev| prev + 1 == k) {
                    before + word.count_ones() as usize
                } else {
                    self.rank(k * 64, w)
                };
                word = inspect(&self.words, k, w);
                active = Some(k);
            }
            before + (word << (63 - i % 64)).count_ones() as usize - 1
        }
    }
}

impl Matrix {
    /// Recover predicate labels for temporary query ownership maps.
    /// Two byte columns coexist transiently, never a u32 image.
    pub(in super::super::super) fn labels8(&self, n: usize, w: &mut Work) -> Vec<u8> {
        debug_assert!(self.lsd && self.layers.len() <= 8);
        let mut labels = vec![0; n];
        let mut next = vec![0; n];
        if self.layers.is_empty() {
            w.buffered += n as u64;
        }
        self.seed(&mut labels, &mut next, w, |x| x as u8);
        for (shift, layer) in self.lower().iter().enumerate().rev() {
            let zeros = n - layer.ones;
            let mut ones = 0;
            layer.digits::<false>(0..n, w, |i, b| {
                let slot = if b == 0 { i - ones } else { zeros + ones };
                next[i] = labels[slot] | ((b as u8) << shift);
                ones += b;
            });
            w.buffered += n as u64;
            std::mem::swap(&mut labels, &mut next);
        }
        self.close(&mut labels, w, |x| x as u8);
        labels
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn jumps_polarity_resets_and_both_run_tails() {
        let mut w = Work::default();
        for stride in [1, 2, 7, 67, 701] {
            let bits = Bits::starts(4790, (0..4790).step_by(stride));
            let mut cursor = Selector::default();
            for one in [true, false, true] {
                let n = if one { bits.ones } else { bits.n - bits.ones };
                for skip in [1, 3, 126, 129, 1201] {
                    for rank in (0..n).step_by(skip) {
                        assert_eq!(
                            cursor.select(&bits, one, rank, &mut w),
                            bits.select(one, rank, &mut w)
                        );
                    }
                }
            }
            let mut count = bits.owner_cursor(&mut w);
            for skip in [1, 3, 65, 605] {
                for i in (0..bits.len()).step_by(skip) {
                    assert_eq!(count(i, &mut w), bits.owner(i, &mut w));
                }
            }
        }
    }
}
