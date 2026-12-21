//! Choose the shortest direct, transposed, dense or margin-only
//! representation from the ranked edge set. All sizes exclude one tag.
use super::{fit::Offset, mask::width, repair, Strategy};
use crate::adaptive::image::guard;
use std::io;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Shape {
    Dense,
    Interval(usize),
    Product,
    Planes {
        major: usize,
        marked: bool,
    },
    Aligned {
        reversed: bool,
        shifted: bool,
        marks: usize,
        moved: usize,
    },
}

impl Shape {
    pub(super) fn tag(self) -> u8 {
        match self {
            Self::Product => 8,
            Self::Interval(side) => 9 + side as u8,
            Self::Dense => 11,
            Self::Planes { major, marked } => 12 + major as u8 + 2 * u8::from(marked),
            Self::Aligned {
                reversed,
                shifted,
                marks,
                moved,
            } => {
                16 * moved.clamp(1, repair::EXTENDED) as u8
                    + marks as u8
                    + 4 * u8::from(reversed)
                    + 8 * u8::from(shifted)
            }
        }
    }

    pub(super) fn parse(tag: u8, extended: Option<u8>) -> io::Result<Self> {
        guard(tag >= 8)?;
        let moved = match (usize::from(tag >> 4), extended) {
            (repair::EXTENDED, Some(count)) => usize::from(count) + repair::EXTENDED,
            (2..=14, None) => usize::from(tag >> 4),
            (0 | 1, None) => 0,
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "invalid support size",
                ))
            }
        };
        Ok(match tag {
            8 => Self::Product,
            9..=10 => Self::Interval(usize::from(tag - 9)),
            11 => Self::Dense,
            12..=15 => Self::Planes {
                major: usize::from(tag & 1),
                marked: tag & 2 != 0,
            },
            _ => Self::Aligned {
                reversed: tag & 4 != 0,
                shifted: tag & 8 != 0,
                marks: usize::from(tag & 3),
                moved,
            },
        })
    }

    pub(super) fn bytes(self, dims: [usize; 2], n: usize) -> usize {
        let step = n.div_ceil(8);
        match self {
            Self::Product => 0,
            Self::Interval(_) => 1,
            Self::Dense => (dims[0] * dims[1]).div_ceil(8),
            Self::Planes { major, marked } => step * (width(dims[1 - major]) + usize::from(marked)),
            Self::Aligned {
                shifted,
                marks,
                moved,
                ..
            } => {
                step * marks.count_ones() as usize + usize::from(shifted) + repair::bytes(n, moved)
            }
        }
    }

    pub(super) fn fit(
        pairs: &[[u32; 2]],
        dims: [usize; 2],
        ends: &[Vec<usize>; 2],
        strategy: Strategy,
    ) -> (Self, usize) {
        let n = pairs.len();
        let marks = ends
            .each_ref()
            .map(|v| v.windows(2).any(|z| z[1] - z[0] != v[1]));
        let planes = |major: usize| Self::Planes {
            major,
            marked: marks[major],
        };
        let mut best = (
            [Self::Dense, planes(0), planes(1)]
                .into_iter()
                .min_by_key(|s| s.bytes(dims, n))
                .unwrap(),
            0,
        );
        if strategy == Strategy::Positions {
            return best;
        }
        if dims[0] * dims[1] == n {
            return (Self::Product, 0);
        }
        let mut admit = |shape: Self, extra: usize| {
            if shape.bytes(dims, n) <= best.0.bytes(dims, n) {
                best = (shape, extra);
            }
        };
        // The extreme lexicographic ranks enclose every distinct
        // observed pair. Equality with n leaves no hole in the interval.
        for major in [0, 1] {
            let rank = |e: &[u32; 2]| e[major] as usize * dims[1 - major] + e[1 - major] as usize;
            let (first, last) = pairs
                .iter()
                .map(rank)
                .fold((usize::MAX, 0), |(lo, hi), x| (lo.min(x), hi.max(x)));
            if last + 1 - first == n {
                admit(Self::Interval(major), first);
                break;
            }
        }
        if matches!(strategy, Strategy::Aligned | Strategy::Repaired) {
            let mask = usize::from(marks[0]) + 2 * usize::from(marks[1]);
            let choice = |f: Offset, moved: usize| Self::Aligned {
                reversed: f.reversed,
                shifted: f.turn != 0,
                marks: mask,
                moved,
            };
            if let Some(offset) = Offset::find(pairs, ends) {
                admit(choice(offset, 0), offset.turn);
            } else if strategy == Strategy::Repaired {
                let lower = mask.count_ones() as usize * n.div_ceil(8) + repair::bytes(n, 2);
                if lower < best.0.bytes(dims, n) {
                    let (offset, moved) = repair::best(pairs, ends);
                    debug_assert!((2..=n).contains(&moved));
                    let shape = choice(offset, moved);
                    if shape.bytes(dims, n) < best.0.bytes(dims, n) {
                        best = (shape, offset.turn);
                    }
                }
            }
        }
        best
    }
}
