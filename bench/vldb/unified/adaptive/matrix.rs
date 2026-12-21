//! One physical stream of slots. A slot is either a single sparse edge
//! or a local tile. The reverse directory points to those same slots.
use super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Packed},
    pairing::{Completion, Pairing},
    tiles, Policy, Strategy,
};
use crate::contract::Work;
use std::{io, ops::Range};

struct Directory {
    excess: [Packed; 2],
    by_column: Packed,
    targets: Packed,
    pairing: Option<Pairing>,
}

impl Directory {
    fn build(
        dims: [usize; 2],
        pairs: &[[u32; 2]],
        policy: Policy,
        demand: impl Fn(usize) -> u16,
    ) -> Self {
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
        let (by_column, pairing) = if policy.strategy.paired() {
            let visits: Vec<_> = (0..dims[1]).map(demand).collect();
            let (order, map) = Pairing::build(
                pairs,
                degree,
                &visits,
                policy.strategy == Strategy::Matched,
                policy.replicas.then_some(policy.prices),
            );
            (order, Some(map))
        } else {
            let mut order = vec![0u64; pairs.len()];
            for (slot, &[_, j]) in pairs.iter().enumerate() {
                let pos = &mut degree[1][j as usize];
                order[*pos] = slot as u64;
                *pos += 1;
            }
            (Packed::new(&order), None)
        };
        Self {
            excess,
            by_column,
            pairing,
            targets: Packed::new(&pairs.iter().map(|p| u64::from(p[1])).collect::<Vec<_>>()),
        }
    }

    fn target(&self, side: usize, i: usize, work: &mut Work) -> (usize, usize) {
        if side == 0 {
            (i, self.targets.get(i, work) as usize)
        } else {
            let slot = self.by_column.get(i, work) as usize;
            if self.pairing.is_some() {
                (slot, slot >> 5)
            } else {
                (slot, self.row(slot, work))
            }
        }
    }

    fn probe(&self, row: usize, col: usize, work: &mut Work) -> bool {
        if row >= self.excess[0].len() {
            return false;
        }
        let Range { mut start, mut end } = self.range(0, row, work);
        while start < end {
            let mid = start + (end - start) / 2;
            let target = self.targets.get(mid, work) as usize;
            if target == col {
                return true;
            }
            if target < col {
                start = mid + 1;
            } else {
                end = mid;
            }
        }
        false
    }

    fn paired_word(
        &self,
        mut tag: usize,
        slots: &mut Range<usize>,
        col: usize,
        copy: Option<Completion>,
        work: &mut Work,
    ) -> u64 {
        let pairs = self.pairing.as_ref().unwrap();
        let base = (tag >> 5) * 64;
        let mut bits = 0;
        loop {
            let row = pairs.lanes(tag, work);
            let mut next =
                (slots.start < slots.end).then(|| self.by_column.get(slots.start, work) as usize);
            if next == Some(tag) {
                bits |= 1u64 << (row[0] - base);
                bits |= 1u64 << (row[1] - base);
                slots.start += 1;
                next = (slots.start < slots.end)
                    .then(|| self.by_column.get(slots.start, work) as usize);
            } else {
                let side = if let Some(c) = copy {
                    pairs.low(c, slots.start - 1, work)
                } else {
                    usize::from(!self.probe(row[0], col, work))
                };
                bits |= 1u64 << (row[side] - base);
            }
            let Some(following) = next else {
                break;
            };
            if following >> 5 != tag >> 5 {
                break;
            }
            tag = following;
            slots.start += 1;
        }
        bits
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

    fn window(
        &self,
        tiled: bool,
        side: usize,
        origin: usize,
        limits: &Range<usize>,
        work: &mut Work,
    ) -> (Range<usize>, bool, Option<Completion>) {
        let blocks = side == 1 && self.pairing.is_some();
        let step = if tiled || blocks { 64 } else { 1 };
        work.read_bytes += 1;
        let mut slots = self.range(side, if tiled { origin / 64 } else { origin }, work);
        let copy = if blocks {
            self.pairing
                .as_ref()
                .unwrap()
                .copy(origin, slots.start, work)
        } else {
            None
        };
        if limits.start >= limits.end {
            slots.end = slots.start;
        } else if limits.start >= step {
            slots.start = lower(slots.start, slots.end, |i| {
                self.target(side, i, work).1 < limits.start / step
            });
        }
        (slots, blocks, copy)
    }

    fn save(&self, sink: &mut Sink, tiled: bool) -> io::Result<()> {
        let kind = if self.pairing.is_some() {
            2
        } else {
            u8::from(tiled)
        };
        sink.put(&[kind], Field::Frame)?;
        self.excess[0].save(sink, Field::Data)?;
        self.excess[1].save(sink, Field::Index)?;
        self.by_column.save(sink, Field::Index)?;
        self.targets.save(sink, Field::Data)?;
        if let Some(pairs) = &self.pairing {
            pairs.save(sink)?;
        }
        Ok(())
    }

    fn open(src: &mut Input, dims: [usize; 2], paired: bool) -> io::Result<Self> {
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
            let limit = if paired {
                dims[0].div_ceil(8) * 4
            } else {
                count
            };
            guard(by_column.get(i, &mut work) < limit as u64)?;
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
            pairing: paired.then(|| Pairing::open(src, dims)).transpose()?,
        })
    }
}

pub(super) struct Matrix {
    directory: Directory,
    tiles: Option<tiles::Tiles>,
}

impl Strategy {
    fn paired(self) -> bool {
        [Self::Adjacent, Self::Matched].contains(&self)
    }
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
        let tiles = if matches!(layout, Strategy::Tiled | Strategy::Masked) {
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
        let directory = Directory::build(dims, &pairs, policy, |j| demand(1, j));
        Self { directory, tiles }
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        origin: usize,
        limits: Range<usize>,
        work: &mut Work,
    ) -> Stripe<'_> {
        let (slots, blocks, copy) =
            self.directory
                .window(self.tiles.is_some(), side, origin, &limits, work);
        Stripe {
            matrix: self,
            side,
            lane: if blocks { origin } else { origin % 64 },
            blocks,
            copy,
            limits,
            slots,
            base: 0,
            bits: 0,
        }
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.directory.save(sink, self.tiles.is_some())?;
        if let Some(tiles) = &self.tiles {
            tiles.save(sink)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2], count: usize) -> io::Result<Self> {
        let tiled = src.u8()?;
        guard(tiled <= 2)?;
        let dims = if tiled == 1 { block_counts(dims) } else { dims };
        let directory = Directory::open(src, dims, tiled == 2)?;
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
    blocks: bool,
    copy: Option<Completion>,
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
            let (base, mut bits) = if self.blocks {
                let base = target * 64;
                if base >= self.limits.end {
                    return None;
                }
                (
                    base,
                    self.matrix.directory.paired_word(
                        slot,
                        &mut self.slots,
                        self.lane,
                        self.copy,
                        work,
                    ),
                )
            } else if let Some(tile) = &self.matrix.tiles {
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
        if self.matrix.tiles.is_none() && !self.blocks {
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
