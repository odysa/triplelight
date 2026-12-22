//! Consecutive label blocks map to a power of two monotone prefixes.
//! Paired prefixes alone need the terminal digit. Choose a contiguous
//! residue interval in the order reached by stable MSD partitions.
use super::{width, Bits, Code, Terminal};

#[derive(Clone, Copy, Debug)]
pub(in super::super) struct Book {
    // First label in each prefix. Zero bits mark second labels.
    heads: u128,
    pub(super) sigma: usize,
    // Prefixes admitting a second label.
    paired: u64,
    period: usize,
    stride: usize,
    first: usize,
}

impl Book {
    // Every block of period high prefixes has stride labels. Restrict
    // the period to 64 so both directions use bounded word operations.
    pub(in super::super) fn open(sigma: usize, first: usize) -> Option<Self> {
        if !(3..=1usize << 31).contains(&sigma) {
            return None;
        }
        let k = 1usize << (width(sigma) - 1);
        let period = k.min(64);
        let pairs = (sigma - k).div_ceil(k / period);
        if pairs == period || first > period - pairs {
            return None;
        }
        let mut heads = 0;
        let mut paired = 0;
        let mut at = 0;
        let bits = width(period);
        for q in 0..period {
            let r = q.reverse_bits() >> (usize::BITS as usize - bits);
            let selected = (first..first + pairs).contains(&r);
            heads |= 1u128 << at;
            paired |= u64::from(selected) << q;
            at += 1 + usize::from(selected);
        }
        Some(Self {
            sigma,
            heads,
            paired,
            period,
            stride: at,
            first,
        })
    }

    pub(in super::super) fn select<C: Code>(
        values: &[C],
        sigma: usize,
        alternative: u128,
        mode: Terminal,
    ) -> Option<Self> {
        let book = Self::open(sigma, 0)?;
        let base = Bits::stream_bytes(values.len()) * width(sigma) as u128 + 16;
        if matches!(mode, Terminal::Price) && base >= alternative {
            return None;
        }
        let choices = 2 * book.period - book.stride + 1;
        match mode {
            Terminal::First => return Some(book),
            Terminal::Last => return Self::open(sigma, choices - 1),
            Terminal::Price
            | Terminal::Force
            | Terminal::Compose
            | Terminal::Project
            | Terminal::Singleton => (),
        }
        let (selected, active) = book.lightest(values);
        if matches!(mode, Terminal::Price) && base + Bits::stream_bytes(active) >= alternative {
            return None;
        }
        Some(selected)
    }

    pub(in super::super) fn candidate<C: Code>(
        values: &[C],
        sigma: usize,
    ) -> Option<(Self, usize)> {
        Some(Self::open(sigma, 0)?.lightest(values))
    }

    fn lightest<C: Code>(self, values: &[C]) -> (Self, usize) {
        let book = self;
        let sigma = self.sigma;
        let choices = 2 * self.period - self.stride + 1;
        let mut hist = [0usize; 128];
        for &x in values {
            hist[x.value() % book.stride] += 1;
        }
        let (active, first) = (0..choices)
            .map(|first| {
                let b = Self::open(sigma, first).unwrap();
                let active = (0..b.period)
                    .map(|q| {
                        let (i, pair) = b.split(q);
                        if pair {
                            hist[i] + hist[i + 1]
                        } else {
                            0
                        }
                    })
                    .sum::<usize>();
                (active, first)
            })
            .min()
            .unwrap();
        (Self::open(sigma, first).unwrap(), active)
    }

    /// If the high projection ends above the residue bits, every suffix
    /// uses exactly the same book, with an integral number of periods.
    pub(in super::super) fn local(self, suffix: usize) -> Option<Self> {
        let shift = suffix.checked_sub(1 + width(self.period))?;
        Some(Self {
            sigma: self.stride << shift,
            ..self
        })
    }

    pub(in super::super) fn capacity(self) -> usize {
        self.sigma
    }

    pub(in super::super) fn encode(self, x: usize) -> usize {
        let (q, digit) = self.join(x);
        2 * q + digit
    }

    pub(super) fn tag(self) -> usize {
        self.first
    }

    pub(super) fn interval(self) -> (usize, usize, usize) {
        (
            width(self.period),
            self.first,
            self.first + self.stride - self.period,
        )
    }

    /// Return the high prefix and its final bit. This map is strictly
    /// increasing. Each residue in a label block belongs to one prefix.
    pub(super) fn join(self, x: usize) -> (usize, usize) {
        let i = x % self.stride;
        let ordinal = (self.heads & ((1u128 << (i + 1)) - 1)).count_ones() as usize - 1;
        let digit = ((!self.heads >> i) & 1) as usize;
        (x / self.stride * self.period + ordinal, digit)
    }

    /// The first label in prefix q and whether the second is possible.
    pub(super) fn split(self, q: usize) -> (usize, bool) {
        let i = q % self.period;
        let before = (self.paired & ((1u64 << i) - 1)).count_ones() as usize;
        (
            q / self.period * self.stride + i + before,
            self.paired >> i & 1 != 0,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_small_codebooks_are_monotone_and_invertible() {
        for sigma in (0..=258).chain([511, 512, 513, 10_004, 305_877_616, 1 << 31, usize::MAX]) {
            for t in 0..=64 {
                let Some(book) = Book::open(sigma, t) else {
                    continue;
                };
                let k = 1usize << (width(sigma) - 1);
                let mut previous = None;
                for x in
                    (0..sigma.min(128)).chain(sigma.min(128).max(sigma.saturating_sub(128))..sigma)
                {
                    let (q, bit) = book.join(x);
                    let (first, pair) = book.split(q);
                    assert_eq!(first + bit, x);
                    assert!(bit == 0 || pair);
                    assert!(q < k && previous.is_none_or(|y| y < (q, bit)));
                    previous = Some((q, bit));
                }
            }
        }
    }

    #[test]
    fn every_distribution_has_a_short_last_plane_at_the_large_domain_bound() {
        let k = 1usize << 28;
        let n = 1_253_567_798;
        // Fix the first slot in all legal ways. Average frequencies
        // in a residue class bound the lightest weighted interval.
        for r in 1..=9 {
            let sigma = k + r * (k / 64);
            let mut multiplicity = [0; 128];
            let mut choices = 0;
            for t in 0..64 {
                if let Some(book) = Book::open(sigma, t) {
                    choices += 1;
                    for q in 0..64 {
                        let (first, pair) = book.split(q);
                        if pair {
                            multiplicity[first] += 1;
                            multiplicity[first + 1] += 1;
                        }
                    }
                }
            }
            let worst = multiplicity.into_iter().max().unwrap();
            assert!(28 * worst <= 9 * choices);
            if r == 9 {
                assert_eq!((choices, worst), (56, 18));
            }
        }
        assert_eq!(Book::open(305_877_616, 0).unwrap().stride, 73);
        let v = Bits::stream_bytes;
        assert_eq!(v(n) - v(n * 9 / 28) - 16, 119_620_568);
    }
}
