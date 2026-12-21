//! Nonempty 64 by 64 local submatrices. Each masked tile is serialized
//! directly, including optional copies and exact opposite-group summaries.
mod plan;
use crate::adaptive::Prices;
use crate::adaptive::{
    image::{guard, Field, Input, Sink},
    packed::ones,
    packed::Packed,
};
use crate::contract::Work;
use plan::{groups, Demand, Masks, Plan};
use std::io;

const PAIRS: u8 = 0;
const MASKS: u8 = 1;
const HEADER: usize = 1 + 6 * 8;

pub(super) struct Tiles {
    offsets: Packed,
    data: Vec<u8>,
}

#[derive(Default)]
pub(super) struct Builder {
    offsets: Vec<u64>,
    data: Vec<u8>,
}

impl Builder {
    pub(super) fn push(
        &mut self,
        edges: &[[u32; 2]],
        prices: Prices,
        copies: bool,
        force: bool,
        mut demand: impl FnMut(usize, usize) -> u16,
    ) {
        self.offsets.push(self.data.len() as u64);
        if edges.len() <= 24 && !force {
            // The header alone costs more than one 12-bit local pair
            // in a two-byte cell for every edge in this tile.
            self.data.push(PAIRS);
            for &[a, b] in edges {
                let cell = (((a & 63) << 6) | (b & 63)) as u16;
                self.data.extend_from_slice(&cell.to_le_bytes());
            }
            return;
        }
        let mut all: Masks = [[0; 64]; 2];
        for &[a, b] in edges {
            let i = (a & 63) as usize;
            let j = (b & 63) as usize;
            all[0][i] |= 1 << j;
            all[1][j] |= 1 << i;
        }
        let probes: Demand = std::array::from_fn(|side| {
            std::array::from_fn(|i| {
                if all[side][i] == 0 {
                    0
                } else {
                    demand(side, i)
                }
            })
        });
        let plan = Plan::solve(&all, &probes, prices, copies);
        debug_assert_eq!(plan.price, plan.cost(&all, &probes, prices));
        let mut header = [0u64; 6];
        header[4..].copy_from_slice(&plan.copied);
        for side in 0..2 {
            for i in 0..64 {
                let own = plan.owned[side][i];
                if own != 0 {
                    header[side] |= 1 << i;
                }
                if own != all[side][i] && (plan.copied[side] >> i) & 1 == 0 {
                    header[2 + side] |= 1 << i;
                }
            }
        }
        self.data.push(MASKS);
        for word in header {
            self.data.extend_from_slice(&word.to_le_bytes());
        }
        for side in 0..2 {
            for i in ones(header[side]) {
                self.data
                    .extend_from_slice(&plan.owned[side][i].to_le_bytes());
            }
        }
        for side in 0..2 {
            for i in ones(header[4 + side]) {
                let extra = all[side][i] ^ plan.owned[side][i];
                self.data.extend_from_slice(&extra.to_le_bytes());
            }
        }
        for side in 0..2 {
            for i in ones(header[2 + side]) {
                self.data.push(groups(all[side][i] ^ plan.owned[side][i]));
            }
        }
    }

    pub(super) fn finish(mut self) -> Tiles {
        self.offsets.push(self.data.len() as u64);
        Tiles {
            offsets: Packed::new(&self.offsets),
            data: self.data,
        }
    }
}

fn word(data: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(data[at..at + 8].try_into().unwrap())
}

fn rank(word: u64, i: usize) -> usize {
    (word & ((1u64 << i) - 1)).count_ones() as usize
}

struct Header {
    lanes: [u64; 6],
    offsets: [usize; 6],
    end: usize,
}

impl Header {
    fn new(data: &[u8]) -> Self {
        let lanes = std::array::from_fn(|i| word(data, 1 + 8 * i));
        let mut offsets = [0; 6];
        let mut end = HEADER;
        for i in [0, 1, 4, 5, 2, 3] {
            offsets[i] = end;
            end += lanes[i].count_ones() as usize * if i == 2 || i == 3 { 1 } else { 8 };
        }
        Self {
            lanes,
            offsets,
            end,
        }
    }

