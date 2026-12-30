//! View only the four input arrays needed for the join. Offsets in this
//! module are u64-word offsets unless explicitly named as bits or bytes.
use crate::{Result, ensure};

#[derive(Default)]
pub(crate) struct Reads {
    pub values: u64,
    pub span: u64,
    pub fetches: u64,
}

#[inline(always)]
pub(crate) fn bits<const TRACE: bool>(
    words: &[u64],
    bit: usize,
    width: usize,
    reads: &mut Reads,
) -> u64 {
    if width == 0 {
        return 0;
    }
    let i = bit / 64;
    let k = bit % 64;
    let extra = k + width > 64;
    let mut val = words[i] >> k;
    if extra {
        val |= words[i + 1] << (64 - k);
    }
    if TRACE {
        reads.fetches += 1 + u64::from(extra);
    }
    val & (u64::MAX >> (64 - width))
}

fn take<'a>(src: &mut &'a [u64], n: usize) -> Result<&'a [u64]> {
    let (here, after) = src.split_at_checked(n).ok_or("short frame")?;
    *src = after;
    Ok(here)
}

pub(crate) struct Axis<'a> {
    count: usize,
    base: u64,
    code: usize,
    pages: &'a [u64],
    data: &'a [u64],
}

impl<'a> Axis<'a> {
    fn read(src: &mut &'a [u64], expected: usize) -> Result<Self> {
        let h = take(src, 3)?;
        let (count, base, code) = (h[0] as usize, h[1], h[2] as usize);
        ensure(count == expected, "wrong axis length")?;
        let (entries, size) = match code {
            0..=64 => (0, (count * code).div_ceil(64)),
            65 => {
                ensure(
                    count >= 2 && base.checked_add((count - 1) as u64).is_some(),
                    "bad unit axis",
                )?;
                (0, 0)
            }
            134..=138 => (2 * count.div_ceil(1 << (code - 128)), base as usize),
            _ => return Err("unknown packed axis".into()),
        };
        Ok(Self {
            count,
            base,
            code,
            pages: take(src, entries)?,
            data: take(src, size)?,
        })
    }

    /// One sequential logical pass. Page headers and payload are priced
    /// separately from the frame's already-read fixed descriptors.
    pub(crate) fn scan<const TRACE: bool>(
        &self,
        reads: &mut Reads,
        mut visit: impl FnMut(usize, u64) -> Result<()>,
    ) -> Result<()> {
        if TRACE {
            reads.values += self.count as u64;
            reads.fetches += self.pages.len() as u64;
            reads.span += (self.pages.len() + self.data.len()) as u64;
        }
        if self.code == 65 {
            for i in 0..self.count {
                visit(i, self.base + i as u64)?;
            }
            return Ok(());
        }
        let paged = self.code > 65;
        let len = if paged {
            1 << (self.code - 128)
        } else {
            self.count
        };
        let mut start = 0usize;
        for page in 0..self.count.div_ceil(len) {
            let (base, width, step) = if paged {
                let meta = self.pages[2 * page + 1];
                let width = (meta & 127) as usize;
                ensure(width <= 64 && meta >> 8 == start as u64, "bad page")?;
                (self.pages[2 * page], width, (meta >> 7) & 1)
            } else {
                (self.base, self.code, 0)
            };
            let first = page * len;
            let n = (self.count - first).min(len);
            let end = start + (n * width).div_ceil(64);
            let words = self.data.get(start..end).ok_or("page extent")?;
            for j in 0..n {
                let value = base
                    .checked_add(step * j as u64)
                    .and_then(|a| a.checked_add(bits::<TRACE>(words, j * width, width, reads)))
                    .ok_or("axis value overflow")?;
                visit(first + j, value)?;
            }
            start = end;
        }
        ensure(start == self.data.len(), "unused packed words")
    }
}

pub(crate) struct Frame<'a> {
    pub predicate: u64,
    pub n: usize,
    pub g: usize,
    pub b: usize,
    pub q: usize,
    pub subjects: Axis<'a>,
    pub ends: Axis<'a>,
    pub histogram: &'a [u64],
    pub histogram_bits: usize,
    pub inverse: &'a [u64],
    pub stride: usize,
    pub walk: &'a [u64],
    pub samples: &'a [u64],
}

