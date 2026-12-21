//! Length-delimited image input. Both an in-memory slice and a buffered
//! file use the same little-endian parser. A column cannot allocate its
//! packed words unless their bytes fit in the remaining frame.
use super::{invalid, Column};
use std::io::{self, Read};

const BATCH: usize = 8192;

pub(in super::super) struct Image<'a> {
    source: &'a mut dyn Read,
    remaining: u64,
}

impl<'a> Image<'a> {
    pub fn new(source: &'a mut dyn Read, length: u64) -> Self {
        Self {
            source,
            remaining: length,
        }
    }

    fn take(&mut self, dst: &mut [u8]) -> io::Result<()> {
        self.remaining = self
            .remaining
            .checked_sub(dst.len() as u64)
            .ok_or_else(invalid)?;
        self.source.read_exact(dst)
    }

    pub fn fixed<const N: usize>(&mut self) -> io::Result<[u8; N]> {
        let mut value = [0; N];
        self.take(&mut value)?;
        Ok(value)
    }

    pub fn integer(&mut self) -> io::Result<u64> {
        self.fixed().map(u64::from_le_bytes)
    }

    pub fn column(&mut self) -> io::Result<Column> {
        let len = usize::try_from(self.integer()?).map_err(|_| invalid())?;
        let base = self.integer()?;
        let width = self.fixed::<1>()?[0] as usize;
        if width > 64 {
            return Err(invalid());
        }
        let count = len.checked_mul(width).ok_or_else(invalid)?.div_ceil(64);
        let words = self.words(count)?;
        Ok(Column {
            len,
            base,
            width,
            words,
        })
    }

    fn words(&mut self, count: usize) -> io::Result<Vec<u64>> {
        if count as u64 > self.remaining / 8 {
            return Err(invalid());
        }
        let mut values = Vec::new();
        values.try_reserve_exact(count).map_err(io::Error::other)?;
        let mut scratch = [0; BATCH];
        while values.len() < count {
            let n = (count - values.len()).min(BATCH / 8);
            self.take(&mut scratch[..8 * n])?;
            values.extend(
                scratch[..8 * n]
                    .chunks_exact(8)
                    .map(|chunk| u64::from_le_bytes(chunk.try_into().unwrap())),
            );
        }
        Ok(values)
    }

    /// Reject both residual bytes within the declared extent and extra
    /// data after it. In particular, an I/O failure here is not EOF.
    pub fn finish(self) -> io::Result<()> {
        if self.remaining != 0 {
            return Err(invalid());
        }
        loop {
            match self.source.read(&mut [0]) {
                Ok(0) => return Ok(()),
                Ok(_) => return Err(invalid()),
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        }
    }
}

#[cfg(test)]
mod tests;
