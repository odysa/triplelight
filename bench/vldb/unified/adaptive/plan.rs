//! A canonical edge is owned by one of its two endpoints. The other
//! endpoint either probes only relevant groups of eight owner masks or
//! reads an explicit copy of its missing neighbors. All three decisions
//! share one capacitated cut, with no vertex per edge.
use super::cut::{Network, HARD};

pub(super) type Masks = [[u64; 64]; 2];
pub(super) type Demand = [[u16; 64]; 2];

#[derive(Clone, Copy, Debug)]
pub struct Prices {
    pub stored_byte: u16,
    pub build_record: u16,
    pub read_byte: u16,
    pub decode_word: u16,
    pub cache_line: u16,
    pub page_io: u16,
}

impl Default for Prices {
    fn default() -> Self {
        Self {
            stored_byte: 32,
            build_record: 8,
            read_byte: 1,
            decode_word: 4,
            cache_line: 16,
            page_io: 0,
        }
    }
}

#[derive(Clone, Copy)]
struct Bill {
    owner: u64,
    residual: u64,
    extra_copy: u64,
    group: u64,
}

impl Prices {
    fn bill(self, probes: u16) -> Bill {
        let n = u64::from(probes);
        let byte = u64::from(self.stored_byte);
        let build = u64::from(self.build_record);
        let read = u64::from(self.read_byte);
        let decode = u64::from(self.decode_word);
        let miss = u64::from(self.cache_line) + u64::from(self.page_io);
        let owner = 8 * byte + build + n * (8 * read + decode + miss);
        let residual = byte + build + n * (read + miss);
        Bill {
            owner,
            residual,
            extra_copy: owner - residual,
            // Up to eight consecutive words span at most two lines
            // and two storage pages, even without alignment.
            group: n * (8 * (8 * read + decode) + 2 * miss),
        }
    }
}

pub(super) fn ones(mut word: u64) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if word == 0 {
            return None;
        }
        let i = word.trailing_zeros() as usize;
        word &= word - 1;
        Some(i)
    })
}

pub(super) fn groups(word: u64) -> u8 {
    let mut groups = 0;
    for g in 0..8 {
        groups |= u8::from(((word >> (8 * g)) & 255) != 0) << g;
    }
    groups
}

#[derive(Clone, Copy, Default)]
struct Gates {
    owner: usize,
    residual: usize,
    copied: usize,
    probes: [usize; 8],
}

impl Gates {
    fn add(net: &mut Network, row: bool, all: u64, bill: Bill, copy: bool) -> Self {
        if all == 0 {
            return Self::default();
        }
        // Row ownership is positive. Its residual is column-owned,
        // hence negative. The signs reverse for a column endpoint.
        let owner = net.node();
        let residual = net.node();
        let copied = net.node();
        net.fee(owner, row, bill.owner);
        net.fee(residual, !row, bill.residual);
        net.fee(copied, !row, if copy { bill.extra_copy } else { HARD });
        net.link(copied, residual, !row, HARD);
        let mut probes = [0; 8];
        for g in ones(u64::from(groups(all))) {
            let probe = net.node();
            probes[g] = probe;
            net.link(probe, residual, !row, HARD);
            net.link(probe, copied, !row, bill.group);
            // This endpoint owns an edge or the opposite owner group
            // supplies it. Repeated once per nonempty group.
            net.link(probe, owner, row, HARD);
        }
        Self {
            owner,
            residual,
            copied,
            probes,
        }
    }
}

pub(super) struct Plan {
    pub(super) owned: Masks,
    pub(super) copied: [u64; 2],
    pub(super) price: u64,
}

impl Plan {
    pub(super) fn solve(all: &Masks, probes: &Demand, prices: Prices, copies: bool) -> Self {
        assert!(prices.stored_byte > 0);
        let mut net = Network::new();
        let mut gates = [[Gates::default(); 64]; 2];
        for side in 0..2 {
            for i in 0..64 {
                gates[side][i] = Gates::add(
                    &mut net,
                    side == 0,
                    all[side][i],
                    prices.bill(probes[side][i]),
                    copies,
                );
            }
        }
        for (i, &row) in all[0].iter().enumerate() {
            let a = &gates[0][i];
            for j in ones(row) {
                let b = &gates[1][j];
                // Together with the two local group implications these
                // are precisely (A & Qb) | (B & Qa) in conjunctive form.
                net.arc(b.owner, a.owner, HARD);
                net.arc(a.probes[j / 8], b.probes[i / 8], HARD);
            }
        }
        let (price, selected) = net.solve();
        let mut plan = Self {
            owned: [[0; 64]; 2],
            copied: [0; 2],
            price,
        };
        for (i, &row) in all[0].iter().enumerate() {
            let a = &gates[0][i];
            for j in ones(row) {
                let b = &gates[1][j];
                if selected[a.owner] && selected[b.probes[i / 8]] {
                    plan.owned[0][i] |= 1 << j;
                } else {
                    debug_assert!(!selected[b.owner] && !selected[a.probes[j / 8]]);
                    plan.owned[1][j] |= 1 << i;
                }
            }
        }
        for side in 0..2 {
            for (i, gate) in gates[side].iter().enumerate() {
                if all[side][i] != plan.owned[side][i] {
                    debug_assert_eq!(selected[gate.residual], side == 1);
                    if selected[gate.copied] == (side == 1) {
                        plan.copied[side] |= 1 << i;
                    }
                }
            }
        }
        debug_assert_eq!(price, plan.cost(all, probes, prices));
        plan
    }

    pub(super) fn cost(&self, all: &Masks, probes: &Demand, prices: Prices) -> u64 {
        let mut total = 0;
        for side in 0..2 {
            for i in 0..64 {
                let b = prices.bill(probes[side][i]);
                let own = self.owned[side][i];
                if own != 0 {
                    total += b.owner;
                }
                let missing = all[side][i] ^ own;
                if missing != 0 {
                    total += b.residual;
                    if self.copied[side] >> i & 1 != 0 {
                        total += b.extra_copy;
                    } else {
                        total += u64::from(groups(missing).count_ones()) * b.group;
                    }
                }
            }
        }
        total
    }
}

#[cfg(test)]
#[path = "plan_tests.rs"]
mod tests;
