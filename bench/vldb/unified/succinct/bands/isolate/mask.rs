//! One selected object pays for one PS membership set. Store a dense
//! vector or a monotone set with unary bucket sizes and packed offsets.
//! Its length and universe determine all physical extents.
use super::super::super::bits::{inspect, Ones};
use super::{malformed, Bits, Decoder, Encoder, Span, Work};
use std::io;

struct Layout {
    width: usize,
    high: usize,
    low: usize,
}

impl Layout {
    fn size(&self) -> usize {
        Bits::stream_bytes(self.high) as usize + 8 * self.low
    }

    fn price(rows: usize, count: usize) -> Self {
        debug_assert!(count > 0 && count <= rows);
        let floor = (rows / count).ilog2() as usize;
        let mut best = Self {
            width: 0,
            high: rows,
            low: 0,
        };
        for width in [floor, floor + 1] {
            let sparse = Self {
                width,
                high: count + rows.div_ceil(1 << width),
                low: (width * count).div_ceil(64),
            };
            if sparse.size() < best.size() {
                best = sparse;
            }
        }
        best
    }
}

pub(super) fn price(rows: usize, count: usize) -> usize {
    8 + Layout::price(rows, count).size()
}

pub(super) struct Mask {
    high: Bits,
    low: Vec<u64>,
    width: usize,
}

impl Mask {
    pub(super) fn build(rows: usize, hits: &[u32]) -> Self {
        let layout = Layout::price(rows, hits.len());
        let width = layout.width;
        let high = Bits::starts(
            layout.high,
            hits.iter().enumerate().map(|(i, &v)| {
                if width == 0 {
                    v as usize
                } else {
                    i + ((v as usize) >> width)
                }
            }),
        );
        let mut low = vec![0; layout.low];
        if width > 0 {
            for (i, &v) in hits.iter().enumerate() {
                let offset = u64::from(v) & ((1 << width) - 1);
                let pos = i * width;
                low[pos / 64] |= offset << (pos % 64);
                if pos % 64 + width > 64 {
                    low[pos / 64 + 1] |= offset >> (64 - pos % 64);
                }
            }
        }
        Self { high, low, width }
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        self.high.encode(out)?;
        out.payload(&self.low)
    }

    pub(super) fn decode(input: &mut Decoder, rows: usize, count: usize) -> io::Result<Self> {
        if count == 0 || count > rows {
            return Err(malformed());
        }
        let layout = Layout::price(rows, count);
        let high = Bits::decode(input, layout.high)?;
        if high.ones() != count {
            return Err(malformed());
        }
        let low = input.words(layout.low)?;
        let padding = (layout.width * count) % 64;
        if padding > 0 && low[layout.low - 1] >> padding != 0 {
            return Err(malformed());
        }
        let mask = Self {
            high,
            low,
            width: layout.width,
        };
        if mask.width > 0 {
            let mut last = None;
            let mut w = Work::default();
            for (i, pos) in mask.high.positions().enumerate() {
                let row = mask.unpack(pos, i, &mut w);
                if row >= rows || last.is_some_and(|x| x >= row) {
                    return Err(malformed());
                }
                last = Some(row);
            }
        }
        Ok(mask)
    }

    fn low(&self, i: usize, w: &mut Work) -> usize {
        let bit = self.width * i;
        let mut value = inspect(&self.low, bit / 64, w) >> (bit % 64);
        if bit % 64 + self.width > 64 {
            value |= inspect(&self.low, bit / 64 + 1, w) << (64 - bit % 64);
        }
        value as usize & ((1 << self.width) - 1)
    }

    fn unpack(&self, pos: usize, i: usize, w: &mut Work) -> usize {
        if self.width == 0 {
            pos
        } else {
            ((pos - i) << self.width) | self.low(i, w)
        }
    }

    pub(super) fn owner(&self, i: usize, w: &mut Work) -> usize {
        self.unpack(self.high.select(true, i, w), i, w)
    }

