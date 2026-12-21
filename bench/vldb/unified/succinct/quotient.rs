//! Lossy subject quotients in terminal order. A reverse interval is already
//! sorted by subject, so exact interval intersections only need to inspect
//! buckets surviving a merge. Charge every copied quotient as a replica.
mod phase;
use super::bits::{inspect, width, Bits, Code, Ones, Span};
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
    high: Option<Box<Bits>>,
}

pub(super) const MAGIC: &[u8; 8] = b"TLSUCC09";
const PHASE: usize = 1 << 8;

fn put(codes: &mut [u64], bits: usize, i: usize, value: u64) {
    if bits == 0 {
        return;
    }
    let first = bits * i;
    codes[first / 64] |= value << (first % 64);
    if first % 64 + bits > 64 {
        codes[first / 64 + 1] |= value >> (64 - first % 64);
    }
}

impl Quotients {
    fn eligible(shift: usize, subjects: usize, n: usize) -> bool {
        n > 0
            && shift > 0
            && shift < width(subjects)
            && u32::try_from(n).is_ok()
            && usize::BITS >= 64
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
            put(&mut codes, bits, *at as usize, u64::from(q));
            *at += 1;
        }
        drop(cursor);
        drop(owners);
        let mut result = Self {
            shift,
            bits,
            subjects,
            codes,
            high: None,
        };
        if std::env::var("TL_SUCCINCT_PHASE").as_deref() == Ok("ef") {
            result.compress(n);
        }
        Some(result)
    }

    pub(super) fn framing(&self) -> u128 {
        if self.high.is_some() {
            32
        } else {
            16
        }
    }

    pub(super) fn header(&self, writer: &mut Encoder) -> io::Result<()> {
        let config = self.shift | if self.high.is_some() { PHASE } else { 0 };
        writer.header(&[u64::from_le_bytes(*MAGIC), config as u64])
    }

    pub(super) fn encode(&self, writer: &mut Encoder) -> io::Result<()> {
        if let Some(high) = &self.high {
            writer.header(&[self.bits as u64, high.len() as u64])?;
            high.replica(writer)?;
        }
        writer.replicas(&self.codes)
    }

    pub(super) fn decode(
        input: &mut Decoder,
        config: usize,
        subjects: usize,
        n: usize,
    ) -> io::Result<Self> {
        let shift = config & !PHASE;
        if !Self::eligible(shift, subjects, n) {
            return Err(malformed());
        }
        let raw = width(subjects) - shift;
        let (bits, high) = if config & PHASE != 0 {
            Self::read_phase(input, n, raw)?
        } else {
            (raw, None)
        };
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
            high,
        };
        if !this.valid(n) {
            return Err(malformed());
        }
        Ok(this)
    }

    fn universe(&self) -> usize {
        self.subjects.div_ceil(1 << self.shift)
    }

    fn low(&self, i: usize, w: &mut Work) -> usize {
        if self.bits == 0 {
            return 0;
        }
        let bit = self.bits * i;
        let mut q = inspect(&self.codes, bit / 64, w) >> (bit % 64);
        if bit % 64 + self.bits > 64 {
            q |= inspect(&self.codes, bit / 64 + 1, w) << (64 - bit % 64);
        }
        q as usize & ((1 << self.bits) - 1)
    }

    #[cfg(test)]
    fn get(&self, i: usize, w: &mut Work) -> usize {
        Cursor::new(self, i..i + 1, w).value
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
    origin: usize,
    upper: Option<Ones<'a>>,
}

impl<'a> Cursor<'a> {
    fn new(directory: &'a Quotients, span: Span, w: &mut Work) -> Self {
        let mut result = Self {
            directory,
            span,
            value: 0,
            origin: 0,
            upper: None,
        };
        if !result.span.is_empty() {
            result.upper = directory
                .high
                .as_ref()
                .map(|b| b.ones_at(result.span.start, w));
            let first = result.lifted(w);
            result.value = if result.upper.is_some() {
                first % directory.universe()
            } else {
                first
            };
            result.origin = first - result.value;
        }
        result
    }

    fn lifted(&mut self, w: &mut Work) -> usize {
        let i = self.span.start;
        let h = self.upper.as_mut().map_or(0, |ones| ones.next(w) - i);
        (h << self.directory.bits) | self.directory.low(i, w)
    }

    fn skip(&mut self, lower: usize, w: &mut Work) {
        while self.value < lower {
            self.span.start += 1;
            if self.span.is_empty() {
                break;
            }
            self.value = self.lifted(w) - self.origin;
        }
    }

    fn take(&mut self, w: &mut Work) -> Span {
        let start = self.span.start;
        self.skip(self.value + 1, w);
        start..self.span.start
    }
}
