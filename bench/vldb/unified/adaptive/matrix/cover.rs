//! Direct local labels in selected runs of paired endpoints.
//! Every exceptional 2-by-2 cell requires at least one full endpoint.
//! Hard arcs enforce this condition. Directed transition costs charge
//! serialized run descriptors and every partial byte at run boundaries.
use super::{
    super::{
        cut::{Network, HARD},
        image::{guard, Field, Input, Sink},
        packed::{lower, Packed},
        Policy, Prices, Strategy,
    },
    margins::{cells, correction},
    Completion,
};
use crate::contract::Work;
use std::io;

const RECORD_BYTES: u64 = 12;

fn select(
    edges: &[[u32; 2]],
    starts: &[Vec<usize>; 2],
    prices: Prices,
    visits: impl Fn(usize, usize) -> u16,
) -> [Vec<bool>; 2] {
    let mut net = Network::new();
    let nodes = starts.each_ref().map(|axis| {
        (0..axis.len().div_ceil(2))
            .map(|_| net.node())
            .collect::<Vec<_>>()
    });
    let mut saved = nodes.each_ref().map(|v| vec![0u64; v.len()]);
    let benefit = 7 * u64::from(prices.read_byte)
        + u64::from(prices.decode_word)
        + u64::from(prices.cache_line)
        + u64::from(prices.page_io);
    cells(edges, |row, col, shape| {
        if correction(shape).is_some() {
            net.arc(nodes[1][col], nodes[0][row], HARD);
        }
        for (side, pair, singletons) in [
            (
                0,
                row,
                [(shape & 3).count_ones(), (shape >> 2).count_ones()],
            ),
            (
                1,
                col,
                [(shape & 5).count_ones(), (shape & 10).count_ones()],
            ),
        ] {
            for (i, multiplicity) in singletons.into_iter().enumerate() {
                if multiplicity == 1 {
                    let n = u64::from(visits(side, pair * 2 + i));
                    let price = &mut saved[side][pair];
                    *price = price.saturating_add(n * benefit).min(HARD);
                }
            }
        }
    });
    let byte = u64::from(prices.stored_byte);
    let open = RECORD_BYTES * byte + u64::from(prices.build_record);
    for side in 0..2 {
        let positive = side == 0;
        let chain = &nodes[side];
        for (i, &node) in chain.iter().enumerate() {
            let a = starts[side][2 * i];
            let b = starts[side].get(2 * i + 2).copied().unwrap_or(edges.len());
            net.fee(node, positive, byte * (b / 8 - a / 8) as u64);
            net.fee(node, !positive, saved[side][i]);
            if i == 0 {
                net.fee(node, positive, open);
            } else {
                net.link(node, chain[i - 1], positive, open);
            }
            if b % 8 != 0 {
                if let Some(&next) = chain.get(i + 1) {
                    net.link(node, next, positive, byte);
                } else {
                    net.fee(node, positive, byte);
                }
            }
        }
    }
    let (_, cut) = net.solve();
    std::array::from_fn(|side| {
        nodes[side]
            .iter()
            .map(|&node| cut[node] == (side == 0))
            .collect()
    })
}

struct Run {
    start: u32,
    end: u32,
    jump: i32,
}

#[derive(Default)]
struct Runs {
    spans: Vec<Run>,
    lows: Vec<u8>,
}

impl Runs {
    fn build(chosen: &[bool], starts: &[usize], labels: &[u64]) -> Self {
        let mut result = Self::default();
        let mut pair = 0;
        for block in chosen.chunk_by(|a, b| a == b) {
            let first = pair;
            pair += block.len();
            if !block[0] {
                continue;
            }
            let a = starts[2 * first];
            let b = starts.get(2 * pair).copied().unwrap_or(labels.len());
            let jump = i32::try_from(result.lows.len() as isize - (a / 8) as isize).unwrap();
            result.spans.push(Run {
                start: first as u32,
                end: pair as u32,
                jump,
            });
            let base = result.lows.len();
            result.lows.resize(base + b.div_ceil(8) - a / 8, 0);
            for (delta, &v) in labels[a..b].iter().enumerate() {
                let slot = a + delta;
                result.lows[base + slot / 8 - a / 8] |= ((v & 1) as u8) << (slot % 8);
            }
        }
        result
    }

