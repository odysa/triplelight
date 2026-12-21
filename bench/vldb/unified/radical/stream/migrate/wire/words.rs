//! A small bit reservoir for streaming packed words to a byte writer.
//! A writer never holds a full old word when the next value arrives.
use super::mismatch;
use std::io::{self, Write};

#[derive(Clone, Copy)]
pub(super) struct Format {
    base: u64,
    width: usize,
}

impl Format {
    pub fn new(low: u64, high: u64) -> Self {
        let base = low.min(high);
        Self {
            base,
            width: (64 - (high - base).leading_zeros()) as usize,
        }
    }
    pub fn bits(self, n: usize) -> usize {
        n * self.width
    }
    pub fn bytes(self, n: usize) -> u64 {
        8 * self.bits(n).div_ceil(64) as u64
    }
    pub fn header(self, n: usize, out: &mut impl Write) -> io::Result<()> {
        out.write_all(&(n as u64).to_le_bytes())?;
        out.write_all(&self.base.to_le_bytes())?;
        out.write_all(&[self.width as u8])
    }
    pub fn recover(self, word: u128) -> io::Result<u64> {
        let small = (word & ((1u128 << self.width) - 1)) as u64;
        self.base.checked_add(small).ok_or_else(mismatch)
    }
    pub fn writer(self) -> Packed {
        Packed {
            layout: self,
            reservoir: 0,
            bits: 0,
        }
    }
}

pub(super) struct Packed {
    layout: Format,
    reservoir: u128,
    bits: usize,
}
impl Packed {
    pub fn push(&mut self, n: u64, dest: &mut impl Write) -> io::Result<()> {
        let value = n.checked_sub(self.layout.base).ok_or_else(mismatch)? as u128;
        if value >= 1u128 << self.layout.width {
            return Err(mismatch());
        }
        self.reservoir |= value << self.bits;
        self.bits += self.layout.width;
        if self.bits >= 64 {
            dest.write_all(&(self.reservoir as u64).to_le_bytes())?;
            self.reservoir >>= 64;
            self.bits -= 64;
        }
        Ok(())
    }
    pub fn finish(self, dest: &mut impl Write) -> io::Result<()> {
        if self.bits > 0 {
            dest.write_all(&(self.reservoir as u64).to_le_bytes())?;
        }
        Ok(())
    }
}
