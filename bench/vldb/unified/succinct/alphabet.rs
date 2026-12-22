//! Local order-preserving maps from opaque RDF IDs to matrix symbols.
//! All maps, including the compressed low planes, are navigation bytes.
use super::{
    bits::{inspect, Bits},
    image::{malformed, Decoder, Encoder},
};
use crate::contract::Work;
use std::io;
mod witness;
pub(super) use witness::Roles;

mod cuts;

pub(super) enum Alphabet {
    Reduced(Box<Alphabet>, cuts::Map),
    List(Vec<u64>),
    Progression {
        base: u64,
        step: u64,
        len: usize,
    },
    Bitmap {
        base: u64,
        bits: Bits,
    },
    // Missing offsets h become monotone ranks h-i to support both directions.
    Holes {
        base: u64,
        len: usize,
        before: Vec<u64>,
    },
    EliasFano {
        base: u64,
        width: usize,
        high: Bits,
        low: Vec<u64>,
    },
}

fn packed(values: &[u64], bit: usize, width: usize, w: &mut Work) -> u64 {
    let offset = bit % 64;
    let mut value = inspect(values, bit / 64, w) >> offset;
    if offset + width > 64 {
        value |= inspect(values, bit / 64 + 1, w) << (64 - offset);
    }
    value & ((1 << width) - 1)
}

#[derive(Clone, Copy)]
enum Irregular {
    List,
    Holes(usize),
    Bitmap(usize),
    EliasFano {
        width: usize,
        n_high: usize,
        low_words: usize,
    },
}

impl Irregular {
    fn choose(len: usize, last: u64) -> Self {
        if len < 16 {
            return Self::List;
        }
        let absent = last - (len as u64 - 1);
        if absent <= len as u64 / 64 {
            return Self::Holes(absent as usize);
        }
        if last < 4 * len as u64 {
            return Self::Bitmap(last as usize + 1);
        }
        let width = (last / len as u64).ilog2() as usize + 1;
        let n_high = len + (last >> width) as usize;
        let low_words = (width * len).div_ceil(64);
        if low_words + n_high.div_ceil(64) + n_high.div_ceil(512) + 3 >= len {
            Self::List
        } else {
            Self::EliasFano {
                width,
                n_high,
                low_words,
            }
        }
    }
}

// With width < 64, at most one word becomes complete per input.
// The destination never passes the most recently consumed source.
fn recycle_words(mut ids: Vec<u64>, base: u64, width: usize, words: usize) -> Vec<u64> {
    let mask = (1u64 << width) - 1;
    let (mut pending, mut used, mut at) = (0u128, 0, 0);
    for i in 0..ids.len() {
        pending |= u128::from((ids[i] - base) & mask) << used;
        used += width;
        if used >= 64 {
            ids[at] = pending as u64;
            at += 1;
            pending >>= 64;
            used -= 64;
        }
    }
    if used > 0 {
        ids[at] = pending as u64;
        at += 1;
    }
    debug_assert_eq!(at, words);
    ids.truncate(words);
    ids
}

impl Alphabet {
    /// During construction, rank against the full sorted keys to avoid
    /// paying for select during every pass. Drop them after compilation.
    pub fn sorted(ids: Vec<u64>) -> Self {
        let len = ids.len();
        if len == 0 {
            return Self::List(ids);
        }
        let base = ids[0];
        let step = if len == 1 { 1 } else { ids[1] - base };
        if ids.windows(2).all(|pair| pair[1] - pair[0] == step) {
            return Self::Progression { base, step, len };
        }
        Self::List(ids)
    }

    pub fn distinct(mut ids: Vec<u64>) -> Self {
        ids.sort_unstable();
        ids.dedup();
        ids.shrink_to_fit();
        Self::sorted(ids)
    }

    /// An arithmetic proof of coverage. Irregular alphabets decline.
    pub fn covers(&self, other: &Self) -> bool {
        if other.len() == 0 {
            return true;
        }
        let Self::Progression { base, step, len } = self else {
            return false;
        };
        let Self::Progression {
            base: lo,
            step: delta,
            len: n,
        } = other
        else {
            return false;
        };
        lo >= base
            && (lo - base).is_multiple_of(*step)
            && (*n == 1 || delta.is_multiple_of(*step))
            && lo + delta * (*n as u64 - 1) <= base + step * (*len as u64 - 1)
    }

    /// Exact serialized size of an ordered map from its role support.
    pub(super) fn modeled_bytes(len: usize, last: u64, step: Option<u64>) -> u128 {
        if let Some(step) = step {
            return if step == 1 { 24 } else { 32 };
        }
        match Irregular::choose(len, last) {
            Irregular::List => 16 + 8 * len as u128,
            Irregular::Holes(n) => 32 + 8 * n as u128,
            Irregular::Bitmap(n) => 32 + Bits::stream_bytes(n),
            Irregular::EliasFano {
                n_high, low_words, ..
            } => 40 + Bits::stream_bytes(n_high) + 8 * low_words as u128,
        }
    }

