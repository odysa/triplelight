//! Local ranks in the union of all moved columns. A PS row missing
//! from the residual must occur in that union. Equal cardinality then
//! proves the union is the exact complement, with no stored directory.
use super::{malformed, price, Bits, Decoder, Encoder, Lanes, Mask, Rows, Span, Work};
use std::io;

pub(super) enum Support {
    Global,
    Complement(usize),
    Window {
        start: usize,
        len: usize,
        derived: bool,
    },
    Union(Mask),
}

impl Support {
    /// Price the support and its representation jointly. A directory
    /// too expensive for independent masks can still pay for total
    /// functions over exactly the same local coordinates.
    pub(super) fn plan(
        rows: usize,
        live: usize,
        columns: &mut [Vec<u32>],
        lanes: bool,
    ) -> (Self, usize, usize) {
        let union = Bits::starts(rows, columns.iter().flatten().map(|&x| x as usize));
        let n = union.ones();
        if !lanes && n == rows {
            return (Self::Global, 0, 0);
        }
        let mut w = Work::default();
        let start = union.select(true, 0, &mut w);
        let interval = union.select(true, n - 1, &mut w) + 1 == start + n;
        let implied = n == rows - live;
        let extra = if implied || n == rows {
            0
        } else if interval {
            8
        } else {
            price(rows, n)
        };
        let total = |u: usize| {
            columns
                .iter()
                .map(|hits| price(u, hits.len()))
                .sum::<usize>()
        };
        let (g, discount) = if lanes {
            Lanes::plan(rows, n, columns).unwrap_or((0, 0))
        } else {
            (0, 0)
        };
        let saved = total(rows).saturating_sub(total(n) + extra - discount);
        if saved == 0 {
            return (Self::Global, 0, 0);
        }
        if n == rows {
            return (Self::Global, saved, g);
        }
        let support = if interval {
            Self::Window {
                start,
                len: n,
                derived: implied,
            }
        } else if implied {
            Self::Complement(n)
        } else {
            let owners: Vec<u32> = union.positions().map(|x| x as u32).collect();
            Self::Union(Mask::build(rows, &owners))
        };
        for row in columns.iter_mut().flatten() {
            *row = if interval {
                *row - start as u32
            } else {
                union.rank(*row as usize, &mut w) as u32
            };
        }
        (support, saved, g)
    }

    pub(super) fn tag(&self) -> u64 {
        match self {
            Self::Global => 0,
            Self::Complement(_) | Self::Window { derived: true, .. } => 1,
            Self::Window { derived: false, .. } => 2,
            Self::Union(_) => 3,
        }
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        match self {
            Self::Global | Self::Complement(_) | Self::Window { derived: true, .. } => Ok(()),
            Self::Window {
                start,
                len,
                derived: false,
            } => out.header(&[*start as u64 | ((*len as u64) << 32)]),
            Self::Union(mask) => {
                out.header(&[mask.len() as u64])?;
                mask.encode(out)
            }
        }
    }

    pub(super) fn decode(
        input: &mut Decoder,
        rows: usize,
        live: &Rows,
        retained: usize,
        tag: u64,
    ) -> io::Result<Self> {
        let omitted = rows - retained;
        match tag {
            0 => Ok(Self::Global),
            1 if omitted > 0 && omitted < rows => {
                let mut w = Work::default();
                let start = live.missing(0, &mut w);
                if live.missing(omitted - 1, &mut w) + 1 == start + omitted {
                    Ok(Self::Window {
                        start,
                        len: omitted,
                        derived: true,
                    })
                } else {
                    Ok(Self::Complement(omitted))
                }
            }
            2 => {
                let header = input.word()?;
                let start = header as u32 as usize;
                let len = (header >> 32) as usize;
                if len <= omitted || len >= rows || start > rows - len {
                    return Err(malformed());
                }
                Ok(Self::Window {
                    start,
                    len,
                    derived: false,
                })
            }
            3 => {
                let len = input.number()?;
                if len <= omitted || len >= rows {
                    return Err(malformed());
                }
                Ok(Self::Union(Mask::decode(input, rows, len)?))
            }
            _ => Err(malformed()),
        }
    }

    pub(super) fn universe(&self, rows: usize) -> usize {
        match self {
            Self::Global => rows,
            Self::Complement(n) | Self::Window { len: n, .. } => *n,
            Self::Union(mask) => mask.len(),
        }
    }

    pub(super) fn rank(&self, row: usize, live: &Rows, w: &mut Work) -> usize {
        match self {
            Self::Global => row,
            Self::Complement(_) => row - live.rank(row, w),
            Self::Window { start, len, .. } => row.saturating_sub(*start).min(*len),
            Self::Union(mask) => mask.rank(row, w),
        }
    }

    pub(super) fn map(&self, rows: &Span, live: &Rows, w: &mut Work) -> Span {
        if let Self::Union(mask) = self {
            return mask.map(rows.clone(), w);
        }
        self.rank(rows.start, live, w)..self.rank(rows.end, live, w)
    }

    pub(super) fn owner(&self, index: usize, live: &Rows, w: &mut Work) -> usize {
        match self {
            Self::Global => index,
            Self::Complement(_) => live.missing(index, w),
            Self::Window { start, .. } => start + index,
            Self::Union(mask) => mask.owner(index, w),
        }
    }
}