    fn find(&self, origin: usize, work: &mut Work) -> Option<Completion> {
        work.read_bytes += 4;
        let key = (origin / 2) as u32;
        let i = lower(0, self.spans.len(), |i| {
            work.read_bytes += 4;
            self.spans[i].end <= key
        });
        let run = self.spans.get(i)?;
        work.read_bytes += 4;
        if key < run.start {
            return None;
        }
        work.read_bytes += 4;
        Some(Completion(run.jump as isize * 8))
    }

    fn low(&self, copy: Completion, slot: usize, work: &mut Work) -> usize {
        work.read_bytes += 1;
        let i = copy.at(slot);
        usize::from((self.lows[i / 8] >> (i % 8)) & 1)
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.u32(self.spans.len())?;
        for item in &self.spans {
            sink.put(&item.start.to_le_bytes(), Field::Index)?;
            sink.put(&item.end.to_le_bytes(), Field::Index)?;
            sink.put(&item.jump.to_le_bytes(), Field::Index)?;
        }
        sink.put(&self.lows, Field::Copy)
    }

    fn open(src: &mut Input, excess: &Packed) -> io::Result<Self> {
        let first = |pair: usize| {
            let i = (pair * 2).min(excess.len());
            if i == 0 {
                0
            } else {
                excess.get(i - 1, &mut Work::default()) as usize + i
            }
        };
        let count = src.u32()?;
        guard(count <= excess.len().div_ceil(4))?;
        let mut spans = Vec::new();
        let mut previous = None;
        let mut bytes = 0;
        for _ in 0..count {
            let start = src.u32()?;
            let end = src.u32()?;
            let jump = i32::from_le_bytes(src.take(4)?.try_into().unwrap());
            guard(
                previous.is_none_or(|prior| prior < start)
                    && start < end
                    && end <= excess.len().div_ceil(2),
            )?;
            let a = first(start);
            let b = first(end);
            guard(jump as isize == bytes as isize - (a / 8) as isize)?;
            bytes += b.div_ceil(8) - a / 8;
            spans.push(Run {
                start: start as u32,
                end: end as u32,
                jump,
            });
            previous = Some(end);
        }
        Ok(Self {
            spans,
            lows: src.take(bytes)?.to_vec(),
        })
    }
}

pub(super) struct Cover([Runs; 2]);

impl Cover {
    pub(super) fn build(
        edges: &[[u32; 2]],
        starts: &[Vec<usize>; 2],
        labels: [&[u64]; 2],
        policy: Policy,
        visits: impl Fn(usize, usize) -> u16,
    ) -> Self {
        let chosen = if policy.strategy == Strategy::Dual {
            starts
                .each_ref()
                .map(|axis| vec![true; axis.len().div_ceil(2)])
        } else if policy.replicas {
            let forecast: [Vec<u16>; 2] =
                std::array::from_fn(|s| (0..starts[s].len()).map(|i| visits(s, i)).collect());
            select(edges, starts, policy.prices, |s, i| forecast[s][i])
        } else {
            let bytes = Prices {
                build_record: 0,
                ..policy.prices
            };
            select(edges, starts, bytes, |_, _| 0)
        };
        Self(std::array::from_fn(|k| {
            Runs::build(&chosen[k], &starts[k], labels[k])
        }))
    }

    pub(super) fn find(&self, side: usize, row: usize, work: &mut Work) -> Option<Completion> {
        self.0[side].find(row, work)
    }

    pub(super) fn low(&self, side: usize, copy: Completion, slot: usize, work: &mut Work) -> usize {
        self.0[side].low(copy, slot, work)
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        for direction in &self.0 {
            direction.save(sink)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, excess: &[Packed; 2]) -> io::Result<Self> {
        Ok(Self([
            Runs::open(src, &excess[0])?,
            Runs::open(src, &excess[1])?,
        ]))
    }
}

#[cfg(test)]
#[path = "cover_tests.rs"]
mod tests;
