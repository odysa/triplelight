//! Immutable packed columns. The header in the relation describes each column,
//! so even a constant column occupies its base, length and width on disk.
#[cfg(feature = "footprint")]
use super::diagnostics as footprint;
use crate::contract::{Size, Work};
use std::io::{self, Write};
#[cfg(feature = "orientation")]
mod overwrite;
mod permit;
pub(super) use permit::Permit;
mod reader;
pub(super) use reader::Image;

pub(super) const HEADER: u64 = 17;

pub(super) fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid subject grammar")
}

#[derive(PartialEq)]
pub(super) struct Column {
    base: u64,
    len: usize,
    width: usize,
    words: Vec<u64>,
}

/// Append values after learning the range, without retaining a raw copy.
pub(super) struct Writer {
    col: Column,
}

impl Writer {
    pub fn new(base: u64, max: u64) -> Self {
        let width = (64 - (max - base).leading_zeros()) as usize;
        Self {
            col: Column {
                base,
                len: 0,
                width,
                words: Vec::new(),
            },
        }
    }
    pub fn reserve(&mut self, n: usize) {
        self.col.words.reserve((n * self.col.width).div_ceil(64));
    }
    /// Reserve an empty writer for a trusted final length without growth slack.
    pub fn try_reserve_exact(&mut self, n: usize) -> io::Result<()> {
        debug_assert_eq!(self.col.len, 0);
        let bits = n.checked_mul(self.col.width).ok_or_else(invalid)?;
        self.col
            .words
            .try_reserve_exact(bits.div_ceil(64))
            .map_err(io::Error::other)
    }
    pub fn push(&mut self, value: u64) {
        let c = &mut self.col;
        let bits = value - c.base;
        debug_assert!(c.width == 64 || bits < (1u64 << c.width));
        if c.width > 0 {
            let offset = c.len * c.width % 64;
            if offset == 0 {
                c.words.push(bits);
            } else {
                *c.words.last_mut().unwrap() |= bits << offset;
                if offset + c.width > 64 {
                    c.words.push(bits >> (64 - offset));
                }
            }
        }
        c.len += 1;
    }
    pub fn finish(self) -> Column {
        self.col
    }
}
/// Fixed-width cells written once in any order. The caller owns
/// disjoint position assignment, as in a counting-sort scatter.
pub(super) struct Scatter(Column);

impl Scatter {
    pub fn new(len: usize, max: u64) -> Self {
        let width = (64 - max.leading_zeros()) as usize;
        Self(Column {
            base: 0,
            len,
            width,
            words: vec![0; (width * len).div_ceil(64)],
        })
    }
    pub fn place(&mut self, i: usize, value: u64) {
        let c = &mut self.0;
        assert!(i < c.len);
        debug_assert!(c.width == 64 || value < (1 << c.width));
        if c.width == 0 {
            return;
        }
        let at = i * c.width;
        c.words[at / 64] |= value << (at % 64);
        if at % 64 + c.width > 64 {
            c.words[at / 64 + 1] |= value >> (64 - at % 64);
        }
    }
    pub fn finish(self) -> Column {
        self.0
    }
}

impl Column {
    /// Take ownership of a bit sequence in machine words.
    pub fn words(words: Vec<u64>) -> Self {
        Self {
            base: 0,
            len: words.len(),
            width: 64,
            words,
        }
    }
    pub fn new(values: &[u64]) -> Self {
        let base = values.iter().copied().min().unwrap_or_default();
        let max = values.iter().copied().max().unwrap_or_default();
        let mut out = Writer::new(base, max);
        out.reserve(values.len());
        for &v in values {
            out.push(v);
        }
        out.finish()
    }
    /// Remove the compulsory unit gap from a strictly increasing column.
    pub fn increasing(values: &[u64]) -> Self {
        let Some(&base) = values.first() else {
            return Self::new(&[]);
        };
        let max = *values.last().unwrap() - (values.len() - 1) as u64;
        let mut out = Writer::new(base, max);
        out.reserve(values.len());
        for (i, &value) in values.iter().enumerate() {
            out.push(value - i as u64);
        }
        out.finish()
    }
    pub fn len(&self) -> usize {
        self.len
    }
    pub fn bytes(&self) -> u64 {
        8 * self.words.len() as u64
    }
    /// Given independently checked extrema, accept exactly the width,
    /// base and zero padding produced by Column::new. Empty columns
    /// always use base zero and width zero.
    pub fn canonical(&self, minimum: u64, maximum: u64) -> bool {
        if self.len == 0 {
            return self.base == 0 && self.width == 0;
        }
        let Some(range) = maximum.checked_sub(minimum) else {
            return false;
        };
        let width = (64 - range.leading_zeros()) as usize;
        let end = (self.len % 64) * self.width % 64;
        self.base == minimum
            && self.width == width
            && (end == 0 || self.words.last().is_some_and(|word| word >> end == 0))
    }

