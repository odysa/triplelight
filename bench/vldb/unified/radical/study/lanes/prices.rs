//! Prices count physical array bytes inspected. Forecast histograms
//! are keyed by the queried number, which is a source for outgoing
//! calls and a target for incoming calls.
use super::{chains::Chain, invalid, marks, Policy, STRIDE};
use std::io;

#[derive(Default)]
pub(super) struct Profile {
    prefix: Vec<[u64; 2]>,
    columns: usize,
    forward: u64,
    backward: u64,
    calls: u64,
}

fn inverse(period: usize, pos: usize, mask: u64) -> u64 {
    if period <= STRIDE {
        return period as u64 * (4 + mask);
    }
    let offset = pos % STRIDE;
    let span = (period - pos + offset).min(STRIDE);
    4 * span as u64 + (span - offset) as u64 * mask + 8
}

fn flipped(period: usize, pos: usize, mask: u64) -> [u64; 2] {
    if period <= STRIDE {
        return [period as u64 * (4 + mask), 4 + 2 * mask];
    }
    let offset = pos % STRIDE;
    let span = (period - pos + offset).min(STRIDE);
    let forward = 4 * span as u64
        + if offset == 0 {
            (span + 1) as u64 * mask
        } else {
            (offset + 1) as u64 * mask + 8
        };
    let backward = if offset == 0 && span > 1 { 28 } else { 20 };
    [forward, backward]
}

impl Profile {
    pub fn new(chain: Chain, p: &[u32], mass: &[[u32; 2]], has_marks: bool) -> io::Result<Self> {
        let columns = marks(chain.period).max(1);
        let mut result = Self {
            prefix: vec![[0; 2]; columns * (chain.width + 1)],
            columns,
            ..Self::default()
        };
        let mask = if has_marks { 8 } else { 0 };
        for lane in 0..chain.width {
            let mut x = chain.origin + lane;
            let row = (lane + 1) * columns;
            for pos in 0..chain.period {
                let y = p[x] as usize;
                let f = mass[x][0] as u64;
                let b = mass[y][1] as u64;
                result.calls += f + b;
                if result.calls > u32::MAX as u64 {
                    return Err(invalid("too many forecast requests"));
                }
                let straight = 4 * f + inverse(chain.period, pos, mask) * b;
                let [rf, rb] = flipped(chain.period, pos, mask);
                let cell = &mut result.prefix[row + pos / STRIDE];
                cell[0] += straight;
                cell[1] += f * rf + b * rb;
                result.forward += straight;
                result.backward += inverse(chain.period, chain.period - 1 - pos, mask) * f + 4 * b;
                x = y;
            }
            for j in 0..columns {
                let prev = result.prefix[row - columns + j];
                let cell = &mut result.prefix[row + j];
                cell[0] += prev[0];
                cell[1] += prev[1];
            }
        }
        Ok(result)
    }
    pub fn gaps(&self) -> usize {
        self.columns
    }
    pub fn bytes(&self) -> usize {
        self.prefix.capacity() * size_of::<[u64; 2]>()
    }
    pub fn calls(&self) -> u64 {
        self.calls
    }
    pub fn uniform(&self, mode: Policy) -> u64 {
        match mode {
            Policy::Posting => self.forward,
            Policy::Subject => self.backward,
            Policy::Dual => 4 * self.calls,
            Policy::Mixed => unreachable!(),
        }
    }
    fn prices(&self, i: usize, j: usize, gap: usize) -> [u64; 2] {
        let left = self.prefix[i * self.columns + gap];
        let right = self.prefix[j * self.columns + gap];
        [right[0] - left[0], right[1] - left[1]]
    }
    pub fn score(&self, i: usize, j: usize) -> u64 {
        (0..self.columns)
            .map(|g| {
                let [a, b] = self.prices(i, j, g);
                a.min(b)
            })
            .sum()
    }
    pub fn reverse(&self, i: usize, j: usize, gap: usize) -> bool {
        let [a, b] = self.prices(i, j, gap);
        b < a
    }
    /// The optimum at any larger number of parts is identical. Compare
    /// each lane with the current interval. Earlier vs later strict
    /// preferences cannot cancel because the current interval is lossless.
    pub fn max_parts(&self, width: usize, inspected: &mut u64) -> usize {
        let (mut i, mut parts) = (0, 1);
        for j in 1..width {
            for g in 0..self.columns {
                *inspected += 1;
                let [a, b] = self.prices(i, j, g);
                let [x, y] = self.prices(j, j + 1, g);
                if (a < b && x > y) || (a > b && x < y) {
                    parts += 1;
                    i = j;
                    break;
                }
            }
        }
        parts
    }
}
