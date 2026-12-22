//! Prefix counts plus one packed word stream. Direction words are
//! canonical edge payload. The same rank primitive also routes events.
use super::{invalid, partition, Body, Column, Image, Work};
use std::io;

#[derive(Default)]
pub(super) struct Builder {
    raw: Vec<u64>,
    len: usize,
}
impl Builder {
    pub fn push(&mut self, bit: bool) {
        if self.len.is_multiple_of(64) {
            self.raw.push(0);
        }
        if bit {
            *self.raw.last_mut().unwrap() |= 1 << (self.len % 64);
        }
        self.len += 1;
    }
    pub fn finish(self) -> Bits {
        Bits::index(self.raw)
    }
}

impl Bits {
    pub fn index(raw: Vec<u64>) -> Self {
        let mut sum = 0;
        let mut prefix = Vec::with_capacity(raw.len() + 1);
        prefix.push(sum);
        for word in &raw {
            sum += u64::from(word.count_ones());
            prefix.push(sum);
        }
        Bits {
            data: Column::new(&raw),
            prefix: Column::new(&prefix),
        }
    }
}

#[derive(PartialEq)]
pub(super) struct Bits {
    data: Column,
    prefix: Column,
}
impl Bits {
    pub fn read(image: &mut Image<'_>) -> io::Result<Self> {
        Ok(Self {
            data: image.column()?,
            prefix: image.column()?,
        })
    }
    pub fn register<'a>(&'a self, body: &mut Body<'a>, payload: bool) {
        if payload {
            body.payload([&self.data]);
        } else {
            body.navigation([&self.data]);
        }
        body.navigation([&self.prefix]);
    }
    pub fn validate(&self, len: usize, w: &mut Work) -> io::Result<()> {
        let words = len.div_ceil(64);
        if self.data.len() != words || self.prefix.len() != words + 1 || self.prefix.get(0, w) != 0
        {
            return Err(invalid());
        }
        let (mut sum, mut low, mut high) = (0, u64::MAX, 0);
        for i in 0..words {
            let word = self.data.get(i, w);
            if i + 1 == words && !len.is_multiple_of(64) && word >> (len % 64) != 0 {
                return Err(invalid());
            }
            low = low.min(word);
            high = high.max(word);
            sum += u64::from(word.count_ones());
            if self.prefix.get(i + 1, w) != sum {
                return Err(invalid());
            }
        }
        if !self.data.canonical(low, high) || !self.prefix.canonical(0, sum) {
            return Err(invalid());
        }
        Ok(())
    }
    /// Visit set positions in order, reading each word once. A
    /// validated column has no set bits beyond its logical length.
    pub fn ones(
        &self,
        w: &mut Work,
        mut emit: impl FnMut(usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        for i in 0..self.data.len() {
            let mut bits = self.data.get(i, w);
            while bits != 0 {
                emit(i * 64 + bits.trailing_zeros() as usize, w)?;
                bits &= bits - 1;
            }
        }
        Ok(())
    }
    pub fn get(&self, i: usize, w: &mut Work) -> usize {
        ((self.data.get(i / 64, w) >> (i % 64)) & 1) as usize
    }
    pub fn before(&self, i: usize, w: &mut Work) -> usize {
        let (word, shift) = (i / 64, i % 64);
        let base = self.prefix.get(word, w) as usize;
        if shift == 0 {
            base
        } else {
            base + (self.data.get(word, w) & ((1 << shift) - 1)).count_ones() as usize
        }
    }
    // Absolute 1-based occurrence. The caller already knows this bit is
    // set somewhere in [from,to), even if either boundary splits a word.
    pub fn select(&self, from: usize, to: usize, nth: usize, w: &mut Work) -> usize {
        let q = partition(from / 64..to.div_ceil(64), |i| {
            self.prefix.get(i + 1, w) < nth as u64
        });
        let mut mask = self.data.get(q, w);
        let skip = nth - 1 - self.prefix.get(q, w) as usize;
        for _ in 0..skip {
            mask &= mask - 1;
        }
        debug_assert_ne!(mask, 0);
        q * 64 + mask.trailing_zeros() as usize
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn every_boundary_is_an_exclusive_prefix() {
        let mut w = Work::default();
        for len in [0, 1, 2, 63, 64, 65, 1023, 2048, 4097] {
            for stride in [1, 2, 7, 64, 119, 5000] {
                let mut b = Builder::default();
                let mut ones = Vec::new();
                for i in 0..len {
                    let set = (3 * i + 11) % stride == 0;
                    b.push(set);
                    if set {
                        ones.push(i);
                    }
                }
                let bits = b.finish();
                bits.validate(len, &mut w).unwrap();
                for i in 0..=len {
                    let a = ones.partition_point(|x| *x < i);
                    assert_eq!(bits.before(i, &mut w), a);
                    if let Some(&k) = ones.get(a) {
                        assert_eq!(bits.select(i, len, a + 1, &mut w), k);
                        assert_eq!(bits.select(k, k + 1, a + 1, &mut w), k);
                    }
                }
            }
        }
    }
}
