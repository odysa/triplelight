//! Exact deployment at a resident vector cap. Comparisons here ignore
//! the constant 20-byte directory and 8-byte tag charges per call.
use super::{chains::Chain, invalid, marks, prices::Profile};
use std::io;

const TRANSITIONS: u64 = 80_000_000;
const STATES: usize = 500_000;
const CELLS: usize = 4_000_000;

#[derive(Default)]
pub(super) struct Frontier {
    comparisons: u64,
    prices: u64,
    relaxations: u64,
    joins: u64,
    states: usize,
    saved: usize,
    peak: usize,
}

impl Frontier {
    pub fn report(&self) -> [u64; 6] {
        [
            self.comparisons,
            self.prices,
            self.relaxations,
            self.joins,
            self.states as u64,
            self.peak as u64,
        ]
    }
    pub fn score(&mut self, t: &Profile, i: usize, j: usize) -> u64 {
        self.prices += t.gaps() as u64;
        t.score(i, j)
    }
    fn peak(&mut self, working: usize) {
        self.peak = self.peak.max(self.saved + working);
    }
}

#[derive(Default)]
struct Local {
    last: Vec<u16>,
    width: usize,
}
impl Frontier {
    fn solve(
        &mut self,
        width: usize,
        prices: &Profile,
        clip: usize,
    ) -> io::Result<(Local, Vec<u64>)> {
        let parts = prices.max_parts(width, &mut self.comparisons).min(clip);
        if parts == 1 {
            return Ok((
                Local {
                    last: vec![],
                    width,
                },
                vec![self.score(prices, 0, width)],
            ));
        }
        let len = width + 1;
        let cells = len * len;
        if cells > CELLS
            || self.relaxations + self.prices + (cells * (prices.gaps() + parts)) as u64
                > TRANSITIONS
        {
            return Err(invalid("local segmentation work guard"));
        }
        let mut prices_by_start = vec![0; cells];
        for i in 0..width {
            for j in i + 1..len {
                prices_by_start[i * len + j] = self.score(prices, i, j);
            }
        }
        let mut ends = Vec::with_capacity(parts);
        let mut prev = vec![u64::MAX; len];
        let mut next = vec![u64::MAX; len];
        let mut last = vec![0u16; parts * len];
        self.peak(
            (prices_by_start.capacity() + ends.capacity() + prev.capacity() + next.capacity()) * 8
                + last.capacity() * 2,
        );
        prev[0] = 0;
        for k in 1..=parts {
            for j in k..len {
                let mut best = u64::MAX;
                for i in k - 1..j {
                    self.relaxations += 1;
                    let price = prev[i].saturating_add(prices_by_start[i * len + j]);
                    if price < best {
                        best = price;
                        last[(k - 1) * len + j] = i as u16;
                    }
                }
                next[j] = best;
            }
            ends.push(next[width]);
            std::mem::swap(&mut prev, &mut next);
        }
        self.saved += last.capacity() * 2;
        Ok((Local { last, width }, ends))
    }
}
impl Local {
    fn starts(&self, origin: usize, parts: usize, out: &mut Vec<u32>) {
        let mut end = self.width;
        for k in (1..parts).rev() {
            end = self.last[k * (self.width + 1) + end] as usize;
            out.push((origin + end) as u32);
        }
        out.push(origin as u32);
    }
}

#[derive(Clone, Copy, Ord, PartialOrd, Eq, PartialEq)]
struct State {
    charged: usize,
    residue: usize,
    service: u64,
    prev: usize,
    parts: usize,
}
impl State {
    fn initial() -> Self {
        Self {
            charged: 0,
            residue: 0,
            service: 0,
            prev: 0,
            parts: 0,
        }
    }
    fn append(
        &self,
        prior: usize,
        parts: usize,
        chain: Chain,
        score: u64,
        word_price: usize,
    ) -> Self {
        let next = self.residue + chain.period * parts;
        let add = parts * (8 * chain.period + 4 * marks(chain.period))
            + word_price * (next.div_ceil(64) - self.residue.div_ceil(64));
        Self {
            charged: self.charged + add,
            residue: next % 64,
            service: self.service + score,
            prev: prior,
            parts,
        }
    }
}

struct Layer {
    values: Vec<State>,
    local: Local,
}

pub(super) struct Solution {
    pub starts: Vec<u32>,
    pub cost: u64,
    pub bytes: usize,
}

impl Frontier {
    pub fn optimum(
        &mut self,
        chains: &[Chain],
        tables: &[Profile],
        residual: usize,
        word_price: usize,
    ) -> io::Result<Option<Solution>> {
        let r: usize = chains.iter().map(|c| c.period).sum();
        let m: usize = chains.iter().map(|c| marks(c.period)).sum();
        let floor = 8 * r + word_price * r.div_ceil(64) + 4 * m;
        let Some(extra) = residual.checked_sub(floor) else {
            return Ok(None);
        };
        let mut layers = Vec::with_capacity(chains.len() + 1);
        layers.push(Layer {
            values: vec![State::initial()],
            local: Local::default(),
        });
        self.saved = layers.capacity() * size_of::<Layer>() + size_of::<State>();
        let mut prefix = (0, 0);
        for (&chain, table) in chains.iter().zip(tables) {
            prefix.0 += chain.period;
            prefix.1 += marks(chain.period);
            let remaining = 8 * (r - prefix.0) + 4 * (m - prefix.1);
            let clip = 1 + extra / (8 * chain.period + 4 * marks(chain.period));
            let (local, options) = self.solve(chain.width, table, clip)?;
            let previous = &layers.last().unwrap().values;
            let count = previous.len() * options.len();
            self.joins += count as u64;
            if count > STATES || self.saved > 48 << 20 || self.joins > TRANSITIONS {
                return Err(invalid("cross-chain work guard"));
            }
            let mut scratch = Vec::with_capacity(count);
            for (i, prior) in previous.iter().enumerate() {
                for (extra, &cost) in options.iter().enumerate() {
                    let v = prior.append(i, extra + 1, chain, cost, word_price);
                    if v.charged + remaining <= residual {
                        scratch.push(v);
                    }
                }
            }
            scratch.sort_unstable();
            scratch.dedup_by_key(|s| (s.charged, s.residue));
            let values = scratch.to_vec();
            self.peak(
                8 * options.capacity()
                    + (scratch.capacity() + values.capacity()) * size_of::<State>(),
            );
            self.states += values.len();
            self.saved += values.capacity() * size_of::<State>();
            layers.push(Layer { values, local });
        }
        let (mut prev, best) = layers
            .last()
            .unwrap()
            .values
            .iter()
            .enumerate()
            .min_by_key(|(_, s)| (s.service, s.charged, s.residue))
            .unwrap();
        let mut starts = Vec::with_capacity(chains.iter().map(|c| c.width).sum());
        self.peak(4 * starts.capacity());
        for (layer, chain) in layers[1..].iter().zip(chains).rev() {
            let current = layer.values[prev];
            layer.local.starts(chain.origin, current.parts, &mut starts);
            prev = current.prev;
        }
        starts.reverse();
        Ok(Some(Solution {
            starts,
            cost: best.service,
            bytes: best.charged,
        }))
    }
}