    pub fn get(&self, i: usize, work: &mut Work) -> u64 {
        assert!(i < self.len);
        // Meter every inspected base and every packed word, counting rereads.
        work.read_bytes += 8;
        #[cfg(feature = "footprint")]
        footprint::record(self, 8, &self.base);
        if self.width == 0 {
            return self.base;
        }
        let bit = i * self.width;
        let (word, offset) = (bit / 64, bit % 64);
        work.read_bytes += 8;
        #[cfg(feature = "footprint")]
        footprint::record(self, HEADER + 8 * word as u64, &self.words[word]);
        let mut bits = self.words[word] >> offset;
        if self.width + offset > 64 {
            work.read_bytes += 8;
            #[cfg(feature = "footprint")]
            footprint::record(self, HEADER + 8 * (word + 1) as u64, &self.words[word + 1]);
            bits |= self.words[word + 1] << (64 - offset);
        }
        self.base
            .wrapping_add(bits & (u64::MAX >> (64 - self.width)))
    }
    pub fn at(&self, i: usize, w: &mut Work) -> u64 {
        self.get(i, w).wrapping_add(i as u64)
    }
    pub fn write(&self, out: &mut dyn Write) -> io::Result<()> {
        out.write_all(&(self.len as u64).to_le_bytes())?;
        out.write_all(&self.base.to_le_bytes())?;
        out.write_all(&[self.width as u8])?;
        for word in &self.words {
            out.write_all(&word.to_le_bytes())?;
        }
        Ok(())
    }
}

/// The serialized order and accounting come from the same registrations.
/// The owner of each catalog declares its payload, navigation and replicas.
#[derive(Default)]
pub(super) struct Body<'a> {
    columns: Vec<&'a Column>,
    size: Size,
}

impl<'a> Body<'a> {
    fn append(&mut self, columns: impl IntoIterator<Item = &'a Column>) -> u64 {
        let mut payload = 0;
        for c in columns {
            self.columns.push(c);
            self.size.framing += HEADER;
            payload += c.bytes();
        }
        payload
    }
    pub fn payload(&mut self, columns: impl IntoIterator<Item = &'a Column>) {
        self.size.payload += self.append(columns);
    }
    pub fn navigation(&mut self, columns: impl IntoIterator<Item = &'a Column>) {
        self.size.navigation += self.append(columns);
    }
    pub fn replicas(&mut self, columns: impl IntoIterator<Item = &'a Column>) {
        self.size.replicas += self.append(columns);
    }
    pub fn size(&self) -> Size {
        self.size
    }
    #[cfg(feature = "footprint")]
    fn positions(self, mut offset: u64) -> impl Iterator<Item = (usize, u64)> + 'a {
        self.columns.into_iter().map(move |c| {
            let start = offset;
            offset += HEADER + c.bytes();
            (c as *const Column as usize, start)
        })
    }
    #[cfg(feature = "footprint")]
    pub fn inspect<R>(
        self,
        offset: u64,
        read: impl FnOnce(&mut Work) -> R,
    ) -> (R, Work, footprint::Lines) {
        footprint::measure(self.positions(offset), read)
    }
    #[cfg(feature = "footprint")]
    pub fn trace<R>(
        self,
        offset: u64,
        read: impl FnOnce(&mut Work) -> R,
    ) -> (R, Work, [footprint::cache::Counts; 4]) {
        let len = offset
            + self.size.framing
            + self.size.navigation
            + self.size.payload
            + self.size.replicas;
        footprint::trace(self.positions(offset), len as usize, read)
    }
    pub fn write(self, out: &mut dyn Write) -> io::Result<()> {
        for col in self.columns {
            col.write(out)?;
        }
        Ok(())
    }
}