    pub(super) fn span_savings(&self) -> u128 {
        if !matches!(self, Self::Reduced(..)) {
            return 0;
        }
        // Span cuts are only offered on a nonprogression list. The two
        // decoded endpoints determine its uncut irregular encoding.
        let mut w = Work::default();
        let last = self.get(self.len() - 1, &mut w) - self.get(0, &mut w);
        let before = Self::modeled_bytes(self.len(), last, None);
        let mut meter = Encoder::begin(None);
        self.encode(&mut meter).expect("size-only writer");
        before - u128::from(meter.size.navigation + meter.size.framing)
    }

    pub fn compact(self) -> Self {
        self.reduce(false)
    }

    /// Both constructors choose the same span cuts. FIFO construction
    /// reuses the input ID array for packed low words after shifting.
    pub(super) fn write_sorted(ids: Vec<u64>, writer: &mut Encoder) -> io::Result<()> {
        Self::sorted(ids).reduce(true).encode(writer)
    }

    fn reduce(self, recycle: bool) -> Self {
        match self {
            Self::List(ids) if std::env::var("TL_SUCCINCT_CUTS").as_deref() == Ok("span") => {
                cuts::Map::collapse(ids, recycle)
            }
            a => a.compress(recycle),
        }
    }

    fn compress(self, recycle: bool) -> Self {
        let Self::List(ids) = self else {
            return self;
        };
        let len = ids.len();
        if len == 0 {
            return Self::List(ids);
        }
        let base = ids[0];
        let (width, n_high, low_words) = match Irregular::choose(len, ids[len - 1] - base) {
            Irregular::List => return Self::List(ids),
            Irregular::Holes(absent) => {
                let mut before = Vec::with_capacity(absent);
                for (i, pair) in ids.windows(2).enumerate() {
                    before.extend(std::iter::repeat_n(
                        i as u64 + 1,
                        (pair[1] - pair[0] - 1) as usize,
                    ));
                }
                return Self::Holes { base, len, before };
            }
            Irregular::Bitmap(n) => {
                let bits = Bits::starts(n, ids.iter().map(|&id| (id - base) as usize));
                return Self::Bitmap { base, bits };
            }
            Irregular::EliasFano {
                width,
                n_high,
                low_words,
            } => (width, n_high, low_words),
        };
        let high = Bits::starts(
            n_high,
            ids.iter()
                .enumerate()
                .map(|(i, &x)| i + ((x - base) >> width) as usize),
        );
        if recycle {
            return Self::EliasFano {
                base,
                width,
                high,
                low: recycle_words(ids, base, width, low_words),
            };
        }
        let mut low = vec![0; low_words];
        for (i, id) in ids.into_iter().enumerate() {
            let x = (id - base) & ((1 << width) - 1);
            let pos = i * width;
            low[pos / 64] |= x << (pos % 64);
            if (pos % 64) + width > 64 {
                low[pos / 64 + 1] |= x >> (64 - pos % 64);
            }
        }
        Self::EliasFano {
            base,
            width,
            high,
            low,
        }
    }

    pub fn len(&self) -> usize {
        match self {
            Self::Reduced(body, _) => body.len(),
            Self::List(ids) => ids.len(),
            Self::Progression { len, .. } | Self::Holes { len, .. } => *len,
            Self::Bitmap { bits, .. } => bits.ones(),
            Self::EliasFano { high, .. } => high.ones(),
        }
    }

    pub fn get(&self, i: usize, w: &mut Work) -> u64 {
        match self {
            Self::Reduced(body, cuts) => cuts.original(body.get(i, w), w),
            Self::List(ids) => inspect(ids, i, w),
            Self::Progression { base, step, .. } => *base + *step * i as u64,
            Self::Bitmap { base, bits } => *base + bits.select(true, i, w) as u64,
            Self::Holes { base, before, .. } => {
                let skipped = before.partition_point(|&h| {
                    w.read_bytes += 8;
                    h <= i as u64
                });
                *base + (i + skipped) as u64
            }
            Self::EliasFano {
                base,
                width,
                high,
                low,
            } => {
                let upper = (high.select(true, i, w) - i) as u64;
                *base + ((upper << width) | packed(low, width * i, *width, w))
            }
        }
    }

