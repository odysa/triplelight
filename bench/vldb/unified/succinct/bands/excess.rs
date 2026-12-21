//! The surplus E_i of edges over packets before the i-th PS group is
//! nondecreasing. This Elias–Fano directory restores the exact edge
//! cardinality of any consecutive full group range. Only navigation bytes.
use super::super::{
    bits::{inspect, Bits},
    image::{malformed, Decoder, Encoder},
};
use crate::contract::Work;
use std::io;

pub(super) struct Excess {
    high: Bits,
    low: Vec<u64>,
    shift: usize,
    max: usize,
}

fn parts(groups: usize, max: usize) -> (usize, usize, usize) {
    let ratio = max / groups;
    let shift = (usize::BITS - ratio.leading_zeros()) as usize;
    let high = groups + (max >> shift);
    let low = (groups * shift).div_ceil(64);
    (shift, high, low)
}

impl Excess {
    pub(super) fn bytes(groups: usize, max: usize) -> u128 {
        if max == 0 {
            return 0;
        }
        let (_, high, low) = parts(groups, max);
        Bits::stream_bytes(high) + 8 * low as u128
    }

    pub(super) fn build(source: &Bits, packets: &Bits) -> Option<Box<Self>> {
        let max = source.len() - packets.len();
        if max == 0 {
            return None;
        }
        let (shift, upper, lower) = parts(source.ones(), max);
        let mut low = vec![0; lower];
        let high =
            Bits::starts(
                upper,
                source.positions().zip(packets.positions()).enumerate().map(
                    |(i, (edge, packet))| {
                        let excess = edge - packet;
                        if shift != 0 {
                            let value = (excess as u64) & ((1 << shift) - 1);
                            let at = i * shift;
                            low[at / 64] |= value << (at % 64);
                            if at % 64 + shift > 64 {
                                low[at / 64 + 1] |= value >> (64 - at % 64);
                            }
                        }
                        i + (excess >> shift)
                    },
                ),
            );
        Some(Box::new(Self {
            high,
            low,
            shift,
            max,
        }))
    }

    pub(super) fn get(&self, i: usize, w: &mut Work) -> usize {
        if i == 0 {
            return 0;
        }
        if i == self.high.ones() {
            return self.max;
        }
        let upper = self.high.cut(i, w) - i;
        if self.shift == 0 {
            return upper;
        }
        let at = i * self.shift;
        let mut v = inspect(&self.low, at / 64, w) >> (at % 64);
        if at % 64 + self.shift > 64 {
            v |= inspect(&self.low, at / 64 + 1, w) << (64 - at % 64);
        }
        (upper << self.shift) | (v as usize & ((1 << self.shift) - 1))
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        self.high.directory(out)?;
        out.directory(&self.low)
    }

    pub(super) fn decode(
        input: &mut Decoder,
        groups: usize,
        max: usize,
    ) -> io::Result<Option<Box<Self>>> {
        if max == 0 {
            return Ok(None);
        }
        if groups == 0 {
            return Err(malformed());
        }
        let (shift, upper, lower) = parts(groups, max);
        let high = Bits::decode(input, upper)?;
        let low = input.words(lower)?;
        if !high.valid_starts(groups) {
            return Err(malformed());
        }
        if shift > 0 {
            let padding = groups * shift % 64;
            if low[0] & ((1 << shift) - 1) != 0 || padding != 0 && low[lower - 1] >> padding != 0 {
                return Err(malformed());
            }
        }
        // Validate monotonicity without allocating a decoded array.
        let answer = Self {
            high,
            low,
            shift,
            max,
        };
        if !(0..=groups)
            .map(|i| answer.get(i, &mut Work::default()))
            .is_sorted()
        {
            return Err(malformed());
        }
        Ok(Some(Box::new(answer)))
    }
}
