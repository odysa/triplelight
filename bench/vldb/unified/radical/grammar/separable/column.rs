//! One role-leading ID stream. A packet begins a fresh run even
//! when the preceding packet ends with the same value.
use super::{invalid, prefix, PAGE};
use crate::contract::Work;
use std::io;
use std::ops::Range;

pub(super) struct Packed {
    pub base: u64,
    pub marks: u64,
    pub bits: u8,
    pub bytes: Vec<u8>,
}

fn width(x: u64) -> u8 {
    (64 - x.leading_zeros()) as u8
}

impl Packed {
    pub fn from(values: &[u64], roots: u64) -> Self {
        let base = *values.iter().min().unwrap();
        let bits = width(values.iter().max().unwrap() - base);
        let mut bytes = vec![];
        let mut marks = roots;
        let mut word = 0u128;
        let mut size = 0;
        for (i, &x) in values.iter().enumerate() {
            if roots & (1 << i) == 0 && x == values[i - 1] {
                continue;
            }
            marks |= 1 << i;
            word |= ((x - base) as u128) << size;
            size += bits;
            while size >= 8 {
                bytes.push(word as u8);
                word >>= 8;
                size -= 8;
            }
        }
        if size > 0 {
            bytes.push(word as u8);
        }
        Self {
            base,
            marks,
            bits,
            bytes,
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Column<'a> {
    base: u64,
    starts: u64,
    bits: u8,
    values: &'a [u8],
}

impl<'a> Column<'a> {
    pub fn open(input: &mut &'a [u8], base: u64, bits: u8, starts: u64) -> io::Result<Self> {
        if bits > 64 || starts & 1 == 0 {
            return Err(invalid());
        }
        let size = (bits as usize * starts.count_ones() as usize).div_ceil(8);
        let (values, rest) = input.split_at_checked(size).ok_or_else(invalid)?;
        *input = rest;
        Ok(Self {
            base,
            starts,
            bits,
            values,
        })
    }
    pub fn bytes(self) -> usize {
        self.values.len()
    }

    pub fn constant(self, start: usize, n: usize) -> bool {
        (prefix(start + n) ^ prefix(start + 1)) & self.starts == 0
    }

    fn delta(self, index: usize, w: &mut Work) -> u64 {
        if self.bits == 0 {
            return 0;
        }
        let bit = index * self.bits as usize;
        let start = bit / 8;
        let stop = (bit + self.bits as usize).div_ceil(8);
        let mut word = [0u8; 16];
        word[..stop - start].copy_from_slice(&self.values[start..stop]);
        w.read_bytes += (stop - start) as u64;
        (u128::from_le_bytes(word) >> (bit & 7)) as u64 & prefix(self.bits as usize)
    }

    pub fn get(self, at: usize, w: &mut Work) -> u64 {
        let i = (self.starts & prefix(at + 1)).count_ones() as usize - 1;
        self.base + self.delta(i, w)
    }
    pub fn validate(self, n: usize, roots: u64) -> io::Result<()> {
        if self.starts & roots != roots || self.starts & !prefix(n) != 0 {
            return Err(invalid());
        }
        let len = self.starts.count_ones() as usize;
        let mut lo = u64::MAX;
        let mut hi = 0;
        let mut prev = 0;
        let mut i = 0;
        for offset in 0..n {
            if self.starts & (1 << offset) == 0 {
                continue;
            }
            let x = self.delta(i, &mut Work::default());
            if roots & (1 << offset) == 0 && x <= prev {
                return Err(invalid());
            }
            prev = x;
            lo = lo.min(x);
            hi = hi.max(x);
            i += 1;
        }
        let last = (len * self.bits as usize) % 8;
        if lo != 0
            || self.base.checked_add(hi).is_none()
            || width(hi) != self.bits
            || last != 0 && self.values[self.values.len() - 1] >> last != 0
        {
            return Err(invalid());
        }
        Ok(())
    }

    pub fn may_match(self, lo: u64, hi: u64) -> bool {
        hi >= self.base && lo <= self.base.saturating_add(prefix(self.bits as usize))
    }
    pub fn interval(self, start: usize, n: usize, lo: u64, hi: u64, w: &mut Work) -> Range<usize> {
        let end = start + n;
        let mut cut = |mut l: usize, target: u64, upper: bool| {
            let mut r = end;
            while l < r {
                let i = (r + l) / 2;
                let x = self.get(i, w);
                if x < target || upper && x == target {
                    l = i + 1;
                } else {
                    r = i;
                }
            }
            l
        };
        let left = if lo <= self.base {
            start
        } else {
            cut(start, lo, false)
        };
        let right = if hi >= self.base.saturating_add(prefix(self.bits as usize)) {
            end
        } else {
            cut(left, hi, true)
        };
        left..right
    }
    pub fn all_starts(self) -> u64 {
        self.starts
    }
}

const _: () = assert!(PAGE == 64);