impl<'a> Frame<'a> {
    fn read(mut src: &'a [u64], p: u64, n: usize) -> Result<Option<Self>> {
        let h = take(&mut src, 15)?;
        let g = h[5] as usize;
        ensure(
            h[0] == u64::from_le_bytes(*b"TLRECT02")
                && h[1..5] == [1, n as u64, p, n as u64]
                && (1..=n).contains(&g)
                && h[6] == u64::from_le_bytes(*b"COARSE01")
                && h[7] == u64::from_le_bytes(*b"TLBLK001")
                && matches!(h[8], 70 | 72 | 73),
            "wrong predicate frame",
        )?;
        if h[8] != 73 {
            return Ok(None);
        }
        let (b, stride, histogram_bits) = (h[9] as usize, h[10] as usize, h[14] as usize);
        ensure(
            (9..=19).contains(&b) && (64..=4096).contains(&stride) && stride.is_power_of_two(),
            "bad stride",
        )?;
        let q = n.div_ceil(1 << b);
        ensure(q <= 1024 && (q > 1 || b == 9), "bad block count")?;
        let subjects = Axis::read(&mut src, n)?;
        let ends = Axis::read(&mut src, g)?;
        let _object_ids = Axis::read(&mut src, g)?;
        let unit = if g > 1 { 65 } else { 0 };
        let k = g as u64;
        ensure(
            take(&mut src, 9)? == [k, 0, unit, k, 1, unit, 0, 0, 0],
            "singleton",
        )?;
        ensure(histogram_bits <= src.len() * 64, "bad histogram length")?;
        let histogram = take(&mut src, histogram_bits.div_ceil(64))?;
        let groups = (g - 1) / stride;
        let walk = take(&mut src, groups)?;
        let samples = take(&mut src, (groups * q * (b + 1)).div_ceil(64))?;
        let inverse = take(&mut src, (n * b).div_ceil(64))?;
        ensure(src.is_empty(), "trailing words")?;
        Ok(Some(Self {
            predicate: p,
            n,
            g,
            b,
            q,
            subjects,
            ends,
            histogram,
            histogram_bits,
            inverse,
            stride,
            walk,
            samples,
        }))
    }
}

pub(crate) struct Catalog<'a> {
    words: &'a [u64],
    start: usize,
    pub count: usize,
    rows: u64,
}

impl<'a> Catalog<'a> {
    pub(crate) fn read(words: &'a [u64]) -> Result<Self> {
        ensure(words.len() >= 4, "missing footer")?;
        let h = &words[words.len() - 4..];
        let (count, rows, bytes) = (h[1] as usize, h[2], h[3] as usize);
        ensure(
            h[0] == u64::from_le_bytes(*b"TLCRS001")
                && (1..=100000).contains(&count)
                && rows <= 1_300_000_000
                && bytes.is_multiple_of(8)
                && bytes / 8 + 4 * (1 + count) == words.len(),
            "bad footer",
        )?;
        Ok(Self {
            words,
            start: bytes / 8,
            count,
            rows,
        })
    }

    pub(crate) fn walk(&self, mut visit: impl FnMut(Frame<'a>) -> Result<()>) -> Result<()> {
        let mut total = 0u64;
        let mut at = 0;
        let mut prev = None;
        for h in self.words[self.start..self.words.len() - 4].chunks_exact(4) {
            let (p, n, off, bytes) = (h[0], h[1] as usize, h[2] as usize, h[3] as usize);
            ensure(
                (1..=300_000_000).contains(&n)
                    && prev.is_none_or(|last| last < p)
                    && off == at * 8
                    && (264..=3 << 30).contains(&bytes)
                    && bytes.is_multiple_of(8)
                    && at + bytes / 8 <= self.start,
                "invalid directory entry",
            )?;
            let end = at + bytes / 8;
            if let Some(f) = Frame::read(&self.words[at..end], p, n)? {
                visit(f)?;
            }
            at = end;
            total += n as u64;
            prev = Some(p);
        }
        ensure(at == self.start && total == self.rows, "directory totals")
    }
}

impl Axis<'_> {
    /// The descriptor and all words of a page are consumed exactly once.
    /// Zero-width runs include a unit axis and any constant packed page.
    pub(crate) fn stream<const TRACE: bool>(
        &self,
        reads: &mut Reads,
        fast: &mut u64,
        mut visit: impl FnMut(crate::stream::Span) -> Result<()>,
    ) -> Result<()> {
        let paged = self.code > 65;
        let per = if paged {
            1 << (self.code - 128)
        } else {
            self.count
        };
        let mut at = 0;
        for page in 0..self.count.div_ceil(per) {
            let (base, width, rises) = if paged {
                let meta = self.pages[2 * page + 1];
                let width = (meta & 127) as usize;
                ensure(width <= 64 && meta >> 8 == at as u64, "bad stream page")?;
                (self.pages[2 * page], width, meta & 128 != 0)
            } else if self.code == 65 {
                (self.base, 0, true)
            } else {
                (self.base, self.code, false)
            };
            let first = page * per;
            let len = (self.count - first).min(per);
            let end = at + (len * width).div_ceil(64);
            let words = self.data.get(at..end).ok_or("stream page extent")?;
            let span = crate::stream::Span {
                first,
                len,
                head: base,
                rises,
            };
            crate::stream::page(span, width, words, &mut visit)?;
            if TRACE && width == 0 {
                *fast += len as u64;
            }
            at = end;
        }
        ensure(at == self.data.len(), "unused stream words")?;
        if TRACE {
            let words = (self.pages.len() + at) as u64;
            reads.values += self.count as u64;
            reads.fetches += words;
            reads.span += words;
        }
        Ok(())
    }
}
