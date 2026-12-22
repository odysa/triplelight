//! One ordered position per edge in a small predicate fragment.
//! The opposite endpoint is either implicit from its own ordered
//! occurrence partition, or named by a set of vertical bit lanes.
mod authority;
pub(in crate::adaptive) use authority::Assignment;
mod cycles;
mod fit;
mod mask;
mod prefix;
mod product;
pub(in crate::adaptive) use product::{FactorCost, Partition};
mod repair;
mod shape;
#[cfg(test)]
mod tests;
mod turn;

use crate::adaptive::image::{guard, Field, Input, Sink};
use crate::adaptive::Strategy;
use crate::contract::Work;
use fit::Offset;
use mask::width;
pub(super) use mask::Mask;
use mask::{bit, canonical, mark, Runs};
use shape::Shape;
use std::{io, ops::Range};

pub(in crate::adaptive) const LIMIT: usize = 256;

pub(crate) struct Positions {
    dims: [usize; 2],
    n: usize,
    shape: Shape,
    data: Box<[u8]>,
    stored: usize,
}

fn ends(pairs: &[[u32; 2]], side: usize, labels: usize) -> Vec<usize> {
    let mut out = vec![0; labels + 1];
    for e in pairs {
        out[e[side] as usize + 1] += 1;
    }
    for j in 1..out.len() {
        out[j] += out[j - 1];
    }
    out
}

fn write_ends(lane: &mut [u8], prefix: &[usize]) {
    for &end in &prefix[1..] {
        mark(lane, end - 1);
    }
}

impl Positions {
    pub(super) fn build(pairs: &[[u32; 2]], dims: [usize; 2], strategy: Strategy) -> Self {
        let n = pairs.len();
        assert!((1..=LIMIT).contains(&n));
        let ends = [0, 1].map(|a| ends(pairs, a, dims[a]));
        let (shape, extra) = Shape::fit(pairs, dims, &ends, strategy);
        Self::assemble(pairs, dims, ends, shape, extra)
    }

    fn assemble(
        pairs: &[[u32; 2]],
        dims: [usize; 2],
        mut ends: [Vec<usize>; 2],
        shape: Shape,
        extra: usize,
    ) -> Self {
        let n = pairs.len();
        let mut data = vec![0u8; shape.bytes(dims, n)];
        let step = n.div_ceil(8);
        match shape {
            Shape::Dense => {
                for &[s, o] in pairs {
                    mark(&mut data, s as usize * dims[1] + o as usize);
                }
            }
            Shape::Product => {}
            Shape::Interval(_) => data[0] = extra as u8,
            Shape::Aligned {
                shifted,
                reversed,
                marks,
                moved,
            } => {
                let mut at = 0;
                if moved >= repair::EXTENDED {
                    data[at] = (moved - repair::EXTENDED) as u8;
                    at += 1;
                }
                if shifted {
                    data[at] = extra as u8;
                    at += 1;
                }
                for (side, v) in ends.iter().enumerate() {
                    if marks & (1 << side) != 0 {
                        write_ends(&mut data[at..at + step], v);
                        at += step;
                    }
                }
                if moved != 0 {
                    let offset = Offset {
                        turn: extra,
                        reversed,
                    };
                    repair::write(&mut data[at..], pairs, &ends, offset, moved);
                }
            }
            Shape::Planes { major, marked } => {
                if marked {
                    write_ends(&mut data[..step], &ends[major]);
                }
                let lanes = &mut data[usize::from(marked) * step..];
                // Overwrite the chosen prefix sums with stable cursors.
                // The input is in SO order, hence ties on either axis
                // retain ascending order on the other axis.
                for pair in pairs {
                    let pos = &mut ends[major][pair[major] as usize];
                    let mut value = pair[1 - major];
                    while value != 0 {
                        let j = value.trailing_zeros() as usize;
                        mark(&mut lanes[step * j..], *pos);
                        value &= value - 1;
                    }
                    *pos += 1;
                }
            }
        }
        Self {
            dims,
            n,
            shape,
            stored: data.len(),
            data: data.into_boxed_slice(),
        }
    }

