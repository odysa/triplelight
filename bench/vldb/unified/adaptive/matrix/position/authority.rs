//! Replace a local alphabet and transmitted rank planes by one
//! occurrence-ordered ID column when that wins on total payload.
use super::{ends, mark, write_ends, Positions, Shape, Strategy, LIMIT};
use crate::adaptive::{
    image::{guard, Input},
    packed::Endpoints,
};
use std::io;

fn packed(n: usize, span: u64) -> usize {
    8 * (n * (64 - span.leading_zeros() as usize)).div_ceil(64)
}

fn marked(ends: &[usize]) -> bool {
    ends.windows(2).any(|w| w[1] - w[0] != ends[1])
}

/// The unprojected endpoint labels and rank code in each direction
/// are alternatives to a single column in the opposite run order.
fn target(
    labels: &[Vec<u64>; 2],
    ends: &[Vec<usize>; 2],
    n: usize,
    ordinary: usize,
) -> Option<usize> {
    let mut winner = None;
    let mut gain = 0;
    for (i, values) in labels.iter().enumerate() {
        let span = values.last().unwrap() - values[0];
        if span == 0 {
            continue;
        }
        let prior = packed(values.len(), span - (values.len() as u64 - 1)) + ordinary;
        let direct = packed(n, span) + usize::from(marked(&ends[1 - i])) * n.div_ceil(8);
        if prior.saturating_sub(direct) > gain {
            winner = Some(i);
            gain = prior - direct;
        }
    }
    winner
}

impl Positions {
    /// Derive the bit-sliced occurrence ranks for local consumption.
    /// Their source column is already part of the opposite axis.
    fn generated(dims: [usize; 2], major: usize, marks: &[u8], ranks: &[u8]) -> Self {
        let n = ranks.len();
        let step = n.div_ceil(8);
        let shape = Shape::Planes {
            major,
            marked: !marks.is_empty(),
        };
        let mut data = vec![0u8; shape.bytes(dims, n)];
        data[..marks.len()].copy_from_slice(marks);
        for (i, &rank) in ranks.iter().enumerate() {
            let mut bits = rank;
            while bits != 0 {
                let lane = bits.trailing_zeros() as usize;
                mark(&mut data[marks.len() + lane * step..], i);
                bits &= bits - 1;
            }
        }
        Self {
            dims,
            n,
            shape,
            data: data.into_boxed_slice(),
            stored: marks.len(),
        }
    }

    pub(in crate::adaptive::matrix) fn owned(
        labels: &[Vec<u64>; 2],
        pairs: &[[u32; 2]],
    ) -> (Endpoints, Self) {
        let n = pairs.len();
        let dims = labels.each_ref().map(Vec::len);
        let ends = [0, 1].map(|i| ends(pairs, i, dims[i]));
        let (shape, extra) = Shape::fit(pairs, dims, &ends, Strategy::Repaired);
        let Some(minor) = target(labels, &ends, n, shape.bytes(dims, n)) else {
            return (
                Endpoints::new(labels, None),
                Self::assemble(pairs, dims, ends, shape, extra),
            );
        };
        let major = 1 - minor;
        let mut offsets = ends[major].clone();
        let mut ranks = vec![0u8; n];
        for e in pairs {
            let i = &mut offsets[e[major] as usize];
            ranks[*i] = e[minor] as u8;
            *i += 1;
        }
        let mut marks = Vec::new();
        if marked(&ends[major]) {
            marks.resize(n.div_ceil(8), 0);
            write_ends(&mut marks, &ends[major]);
        }
        let axes = Endpoints::new(labels, Some((minor, &ranks)));
        (axes, Self::generated(dims, major, &marks, &ranks))
    }

    pub(in crate::adaptive::matrix) fn recover(
        src: &mut Input,
        dims: [usize; 2],
        tag: u8,
        minor: usize,
        ranks: &[u8],
    ) -> io::Result<Self> {
        let n = ranks.len();
        guard(
            (1..=LIMIT).contains(&n) && (12..=15).contains(&tag) && usize::from(tag & 1) != minor,
        )?;
        let marks = if tag & 2 != 0 {
            src.take(n.div_ceil(8))?
        } else {
            &[]
        };
        let grid = Self::generated(dims, 1 - minor, marks, ranks);
        guard(grid.valid())?;
        Ok(grid)
    }
}
