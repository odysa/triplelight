//! One physical stream of slots. A slot is either a single sparse edge
//! or a local tile. The reverse directory points to those same slots.
mod chain;
mod cover;
mod directory;
mod margins;
mod pairing;
mod position;
mod tiles;
use super::{
    bands::{BandStripe, Bands, LocalSink},
    image::{guard, Input, Sink},
    packed::{Endpoints, SlotRanks},
    Policy, Strategy,
};
use crate::contract::Work;
use directory::Directory;
pub(super) use position::{Assignment, LIMIT};

use std::{io, ops::Range};

#[derive(Clone, Copy)]
struct Completion(isize);

impl Completion {
    fn at(self, slot: usize) -> usize {
        slot.checked_add_signed(self.0).unwrap()
    }
}

pub(super) struct Slots {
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

impl Slots {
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
        let directory = Directory::build(dims, &pairs, policy, demand);
        Self { directory, tiles }
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        origin: usize,
        limits: Range<usize>,
        work: &mut Work,
    ) -> SlotStripe<'_> {
        let (slots, blocks, copy) =
            self.directory
                .window(self.tiles.is_some(), side, origin, &limits, work);
        SlotStripe {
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

    fn open(src: &mut Input, dims: [usize; 2], count: usize, tiled: u8) -> io::Result<Self> {
        guard(tiled <= 4)?;
        let dims = if tiled == 1 { block_counts(dims) } else { dims };
        let directory = Directory::open(src, dims, tiled)?;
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

pub(super) struct SlotStripe<'a> {
    matrix: &'a Slots,
    side: usize,
    lane: usize,
    blocks: bool,
    copy: Option<Completion>,
    limits: Range<usize>,
    slots: Range<usize>,
    base: usize,
    bits: u64,
}

impl SlotStripe<'_> {
    pub(super) fn word(&mut self, work: &mut Work) -> Option<(usize, u64)> {
        while self.slots.start < self.slots.end {
            let (slot, target) =
                self.matrix
                    .directory
                    .target(self.side, self.slots.start, self.copy, work);
            self.slots.start += 1;
            let (base, mut bits) = if self.blocks {
                let base = target * 64;
                if base >= self.limits.end {
                    return None;
                }
                (
                    base,
                    self.matrix.directory.paired_word(
                        self.side,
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
                        .target(self.side, self.slots.start, self.copy, work)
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
            let rank = self
                .matrix
                .directory
                .target(self.side, i, self.copy, work)
                .1;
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

pub(super) enum Matrix {
    Slots(Slots),
    Bands(Bands),
    Positions(position::Positions),
}

impl Matrix {
    pub(super) fn owned(labels: &[Vec<u64>; 2], pairs: &[[u32; 2]]) -> Option<(Endpoints, Self)> {
        if pairs.len() > position::LIMIT {
            return None;
        }
        let (axes, grid) =
            Assignment::fit(labels.each_ref().map(Vec::len), pairs).encode(labels, pairs);
        Some((axes, Self::Positions(grid)))
    }

    pub(super) fn build(
        dims: [usize; 2],
        pairs: Vec<[u32; 2]>,
        policy: Policy,
        demand: impl Fn(usize, usize) -> u16,
    ) -> Self {
        if [
            Strategy::Occurrences,
            Strategy::Positions,
            Strategy::Products,
            Strategy::Aligned,
            Strategy::Repaired,
        ]
        .contains(&policy.strategy)
        {
            if pairs.len() <= position::LIMIT {
                return Self::Positions(position::Positions::build(&pairs, dims, policy.strategy));
            }
            return Self::Bands(Bands::build(
                dims,
                pairs,
                Policy {
                    strategy: Strategy::Anchors,
                    ..policy
                },
                demand,
            ));
        }
        if [Strategy::Bands, Strategy::Balanced].contains(&policy.strategy)
            || policy.strategy.addressed()
        {
            Self::Bands(Bands::build(dims, pairs, policy, demand))
        } else {
            Self::Slots(Slots::build(dims, pairs, policy, demand))
        }
    }

    pub(super) fn stripe(
        &self,
        side: usize,
        origin: usize,
        limits: Range<usize>,
        work: &mut Work,
    ) -> Stripe<'_> {
        match self {
            Self::Slots(grid) => Stripe::Slots(grid.stripe(side, origin, limits, work)),
            Self::Bands(grid) => Stripe::Bands(grid.stripe(side, origin, limits, work)),
            Self::Positions(grid) => Stripe::Positions(grid.stripe(side, origin, limits, work)),
        }
    }

    pub(super) fn degree(&self, side: usize, origin: usize, extent: usize, work: &mut Work) -> u64 {
        match self {
            Self::Positions(grid) => grid.degree(side, origin, work),
            _ => self.stripe(side, origin, 0..extent, work).count(work),
        }
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        match self {
            Self::Slots(grid) => grid.save(sink),
            Self::Bands(grid) => grid.save(sink),
            Self::Positions(grid) => grid.save(sink),
        }
    }

    /// Read only the authoritative run boundaries. The caller scans
    /// the packed values to validate the strict order within each run.
    pub(super) fn boundaries<'a>(
        src: &mut Input<'a>,
        n: usize,
        major: usize,
        labels: usize,
        w: &mut Work,
    ) -> io::Result<impl ExactSizeIterator<Item = bool> + 'a> {
        let tag = src.u8()?;
        let bits = position::Positions::boundaries(src, n, tag, major, labels)?;
        w.read_bytes += 1 + bits.len() as u64;
        Ok((0..n).map(move |i| {
            if bits.is_empty() {
                (i + 1).is_multiple_of(n / labels)
            } else {
                bits[i / 8] & (1 << (i % 8)) != 0
            }
        }))
    }

    pub(super) fn open(
        src: &mut Input,
        dims: [usize; 2],
        count: usize,
        recovered: Option<SlotRanks>,
    ) -> io::Result<Self> {
        let kind = src.u8()?;
        if let Some((minor, ranks)) = recovered {
            guard(ranks.len() == count)?;
            Ok(Self::Positions(position::Positions::recover(
                src, dims, kind, minor, &ranks,
            )?))
        } else if kind >= 8 {
            Ok(Self::Positions(position::Positions::open(
                src, dims, count, kind,
            )?))
        } else if (5..=7).contains(&kind) {
            Ok(Self::Bands(Bands::open(src, dims, count, kind)?))
        } else {
            Ok(Self::Slots(Slots::open(src, dims, count, kind)?))
        }
    }
}

pub(super) enum Stripe<'a> {
    Slots(SlotStripe<'a>),
    Bands(BandStripe<'a>),
    Positions(position::Mask),
}

impl Stripe<'_> {
    pub(super) fn word(&mut self, work: &mut Work) -> Option<(usize, u64)> {
        match self {
            Self::Slots(s) => s.word(work),
            Self::Bands(s) => s.word(work),
            Self::Positions(mask) => mask.word(),
        }
    }

    pub(super) fn next(&mut self, work: &mut Work) -> Option<usize> {
        match self {
            Self::Slots(s) => s.next(work),
            Self::Bands(s) => s.next(work),
            Self::Positions(mask) => mask.next(),
        }
    }

    pub(super) fn count(&mut self, work: &mut Work) -> u64 {
        if let Self::Bands(s) = self {
            return s.count(work);
        }
        let mut n = 0;
        while let Some((_, bits)) = self.word(work) {
            n += u64::from(bits.count_ones());
        }
        n
    }

    pub(super) fn together(
        &self,
        other: &Self,
        work: &mut Work,
        send: Option<LocalSink<'_>>,
    ) -> Option<u64> {
        if let (Self::Bands(u), Self::Bands(v)) = (self, other) {
            u.together(v, work, send)
        } else {
            None
        }
    }
}
