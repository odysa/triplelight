//! Project inverse references to pairs of rows. Two references to the
//! same pair settle both rows without probing. A singleton needs just
//! one canonical membership test, or one selectively copied low bit.
use super::super::{
    image::{guard, Field, Input, Sink},
    packed::ones,
    packed::{lower, Packed},
    Prices,
};
use crate::contract::Work;
use std::io;

fn weight(row: &[[u32; 2]]) -> u64 {
    if row.is_empty() {
        0
    } else {
        2 + u64::from(row.len().ilog2()) + 1
    }
}

fn difference(a: &[[u32; 2]], b: &[[u32; 2]], visits: &[u16]) -> u64 {
    let mut sum = 0;
    let (mut i, mut j) = (0, 0);
    while i < a.len() || j < b.len() {
        let x = a.get(i).map_or(u32::MAX, |p| p[1]);
        let y = b.get(j).map_or(u32::MAX, |p| p[1]);
        if x != y {
            sum += u64::from(visits[x.min(y) as usize]);
        }
        i += usize::from(x <= y);
        j += usize::from(y <= x);
    }
    sum
}

fn minimum(left: u8, price: &[[u64; 8]; 8], memo: &mut [(u64, u8); 256]) -> u64 {
    if left == 0 {
        return 0;
    }
    if memo[left as usize].0 != u64::MAX {
        return memo[left as usize].0;
    }
    let a = left.trailing_zeros() as usize;
    let rest = left & (left - 1);
    let mut best = (u64::MAX, 0);
    for b in ones(u64::from(rest)) {
        let cost = price[a][b] + minimum(rest ^ (1 << b), price, memo);
        if cost < best.0 {
            best = (cost, b as u8);
        }
    }
    memo[left as usize] = best;
    best.0
}

fn order(rows: [&[[u32; 2]]; 8], visits: &[u16], optimize: bool) -> [usize; 8] {
    let weights = rows.map(weight);
    let mut memo = [(u64::MAX, 0); 256];
    if optimize {
        let mut price = [[0; 8]; 8];
        for i in 0..8 {
            for j in i + 1..8 {
                price[i][j] = weights[i].min(weights[j]) * difference(rows[i], rows[j], visits);
            }
        }
        minimum(255, &price, &mut memo);
    }
    let mut left = 255u8;
    let mut result = [0; 8];
    for pair in result.as_chunks_mut::<2>().0 {
        let a = left.trailing_zeros() as usize;
        let b = if optimize {
            memo[left as usize].1 as usize
        } else {
            a + 1
        };
        *pair = if weights[a] <= weights[b] {
            [a, b]
        } else {
            [b, a]
        };
        left ^= (1 << a) | (1 << b);
    }
    result
}

pub(super) struct Pairing {
    routes: Packed,
    // (column rank, first completion bit) in two 32-bit halves.
    copies: Vec<u64>,
    bits: Packed,
}

impl Pairing {
    pub(super) fn build(
        edges: &[[u32; 2]],
        starts: [Vec<usize>; 2],
        visits: &[u16],
        optimize: bool,
        copies: Option<Prices>,
    ) -> (Packed, Self) {
        let [row_starts, columns] = starts;
        let mut at = columns.clone();
        let mut refs = vec![0u64; edges.len()];
        let mut maps = Vec::new();
        let mut avoided = vec![0u64; if copies.is_some() { columns.len() } else { 0 }];
        for base in (0..row_starts.len()).step_by(8) {
            let rows = std::array::from_fn(|i| {
                let begin = row_starts.get(base + i).copied().unwrap_or(edges.len());
                let end = row_starts.get(base + i + 1).copied().unwrap_or(edges.len());
                &edges[begin..end]
            });
            let route = order(rows, visits, optimize);
            let mut map = 0;
            for (lane, &id) in route.iter().enumerate() {
                map |= (id as u64) << (3 * lane);
                let tag = (base + lane) as u64;
                let estimate = weight(rows[route[lane & !1]]);
                for &[_, col] in rows[id] {
                    let j = col as usize;
                    let i = at[j];
                    if copies.is_some() {
                        if i > columns[j] && refs[i - 1] >> 1 == tag >> 1 {
                            avoided[j] -= estimate;
                        } else {
                            avoided[j] += estimate;
                        }
                    }
                    refs[i] = tag;
                    at[j] += 1;
                }
            }
            maps.push(map);
        }
        let mut copied = vec![];
        let mut lows = vec![];
        if let Some(prices) = copies {
            let unit = 8 * u64::from(prices.read_byte)
                + u64::from(prices.decode_word)
                + u64::from(prices.cache_line)
                + u64::from(prices.page_io);
            for (j, &begin) in columns.iter().enumerate() {
                let len = at[j] - begin;
                let stored = (8 + len.div_ceil(8)) as u64 * u64::from(prices.stored_byte);
                let benefit = u128::from(avoided[j].saturating_sub(len as u64))
                    * u128::from(visits[j])
                    * u128::from(unit);
                if benefit > u128::from(stored) {
                    copied.push(((j as u64) << 32) | lows.len() as u64);
                    lows.extend(refs[begin..at[j]].iter().map(|v| v & 1));
                }
            }
        }
        for v in &mut refs {
            *v >>= 1;
        }
        (
            Packed::new(&refs),
            Self {
                routes: Packed::new(&maps),
                copies: copied,
                bits: Packed::new(&lows),
            },
        )
    }

