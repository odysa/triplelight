//! A rank substitution internal to one leaf. The first ID is in the
//! column header. Omit its zero offset and the known final unary mark.
//! The former count word carries both type information and twelve bits
//! of this alphabet. Event length is already in the enclosing part.
use super::{guard, Field, Form, Input, Layout, Sink};
use std::io;

const PREFIX: usize = 12;
const LOW: usize = 65;
const HIGH: usize = 127;

#[derive(Clone, Copy)]
struct Shape {
    count: usize,
    low: usize,
    high: usize,
}

impl Shape {
    fn fit(count: usize, excess: u64) -> Self {
        // Beyond the final power of two a further low bit can save
        // at most count−1 unary positions and costs that many bits.
        let ratio = (excess / (count - 1) as u64).max(1);
        let low = (ratio.ilog2() as usize).min(HIGH - LOW);
        let high = (excess >> low) as usize;
        debug_assert!(high < 512);
        Self { count, low, high }
    }

    fn bits(self) -> usize {
        (self.count - 1) * (1 + self.low) + self.high - 1
    }

    fn tail(self) -> usize {
        self.bits().saturating_sub(PREFIX).div_ceil(8)
    }

    fn marker(self, i: usize, high: usize) -> usize {
        (self.count - 1) * self.low + i + high
    }

    fn write(self, out: &mut Sink, form: Form, offsets: &[u64]) -> io::Result<()> {
        let mut bits = vec![0u8; 2 + self.tail()];
        for (i, &v) in offsets[1..].iter().enumerate() {
            let gap = v - (i + 1) as u64;
            put(&mut bits, i * self.low, self.low, gap);
            if i + 2 < self.count {
                put(&mut bits, self.marker(i, (gap >> self.low) as usize), 1, 1);
            }
        }
        let kind = match form {
            Form::Labels => 0,
            Form::Events(layout, linked) => {
                let role = match layout {
                    Layout::Ascending => 1,
                    Layout::Cyclic => 2,
                    Layout::Expanded => 3,
                };
                role + 3 * usize::from(linked)
            }
        };
        let header = (self.count - 1) | (self.high << 8) | (kind << 17);
        let prefix = usize::from(u16::from_le_bytes([bits[0], bits[1]]) >> 4);
        out.u32(header | (prefix << 20))?;
        out.put(&[(LOW + self.low) as u8], Field::Frame)?;
        out.put(&bits[2..], Field::Data)
    }

    fn restore(self, first: u64, bits: Tape<'_>) -> io::Result<Dictionary> {
        let mut offsets = Vec::with_capacity(self.count);
        offsets.push(0);
        let (mut high, mut old) = (0, 0);
        for i in 0..self.count - 1 {
            // Reject an extra or missing high mark before the implicit
            // final one. At the final rank only zeroes may remain.
            let final_rank = i + 2 == self.count;
            loop {
                let j = self.marker(i, high);
                if j == self.bits() {
                    guard(final_rank && high == self.high)?;
                    break;
                }
                if bits.get(j, 1) == 1 {
                    guard(!final_rank)?;
                    break;
                }
                high += 1;
                guard(high <= self.high)?;
            }
            let prefix = (high as u128) << self.low;
            let gap = prefix + u128::from(bits.get(i * self.low, self.low));
            let offset = gap + (i + 1) as u128;
            guard(gap >= old && offset + u128::from(first) <= u128::from(u64::MAX))?;
            offsets.push(offset as u64);
            old = gap;
        }
        guard(old != 0 && Self::fit(self.count, old as u64).low == self.low)?;
        Ok(Dictionary {
            offsets: offsets.into_boxed_slice(),
        })
    }
}

/// The alphabet borrows the tail until all offsets have been checked.
/// A decoder holds two inline header bytes and no second payload copy.
struct Tape<'a> {
    prefix: [u8; 2],
    tail: &'a [u8],
}

impl<'a> Tape<'a> {
    fn read(src: &mut Input<'a>, header: usize, bits: usize) -> io::Result<Self> {
        let len = bits.saturating_sub(PREFIX).div_ceil(8);
        let prefix = (((header >> 20) as u16) << 4).to_le_bytes();
        let tape = Self {
            prefix,
            tail: src.take(len)?,
        };
        guard(tape.get(bits, PREFIX + 8 * len - bits) == 0)?;
        Ok(tape)
    }

    fn get(&self, at: usize, len: usize) -> u64 {
        let mut value = 0;
        let mut k = 0;
        while k < len {
            let p = at + 4 + k;
            let byte = if p < 16 {
                self.prefix[p / 8]
            } else {
                self.tail[p / 8 - 2]
            };
            let step = (len - k).min(8 - p % 8);
            let mask = (1u64 << step) - 1;
            value |= (u64::from(byte >> (p % 8)) & mask) << k;
            k += step;
        }
        value
    }
}

/// Four leading zeroes put the inline prefix on a byte boundary.
fn put(bits: &mut [u8], at: usize, mut len: usize, mut value: u64) {
    let mut p = at + 4;
    while len > 0 {
        let step = len.min(8 - p % 8);
        let mask = (1u64 << step) - 1;
        bits[p / 8] |= ((value & mask) as u8) << (p % 8);
        value >>= step;
        p += step;
        len -= step;
    }
}

pub(super) struct Dictionary {
    offsets: Box<[u64]>,
}

/// Omit a local field on dense alphabets. Their unprojected
/// coordinates use precisely the same displacement width as ranks.
pub(in crate::adaptive) fn local_bytes(count: usize, span: u64) -> Option<usize> {
    let gap = span - (count - 1) as u64;
    (count > 1 && count <= 256 && gap > 0).then(|| Shape::fit(count, gap).tail())
}

impl Dictionary {
    pub(super) fn new(ids: &[u64]) -> Self {
        let first = ids[0];
        let count = ids.len();
        let gap = ids[count - 1] - first - (count - 1) as u64;
        debug_assert!(count > 1 && count <= 256 && gap > 0);
        Self {
            offsets: ids.iter().map(|x| x - first).collect(),
        }
    }

    fn shape(&self) -> Shape {
        let count = self.len();
        Shape::fit(count, self.offsets[count - 1] - (count - 1) as u64)
    }

    pub(super) fn read(
        src: &mut Input,
        first: u64,
        n: usize,
        header: usize,
        tag: u8,
    ) -> io::Result<(Form, Self)> {
        let count = (header & 255) + 1;
        let high = (header >> 8) & 511;
        let code = (header >> 17) & 7;
        guard(n <= 256 && (2..=n).contains(&count) && code < 7)?;
        let form = match code {
            0 => Form::Labels,
            1 | 4 => Form::Events(Layout::Ascending, code == 4),
            2 | 5 => Form::Events(Layout::Cyclic, code == 5),
            _ => Form::Events(Layout::Expanded, code == 6),
        };
        let shape = Shape {
            count,
            low: usize::from(tag) - LOW,
            high,
        };
        let bits = Tape::read(src, header, shape.bits())?;
        Ok((form, shape.restore(first, bits)?))
    }

    pub(super) fn write(&self, sink: &mut Sink, form: Form) -> io::Result<()> {
        self.shape().write(sink, form, &self.offsets)
    }

    pub(super) fn len(&self) -> usize {
        self.offsets.len()
    }

    pub(super) fn bytes(&self) -> usize {
        self.shape().tail()
    }

    pub(super) fn offset(&self, rank: usize) -> u64 {
        self.offsets[rank]
    }
}
