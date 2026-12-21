//! Immutable packed columns. The header in the relation describes each column,
//! so even a constant column occupies its base, length and width on disk.
use crate::contract::Work;
use std::io::{self, Read, Write};

pub(super) const HEADER: u64 = 17;

pub(super) fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid subject grammar")
}

pub(super) fn integer(input: &mut &[u8]) -> io::Result<u64> {
    let mut bytes = [0; 8];
    input.read_exact(&mut bytes)?;
    Ok(u64::from_le_bytes(bytes))
}

#[derive(PartialEq)]
pub(super) struct Column {
    base: u64,
    len: usize,
    width: usize,
    words: Vec<u64>,
}

impl Column {
    pub fn new(values: &[u64]) -> Self {
        let base = values.iter().copied().min().unwrap_or_default();
        let max = values.iter().copied().max().unwrap_or_default() - base;
        let width = (64 - max.leading_zeros()) as usize;
        let mut words = vec![0; (values.len() * width).div_ceil(64)];
        if width > 0 {
            for (i, v) in values.iter().enumerate() {
                let bit = i * width;
                let (word, offset) = (bit / 64, bit % 64);
                words[word] |= (v - base) << offset;
                if offset + width > 64 {
                    words[word + 1] |= (v - base) >> (64 - offset);
                }
            }
        }
        Self {
            base,
            len: values.len(),
            width,
            words,
        }
    }

    /// Remove the compulsory unit gap from a strictly increasing column.
    pub fn increasing(values: &[u64]) -> Self {
        Self::new(
            &values
                .iter()
                .enumerate()
                .map(|(i, x)| x - i as u64)
                .collect::<Vec<_>>(),
        )
    }
    pub fn len(&self) -> usize {
        self.len
    }
    pub fn bytes(&self) -> u64 {
        8 * self.words.len() as u64
    }
    pub fn get(&self, i: usize, work: &mut Work) -> u64 {
        assert!(i < self.len);
        // Meter every inspected base and every packed word, counting rereads.
        work.read_bytes += 8;
        if self.width == 0 {
            return self.base;
        }
        let bit = i * self.width;
        let (word, offset) = (bit / 64, bit % 64);
        work.read_bytes += 8;
        let mut bits = self.words[word] >> offset;
        if self.width + offset > 64 {
            work.read_bytes += 8;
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
    pub fn read(input: &mut &[u8]) -> io::Result<Self> {
        let len = usize::try_from(integer(input)?).map_err(|_| invalid())?;
        let base = integer(input)?;
        let mut width = [0];
        input.read_exact(&mut width)?;
        let width = width[0] as usize;
        if width > 64 {
            return Err(invalid());
        }
        let count = len.checked_mul(width).ok_or_else(invalid)?.div_ceil(64);
        if count > input.len() / 8 {
            return Err(invalid());
        }
        let words = (0..count)
            .map(|_| integer(input))
            .collect::<io::Result<_>>()?;
        Ok(Self {
            len,
            base,
            width,
            words,
        })
    }
}