    pub(super) fn copy(&self, col: usize, start: usize, work: &mut Work) -> Option<Completion> {
        work.read_bytes += 4;
        if self.copies.is_empty() {
            return None;
        }
        let i = lower(0, self.copies.len(), |i| {
            work.read_bytes += 8;
            self.copies[i] >> 32 < col as u64
        });
        let &entry = self.copies.get(i)?;
        work.read_bytes += 8;
        (entry >> 32 == col as u64).then_some(Completion {
            start,
            bit: (entry as u32) as usize,
        })
    }

    pub(super) fn lanes(&self, tag: usize, work: &mut Work) -> [usize; 2] {
        let block = tag >> 2;
        let code = self.routes.get(block, work) >> (6 * (tag & 3));
        [
            block * 8 + (code as usize & 7),
            block * 8 + ((code >> 3) as usize & 7),
        ]
    }

    pub(super) fn low(&self, c: Completion, slot: usize, work: &mut Work) -> usize {
        self.bits.get(c.bit + (slot - c.start), work) as usize
    }

    pub(super) fn save(&self, sink: &mut Sink) -> io::Result<()> {
        self.routes.save(sink, Field::Index)?;
        sink.u32(self.copies.len())?;
        if !self.copies.is_empty() {
            for entry in &self.copies {
                sink.put(&entry.to_le_bytes(), Field::Index)?;
            }
            self.bits.save(sink, Field::Copy)?;
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2]) -> io::Result<Self> {
        let routes = Packed::open(src)?;
        guard(routes.len() == dims[0].div_ceil(8))?;
        for i in 0..routes.len() {
            let map = routes.get(i, &mut Work::default());
            let used = (0..8).fold(0u8, |m, j| m | (1 << ((map >> (3 * j)) & 7)));
            guard(used == 255 && map >> 24 == 0)?;
        }
        let n = src.u32()?;
        guard(n <= dims[1])?;
        let mut copies = vec![];
        for _ in 0..n {
            let entry = src.u64()?;
            guard(
                entry >> 32 < dims[1] as u64
                    && copies.last().is_none_or(|v: &u64| *v >> 32 < entry >> 32),
            )?;
            copies.push(entry);
        }
        let bits = if n == 0 {
            Packed::new(&[])
        } else {
            Packed::open(src)?
        };
        Ok(Self {
            routes,
            copies,
            bits,
        })
    }
}

#[derive(Clone, Copy)]
pub(super) struct Completion {
    start: usize,
    bit: usize,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn permutations(prefix: &mut Vec<usize>, available: &[usize], out: &mut Vec<[usize; 8]>) {
        if available.is_empty() {
            out.push(prefix.as_slice().try_into().unwrap());
            return;
        }
        for (j, &v) in available[1..].iter().enumerate() {
            prefix.push(available[0]);
            prefix.push(v);
            let mut rest = available[1..].to_vec();
            rest.remove(j);
            permutations(prefix, &rest, out);
            prefix.truncate(prefix.len() - 2);
        }
    }

    #[test]
    fn matched_octets_minimize_weighted_probes_over_all_105_pairings() {
        let mut options = vec![];
        permutations(&mut vec![], &[0, 1, 2, 3, 4, 5, 6, 7], &mut options);
        assert_eq!(options.len(), 105);
        let mut state = 123456789u64;
        let mut random = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            state
        };
        for case in 0..4096 {
            let masks: [u16; 8] = std::array::from_fn(|i| {
                let v = random() as u16;
                if i > case % 9 {
                    0
                } else {
                    v
                }
            });
            let visits: [u16; 16] = std::array::from_fn(|_| (random() % 100) as u16);
            let sets: [Vec<_>; 8] = std::array::from_fn(|i| {
                (0..16)
                    .filter(|&j| (masks[i] >> j) & 1 != 0)
                    .map(|j| [i as u32, j])
                    .collect()
            });
            let costs = masks.map(|m| {
                if m == 0 {
                    0
                } else {
                    3 + u64::from(m.count_ones().ilog2())
                }
            });
            let price = |assignment: [usize; 8], actual: bool| {
                let mut cost = 0;
                for &[a, b] in assignment.as_chunks::<2>().0 {
                    let probe = if actual {
                        costs[a]
                    } else {
                        costs[a].min(costs[b])
                    };
                    for (j, &demand) in visits.iter().enumerate() {
                        if (masks[a] ^ masks[b]) & (1 << j) != 0 {
                            cost += probe * u64::from(demand);
                        }
                    }
                }
                cost
            };
            let optimal = options.iter().map(|&p| price(p, false)).min().unwrap();
            let answer = order(sets.each_ref().map(Vec::as_slice), &visits, true);
            let mut sorted = answer;
            sorted.sort_unstable();
            assert_eq!(sorted, [0, 1, 2, 3, 4, 5, 6, 7]);
            assert_eq!(price(answer, true), optimal);
        }
    }
}