    fn step(&self) -> usize {
        self.n.div_ceil(8)
    }

    fn runs(&self, side: usize) -> Runs<'_> {
        let start = match self.shape {
            Shape::Aligned {
                marks,
                shifted,
                moved,
                ..
            } if marks & (1 << side) != 0 => Some(
                usize::from(moved >= repair::EXTENDED)
                    + usize::from(shifted)
                    + side * (marks & 1) * self.step(),
            ),
            Shape::Planes {
                major,
                marked: true,
            } if major == side => Some(0),
            _ => None,
        };
        let lane = start.map(|at| &self.data[at..at + self.step()]);
        Runs::new(self.n, self.dims[side], lane)
    }

    fn offset(&self, w: &mut Work) -> Offset {
        let Shape::Aligned {
            reversed,
            shifted,
            moved,
            ..
        } = self.shape
        else {
            unreachable!()
        };
        w.read_bytes += u64::from(shifted);
        Offset {
            turn: if shifted {
                self.data[usize::from(moved >= repair::EXTENDED)] as usize
            } else {
                0
            },
            reversed,
        }
    }

    fn cycles(&self, moved: usize) -> cycles::Cycles<'_> {
        let len = repair::bytes(self.n, moved) - usize::from(moved >= repair::EXTENDED);
        cycles::Cycles::new(&self.data[self.data.len() - len..], moved, self.n)
    }

    fn lanes(&self) -> impl Iterator<Item = &[u8]> {
        let Shape::Planes { marked, .. } = self.shape else {
            unreachable!()
        };
        self.data[usize::from(marked) * self.step()..].chunks_exact(self.step())
    }

    fn target(&self, pos: usize, w: &mut Work) -> usize {
        let mut value = 0;
        for (j, lane) in self.lanes().enumerate() {
            value |= usize::from(bit(lane, pos, w)) << j;
        }
        value
    }

    fn select(&self, rank: usize, w: &mut Work) -> Mask {
        let mut active = Mask::default();
        active.interval(0..self.n);
        for (j, lane) in self.lanes().enumerate() {
            active.filter(lane, rank & (1 << j) != 0, w);
        }
        active
    }

    fn fringe(&self, major: usize, side: usize, id: usize, w: &mut Work) -> Range<usize> {
        let width = self.dims[1 - major];
        w.read_bytes += 1;
        let start = self.data[0] as usize;
        let end = start + self.n;
        if major == side {
            let base = id * width;
            start.saturating_sub(base)..(end - base).min(width)
        } else {
            start.saturating_sub(id).div_ceil(width)..(end - id).div_ceil(width)
        }
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        id: usize,
        limits: Range<usize>,
        w: &mut Work,
    ) -> Mask {
        let mut out = Mask::default();
        let other = 1 - side;
        let d = self.dims[other];
        w.read_bytes += 1;
        match self.shape {
            Shape::Product => out.interval(0..d),
            Shape::Interval(major) => out.interval(self.fringe(major, side, id, w)),
            Shape::Dense => {
                for label in limits.clone() {
                    let i = if side == 0 {
                        id * d + label
                    } else {
                        label * self.dims[1] + id
                    };
                    if bit(&self.data, i, w) {
                        out.insert(label);
                    }
                }
            }
            Shape::Planes { major, .. } => {
                let owners = self.runs(major);
                if side == major {
                    for i in owners.interval(id, w) {
                        out.insert(self.target(i, w));
                    }
                } else {
                    let mut hits = self.select(id, w);
                    while let Some(i) = hits.next() {
                        out.insert(owners.owner(i, w));
                    }
                }
            }
            Shape::Aligned { moved, .. } if moved != 0 => {
                let r = self.runs(side).interval(id, w);
                out = self
                    .cycles(moved)
                    .stripe(self.offset(w), side, r, self.runs(other), w);
            }
            Shape::Aligned { .. } => {
                let r = self.runs(side).interval(id, w);
                let start = self.offset(w).start(side, r.start, r.end, self.n);
                let first = self.runs(other).owner(start, w);
                let end = first + r.len();
                out.interval(first..end.min(d));
                out.interval(0..end.saturating_sub(d));
            }
        }
        out.intersect(limits);
        out
    }

    pub(super) fn degree(&self, side: usize, id: usize, w: &mut Work) -> u64 {
        w.read_bytes += 1;
        let other = self.dims[1 - side];
        let result = match self.shape {
            Shape::Product => other,
            Shape::Interval(major) => self.fringe(major, side, id, w).len(),
            Shape::Planes { major, .. } if side != major => self.select(id, w).count(),
            Shape::Dense => self.stripe(side, id, 0..other, w).count(),
            _ => self.runs(side).interval(id, w).len(),
        };
        result as u64
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&[self.shape.tag()], Field::Frame)?;
        sink.put(&self.data[..self.stored], Field::Data)
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2], n: usize, tag: u8) -> io::Result<Self> {
        guard((1..=LIMIT).contains(&n) && dims.iter().all(|&d| (1..=n).contains(&d)))?;
        let extended = if usize::from(tag >> 4) == repair::EXTENDED {
            Some(src.u8()?)
        } else {
            None
        };
        let shape = Shape::parse(tag, extended)?;
        let size = shape.bytes(dims, n);
        let data = if let Some(count) = extended {
            let mut bytes = Vec::with_capacity(size);
            bytes.push(count);
            bytes.extend_from_slice(src.take(size - 1)?);
            bytes.into_boxed_slice()
        } else {
            src.take(size)?.into()
        };
        let grid = Self {
            dims,
            n,
            shape,
            stored: data.len(),
            data,
        };
        guard(grid.valid())?;
        Ok(grid)
    }

    fn valid(&self) -> bool {
        let mut w = Work::default();
        let n = self.n;
        match self.shape {
            Shape::Product => self.dims[0] * self.dims[1] == n,
            Shape::Interval(major) => {
                let width = self.dims[1 - major];
                let total = self.dims[major] * width;
                let offset = self.data[0] as usize;
                offset < width && (total - width + 1..=total).contains(&(offset + n))
            }
            Shape::Dense => {
                if !canonical(&self.data, self.dims[0] * self.dims[1]) {
                    return false;
                }
                let mut used = [Mask::default(); 2];
                let mut count = 0;
                for i in 0..self.dims[0] * self.dims[1] {
                    if bit(&self.data, i, &mut w) {
                        used[0].insert(i / self.dims[1]);
                        used[1].insert(i % self.dims[1]);
                        count += 1;
                    }
                }
                count == n && used.map(Mask::count) == self.dims
            }
            Shape::Planes { major, .. } => {
                let runs = self.runs(major);
                let d = self.dims[1 - major];
                if !runs.valid()
                    || !self.lanes().all(|lane| canonical(lane, n))
                    || self.lanes().count() != width(d)
                {
                    return false;
                }
                let mut seen = Mask::default();
                for row in 0..self.dims[major] {
                    let mut previous = None;
                    for i in runs.interval(row, &mut w) {
                        let target = self.target(i, &mut w);
                        if target >= d || previous.is_some_and(|prev| prev >= target) {
                            return false;
                        }
                        seen.insert(target);
                        previous = Some(target);
                    }
                }
                seen.count() == d
            }
            Shape::Aligned { moved, .. } => {
                let offset = self.offset(&mut w);
                let a = self.runs(0);
                let b = self.runs(1);
                if offset.turn >= n || !a.valid() || !b.valid() {
                    return false;
                }
                if moved != 0 {
                    return moved <= n
                        && self
                            .cycles(moved)
                            .valid(offset, [a, b], self.dims[0], &mut w);
                }
                (0..self.dims[0]).all(|x| {
                    let r = a.interval(x, &mut w);
                    let start = offset.start(0, r.start, r.end, n);
                    // Each consecutive pair must change column. With
                    // length <= d, wrapping cannot repeat any other ID.
                    r.len() <= self.dims[1]
                        && (1..r.len()).all(|i| {
                            b.owner((start + i - 1) % n, &mut w) != b.owner((start + i) % n, &mut w)
                        })
                })
            }
        }
    }
}
