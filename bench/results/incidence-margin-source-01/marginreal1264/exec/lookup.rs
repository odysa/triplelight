//! Recover an original row degree at an inverse slot, and original
//! column degree at a forward label. Neither table stores an adjacency.
use crate::{
    check,
    margins::{self, Margin},
    seg::Frame,
};
use std::io;

pub(crate) struct Rows {
    starts: Vec<u64>,
    boundary: Vec<u32>,
    filled: u32,
    n: u32,
}
impl Rows {
    fn new(n: u32) -> Self {
        let count = (n as usize).div_ceil(64);
        Self {
            starts: vec![0; count],
            boundary: vec![0; count + 1],
            filled: 0,
            n,
        }
    }
    fn push(&mut self, d: u32) {
        let a = self.filled as usize;
        self.filled += d;
        let end = self.filled as usize;
        self.starts[a / 64] |= 1 << (a & 63);
        // boundary[j] owns the slot immediately before word j, clipped at n.
        let next = if self.filled == self.n {
            end.div_ceil(64)
        } else {
            end / 64
        };
        if next > a / 64 {
            self.boundary[a / 64 + 1..next + 1].fill(d);
        }
    }

    #[inline]
    pub(crate) fn degree(&self, slot: u32) -> u32 {
        let w = (slot >> 6) as usize;
        let word = self.starts[w];
        let mask = u64::MAX >> (63 - (slot & 63));
        let left = word & mask;
        let right = word & !mask;
        if left == 0 {
            self.boundary[w]
        } else if right == 0 {
            self.boundary[w + 1]
        } else {
            right.trailing_zeros() - (63 - left.leading_zeros())
        }
    }

    pub(crate) fn each(&self, mut visit: impl FnMut(u32, u32) -> io::Result<()>) -> io::Result<()> {
        let mut prev = 0;
        for (j, &block) in self.starts.iter().enumerate() {
            let mut marked = block;
            while marked != 0 {
                let at = (j as u32) * 64 + marked.trailing_zeros();
                if at != 0 {
                    visit(prev, at - prev)?;
                }
                prev = at;
                marked &= marked - 1;
            }
        }
        visit(prev, self.n - prev)
    }

    pub(crate) fn bytes(&self) -> usize {
        self.starts.capacity() * 8 + self.boundary.capacity() * 4
    }
}

pub(crate) struct Columns {
    degree: Vec<u8>,
    masks: Vec<u64>,
    offsets: Vec<u32>,
    large: Vec<u32>,
}

impl Columns {
    fn new(g: usize) -> Self {
        Self {
            degree: Vec::with_capacity(g),
            masks: vec![0; g.div_ceil(64)],
            offsets: Vec::with_capacity(g.div_ceil(64)),
            large: Vec::new(),
        }
    }

    fn push(&mut self, d: u32) {
        let j = self.degree.len();
        if j % 64 == 0 {
            self.offsets.push(self.large.len() as u32);
        }
        if d <= 255 {
            self.degree.push(d as u8);
        } else {
            self.degree.push(0);
            self.masks[j / 64] |= 1 << (j & 63);
            self.large.push(d);
        }
    }

    #[inline]
    pub(crate) fn degree(&self, j: usize) -> u32 {
        let d = self.degree[j];
        if d != 0 {
            return d as u32;
        }
        let mask = (1u64 << (j & 63)) - 1;
        let offset = self.offsets[j / 64] + (self.masks[j / 64] & mask).count_ones();
        self.large[offset as usize]
    }

    pub(crate) fn bytes(&self) -> usize {
        self.degree.capacity()
            + 8 * self.masks.capacity()
            + 4 * (self.offsets.capacity() + self.large.capacity())
    }
}

pub(crate) struct Lookup {
    pub rows: Rows,
    pub cols: Columns,
    pub outgoing: Margin,
    pub incoming: Margin,
    pub cursor_bytes: usize,
}

impl Lookup {
    pub(crate) fn build(f: &Frame<'_>) -> io::Result<Self> {
        let mut rows = Rows::new(f.n as u32);
        let mut cols = Columns::new(f.g as usize);
        let (outgoing, incoming, cursor_bytes) =
            margins::extract(f, |d| rows.push(d), |d| cols.push(d))?;
        check(
            rows.filled == f.n as u32 && cols.degree.len() == f.g as usize,
            "lookup coverage",
        )?;
        Ok(Self {
            rows,
            cols,
            outgoing,
            incoming,
            cursor_bytes,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_alignment_and_boundary_degree() {
        for lead in 1..=64 {
            for n in [1, 2, 63, 64, 65, 126, 127, 128, 129, 511, 4097] {
                let lengths = [lead, n, 1, 4, 61, n, 63, 1, 1, 64, 65, 9];
                let total = lengths.iter().sum();
                let mut rows = Rows::new(total);
                let mut source = vec![];
                for d in lengths {
                    rows.push(d);
                    source.extend(std::iter::repeat_n(d, d as usize));
                }
                for i in 0..total {
                    assert_eq!(rows.degree(i), source[i as usize]);
                }
                let mut next = 0;
                rows.each(|i, d| {
                    assert_eq!(i, next);
                    assert_eq!(d, source[i as usize]);
                    next += d;
                    Ok(())
                })
                .unwrap();
                assert_eq!(next, total);
            }
        }
    }

    #[test]
    fn mixed_and_repeated_exceptions() {
        let seq = [1, 255, 256, 257, 64, 1, u32::MAX, 400, 400, 10];
        let mut cols = Columns::new(1000);
        for &n in seq.iter().cycle().take(1000) {
            cols.push(n);
        }
        for i in (0..1000).rev() {
            assert_eq!(cols.degree(i), seq[i % seq.len()]);
        }
    }
}
