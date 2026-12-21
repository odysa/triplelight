//! Evaluate a query's local witness membership for 64 occurrence
//! positions at once. Merge identical Boolean cofactors at every bit.
use super::choice::MAX_BITS;
use crate::contract::Work;
use std::collections::BTreeMap;

const LIMIT: usize = 1 << MAX_BITS;

#[derive(Default)]
pub(super) struct Set {
    words: [u64; LIMIT.div_ceil(64)],
    n: usize,
    last: usize,
}

impl Set {
    pub(super) fn insert(&mut self, local: usize, w: &mut Work) {
        let mask = 1u64 << (local % 64);
        let slot = &mut self.words[local / 64];
        if *slot & mask == 0 {
            *slot |= mask;
            self.last = local;
            self.n += 1;
            w.buffered += 1;
        }
    }

    pub(super) fn lone(&self) -> Option<usize> {
        (self.n == 1).then_some(self.last)
    }

    pub(super) fn empty(&self) -> bool {
        self.n == 0
    }

    pub(super) fn compile(&self, bits: usize) -> Circuit {
        let mut state = [0u16; LIMIT];
        let mut count = 1 << bits;
        for (i, dest) in state[..count].iter_mut().enumerate() {
            *dest = ((self.words[i / 64] >> (i % 64)) & 1) as u16;
        }
        let mut gates = Vec::new();
        for bit in 0..bits {
            let mut shared = BTreeMap::new();
            count /= 2;
            for i in 0..count {
                let a = state[2 * i];
                let b = state[2 * i + 1];
                state[i] = if a == b {
                    a
                } else {
                    *shared.entry((a, b)).or_insert_with(|| {
                        gates.push([bit as u16, a, b]);
                        (gates.len() + 1) as u16
                    })
                };
            }
        }
        let mut values = vec![0u64; gates.len() + 2];
        values[1] = u64::MAX;
        Circuit {
            gates,
            answer: state[0] as usize,
            values,
        }
    }
}

pub(super) struct Circuit {
    gates: Vec<[u16; 3]>,
    answer: usize,
    values: Vec<u64>,
}

/// Projection from local row IDs onto a word of occurrence positions.
pub(super) enum Projection {
    All,
    One(usize),
    Several(Circuit),
}

impl Projection {
    pub(super) fn new(rows: &[u32], total: usize, bits: usize, w: &mut Work) -> Self {
        if rows.len() == total {
            return Self::All;
        }
        let mask = (1 << bits) - 1;
        if let [rank] = rows {
            return Self::One(*rank as usize & mask);
        }
        let mut set = Set::default();
        for &rank in rows {
            set.insert(rank as usize & mask, w);
        }
        Self::Several(set.compile(bits))
    }

    pub(super) fn matching(&mut self, planes: &[u64], mut live: u64) -> u64 {
        match self {
            Self::All => live,
            Self::One(rank) => {
                for (i, &word) in planes.iter().enumerate() {
                    live &= if *rank >> i & 1 != 0 { word } else { !word };
                }
                live
            }
            Self::Several(circuit) => live & circuit.evaluate(planes),
        }
    }
}

impl Circuit {
    pub(super) fn evaluate(&mut self, planes: &[u64]) -> u64 {
        let values = &mut self.values;
        for (i, &[bit, low, high]) in self.gates.iter().enumerate() {
            let a = values[low as usize];
            let b = values[high as usize];
            values[i + 2] = a ^ ((a ^ b) & planes[bit as usize]);
        }
        values[self.answer]
    }
}

#[test]
fn every_boolean_function_of_three_row_bits() {
    let mut work = Work::default();
    let lanes: [u64; 3] =
        std::array::from_fn(|b| (0..64).fold(0u64, |mask, i| mask | (((i >> b) & 1) << i)));
    for bits in 0..256u64 {
        let mut set = Set::default();
        for i in 0..8 {
            if bits >> i & 1 != 0 {
                set.insert(i, &mut work);
            }
        }
        let want = bits * 0x0101010101010101;
        assert_eq!(set.compile(3).evaluate(&lanes), want);
    }
}
