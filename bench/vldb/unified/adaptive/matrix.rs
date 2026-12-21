//! One physical stream of slots. A slot is either a single sparse edge
//! or a local tile. The reverse directory points to those same slots.
use super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Packed},
    tiles, Policy, Strategy,
};
use crate::contract::Work;
use std::{io, ops::Range};

struct Directory {
    excess: [Packed; 2],
    by_column: Packed,
    targets: Packed,
}

impl Directory {
    fn build(dims: [usize; 2], pairs: &[[u32; 2]]) -> Self {
        let mut degree: [Vec<usize>; 2] = dims.map(|n| vec![0; n]);
        for &[i, j] in pairs {
            degree[0][i as usize] += 1;
            degree[1][j as usize] += 1;
        }
        let excess = std::array::from_fn(|side| {
            let mut total = 0;
            let values: Vec<_> = degree[side]
                .iter_mut()
                .enumerate()
                .map(|(i, v)| {
                    let before = total;
                    total += *v;
                    *v = before;
                    (total - i - 1) as u64
                })
                .collect();
            Packed::new(&values)
        });
        let mut order = vec![0u64; pairs.len()];
        for (slot, &[_, j]) in pairs.iter().enumerate() {
            let pos = &mut degree[1][j as usize];
            order[*pos] = slot as u64;
            *pos += 1;
        }
        Self {
            excess,
            by_column: Packed::new(&order),
            targets: Packed::new(&pairs.iter().map(|p| u64::from(p[1])).collect::<Vec<_>>()),
        }
    }

    fn target(&self, side: usize, i: usize, work: &mut Work) -> (usize, usize) {
        if side == 0 {
            (i, self.targets.get(i, work) as usize)
        } else {
            let slot = self.by_column.get(i, work) as usize;
            (slot, self.row(slot, work))
        }
    }

    fn range(&self, side: usize, i: usize, work: &mut Work) -> Range<usize> {
        let e = &self.excess[side];
        let start = if i == 0 {
            0
        } else {
            e.get(i - 1, work) as usize + i
        };
        let end = e.get(i, work) as usize + i + 1;
        start..end
    }

    fn len(&self) -> usize {
        self.targets.len()
    }

    fn row(&self, slot: usize, work: &mut Work) -> usize {
        let rows = &self.excess[0];
        if self.by_column.len() == rows.len() {
            work.read_bytes += 8;
            return slot;
        }
        lower(0, rows.len(), |i| rows.get(i, work) as usize + i < slot)
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.excess[0].save(sink, Field::Data)?;
        self.excess[1].save(sink, Field::Index)?;
        self.by_column.save(sink, Field::Index)?;
        self.targets.save(sink, Field::Data)
    }

    fn open(src: &mut Input, dims: [usize; 2]) -> io::Result<Self> {
        let excess = [Packed::open(src)?, Packed::open(src)?];
        let by_column = Packed::open(src)?;
        let count = by_column.len();
        let mut work = Work::default();
        for side in 0..2 {
            let lane = &excess[side];
            guard(lane.len() == dims[side] && dims[side] <= count)?;
            let mut previous = 0;
            for i in 0..lane.len() {
                let current = lane.get(i, &mut work);
                guard(previous <= current)?;
                previous = current;
            }
            guard(previous == (count - lane.len()) as u64)?;
        }
        for i in 0..count {
            guard(by_column.get(i, &mut work) < count as u64)?;
        }
        let targets = Packed::open(src)?;
        let len = targets.len();
        guard(len == count)?;
        for i in 0..len {
            guard(targets.get(i, &mut Work::default()) < dims[1] as u64)?;
        }
        Ok(Self {
            excess,
            by_column,
            targets,
        })
    }
}

pub(super) struct Matrix {
    directory: Directory,
    tiles: Option<tiles::Tiles>,
}

fn block_counts(dims: [usize; 2]) -> [usize; 2] {
    dims.map(|n| n.div_ceil(64))
}

fn clustered(dims: [usize; 2], pairs: &[[u32; 2]]) -> bool {
    let mut last = vec![u32::MAX; dims[1].div_ceil(64)];
    let mut cells = 0;
    for &[i, j] in pairs {
        let slot = &mut last[(j >> 6) as usize];
        if *slot != i >> 6 {
            *slot = i >> 6;
            cells += 1;
            if cells * 12 > pairs.len() {
                return false;
            }
        }
    }
    true
}

