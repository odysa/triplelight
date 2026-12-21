//! Optional file lengths sharing the one retained u64 per partition.
//! Plain runs do not maintain a width sum. A rare overflow of either
//! exact layout reverts to count-only planning for that file.
mod dense;
#[cfg(test)]
mod tests;

use super::ordinal_minimum;
use std::io;

#[derive(Clone, Copy, Default)]
#[repr(transparent)]
pub(crate) struct Word(u64);

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Format {
    Plain,
    Residual,
    Rank,
}

impl Format {
    pub(crate) fn count(self, word: Word) -> u64 {
        match self {
            Self::Plain => word.0,
            Self::Residual => Residual::count(word.0),
            Self::Rank => dense::count(word.0),
        }
    }

    pub(crate) fn extent(self, word: Word, width: usize) -> (u64, Option<u64>) {
        let n = self.count(word);
        let lanes = match self {
            Self::Plain => None,
            Self::Residual => Residual::lanes(word.0, n),
            Self::Rank => dense::lanes(word.0, n),
        };
        (
            n,
            lanes.and_then(|l| u64::try_from(l as u128 * (width as u128 + 1)).ok()),
        )
    }
}

/// The writer's temporary state is selected statically. The ordinary
/// path has a zero-sized counter and a single increment per record.
pub(crate) trait Tally: Default {
    const FORMAT: Format;
    fn record(&mut self, word: &mut Word, bytes: &[u8]) -> io::Result<()>;
    fn finish(self, _: &mut Word) {}
}

#[derive(Default)]
pub(crate) struct Plain;

impl Tally for Plain {
    const FORMAT: Format = Format::Plain;
    fn record(&mut self, word: &mut Word, _: &[u8]) -> io::Result<()> {
        word.0 += 1;
        Ok(())
    }
}

fn lane(record: &[u8]) -> u64 {
    u64::from(record[0] & 7) + 1
}

fn too_many() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "too many distinct spill positions",
    )
}

#[derive(Default)]
pub(crate) struct Residual;

impl Residual {
    const MASK: u64 = (1 << 31) - 1;
    const PLAIN: u64 = 7 << 61;

    fn count(word: u64) -> u64 {
        if word >= Self::PLAIN {
            word - Self::PLAIN + 1
        } else {
            word & Self::MASK
        }
    }

    fn lanes(word: u64, n: u64) -> Option<u64> {
        (word < Self::PLAIN).then(|| ordinal_minimum(n, 0) as u64 + (word >> 31))
    }
}

impl Tally for Residual {
    const FORMAT: Format = Format::Residual;
    fn record(&mut self, word: &mut Word, record: &[u8]) -> io::Result<()> {
        if word.0 >= Self::PLAIN {
            word.0 = word.0.checked_add(1).ok_or_else(too_many)?;
            return Ok(());
        }
        let n = word.0 & Self::MASK;
        // The mandatory sum increases by the width of position n.
        // Excess above this sum fits in 33 bits for every 31-bit count.
        let next = u64::from((64 - (n << 3).leading_zeros()).div_ceil(8).max(1));
        let extra = ((word.0 >> 31) + lane(record)).checked_sub(next);
        word.0 = match extra {
            Some(slack) if n < Self::MASK && slack < Self::PLAIN >> 31 => (slack << 31) | (n + 1),
            _ => Self::PLAIN + n,
        };
        Ok(())
    }
}

/// Keep a u32 count in the live writer and the running lane sum in
/// the retained word. Compute the dense rank only after a clean flush.
#[derive(Default)]
pub(crate) struct Rank(u32);

impl Tally for Rank {
    const FORMAT: Format = Format::Rank;

    fn record(&mut self, word: &mut Word, record: &[u8]) -> io::Result<()> {
        if self.0 < dense::LAST {
            self.0 += 1;
            word.0 += lane(record);
        } else {
            if self.0 == dense::LAST {
                word.0 = dense::LAST as u64;
                self.0 = u32::MAX;
            }
            if word.0 >= 1 << 61 {
                return Err(too_many());
            }
            word.0 += 1;
        }
        Ok(())
    }

    fn finish(self, word: &mut Word) {
        word.0 = if self.0 == u32::MAX {
            dense::plain(word.0)
        } else {
            dense::pack(self.0 as u64, word.0)
        };
    }
}
