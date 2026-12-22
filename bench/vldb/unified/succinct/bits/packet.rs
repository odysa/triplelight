//! A level-synchronous inverse for selected object positions.
//! Route each selected word once. Carry popcounts across cheap gaps
//! and keep a sample for the remainder of its block on a paid jump.
//! The query's decision bits undo the radix permutation in reverse.
use super::{inspect, Bits, Matrix, Span, WORDS};
use crate::contract::Work;

impl Bits {
    /// Input and output are strictly increasing physical positions.
    /// Decisions refer to the input sequence, not to physical offsets.
    fn route(&self, src: &[u32], dst: &mut [u32], decisions: &mut [u64], w: &mut Work) -> usize {
        debug_assert!(!self.sparse && self.n <= u32::MAX as usize);
        debug_assert!(src.windows(2).all(|x| x[0] < x[1]));
        let (mut lo, mut hi) = (0, src.len());
        let (mut next, mut prefix) = (0, 0);
        let mut sample = (usize::MAX, 0);
        let mut k = 0;
        while k < src.len() {
            let word = src[k] as usize / 64;
            let gap = word - next;
            if gap > word % 2 {
                let block = word / WORDS;
                if sample.0 != block {
                    sample = (block, inspect(&self.samples, block, w));
                }
                prefix = self.packed_prefix(word, sample.1, w);
            } else if gap != 0 {
                // The missing even word also costs one with a sample.
                prefix += inspect(&self.words, next, w).count_ones() as usize;
            }
            let bits = inspect(&self.words, word, w);
            next = word + 1;
            while k < src.len() && (src[k] as usize) < next * 64 {
                let i = src[k] as usize;
                let mask = 1u64 << (i % 64);
                let r = prefix + (bits & (mask - 1)).count_ones() as usize;
                if bits & mask == 0 {
                    dst[lo] = (i - r) as u32;
                    lo += 1;
                } else {
                    hi -= 1;
                    dst[hi] = (self.n - self.ones + r) as u32;
                    decisions[k / 64] |= 1 << (k % 64);
                }
                k += 1;
            }
            prefix += bits.count_ones() as usize;
        }
        debug_assert_eq!(lo, hi);
        dst[hi..].reverse();
        w.buffered += (src.len() + dst.len() - hi + decisions.len()) as u64;
        lo
    }
}

/// The projection of a consecutive terminal interval is a consecutive
/// subsequence here. The partial terminal is never ranked or partitioned.
fn terminal(positions: &mut [u32], tail: Option<(&Bits, usize)>, w: &mut Work) {
    w.buffered += positions.len() as u64;
    let Some((plane, start)) = tail else {
        positions.fill(0);
        return;
    };
    let (mut at, mut bits) = (usize::MAX, 0);
    for pos in positions {
        let i = (*pos as usize).wrapping_sub(start);
        *pos = if i < plane.n {
            if at != i / 64 {
                at = i / 64;
                bits = inspect(&plane.words, at, w);
            }
            ((bits >> (i % 64)) & 1) as u32
        } else {
            0
        };
    }
}

impl Matrix {
    /// A full low inverse uses each payload word of every layer
    /// containing a one. Sparse source matrices do not participate.
    pub(in super::super) fn mandatory_layers(&self) -> usize {
        debug_assert!(self.fold.is_none() && !self.lsd);
        self.layers.iter().filter(|b| b.ones != 0).count()
    }

    /// Scratch is caller-billed. Reuse it between projected packets,
    /// overwriting every decision before inspecting it.
    pub(in super::super) fn sweep_packet(
        &self,
        r: Span,
        tail: Option<(&Bits, usize)>,
        out: &mut [u32],
        tmp: &mut [u32],
        scratch: &mut [u64],
        w: &mut Work,
    ) {
        let depth = self.layers.len();
        let offset = usize::from(tail.is_some());
        debug_assert!(depth + offset <= 31 && self.fold.is_none() && !self.lsd);
        debug_assert_eq!(r.len(), out.len());
        debug_assert_eq!(r.len(), tmp.len());
        for (x, i) in out.iter_mut().zip(r) {
            *x = i as u32;
        }
        let n = out.len();
        let words = n.div_ceil(64);
        w.buffered += n as u64;
        if depth != 0 {
            w.sorted += n as u64;
        }
        let mut zeros = [0usize; 31];
        let (mut src, mut dst) = (&mut *out, &mut *tmp);
        for (d, plane) in self.layers.iter().enumerate() {
            let decisions = &mut scratch[d * words..(d + 1) * words];
            decisions.fill(0);
            zeros[d] = plane.route(src, dst, decisions, w);
            std::mem::swap(&mut src, &mut dst);
        }
        terminal(src, tail, w);
        for d in (0..depth).rev() {
            let decisions = &scratch[d * words..(d + 1) * words];
            let mut at = [0, zeros[d]];
            let shift = depth - 1 - d + offset;
            for (i, x) in dst.iter_mut().enumerate() {
                let one = ((decisions[i / 64] >> (i % 64)) & 1) as usize;
                *x = src[at[one]] | ((one as u32) << shift);
                at[one] += 1;
            }
            w.buffered += n as u64;
            std::mem::swap(&mut src, &mut dst);
        }
    }
}

