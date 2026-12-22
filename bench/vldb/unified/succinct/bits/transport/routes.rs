//! A digit names a stream. Avoid a dependent read-modify-write chain
//! through a two-entry counter array by advancing scalar cursors or
//! computing offsets independently within a byte.
use super::{inspect, Bits, Matrix, Span, Work};
use std::sync::OnceLock;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Route {
    Original,
    Twin,
    Byte,
    Narrow,
    Both,
    ByteNarrow,
    Fan,
}

impl Route {
    pub(super) fn configured() -> Self {
        static ROUTE: OnceLock<Route> = OnceLock::new();
        *ROUTE.get_or_init(|| match std::env::var("TL_SUCCINCT_ROUTE").as_deref() {
            Ok("twin") => Self::Twin,
            Ok("byte") => Self::Byte,
            Ok("narrow") => Self::Narrow,
            Ok("both") => Self::Both,
            Ok("byte-narrow") => Self::ByteNarrow,
            Ok("fan") => Self::Fan,
            _ => Self::Original,
        })
    }
}

const OFFSETS: [[u8; 8]; 256] = {
    let mut output = [[0; 8]; 256];
    let mut x = 0;
    while x < 256 {
        let mut next = [0, 8];
        let mut i = 0;
        while i < 8 {
            let b = (x >> i) & 1;
            output[x][i] = next[b];
            next[b] += 1;
            i += 1;
        }
        x += 1;
    }
    output
};

impl Bits {
    pub(super) fn byte_scatter<T: Copy>(
        &self,
        r: Span,
        zeros: usize,
        tags: &[T],
        tmp: &mut [T],
        w: &mut Work,
    ) {
        let mut at = [0, zeros];
        let mut i = r.start;
        while i < r.end {
            let mut word = inspect(&self.words, i / 64, w) >> (i % 64);
            let end = r.end.min((i / 64 + 1) * 64);
            while i + 8 <= end {
                let byte = word as u8;
                let offsets = OFFSETS[byte as usize];
                let source = &tags[i - r.start..i - r.start + 8];
                for k in 0..8 {
                    let lane = offsets[k] as usize;
                    tmp[at[lane >> 3] + (lane & 7)] = source[k];
                }
                let ones = byte.count_ones() as usize;
                at[0] += 8 - ones;
                at[1] += ones;
                word >>= 8;
                i += 8;
            }
            while i < end {
                let b = (word & 1) as usize;
                tmp[at[b]] = tags[i - r.start];
                at[b] += 1;
                word >>= 1;
                i += 1;
            }
        }
    }

    pub(super) fn direct_scatter<T: Copy>(
        &self,
        r: Span,
        zeros: usize,
        tags: &[T],
        tmp: &mut [T],
        w: &mut Work,
    ) {
        let mut ones = 0;
        self.digits::<false>(r, w, |i, b| {
            let dest = if b == 0 { i - ones } else { zeros + ones };
            tmp[dest] = tags[i];
            ones += b;
        });
    }

    fn suffixes(&self, shift: usize, source: &[u16], target: &mut [u16], w: &mut Work) {
        let zeros = self.n - self.ones;
        let mut ones = 0;
        self.digits::<false>(0..self.n, w, |i, b| {
            let k = if b == 0 { i - ones } else { zeros + ones };
            target[i] = source[k] | ((b as u16) << shift);
            ones += b;
        });
        w.buffered += self.n as u64;
    }
}

impl Matrix {
    fn short_digits(&self, n: usize, low: usize, w: &mut Work) -> Vec<u16> {
        let mut suffix = vec![0u16; n];
        let mut next = vec![0u16; n];
        self.seed(&mut suffix, &mut next, w, |x| x as u16);
        for d in (low..self.lower().len()).rev() {
            self.layers[d].suffixes(self.shift(d), &suffix, &mut next, w);
            std::mem::swap(&mut suffix, &mut next);
        }
        self.close(&mut suffix, w, |x| x as u16);
        suffix
    }

    /// The complete LSD predicate support fits one half-word per row.
    pub(in super::super::super) fn short_labels(&self, n: usize, w: &mut Work) -> Vec<u16> {
        debug_assert!(self.lsd && self.layers.len() <= 16);
        if self.layers.is_empty() {
            w.buffered += n as u64;
            return vec![0; n];
        }
        self.short_digits(n, 0, w)
    }

    /// While only 16 bits have been encountered, the two scratch planes
    /// together cost one u32 slot per edge. Widen once and reuse the
    /// freed half-plane for any remaining high digits.
    pub(super) fn narrow(&self, n: usize, w: &mut Work) -> Vec<u32> {
        let low = if self.lsd {
            if self.layers.len() > 16 {
                return self.restore_unpacked(n, w);
            }
            0
        } else {
            self.layers.len().saturating_sub(16)
        };
        let suffix = self.short_digits(n, low, w);
        if (1..=8).contains(&low) && Route::configured() == Route::Fan {
            return super::fan::gather(&self.layers[..low], &suffix, w);
        }
        let mut values = Vec::with_capacity(n);
        values.extend(suffix.into_iter().map(u32::from));
        w.buffered += n as u64;
        if low > 0 {
            let mut tmp = vec![0; n / 2];
            for d in (0..low).rev() {
                self.layers[d].merge(&mut values, &mut tmp, self.shift(d), w);
            }
        }
        values
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn tags_for(start: usize, end: usize) -> Vec<u32> {
        (start..end).map(|i| i as u32).collect()
    }

    #[test]
    fn byte_and_scalar_streams_match_stable_subrange() {
        let positions = (0usize..159).filter(|i| (i.wrapping_mul(53usize) + 13) % 103 < 67);
        let bits = Bits::starts(159, positions);
        for start in 0..70 {
            for end in start..=159 {
                let tags = tags_for(start, end);
                let mut direct = vec![0; tags.len()];
                let mut bytes = vec![0; tags.len()];
                let mut w = Work::default();
                let [zero, _] = bits.split(start..end, &mut w);
                bits.direct_scatter(start..end, zero.len(), &tags, &mut direct, &mut w);
                bits.byte_scatter(start..end, zero.len(), &tags, &mut bytes, &mut w);
                let mut expected = tags;
                expected.sort_by_key(|&i| bits.test(i as usize, &mut w));
                assert_eq!(direct, expected);
                assert_eq!(bytes, expected);
                let mut paired = tags_for(start, end);
                let mut spill = vec![0; zero.len().min(paired.len() - zero.len()) + 1];
                bits.paired(start..end, zero.len(), &mut paired, &mut spill, &mut w);
                assert_eq!(paired, expected);
            }
        }
    }

    #[test]
    fn inverse_promotion_preserves_labels_around_16_bits() {
        for n in [1, 3, 63, 64, 131, 521] {
            for sigma in [
                1, 2, 255, 256, 257, 65536, 65537, 170001, 412300, 1000000, 2000000, 4000000,
                6000000, 12000000,
            ] {
                for lsd in [true, false] {
                    let input = (0..n)
                        .map(|k| (k * 0x1c07usize + 301) % sigma)
                        .collect::<Vec<_>>();
                    let matrix = Matrix::new(input.clone(), sigma, lsd);
                    let values = matrix.narrow(n, &mut Work::default());
                    assert_eq!(
                        values,
                        input.into_iter().map(|i| i as u32).collect::<Vec<_>>()
                    );
                }
            }
        }
    }
}