    pub fn lower(&self, id: u64, w: &mut Work) -> usize {
        match self {
            Self::Reduced(body, cuts) => body.lower(cuts.lower(id, w), w),
            Self::List(ids) => ids.partition_point(|&x| {
                w.read_bytes += 8;
                x < id
            }),
            Self::Progression { base, step, len } => {
                id.saturating_sub(*base).div_ceil(*step).min(*len as u64) as usize
            }
            Self::Bitmap { base, bits } => {
                bits.rank(id.saturating_sub(*base).min(bits.len() as u64) as usize, w)
            }
            Self::Holes { base, len, before } => {
                let x = id.saturating_sub(*base).min((*len + before.len()) as u64);
                let (mut lo, mut hi) = (0, before.len());
                while lo < hi {
                    let mid = (lo + hi) / 2;
                    if inspect(before, mid, w) + (mid as u64) < x {
                        lo = mid + 1;
                    } else {
                        hi = mid;
                    }
                }
                x as usize - lo
            }
            Self::EliasFano {
                base,
                width,
                high,
                low,
            } => {
                let v = id.saturating_sub(*base);
                let h = (v >> width) as usize;
                let zeros = high.len() - high.ones();
                if h > zeros {
                    return high.ones();
                }
                let cut = |k: usize, w: &mut Work| {
                    if k == 0 {
                        0
                    } else if k > zeros {
                        high.ones()
                    } else {
                        high.select(false, k - 1, w) + 1 - k
                    }
                };
                let (mut lo, mut hi) = (cut(h, w), cut(h + 1, w));
                let target = v & ((1 << width) - 1);
                while lo < hi {
                    let mid = (lo + hi) / 2;
                    if packed(low, width * mid, *width, w) < target {
                        lo = mid + 1;
                    } else {
                        hi = mid;
                    }
                }
                lo
            }
        }
    }

    pub fn lookup(&self, id: u64, w: &mut Work) -> Option<usize> {
        let i = self.lower(id, w);
        (i < self.len() && self.get(i, w) == id).then_some(i)
    }

    pub fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        let n = self.len() as u64;
        match self {
            Self::Reduced(body, cuts) => {
                out.header(&[6, n])?;
                cuts.write(out)?;
                body.encode(out)
            }
            Self::List(ids) => {
                out.header(&[0, n])?;
                out.directory(ids)
            }
            Self::Progression { base, step, .. } => {
                if *step == 1 {
                    out.header(&[1, n])?;
                    out.directory(&[*base])
                } else {
                    out.header(&[2, n])?;
                    out.directory(&[*base, *step])
                }
            }
            Self::Bitmap { base, bits } => {
                out.header(&[3, n, bits.len() as u64])?;
                out.directory(&[*base])?;
                bits.directory(out)
            }
            Self::Holes { base, before, .. } => {
                out.header(&[4, n, before.len() as u64])?;
                out.directory(&[*base])?;
                out.directory(before)
            }
            Self::EliasFano {
                base,
                width,
                high,
                low,
            } => {
                out.header(&[5, n, *width as u64, high.len() as u64])?;
                out.directory(&[*base])?;
                high.directory(out)?;
                out.directory(low)
            }
        }
    }

    pub fn decode(r: &mut Decoder, limit: usize) -> io::Result<Self> {
        Self::read(r, limit, true)
    }

    fn read(r: &mut Decoder, limit: usize, nest: bool) -> io::Result<Self> {
        let mode = r.word()?;
        let len = r.number()?;
        if len > limit || (len == 0) != (limit == 0) || (len == 0 && mode != 0) {
            return Err(malformed());
        }
        match mode {
            6 if nest => cuts::Map::decode(r, len),
            0 => {
                let ids = r.words(len)?;
                if ids.windows(2).any(|pair| pair[0] >= pair[1]) {
                    return Err(malformed());
                }
                Ok(Self::List(ids))
            }
            1 | 2 => {
                let base = r.word()?;
                let step = if mode == 1 { 1 } else { r.word()? };
                if step == 0 || (u64::MAX - base) / step < len as u64 - 1 {
                    return Err(malformed());
                }
                Ok(Self::Progression { base, step, len })
            }
            3 => {
                let n = r.number()?;
                let base = r.word()?;
                if n < len || n > len.saturating_mul(4) || base.checked_add(n as u64 - 1).is_none()
                {
                    return Err(malformed());
                }
                let bits = Bits::decode(r, n)?;
                if !bits.valid_starts(len) {
                    return Err(malformed());
                }
                Ok(Self::Bitmap { base, bits })
            }
            4 => {
                let missing = r.number()?;
                let base = r.word()?;
                if missing > len / 64 || base.checked_add((len + missing) as u64 - 1).is_none() {
                    return Err(malformed());
                }
                let before = r.words(missing)?;
                if !before.is_sorted() || before.last().is_some_and(|&v| v >= len as u64) {
                    return Err(malformed());
                }
                Ok(Self::Holes { base, len, before })
            }
            5 => {
                let width = r.number()?;
                let n = r.number()?;
                let base = r.word()?;
                if !(1..64).contains(&width)
                    || n < len
                    || n - len >= len
                    || (n - len) as u64 > ((u64::MAX - base) >> width)
                {
                    return Err(malformed());
                }
                let words = width.checked_mul(len).ok_or_else(malformed)?.div_ceil(64);
                r.require(Bits::stream_bytes(n) + 8 * words as u128)?;
                let high = Bits::decode(r, n)?;
                let low = r.words(words)?;
                let last = packed(&low, width * (len - 1), width, &mut Work::default());
                if !high.valid_starts(len)
                    || base
                        .checked_add((((n - len) as u64) << width) | last)
                        .is_none()
                {
                    return Err(malformed());
                }
                Ok(Self::EliasFano {
                    base,
                    width,
                    high,
                    low,
                })
            }
            _ => Err(malformed()),
        }
    }
}
