//! The low k bits of high prefixes occupy complete contiguous blocks
//! in bit-reversal order after k final stable MSD partitions.
use super::{Bits, Matrix, Span, Work};

impl Matrix {
    /// Complete terminal bits before reversing the higher MSD layers.
    /// Plane positions remain in the original stable leaf order.
    pub(in super::super) fn restore_tail(
        &self,
        tail: &Bits,
        start: usize,
        out: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) {
        debug_assert!(!self.lsd && self.fold.is_none());
        w.buffered += out.len() as u64;
        for (j, group) in out[start..start + tail.len()].chunks_mut(64).enumerate() {
            let bits = tail.slice(j * 64, group.len(), w);
            for (i, v) in group.iter_mut().enumerate() {
                *v = ((bits >> i) & 1) as u32;
            }
        }
        for (i, layer) in self.layers.iter().rev().enumerate() {
            layer.merge(out, tmp, i + 1, w);
        }
    }

    fn residue_cut(&self, digits: usize, slot: usize) -> usize {
        debug_assert!(!self.lsd && self.fold.is_none() && digits <= self.layers.len());
        let levels = &self.layers[self.layers.len() - digits..];
        if slot == 1 << digits {
            return levels[0].n;
        }
        let mut i = 0;
        let mut w = Work::default();
        for (d, bits) in levels.iter().enumerate() {
            let one = bits.rank(i, &mut w);
            i = if (slot >> d) & 1 == 1 {
                bits.n - bits.ones + one
            } else {
                i - one
            };
        }
        i
    }

    pub(in super::super) fn residues(&self, (digits, lo, hi): (usize, usize, usize)) -> Span {
        self.residue_cut(digits, lo)..self.residue_cut(digits, hi)
    }

    /// Drop the last plane, then keep only the prefix classes that use
    /// its digit. Shift toward lower addresses in the original allocation.
    pub(in super::super) fn clip(&mut self, interval: (usize, usize, usize)) -> (usize, Bits) {
        let Bits {
            mut words, samples, ..
        } = self.layers.pop().unwrap();
        drop(samples);
        let span = self.residues(interval);
        let n = span.len();
        let shift = span.start % 64;
        for dst in 0..n.div_ceil(64) {
            let src = span.start / 64 + dst;
            let mut word = words[src] >> shift;
            if shift > 0 && src + 1 < words.len() {
                word |= words[src + 1] << (64 - shift);
            }
            words[dst] = word;
        }
        words.truncate(n.div_ceil(64));
        if !n.is_multiple_of(64) {
            words[n / 64] &= (1 << (n % 64)) - 1;
        }
        (span.start, Bits::from_words(n, words))
    }
}
