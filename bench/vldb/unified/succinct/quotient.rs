//! Lossy subject quotients in terminal order. A reverse interval is already
//! sorted by subject, so exact interval intersections only need to inspect
//! buckets surviving a merge. Charge every copied quotient as a replica.
use super::bits::{inspect, width, Bits, Code, Span};
use super::image::{malformed, Decoder, Encoder};
use crate::contract::Work;
use std::io;

#[cfg(test)]
mod tests;

pub(super) struct Quotients {
    shift: usize,
    bits: usize,
    subjects: usize,
    codes: Vec<u64>,
}

pub(super) const MAGIC: &[u8; 8] = b"TLSUCC09";

impl Quotients {
    fn eligible(shift: usize, subjects: usize, n: usize) -> bool {
        shift > 0 && shift < width(subjects) && u32::try_from(n).is_ok() && usize::BITS >= 64
    }

    /// Every split plan reaches the same stable object terminal order.
    /// Scatter subject buckets without invoking the inverse once per edge.
    pub(super) fn build<C: Code>(
        shift: usize,
        stream: &[C],
        positions: &[usize],
        groups: &Bits,
        alphabet: usize,
    ) -> Option<Self> {
        let n = stream.len();
        let subjects = groups.ones();
        if !Self::eligible(shift, subjects, n) {
            return None;
        }
        let bits = width(subjects) - shift;
        let radix = width(alphabet);
        let bucket = |o: C| {
            if radix == 0 {
                0
            } else {
                o.value().reverse_bits() >> (usize::BITS as usize - radix)
            }
        };
        let mut cursor = vec![0u32; 1 << radix];
        for &o in stream {
            cursor[bucket(o)] += 1;
        }
        let mut offset = 0;
        for count in &mut cursor {
            let next = offset + *count;
            *count = offset;
            offset = next;
        }
        let mut owners = vec![u32::MAX; n];
        for (i, &start) in positions.iter().enumerate() {
            owners[start] = (groups.owner(i, &mut Work::default()) >> shift) as u32;
        }
        let mut codes = vec![0u64; (bits * n).div_ceil(64)];
        let mut q = u32::MAX;
        for (&o, &owner) in stream.iter().zip(&owners) {
            if owner != u32::MAX {
                q = owner;
            }
            let at = &mut cursor[bucket(o)];
            let first = *at as usize * bits;
            *at += 1;
            codes[first / 64] |= u64::from(q) << (first % 64);
            if first % 64 + bits > 64 {
                codes[first / 64 + 1] |= u64::from(q) >> (64 - first % 64);
            }
        }
        Some(Self {
            shift,
            bits,
            subjects,
            codes,
        })
    }

    pub(super) fn header(&self, writer: &mut Encoder) -> io::Result<()> {
        writer.header(&[u64::from_le_bytes(*MAGIC), self.shift as u64])
    }

    pub(super) fn encode(&self, writer: &mut Encoder) -> io::Result<()> {
        writer.replicas(&self.codes)
    }

    pub(super) fn decode(
        input: &mut Decoder,
        shift: usize,
        subjects: usize,
        n: usize,
    ) -> io::Result<Self> {
        if !Self::eligible(shift, subjects, n) {
            return Err(malformed());
        }
        let bits = width(subjects) - shift;
        let size = n.checked_mul(bits).ok_or_else(malformed)?;
        let codes = input.words(size.div_ceil(64))?;
        if size % 64 != 0 && codes[size / 64] >> (size % 64) != 0 {
            return Err(malformed());
        }
        let this = Self {
            shift,
            bits,
            subjects,
            codes,
        };
        let mut w = Work::default();
        if (0..n).any(|i| this.get(i, &mut w) << shift >= subjects) {
            return Err(malformed());
        }
        Ok(this)
    }

    fn get(&self, i: usize, w: &mut Work) -> usize {
        let bit = self.bits * i;
        let mut q = inspect(&self.codes, bit / 64, w) >> (bit % 64);
        if bit % 64 + self.bits > 64 {
            q |= inspect(&self.codes, bit / 64 + 1, w) << (64 - bit % 64);
        }
        q as usize & ((1 << self.bits) - 1)
    }

    pub(super) fn intersect(
        &self,
        a: Span,
        b: Span,
        work: &mut Work,
        mut visit: impl FnMut(Span, Span, Span, &mut Work) -> bool,
    ) {
        let mut left = Cursor::new(self, a, work);
        let mut right = Cursor::new(self, b, work);
        while !left.span.is_empty() && !right.span.is_empty() {
            if left.value < right.value {
                left.skip(right.value, work);
            } else if right.value < left.value {
                right.skip(left.value, work);
            } else {
                let lo = left.value << self.shift;
                let hi = self.subjects.min(lo + (1 << self.shift));
                let l = left.take(work);
                let r = right.take(work);
                if !visit(l, r, lo..hi, work) {
                    break;
                }
            }
        }
    }
}

struct Cursor<'a> {
    directory: &'a Quotients,
    span: Span,
    value: usize,
}

impl<'a> Cursor<'a> {
    fn new(directory: &'a Quotients, span: Span, w: &mut Work) -> Self {
        let value = if span.is_empty() {
            0
        } else {
            directory.get(span.start, w)
        };
        Self {
            directory,
            span,
            value,
        }
    }

    fn skip(&mut self, lower: usize, w: &mut Work) {
        while self.value < lower {
            self.span.start += 1;
            if self.span.is_empty() {
                break;
            }
            self.value = self.directory.get(self.span.start, w);
        }
    }

    fn take(&mut self, w: &mut Work) -> Span {
        let start = self.span.start;
        self.skip(self.value + 1, w);
        start..self.span.start
    }
}