    pub(super) fn len(&self) -> usize {
        self.high.ones()
    }

    fn boundary(&self, page: usize, w: &mut Work) -> usize {
        if page == 0 {
            0
        } else {
            self.high.select(false, page - 1, w) - (page - 1)
        }
    }

    fn lower(&self, row: usize, seek: bool, w: &mut Work) -> (usize, bool) {
        let page = row >> self.width;
        let offset = row & ((1 << self.width) - 1);
        let mut i = self.boundary(page, w);
        if !seek && offset == 0 {
            return (i, false);
        }
        let mut j = self.boundary(page + 1, w);
        while i < j {
            let mid = i + (j - i) / 2;
            match self.low(mid, w).cmp(&offset) {
                std::cmp::Ordering::Equal => return (mid, true),
                std::cmp::Ordering::Less => i = mid + 1,
                std::cmp::Ordering::Greater => j = mid,
            }
        }
        (i, false)
    }

    pub(super) fn rank(&self, row: usize, w: &mut Work) -> usize {
        if self.width == 0 {
            self.high.rank(row, w)
        } else {
            self.lower(row, false, w).0
        }
    }

    pub(super) fn hit(&self, row: usize, w: &mut Work) -> bool {
        if self.width == 0 {
            self.high.test(row, w)
        } else {
            self.lower(row, true, w).1
        }
    }

    pub(super) fn map(&self, rows: Span, w: &mut Work) -> Span {
        if self.width != 0 && rows.len() == 1 {
            let (lo, hit) = self.lower(rows.start, true, w);
            lo..lo + usize::from(hit)
        } else {
            self.rank(rows.start, w)..self.rank(rows.end, w)
        }
    }

    fn cursor(&self, span: Span, w: &mut Work) -> Cursor<'_> {
        Cursor {
            mask: self,
            ones: self.high.ones_at(span.start, w),
            span,
        }
    }

    pub(super) fn owners(&self, span: Span, w: &mut Work, mut visit: impl FnMut(usize, &mut Work)) {
        if !span.is_empty() {
            let mut cursor = self.cursor(span, w);
            while let Some(row) = cursor.next(w) {
                visit(row, w);
            }
        }
    }

    fn word_count(&self, x: Span, other: &Self, y: Span, w: &mut Work) -> u64 {
        let mut lo = self.owner(x.start, w).max(other.owner(y.start, w));
        let hi = self.owner(x.end - 1, w).min(other.owner(y.end - 1, w)) + 1;
        let mut count = 0;
        while lo < hi {
            let size = (hi - lo).min(64);
            let z = self.high.slice(lo, size, w) & other.high.slice(lo, size, w);
            count += u64::from(z.count_ones());
            lo += size;
        }
        count
    }

    pub(super) fn intersect(
        &self,
        x: Span,
        other: &Self,
        y: Span,
        w: &mut Work,
        mut emit: Option<&mut super::Sink>,
    ) -> u64 {
        if x.is_empty() || y.is_empty() {
            return 0;
        }
        if self.width == 0 && other.width == 0 && emit.is_none() {
            return self.word_count(x, other, y, w);
        }
        let mut left = self.cursor(x, w);
        let mut right = other.cursor(y, w);
        let (mut a, mut b) = (left.next(w), right.next(w));
        let mut count = 0;
        while let (Some(u), Some(v)) = (a, b) {
            if u == v {
                count += 1;
                if emit.as_mut().is_some_and(|f| !f(u, w)) {
                    break;
                }
            }
            if u <= v {
                a = left.next(w)
            }
            if v <= u {
                b = right.next(w)
            }
        }
        count
    }
}

struct Cursor<'a> {
    mask: &'a Mask,
    ones: Ones<'a>,
    span: Span,
}

impl Cursor<'_> {
    fn next(&mut self, w: &mut Work) -> Option<usize> {
        let i = self.span.next()?;
        let pos = self.ones.next(w);
        Some(self.mask.unpack(pos, i, w))
    }
}
