//! Map logical PS rows into the retained row stream. Small exclusions
//! store the omitted ordinal itself. Subtracting the number of earlier
//! omissions makes the same sorted array support complement select.
use super::super::super::bits::inspect;
use super::{malformed, Bits, Decoder, Encoder, Span, Work};
use std::io;

pub(super) enum Rows {
    All,
    Empty,
    Dense(Bits),
    Holes { count: usize, pairs: Vec<u64> },
}

fn holes(d: usize) -> usize {
    8 + 8 * d.div_ceil(2)
}

pub(super) fn price(rows: usize, live: usize) -> usize {
    if live == 0 || live == rows {
        0
    } else {
        holes(rows - live).min(Bits::stream_bytes(rows) as usize)
    }
}

fn at(pairs: &[u64], i: usize, w: &mut Work) -> usize {
    (inspect(pairs, i / 2, w) >> (32 * (i % 2))) as u32 as usize
}

fn lower(n: usize, mut before: impl FnMut(usize) -> bool) -> usize {
    let mut lo = 0;
    let mut hi = n;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if before(mid) {
            lo = mid + 1
        } else {
            hi = mid
        }
    }
    lo
}

impl Rows {
    pub(super) fn build(total: usize, rows: &[usize]) -> Self {
        if rows.is_empty() {
            return Self::Empty;
        }
        if rows.len() == total {
            return Self::All;
        }
        let count = total - rows.len();
        if holes(count) >= Bits::stream_bytes(total) as usize {
            return Self::Dense(Bits::starts(total, rows.iter().copied()));
        }
        let mut pairs = vec![0; count.div_ceil(2)];
        let mut current = rows.iter().copied().peekable();
        let mut i = 0;
        for row in 0..total {
            if current.next_if_eq(&row).is_none() {
                pairs[i / 2] |= (row as u64) << (32 * (i % 2));
                i += 1;
            }
        }
        Self::Holes { count, pairs }
    }

    pub(super) fn tag(&self) -> u64 {
        match self {
            Self::All => 0,
            Self::Empty => 1,
            Self::Dense(_) => 2,
            Self::Holes { .. } => 3,
        }
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        match self {
            Self::All | Self::Empty => Ok(()),
            Self::Dense(b) => b.encode(out),
            Self::Holes { count, pairs } => {
                out.header(&[*count as u64])?;
                out.directory(pairs)
            }
        }
    }

    pub(super) fn decode(input: &mut Decoder, total: usize, tag: u64) -> io::Result<Self> {
        match tag {
            0 => Ok(Self::All),
            1 => Ok(Self::Empty),
            2 => {
                let bits = Bits::decode(input, total)?;
                if bits.ones() == 0 || bits.ones() == total {
                    return Err(malformed());
                }
                Ok(Self::Dense(bits))
            }
            3 => {
                let count = input.number()?;
                if count == 0 || count >= total {
                    return Err(malformed());
                }
                let pairs = input.words(count.div_ceil(2))?;
                if count % 2 == 1 && pairs[count / 2] >> 32 != 0 {
                    return Err(malformed());
                }
                let mut w = Work::default();
                for i in 0..count {
                    let q = at(&pairs, i, &mut w);
                    if q >= total || (i > 0 && at(&pairs, i - 1, &mut w) >= q) {
                        return Err(malformed());
                    }
                }
                Ok(Self::Holes { count, pairs })
            }
            _ => Err(malformed()),
        }
    }

    pub(super) fn rank(&self, row: usize, w: &mut Work) -> usize {
        match self {
            Self::All => row,
            Self::Empty => 0,
            Self::Dense(b) => b.rank(row, w),
            Self::Holes { count, pairs } => row - lower(*count, |i| at(pairs, i, w) < row),
        }
    }

    pub(super) fn map(&self, rows: &Span, w: &mut Work) -> Span {
        self.rank(rows.start, w)..self.rank(rows.end, w)
    }

    pub(super) fn missing(&self, i: usize, w: &mut Work) -> usize {
        match self {
            Self::All => unreachable!("no omitted owners"),
            Self::Empty => i,
            Self::Dense(bits) => bits.select(false, i, w),
            Self::Holes { pairs, .. } => at(pairs, i, w),
        }
    }

    pub(super) fn owner(&self, idx: usize, w: &mut Work) -> usize {
        match self {
            Self::All => idx,
            Self::Empty => unreachable!("empty map has no leaf"),
            Self::Dense(b) => b.select(true, idx, w),
            Self::Holes { count, pairs } => idx + lower(*count, |i| at(pairs, i, w) - i <= idx),
        }
    }
}

/// Sequential select of logical PS owners starting at retained ordinal i.
/// A sparse complement keeps one moving boundary through consecutive holes.
pub(super) enum Cursor<'a> {
    Dense(super::super::super::bits::Ones<'a>),
    Linear {
        row: usize,
        holes: usize,
        end: usize,
        pairs: &'a [u64],
    },
}

impl Rows {
    pub(super) fn cursor(&self, i: usize, w: &mut Work) -> Cursor<'_> {
        match self {
            Self::Empty => unreachable!("empty row stream"),
            Self::Dense(bits) => Cursor::Dense(bits.ones_at(i, w)),
            Self::All => Cursor::Linear {
                row: i,
                holes: 0,
                end: 0,
                pairs: &[],
            },
            Self::Holes { count, pairs } => {
                let row = self.owner(i, w);
                Cursor::Linear {
                    row,
                    holes: row - i,
                    end: *count,
                    pairs,
                }
            }
        }
    }
}

impl Cursor<'_> {
    pub(super) fn next(&mut self, w: &mut Work) -> usize {
        match self {
            Self::Dense(bits) => bits.next(w),
            Self::Linear {
                row,
                holes,
                end,
                pairs,
            } => {
                while *holes < *end && at(pairs, *holes, w) == *row {
                    *holes += 1;
                    *row += 1;
                }
                *row += 1;
                *row - 1
            }
        }
    }
}
