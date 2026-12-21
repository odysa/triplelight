//! Identity-ordered bit planes per 64 active rows. A symbol-major
//! directory samples cumulative occurrence counts at deterministic
//! page boundaries. Each slot includes the last partial page.
use super::{malformed, width, Decoder, Encoder, Sink, Span, Work};
use std::io;

const MAX_BITS: usize = 12;
const MAX_COUNT: usize = u16::MAX as usize;

#[derive(Clone, Copy)]
struct Layout {
    n: usize,
    sigma: usize,
    bits: usize,
    tiles: usize,
    per_page: usize,
    pages: usize,
}

impl Layout {
    fn new(n: usize, sigma: usize) -> Option<Self> {
        let bits = width(sigma);
        if !(1..=MAX_BITS).contains(&bits) || sigma > n || n > sigma * MAX_COUNT {
            return None;
        }
        let tiles = n.div_ceil(64);
        // Choose a power-of-two number of tiles with target directory
        // at most 10% of one full page. The exact price includes padding.
        let per_page = (5 * sigma).div_ceil(2 * bits).next_power_of_two();
        let pages = tiles.div_ceil(per_page);
        Some(Self {
            n,
            sigma,
            bits,
            tiles,
            per_page,
            pages,
        })
    }
    fn payload(self) -> usize {
        self.tiles * self.bits
    }
    fn samples(self) -> usize {
        (self.pages * self.sigma).div_ceil(4)
    }
    fn slot(self, x: usize, page: usize) -> usize {
        x * self.pages + page
    }
}

pub(super) struct Vertical {
    layout: Layout,
    words: Vec<u64>,
    samples: Vec<u64>,
}

#[inline]
fn equal(words: &[u64], flip: &[u64; MAX_BITS]) -> u64 {
    let mut keep = u64::MAX;
    for (&actual, &mask) in words.iter().zip(flip) {
        keep &= actual ^ mask;
    }
    keep
}

fn flips(x: usize) -> [u64; MAX_BITS] {
    std::array::from_fn(|i| (((x >> i) & 1) as u64).wrapping_sub(1))
}

fn low(bits: usize) -> u64 {
    if bits == 0 {
        0
    } else {
        u64::MAX >> (64 - bits)
    }
}

impl Vertical {
    pub(super) fn price(n: usize, sigma: usize) -> Option<usize> {
        let shape = Layout::new(n, sigma)?;
        Some(8 * (shape.payload() + shape.samples()))
    }

    pub(super) fn build(
        n: usize,
        sigma: usize,
        columns: impl Iterator<Item = impl AsRef<[u32]>>,
    ) -> Self {
        let l = Layout::new(n, sigma).unwrap();
        let mut samples = vec![0u64; l.samples()];
        let mut words = vec![0u64; l.payload()];
        for (sym, col) in columns.enumerate() {
            let hits = col.as_ref();
            assert!(hits.len() <= MAX_COUNT);
            for &coordinate in hits {
                let pos = coordinate as usize;
                let block = (pos / 64) * l.bits;
                let mut value = sym;
                while value != 0 {
                    words[block + value.trailing_zeros() as usize] |= 1 << (pos % 64);
                    value &= value - 1;
                }
            }
            for j in 0..l.pages {
                let ix = l.slot(sym, j);
                let bound = 64 * l.per_page * (j + 1);
                let count = hits.partition_point(|&v| (v as usize) < bound);
                samples[ix / 4] |= (count as u64) << (16 * (ix % 4));
            }
        }
        Self {
            layout: l,
            words,
            samples,
        }
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.payload(&self.words)?;
        out.directory(&self.samples)
    }

    pub(super) fn decode(input: &mut Decoder, n: usize, sigma: usize) -> io::Result<Self> {
        let l = Layout::new(n, sigma).ok_or_else(malformed)?;
        let plane = Self {
            layout: l,
            words: input.words(l.payload())?,
            samples: input.words(l.samples())?,
        };
        plane.validate()?;
        Ok(plane)
    }

