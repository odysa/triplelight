//! The global sequence of subject quotients is monotone inside each PO
//! range. Add the smallest whole number of universes needed at each drop.
//! One Elias–Fano stream then suffices, with no PO offset directory.
use super::{malformed, put, Bits, Decoder, Quotients};
use crate::contract::Work;
use std::io;

fn packed(n: usize, bits: usize) -> u128 {
    (n as u128 * bits as u128).div_ceil(64) * 8
}

fn bytes(n: usize, bits: usize, high: usize) -> u128 {
    16 + packed(n, bits) + Bits::stream_bytes(high)
}

impl Quotients {
    pub(super) fn lifted(&self, n: usize) -> impl Iterator<Item = usize> + '_ {
        let mut previous = 0;
        let mut origin = 0;
        let m = self.universe();
        (0..n).map(move |i| {
            let q = self.low(i, &mut Work::default());
            if q < previous {
                origin += m;
            }
            previous = q;
            origin + q
        })
    }

    pub(super) fn compress(&mut self, n: usize) {
        debug_assert!(self.high.is_none());
        let maximum = self.lifted(n).last().unwrap();
        let (price, bits, len) = (0..self.bits)
            .map(|bits| {
                let len = n + (maximum >> bits);
                (bytes(n, bits, len), bits, len)
            })
            .min()
            .unwrap();
        if price >= packed(n, self.bits) {
            return;
        }
        let mut codes = vec![0u64; (n * bits).div_ceil(64)];
        let high = Bits::starts(
            len,
            self.lifted(n).enumerate().map(|(i, x)| {
                put(&mut codes, bits, i, (x & ((1 << bits) - 1)) as u64);
                i + (x >> bits)
            }),
        );
        self.codes = codes;
        self.bits = bits;
        self.high = Some(Box::new(high));
    }

    pub(super) fn read_phase(
        input: &mut Decoder,
        n: usize,
        raw: usize,
    ) -> io::Result<(usize, Option<Box<Bits>>)> {
        let bits = input.number()?;
        let len = input.number()?;
        if bits >= raw || len < n || bytes(n, bits, len) >= packed(n, raw) {
            return Err(malformed());
        }
        let high = Bits::decode(input, len)?;
        if high.ones() != n || !high.test(len - 1, &mut Work::default()) {
            return Err(malformed());
        }
        Ok((bits, Some(Box::new(high))))
    }

    pub(super) fn valid(&self, n: usize) -> bool {
        let mut work = Work::default();
        let universe = self.universe();
        let Some(high) = &self.high else {
            return (0..n).all(|i| self.low(i, &mut work) < universe);
        };
        let mut prior = 0;
        for (i, pos) in high.positions().enumerate() {
            let next = ((pos - i) << self.bits) | self.low(i, &mut work);
            if next < prior || next - prior >= universe {
                return false;
            }
            prior = next;
        }
        true
    }
}