impl Matrix {
    pub(super) fn build(
        dims: [usize; 2],
        mut pairs: Vec<[u32; 2]>,
        policy: Policy,
        demand: impl Fn(usize, usize) -> u16,
    ) -> Self {
        let layout = match policy.strategy {
            Strategy::Auto if clustered(dims, &pairs) => Strategy::Tiled,
            Strategy::Auto => Strategy::Sparse,
            mode => mode,
        };
        let mut dims = dims;
        let tiles = if layout != Strategy::Sparse {
            let mut builder = tiles::Builder::default();
            let mut cells = Vec::new();
            for band in pairs.chunk_by_mut(|a, b| a[0] >> 6 == b[0] >> 6) {
                band.sort_unstable_by_key(|&[s, o]| (o >> 6, s, o));
                for edges in band.chunk_by(|a, b| a[1] >> 6 == b[1] >> 6) {
                    let key = edges[0].map(|x| x >> 6);
                    cells.push(key);
                    builder.push(
                        edges,
                        policy.prices,
                        policy.replicas,
                        policy.strategy == Strategy::Masked,
                        |side, i| demand(side, (key[side] as usize) * 64 + i),
                    );
                }
            }
            pairs = cells;
            dims = block_counts(dims);
            Some(builder.finish())
        } else {
            None
        };
        let directory = Directory::build(dims, &pairs);
        Self { directory, tiles }
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        origin: usize,
        limits: Range<usize>,
        work: &mut Work,
    ) -> Stripe<'_> {
        let step = if self.tiles.is_some() { 64 } else { 1 };
        work.read_bytes += 1;
        let mut slots = self.directory.range(side, origin / step, work);
        if limits.start >= limits.end {
            slots.end = slots.start;
        } else if limits.start >= step {
            slots.start = lower(slots.start, slots.end, |i| {
                self.directory.target(side, i, work).1 < limits.start / step
            });
        }
        Stripe {
            matrix: self,
            side,
            lane: origin % 64,
            limits,
            slots,
            base: 0,
            bits: 0,
        }
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&[u8::from(self.tiles.is_some())], Field::Frame)?;
        self.directory.save(sink)?;
        if let Some(tiles) = &self.tiles {
            tiles.save(sink)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2], count: usize) -> io::Result<Self> {
        let tiled = src.u8()?;
        guard(tiled <= 1)?;
        let dims = if tiled == 1 { block_counts(dims) } else { dims };
        let directory = Directory::open(src, dims)?;
        let len = directory.len();
        guard(len <= count)?;
        let tiles = if tiled == 1 {
            Some(tiles::Tiles::open(src, len)?)
        } else {
            guard(len == count)?;
            None
        };
        Ok(Self { directory, tiles })
    }
}

pub(super) struct Stripe<'a> {
    matrix: &'a Matrix,
    side: usize,
    lane: usize,
    limits: Range<usize>,
    slots: Range<usize>,
    base: usize,
    bits: u64,
}

impl Stripe<'_> {
    pub(super) fn word(&mut self, work: &mut Work) -> Option<(usize, u64)> {
        while self.slots.start < self.slots.end {
            let (slot, target) = self
                .matrix
                .directory
                .target(self.side, self.slots.start, work);
            self.slots.start += 1;
            let (base, mut bits) = if let Some(tile) = &self.matrix.tiles {
                let base = target * 64;
                if base >= self.limits.end {
                    return None;
                }
                (base, tile.mask(slot, self.side, self.lane, work))
            } else {
                if target >= self.limits.end {
                    return None;
                }
                let base = target & !63;
                let mut bits = 1u64 << (target - base);
                while self.slots.start < self.slots.end {
                    let n = self
                        .matrix
                        .directory
                        .target(self.side, self.slots.start, work)
                        .1;
                    if n >= base + 64 {
                        break;
                    }
                    self.slots.start += 1;
                    bits |= 1 << (n - base);
                }
                (base, bits)
            };
            if base < self.limits.start {
                bits &= u64::MAX << (self.limits.start - base);
            }
            if base + 64 > self.limits.end {
                bits &= (1u64 << (self.limits.end - base)) - 1;
            }
            if bits != 0 {
                return Some((base, bits));
            }
        }
        None
    }

    pub(super) fn next(&mut self, work: &mut Work) -> Option<usize> {
        if self.matrix.tiles.is_none() {
            let i = self.slots.next()?;
            let rank = self.matrix.directory.target(self.side, i, work).1;
            return (rank < self.limits.end).then_some(rank);
        }
        if self.bits == 0 {
            (self.base, self.bits) = self.word(work)?;
        }
        let rank = self.base + self.bits.trailing_zeros() as usize;
        self.bits &= self.bits - 1;
        Some(rank)
    }
}