    fn validate(&self) -> io::Result<()> {
        let l = self.layout;
        let last = (l.sigma * l.pages) % 4;
        if last > 0 && self.samples[l.samples() - 1] >> (16 * last) != 0 {
            return Err(malformed());
        }
        let mut cumulative = vec![0usize; l.sigma];
        let mut w = Work::default();
        for (i, tile) in self.words.chunks_exact(l.bits).enumerate() {
            let end = (l.n - i * 64).min(64);
            let mut symbols = [0u16; 64];
            for (b, &word) in tile.iter().enumerate() {
                if word & !low(end) != 0 {
                    return Err(malformed());
                }
                let mut set = word;
                while set != 0 {
                    symbols[set.trailing_zeros() as usize] |= 1 << b;
                    set &= set - 1;
                }
            }
            for &value in &symbols[..end] {
                *cumulative.get_mut(value as usize).ok_or_else(malformed)? += 1;
            }
            if (i + 1).is_multiple_of(l.per_page) || i + 1 == l.tiles {
                for (sym, &count) in cumulative.iter().enumerate() {
                    if self.sample(sym, i / l.per_page, &mut w) != count {
                        return Err(malformed());
                    }
                }
            }
        }
        if cumulative.contains(&0) {
            return Err(malformed());
        }
        Ok(())
    }

    #[inline]
    fn sample(&self, x: usize, page: usize, w: &mut Work) -> usize {
        let ix = self.layout.slot(x, page);
        w.read_bytes += 8;
        ((self.samples[ix / 4] >> (16 * (ix % 4))) as u16) as usize
    }

    #[inline]
    fn tile(&self, i: usize) -> &[u64] {
        let lo = i * self.layout.bits;
        &self.words[lo..lo + self.layout.bits]
    }

    #[inline]
    pub(super) fn symbol(&self, r: usize, w: &mut Work) -> usize {
        let mut code = 0;
        w.read_bytes += 8 * self.layout.bits as u64;
        for (i, &word) in self.tile(r / 64).iter().enumerate() {
            code |= (((word >> (r % 64)) & 1) as usize) << i;
        }
        code
    }

    pub(super) fn rank(&self, r: usize, x: usize, w: &mut Work) -> usize {
        let l = self.layout;
        if r == 0 {
            return 0;
        }
        if r == l.n {
            return self.sample(x, l.pages - 1, w);
        }
        let page = (r / 64) / l.per_page;
        let mut total = if page == 0 {
            0
        } else {
            self.sample(x, page - 1, w)
        };
        let flip = flips(x);
        let first = page * l.per_page;
        let stop = r.div_ceil(64);
        w.read_bytes += 8 * (l.bits * (stop - first)) as u64;
        for i in first..stop {
            let valid = low((r - i * 64).min(64));
            total += (equal(self.tile(i), &flip) & valid).count_ones() as usize;
        }
        total
    }

    pub(super) fn owner(&self, x: usize, mut k: usize, w: &mut Work) -> usize {
        let l = self.layout;
        let (mut lo, mut hi) = (0, l.pages);
        while lo < hi {
            let mid = (lo + hi) / 2;
            if self.sample(x, mid, w) <= k {
                lo = mid + 1
            } else {
                hi = mid
            }
        }
        if lo > 0 {
            k -= self.sample(x, lo - 1, w);
        }
        let flip = flips(x);
        for i in lo * l.per_page..((lo + 1) * l.per_page).min(l.tiles) {
            w.read_bytes += 8 * l.bits as u64;
            let mut hits = equal(self.tile(i), &flip);
            let count = hits.count_ones() as usize;
            if k < count {
                for _ in 0..k {
                    hits &= hits - 1;
                }
                return 64 * i + hits.trailing_zeros() as usize;
            }
            k -= count;
        }
        unreachable!("validated occurrence")
    }

    pub(super) fn rows(&self) -> usize {
        self.layout.n
    }