    fn mask(&self, data: &[u8], side: usize, i: usize, work: &mut Work) -> u64 {
        let mut out = 0;
        let bit = 1 << i;
        for k in [side, side + 4] {
            if self.lanes[k] & bit != 0 {
                out |= word(data, self.offsets[k] + rank(self.lanes[k], i) * 8);
                work.read_bytes += 8;
            }
        }
        let probes = self.lanes[2 + side];
        if probes & bit == 0 {
            return out;
        }
        let grps = data[self.offsets[2 + side] + rank(probes, i)];
        work.read_bytes += 1;
        let other = 1 - side;
        let active = self.lanes[other];
        for g in ones(u64::from(grps)) {
            let mut at = self.offsets[other] + 8 * rank(active, 8 * g);
            for j in ones(active & (255 << (8 * g))) {
                out |= ((word(data, at) >> i) & 1) << j;
                work.read_bytes += 8;
                at += 8;
            }
        }
        out
    }
}

impl Tiles {
    fn tile(&self, slot: usize, work: &mut Work) -> &[u8] {
        let begin = self.offsets.get(slot, work) as usize;
        let end = self.offsets.get(slot + 1, work) as usize;
        &self.data[begin..end]
    }

    pub(super) fn mask(&self, slot: usize, side: usize, lane: usize, work: &mut Work) -> u64 {
        let tile = self.tile(slot, work);
        if tile[0] == PAIRS {
            work.read_bytes += tile.len() as u64;
            let mut out = 0;
            for pair in tile[1..].as_chunks::<2>().0 {
                let cell = u16::from_le_bytes(*pair) as usize;
                if (cell >> (6 * (1 - side))) & 63 == lane {
                    out |= 1 << ((cell >> (6 * side)) & 63);
                }
            }
            out
        } else {
            work.read_bytes += HEADER as u64;
            Header::new(tile).mask(tile, side, lane, work)
        }
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.offsets.save(sink, Field::Index)?;
        sink.put(&(self.data.len() as u64).to_le_bytes(), Field::Frame)?;
        for slot in 0..self.offsets.len() - 1 {
            let tile = self.tile(slot, &mut Work::default());
            sink.put(&tile[..1], Field::Frame)?;
            if tile[0] == PAIRS {
                sink.put(&tile[1..], Field::Data)?;
            } else {
                let h = Header::new(tile);
                sink.put(&tile[1..HEADER], Field::Index)?;
                sink.put(&tile[HEADER..h.offsets[4]], Field::Data)?;
                sink.put(&tile[h.offsets[4]..h.offsets[2]], Field::Copy)?;
                sink.put(&tile[h.offsets[2]..], Field::Index)?;
            }
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, len: usize) -> io::Result<Self> {
        let offsets = Packed::open(src)?;
        guard(offsets.len() == len + 1)?;
        let n = src.u64()? as usize;
        let data = src.take(n)?.to_vec();
        let mut work = Work::default();
        let mut at = 0;
        guard(offsets.get(0, &mut work) == 0)?;
        for i in 1..=len {
            let end = offsets.get(i, &mut work) as usize;
            guard(at < end && end <= data.len())?;
            let tile = &data[at..end];
            match tile[0] {
                PAIRS => guard(tile.len() >= 3 && tile.len() % 2 == 1)?,
                MASKS => {
                    guard(tile.len() >= HEADER)?;
                    let h = Header::new(tile);
                    guard(
                        h.end == tile.len()
                            && h.lanes[2] & h.lanes[4] == 0
                            && h.lanes[3] & h.lanes[5] == 0,
                    )?;
                }
                _ => guard(false)?,
            }
            at = end;
        }
        guard(at == data.len())?;
        Ok(Self { offsets, data })
    }
}
