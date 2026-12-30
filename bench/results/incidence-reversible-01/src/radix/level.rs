//! One stable partition by a fixed-width digit. Symbols are bit-sliced
//! in packets of 64. Internal rank cuts occur every four packets.
use crate::{
    bits::in_word,
    lanes::before,
    lower,
    wire::{Reader, words},
};

pub(super) struct Level {
    n: usize,
    d: usize,
    planes: Vec<u64>,
    cuts: Vec<u16>,
    starts: [u32; 9],
}
impl Level {
    fn empty(n: usize, d: usize) -> Self {
        assert!((1..=300_000_000).contains(&n) && (1..=3).contains(&d) && (d <= 2 || n < 1 << 25));
        Self {
            n,
            d,
            planes: vec![0; n.div_ceil(64) * d],
            cuts: vec![0; (((n - 1) >> 8) << d) * (1 + usize::from(n > 65536))],
            starts: [0; 9],
        }
    }
    pub(super) fn build(n: usize, d: usize, digits: impl ExactSizeIterator<Item = usize>) -> Self {
        let mut out = Self::empty(n, d);
        assert_eq!(digits.len(), n);
        let mut counts = [0u32; 8];
        for (x, t) in digits.enumerate() {
            assert!(t < 1 << d);
            if x > 0 && x & 255 == 0 {
                let offset = ((x >> 8) - 1) << d;
                for (r, &c) in counts[..1 << d].iter().enumerate() {
                    if n <= 65536 {
                        out.cuts[offset + r] = u16::try_from(c).unwrap();
                    } else {
                        let j = 2 * (offset + r);
                        out.cuts[j] = c as u16;
                        out.cuts[j + 1] = (c >> 16) as u16;
                    }
                }
            }
            for bit in 0..d {
                out.planes[(x >> 6) * d + bit] |= (((t >> bit) & 1) as u64) << (x & 63);
            }
            counts[t] += 1;
        }
        out.finish();
        for (r, &c) in counts[..1 << d].iter().enumerate() {
            assert_eq!(out.starts[r + 1] - out.starts[r], c);
        }
        out
    }
    fn finish(&mut self) {
        for t in 0..1 << self.d {
            self.starts[t + 1] = self.starts[t] + self.rank(t, self.n) as u32;
        }
        assert_eq!(self.starts[1 << self.d] as usize, self.n);
    }
    pub(super) fn len(&self) -> usize {
        self.n
    }
    pub(super) fn width(&self) -> usize {
        self.d
    }
    pub(super) fn start(&self, t: usize) -> usize {
        self.starts[t] as usize
    }
    pub(super) fn digit(&self, x: usize) -> usize {
        let mut digit = 0;
        for bit in 0..self.d {
            let w = self.planes[(x >> 6) * self.d + bit];
            digit |= (((w >> (x & 63)) & 1) as usize) << bit;
        }
        digit
    }
    #[inline]
    pub(super) fn mask(&self, b: usize, t: usize) -> u64 {
        let mut m = before(self.n - b * 64);
        for bit in 0..self.d {
            let w = self.planes[b * self.d + bit];
            m &= if t & (1 << bit) != 0 { w } else { !w };
        }
        m
    }
    #[inline]
    pub(super) fn major(&self, block: usize, t: usize) -> usize {
        if block == 0 {
            0
        } else {
            let k = ((block - 1) << self.d) + t;
            if self.n <= 65536 {
                self.cuts[k] as usize
            } else {
                self.cuts[2 * k] as usize | ((self.cuts[2 * k + 1] as usize) << 16)
            }
        }
    }
    #[inline]
    pub(super) fn rank(&self, t: usize, x: usize) -> usize {
        if x == 0 {
            return 0;
        }
        let b = (x - 1) >> 8;
        let mut count = self.major(b, t);
        for p in b * 4..=(x - 1) >> 6 {
            count += (self.mask(p, t) & before(x - 64 * p)).count_ones() as usize;
        }
        count
    }
    pub(super) fn select(&self, t: usize, j: usize) -> usize {
        debug_assert!(j < self.start(t + 1) - self.start(t));
        let b = lower((self.n - 1) >> 8, |k| self.major(k + 1, t) <= j);
        let mut rem = j - self.major(b, t);
        for p in b * 4..(b * 4 + 4).min(self.n.div_ceil(64)) {
            let bits = self.mask(p, t);
            let pop = bits.count_ones() as usize;
            if rem < pop {
                return p * 64 + in_word(bits, rem);
            }
            rem -= pop;
        }
        unreachable!("occurrence outside digit range")
    }
    pub(super) fn heap(&self) -> usize {
        self.planes.capacity() * 8 + self.cuts.capacity() * 2
    }
    pub(super) fn charges(&self) -> [usize; 2] {
        [
            self.planes.len() * 8,
            (self.cuts.len() * 2).next_multiple_of(8),
        ]
    }
    pub(super) fn write(&self, out: &mut Vec<u8>) {
        words(out, &self.planes);
        for &c in &self.cuts {
            out.extend(c.to_le_bytes());
        }
        out.resize(out.len().next_multiple_of(8), 0);
    }
    pub(super) fn reload(r: &mut Reader<'_>, n: usize, d: usize) -> Self {
        let mut out = Self::empty(n, d);
        r.copy_words(&mut out.planes);
        let used = 2 * out.cuts.len();
        let padded = used.next_multiple_of(8);
        let (bytes, remaining) = r.0.split_at(padded);
        assert!(bytes[used..].iter().all(|&x| x == 0));
        for (v, raw) in out.cuts.iter_mut().zip(bytes[..used].chunks_exact(2)) {
            *v = u16::from_le_bytes([raw[0], raw[1]]);
        }
        r.0 = remaining;
        out.finish();
        out
    }
}