    /// Return up to 64 equality bits starting at an arbitrary offset.
    /// A window crossing a tile boundary pays for both loads.
    pub(super) fn equality(&self, x: usize) -> impl Fn(usize, usize, &mut Work) -> u64 + '_ {
        let target = flips(x);
        move |pos, len, w| {
            debug_assert!(len > 0 && len <= 64 && pos + len <= self.layout.n);
            let offset = pos % 64;
            let index = pos / 64;
            let cost = 8 * self.layout.bits as u64;
            w.read_bytes += cost;
            let mut result = equal(self.tile(index), &target) >> offset;
            if offset + len > 64 {
                w.read_bytes += cost;
                result |= equal(self.tile(index + 1), &target) << (64 - offset);
            }
            result & low(len)
        }
    }

    pub(super) fn join(
        (a, x): (&Self, usize),
        (b, y): (&Self, usize),
        region: Span,
        w: &mut Work,
        mut sink: Option<&mut Sink>,
    ) -> u64 {
        if region.is_empty() {
            return 0;
        }
        debug_assert_eq!(a.rows(), b.rows());
        let left = flips(x);
        let right = flips(y);
        let mut total = 0u64;
        let cost = 8 * (a.layout.bits + b.layout.bits) as u64;
        for t in region.start / 64..region.end.div_ceil(64) {
            w.read_bytes += cost;
            let low_bound = region.start.saturating_sub(64 * t);
            let high_bound = (region.end - 64 * t).min(64);
            let mut common = equal(a.tile(t), &left)
                & equal(b.tile(t), &right)
                & !low(low_bound)
                & low(high_bound);
            if let Some(emit) = sink.as_mut() {
                while common != 0 {
                    total += 1;
                    if !emit(64 * t + common.trailing_zeros() as usize, w) {
                        return total;
                    }
                    common &= common - 1;
                }
            } else {
                total += common.count_ones() as u64;
            }
        }
        total
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample(n: usize, sigma: usize) -> (Vertical, Vec<usize>, Vec<Vec<u32>>) {
        let mut src = vec![];
        let mut occ = vec![vec![]; sigma];
        for r in 0..n {
            let sym = if r < sigma {
                r
            } else {
                (r * 7319 + r / 7) % sigma
            };
            src.push(sym);
            occ[sym].push(r as u32)
        }
        let v = Vertical::build(n, sigma, occ.iter());
        v.validate().unwrap();
        (v, src, occ)
    }

    #[test]
    fn vertical_occurrence_directory_matches_columns_across_partial_tiles() {
        for (n, sigma) in [
            (2, 2),
            (127, 5),
            (129, 65),
            (975, 64),
            (16381, 15),
            (100_003, 390),
            (8171, 4096),
        ] {
            let (v, src, occ) = sample(n, sigma);
            let mut w = Work::default();
            assert_eq!(
                Vertical::price(n, sigma),
                Some(8 * (v.words.len() + v.samples.len()))
            );
            for (i, &sym) in src.iter().enumerate() {
                assert_eq!(v.symbol(i, &mut w), sym);
            }
            for (sym, hits) in occ.iter().enumerate() {
                for r in [
                    0,
                    1,
                    n / 2,
                    n - 1,
                    n,
                    63.min(n),
                    64.min(n),
                    65.min(n),
                    2047.min(n),
                    2048.min(n),
                ] {
                    assert_eq!(
                        v.rank(r, sym, &mut w),
                        hits.partition_point(|&x| (x as usize) < r)
                    );
                }
                for k in [0, hits.len() / 2, hits.len() - 1] {
                    assert_eq!(v.owner(sym, k, &mut w), hits[k] as usize);
                }
            }
            assert_eq!((w.sorted, w.buffered, w.decoded), (0, 0, 0));
        }
    }

    #[test]
    fn vertical_validate_rejects_impossible_counts_padding_and_digits() {
        for (n, sigma) in [(1, 1), (16, 17), (u32::MAX as usize, 5), (65536, 4097)] {
            assert!(Vertical::price(n, sigma).is_none());
        }
        let (mut v, _, _) = sample(129, 5);
        v.samples[0] ^= 1;
        assert!(v.validate().is_err());
        v.samples[0] ^= 1;
        *v.samples.last_mut().unwrap() |= 1 << 63;
        assert!(v.validate().is_err());
        *v.samples.last_mut().unwrap() &= !(1 << 63);
        *v.words.last_mut().unwrap() |= 1 << 63;
        assert!(v.validate().is_err());
        *v.words.last_mut().unwrap() &= !(1 << 63);
        for word in &mut v.words[..3] {
            *word |= 1;
        }
        assert!(v.validate().is_err());
    }

    #[test]
    fn vertical_join_masks_all_padding_and_stops_on_demand() {
        let (a, u, _) = sample(4103, 5);
        let (b, v, _) = sample(4103, 11);
        for (x, y) in [(0, 0), (2, 7), (4, 10), (1, 2)] {
            for range in [0..0, 0..1, 0..4103, 63..313, 64..4032, 1..4099, 17..17] {
                let mut w = Work::default();
                let expected: Vec<_> = range.clone().filter(|&i| u[i] == x && v[i] == y).collect();
                let count = Vertical::join((&a, x), (&b, y), range.clone(), &mut w, None);
                assert_eq!(count, expected.len() as u64);
                for cap in [1, 3, usize::MAX] {
                    let mut got = vec![];
                    let n = Vertical::join(
                        (&a, x),
                        (&b, y),
                        range.clone(),
                        &mut w,
                        Some(&mut |r, _| {
                            got.push(r);
                            got.len() < cap
                        }),
                    );
                    assert_eq!(got.len() as u64, n);
                    assert_eq!(got, expected[..expected.len().min(cap)]);
                }
                assert_eq!((w.sorted, w.buffered, w.decoded), (0, 0, 0));
            }
        }
    }
}