impl Matrix {
    pub(in super::super) fn read_packet(
        &self,
        r: Span,
        base: u32,
        out: &mut [u32],
        tmp: &mut [u32],
        scratch: &mut [u64],
        w: &mut Work,
    ) {
        if scratch.is_empty() {
            self.decode_window(r, self.remaining(), base, out, tmp, w);
        } else {
            self.sweep_packet(r, None, out, tmp, scratch, w);
            if base != 0 {
                for x in out.iter_mut() {
                    *x |= base;
                }
                w.buffered += out.len() as u64;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Independent rent/buy DP. Keep both choices at each gap, then
    /// discard the previous block's sample upon crossing a block.
    fn optimum(words: &[usize]) -> u64 {
        let high = 1 << 30;
        let (mut cold, mut hot) = (0, high);
        let (mut block, mut next) = (0, 0);
        for &word in words {
            if block != word / WORDS {
                cold = cold.min(hot);
                hot = high;
                block = word / WORDS;
            }
            let gap = word - next;
            let jump = if gap > 0 { word % 2 } else { 0 };
            hot = (hot + gap).min(hot.min(cold + 1) + jump) + 1;
            cold += gap + 1;
            next = word + 1;
        }
        cold.min(hot) as u64 * 8
    }

    #[test]
    fn carrying_or_buying_matches_the_optimal_two_block_tariff() {
        let plane = Bits::starts(1024, (0..1024).filter(|i| (i * 13 + i / 7) % 17 < 9));
        for mask in 0usize..1 << 16 {
            let words = (0..16).filter(|x| mask & (1 << x) != 0).collect::<Vec<_>>();
            let positions = words
                .iter()
                .map(|&j| (j * 64 + j * 19 % 64) as u32)
                .collect::<Vec<_>>();
            let mut dst = vec![0; positions.len()];
            let mut path = [0];
            let mut w = Work::default();
            let split = plane.route(&positions, &mut dst, &mut path, &mut w);
            assert_eq!(w.read_bytes, optimum(&words));
            let mut next = [0, split];
            for (k, &i) in positions.iter().enumerate() {
                let (b, j) = plane.forward(i as usize, &mut w);
                assert_eq!(((path[0] >> k) & 1) as usize, b);
                assert_eq!(dst[next[b]] as usize, j);
                next[b] += 1;
            }
        }
    }

    #[test]
    fn all_charged_positions_fit_the_plane_and_recursive_comparison() {
        let mut seed = 1u64;
        for n in [1, 8, 9, 63, 64, 65, 127, 129, 511, 512, 513, 1025, 4097] {
            for depth in [0, 1, 2, 7, 14, 31] {
                let values = (0..n)
                    .map(|_| {
                        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                        (seed >> 32) as usize % (1 << depth)
                    })
                    .collect::<Vec<_>>();
                let m = Matrix::new(values.clone(), 1 << depth, false);
                for first in [0, 1, n / 3, n / 2, n - 1, n] {
                    for len in [0, 1, 2, 7, 8, 9, 63, 64, 65, 255, n] {
                        let r = first..n.min(first + len);
                        let mut baseline = Work::default();
                        let old = m.symbols(r.clone(), depth, 0, &mut baseline);
                        let mut w = Work::default();
                        let mut scratch = vec![u64::MAX; r.len().div_ceil(64) * depth];
                        let mut out = vec![!0; r.len()];
                        let mut tmp = out.clone();
                        m.sweep_packet(r.clone(), None, &mut out, &mut tmp, &mut scratch, &mut w);
                        assert_eq!(old, out);
                        assert!(out
                            .iter()
                            .map(|x| *x as usize)
                            .eq(values[r.clone()].iter().copied()));
                        assert!(w.read_bytes <= baseline.read_bytes);
                        assert!(w.read_bytes <= (8 * depth * n.div_ceil(64)) as u64);
                        assert_eq!(w.sorted, if depth > 0 { r.len() as u64 } else { 0 });
                    }
                }
            }
        }
    }
}
