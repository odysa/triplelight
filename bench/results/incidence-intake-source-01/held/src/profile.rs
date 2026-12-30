//! Exact Auto page choice for the feed's tagged 29-bit subset. Adapted from
//! the segmented writer's packed.rs. Plan before writing any physical column.
use crate::{fill, word};
use std::io::{self, Write};

// Coordinates and labels are < 2^62. The smallest residual is > -300M.
// Thus the difference of any two residuals is representable in i64.
#[derive(Clone, Copy)]
struct Bounds {
    lo: u64,
    hi: u64,
    left: i64,
    right: i64,
}

impl Bounds {
    const EMPTY: Self = Self {
        lo: u64::MAX,
        hi: 0,
        left: i64::MAX,
        right: i64::MIN,
    };

    #[inline]
    fn push(&mut self, i: usize, value: u64) {
        let delta = value as i64 - i as i64;
        self.lo = self.lo.min(value);
        self.hi = self.hi.max(value);
        self.left = self.left.min(delta);
        self.right = self.right.max(delta);
    }

    fn merge(self, other: Self) -> Self {
        Self {
            lo: self.lo.min(other.lo),
            hi: self.hi.max(other.hi),
            left: self.left.min(other.left),
            right: self.right.max(other.right),
        }
    }

    fn page(self, start: usize, len: usize) -> Page {
        let width = bits(self.hi - self.lo);
        let base = self.left + start as i64;
        let line = bits((self.right - self.left) as u64);
        if base >= 0 && line < width {
            Page {
                base: base as u64,
                width: line,
                slope: 1,
                len,
            }
        } else {
            Page {
                base: self.lo,
                width,
                slope: 0,
                len,
            }
        }
    }
}

const _: () = assert!(size_of::<Bounds>() == 32);

fn bits(x: u64) -> usize {
    (64 - x.leading_zeros()) as usize
}

struct Page {
    base: u64,
    width: usize,
    slope: usize,
    len: usize,
}

impl Page {
    fn words(&self) -> usize {
        (self.len * self.width).div_ceil(64)
    }

    fn encode(
        &self,
        values: &mut impl Iterator<Item = u64>,
        out: &mut impl Write,
    ) -> io::Result<()> {
        if self.width == 0 {
            if self.len != 0 {
                values.nth(self.len - 1).expect("missing constant field");
            }
            return Ok(());
        }
        let mut current = 0;
        let mut offset = 0usize;
        for i in 0..self.len {
            let d = values.next().expect("missing field") - self.base - (self.slope * i) as u64;
            debug_assert!(bits(d) <= self.width);
            current |= d << offset;
            let end = offset + self.width;
            if end >= 64 {
                word(out, current)?;
                current = if end == 64 { 0 } else { d >> (64 - offset) };
            }
            offset = end % 64;
        }
        if offset > 0 {
            word(out, current)?;
        }
        Ok(())
    }
}

fn pages(n: usize, chunks: &[Bounds], h: usize) -> impl Iterator<Item = Page> + '_ {
    chunks
        .chunks(1 << (h - 6))
        .enumerate()
        .map(move |(i, data)| {
            let start = i << h;
            data.iter()
                .copied()
                .reduce(Bounds::merge)
                .unwrap()
                .page(start, (n - start).min(1 << h))
        })
}

pub struct Plan {
    chunks: Vec<Bounds>,
    n: usize,
    base: u64,
    code: usize,
    words: usize,
}

impl Plan {
    pub fn analyze(values: impl ExactSizeIterator<Item = u64>) -> io::Result<Self> {
        let n = values.len();
        let mut chunks = fill(n.div_ceil(64), Bounds::EMPTY)?;
        for (i, v) in values.enumerate() {
            chunks[i / 64].push(i, v);
        }
        Ok(Self::choose(n, chunks))
    }

    // A stable inverse is determined by its destination ordinals. The
    // pricing pass scatters extrema only, never the permutation itself.
    pub fn inverse(labels: &[u32], ends: &mut [u32]) -> io::Result<Self> {
        if labels.is_sorted() {
            return Self::analyze(std::iter::empty());
        }
        let n = labels.len();
        let mut chunks = fill(n.div_ceil(64), Bounds::EMPTY)?;
        scatter(labels, ends, |j, x| chunks[j / 64].push(j, x as u64));
        Ok(Self::choose(n, chunks))
    }

    fn choose(n: usize, mut chunks: Vec<Bounds>) -> Self {
        let all = chunks.iter().copied().fold(Bounds::EMPTY, Bounds::merge);
        let mut base = if n == 0 { 0 } else { all.lo };
        let mut code = bits(all.hi - base);
        let mut best = (n * code).div_ceil(64);
        if n >= 2 && all.left == all.right {
            code = 65;
            best = 0;
        } else {
            for h in 6..=10 {
                let metadata = 2 * n.div_ceil(1 << h);
                if metadata >= best {
                    continue;
                }
                let payload = pages(n, &chunks, h).map(|p| p.words()).sum::<usize>();
                if metadata + payload < best {
                    code = 128 + h;
                    best = metadata + payload;
                    base = payload as u64;
                }
            }
        }
        if code < 128 {
            chunks = Vec::new();
        }
        Self {
            chunks,
            n,
            base,
            code,
            words: best,
        }
    }

    pub fn bytes(&self) -> usize {
        24 + 8 * self.words
    }

    // The caller can only request the stored inverse on a declined packet.
    pub fn needs_slots(&self) -> bool {
        self.n != 0
    }

    pub fn write(
        &self,
        mut values: impl ExactSizeIterator<Item = u64>,
        out: &mut impl Write,
    ) -> io::Result<()> {
        assert_eq!(self.n, values.len());
        for v in [self.n as u64, self.base, self.code as u64] {
            word(out, v)?;
        }
        if self.code == 65 {
            return Ok(());
        }
        if self.code < 128 {
            Page {
                base: self.base,
                width: self.code,
                slope: 0,
                len: self.n,
            }
            .encode(&mut values, out)?;
        } else {
            let h = self.code - 128;
            let mut offset = 0usize;
            for p in pages(self.n, &self.chunks, h) {
                word(out, p.base)?;
                word(out, ((offset << 8) | (p.slope << 7) | p.width) as u64)?;
                offset += p.words();
            }
            assert_eq!(offset as u64, self.base);
            for p in pages(self.n, &self.chunks, h) {
                p.encode(&mut values, out)?;
            }
        }
        assert_eq!(values.len(), 0);
        Ok(())
    }
}

// Walking backward preserves PSO order inside equal object labels. The
// decremented ends become starts. Shift once to restore the input directory.
pub fn scatter(labels: &[u32], ends: &mut [u32], mut emit: impl FnMut(usize, usize)) {
    for (x, &g) in labels.iter().enumerate().rev() {
        let end = &mut ends[g as usize];
        *end -= 1;
        emit(*end as usize, x);
    }
    assert_eq!(ends[0], 0);
    ends.copy_within(1.., 0);
    *ends.last_mut().unwrap() = labels.len() as u32;
}
