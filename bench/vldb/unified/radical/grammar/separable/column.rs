//! One role-leading ID stream. A packet begins a fresh run even
//! when the preceding packet ends with the same value.
use super::translation::{packed, width, Effort, Projection};
use super::{invalid, prefix, Encoding, PAGE};
use crate::contract::Work;
use std::io;
use std::ops::Range;

pub(super) struct Packed {
    pub projection: Projection,
    pub marks: u64,
    pub bytes: Vec<u8>,
}

impl Packed {
    pub fn from(values: &[u64], roots: u64, mode: Encoding, effort: &mut Effort) -> Self {
        let mut marks = roots;
        for (i, pair) in values.windows(2).enumerate() {
            if pair[0] != pair[1] {
                marks |= 1 << (i + 1);
            }
        }
        let projection = Projection::choose(values, marks.count_ones(), mode, effort);
        let bits = projection.bits();
        let mut bytes = Vec::with_capacity(packed(bits, marks.count_ones()));
        let mut word = 0u128;
        let mut size = 0;
        for (i, &x) in values.iter().enumerate() {
            if marks & (1 << i) == 0 {
                continue;
            }
            word |= (projection.encode(x) as u128) << size;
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
            projection,
            marks,
            bytes,
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Column<'a> {
    projection: Projection,
    starts: u64,
    bits: u8,
    values: &'a [u8],
}

impl<'a> Column<'a> {
    pub fn open(input: &mut &'a [u8], projection: Projection, starts: u64) -> io::Result<Self> {
        if starts & 1 == 0 {
            return Err(invalid());
        }
        let bits = projection.bits();
        let size = packed(bits, starts.count_ones());
        let (values, rest) = input.split_at_checked(size).ok_or_else(invalid)?;
        *input = rest;
        Ok(Self {
            projection,
            starts,
            bits,
            values,
        })
    }
    pub fn bytes(self) -> usize {
        self.values.len() + 8 * usize::from(self.projection.mask().is_some())
    }

    pub fn constant(self, start: usize, n: usize) -> bool {
        (prefix(start + n) ^ prefix(start + 1)) & self.starts == 0
    }

    /// The local run crossing a child boundary, or an empty range
    /// when the two primary values differ.
    pub fn crossing(self, base: usize, n: usize, cut: usize) -> Range<usize> {
        let boundary = base + cut;
        if self.starts & (1 << boundary) != 0 {
            return cut..cut;
        }
        let below = self.starts & prefix(boundary);
        let first = below.ilog2() as usize;
        let end = (self.starts & !prefix(boundary)).trailing_zeros() as usize;
        first.max(base) - base..end.min(base + n) - base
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

    fn code(self, at: usize, w: &mut Work) -> u64 {
        let i = (self.starts & prefix(at + 1)).count_ones() as usize - 1;
        self.delta(i, w)
    }
    pub fn get(self, at: usize, w: &mut Work) -> u64 {
        self.projection.base() + self.projection.deposit(self.code(at, w))
    }
    pub fn validate(self, n: usize, roots: u64) -> io::Result<()> {
        if self.starts & roots != roots || self.starts & !prefix(n) != 0 {
            return Err(invalid());
        }
        let len = self.starts.count_ones() as usize;
        let mut lo = u64::MAX;
        let mut hi = 0;
        let mut used = 0;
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
            used |= x;
            prev = x;
            lo = lo.min(x);
            hi = hi.max(x);
            i += 1;
        }
        let last = (len * self.bits as usize) % 8;
        let max = self.projection.deposit(hi);
        if self.projection.mask().is_some() {
            let span = max - self.projection.deposit(lo);
            if used != prefix(self.bits as usize)
                || self.bytes() >= packed(width(span), self.starts.count_ones())
            {
                return Err(invalid());
            }
        } else if lo != 0 || width(hi) != self.bits {
            return Err(invalid());
        }
        if self.projection.base().checked_add(max).is_none()
            || last != 0 && self.values[self.values.len() - 1] >> last != 0
        {
            return Err(invalid());
        }
        Ok(())
    }

    pub fn may_match(self, lo: u64, hi: u64) -> bool {
        hi >= self.projection.base() && lo <= self.projection.upper()
    }
    pub fn interval(self, start: usize, n: usize, lo: u64, hi: u64, w: &mut Work) -> Range<usize> {
        let end = start + n;
        let mut cut = |mut l: usize, target: u64, upper: bool| {
            let (code, exact) = self.projection.predecessor(target);
            let mut r = end;
            while l < r {
                let i = (r + l) / 2;
                let x = self.code(i, w);
                if x < code || (upper || !exact) && x == code {
                    l = i + 1;
                } else {
                    r = i;
                }
            }
            l
        };
        let left = if lo <= self.projection.base() {
            start
        } else {
            cut(start, lo, false)
        };
        let right = if hi >= self.projection.upper() {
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
