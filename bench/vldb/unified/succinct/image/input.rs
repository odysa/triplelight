//! Same field decoder for a preverified byte slice and a single-pass
//! bounded reader. In the latter, the checksum is verified at EOF.
use super::{malformed, update, SEED};
use std::io::{self, BufReader, Read};

pub(in super::super) enum Decoder<'a> {
    Slice(&'a [u8]),
    Stream {
        source: BufReader<&'a mut dyn Read>,
        remaining: usize,
        check: u64,
    },
}

impl<'a> Decoder<'a> {
    pub(super) fn stream(source: &'a mut dyn Read, payload: usize) -> Self {
        Self::Stream {
            source: BufReader::with_capacity(1 << 16, source),
            remaining: payload,
            check: SEED,
        }
    }

    pub(super) fn streamed(&self) -> bool {
        matches!(self, Self::Stream { .. })
    }

    pub(super) fn remaining(&self) -> usize {
        match self {
            Self::Slice(bytes) => bytes.len(),
            Self::Stream { remaining, .. } => *remaining,
        }
    }

    /// Headers cannot reserve a vector whose payload or directory
    /// extends past the declared frame, even on a short underlying read.
    pub(in super::super) fn require(&self, bytes: u128) -> io::Result<()> {
        if bytes > self.remaining() as u128 {
            return Err(malformed());
        }
        Ok(())
    }

    pub(in super::super) fn word(&mut self) -> io::Result<u64> {
        self.require(8)?;
        match self {
            Self::Slice(input) => {
                let (bytes, rest) = input.split_at(8);
                *input = rest;
                Ok(u64::from_le_bytes(bytes.try_into().unwrap()))
            }
            Self::Stream {
                source,
                remaining,
                check,
            } => {
                let mut bytes = [0; 8];
                source.read_exact(&mut bytes)?;
                *remaining -= 8;
                let word = u64::from_le_bytes(bytes);
                *check = update(*check, word);
                Ok(word)
            }
        }
    }

    pub(in super::super) fn number(&mut self) -> io::Result<usize> {
        usize::try_from(self.word()?).map_err(|_| malformed())
    }

    pub(in super::super) fn words(&mut self, n: usize) -> io::Result<Vec<u64>> {
        self.require(n as u128 * 8)?;
        match self {
            Self::Slice(input) => {
                let (bytes, rest) = input.split_at(n * 8);
                *input = rest;
                Ok(bytes
                    .as_chunks::<8>()
                    .0
                    .iter()
                    .map(|v| u64::from_le_bytes(*v))
                    .collect())
            }
            Self::Stream {
                source,
                remaining,
                check,
            } => {
                let mut words = Vec::new();
                words
                    .try_reserve_exact(n)
                    .map_err(|_| io::ErrorKind::OutOfMemory)?;
                let mut buffer = [0; 8192];
                while words.len() != n {
                    let count = buffer.len().min(8 * (n - words.len()));
                    source.read_exact(&mut buffer[..count])?;
                    for bytes in buffer[..count].as_chunks::<8>().0 {
                        let word = u64::from_le_bytes(*bytes);
                        *check = update(*check, word);
                        words.push(word);
                    }
                    *remaining -= count;
                }
                Ok(words)
            }
        }
    }

    pub(super) fn complete(self) -> io::Result<()> {
        if self.remaining() != 0 {
            return Err(malformed());
        }
        if let Self::Stream {
            mut source, check, ..
        } = self
        {
            let mut tail = [0; 8];
            source.read_exact(&mut tail)?;
            if tail != check.to_le_bytes() {
                return Err(malformed());
            }
            loop {
                match source.read(&mut [0]) {
                    Ok(0) => break,
                    Ok(_) => return Err(malformed()),
                    Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                    Err(error) => return Err(error),
                }
            }
        }
        Ok(())
    }
}
