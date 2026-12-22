//! Append-only file of compressed bidirectional windows. The writer
//! buffers a radix-64 carry chain of subtree summaries. Tree blocks
//! follow their children so the byte sink need not support seeking.
mod atlas;
mod build;
mod read;
mod screen;
pub(super) use screen::{Estimate, Screening};
#[cfg(test)]
mod tests;
pub(super) use build::{deferred, grid, grouped, screened, write, Plan};
pub(super) use read::reach::{
    proved, reach, retained, Account, Billing, Claims, Epoch, Proofs, Propagation, Round, Search,
    Tariff,
};
pub(super) use read::{
    batch, degree_join, endpoint_counts, retained_scan, Archive, Batch, DegreePlan, DegreeStats,
    Join, Query, Retain, Schedule, Sharing, Traffic, Witnesses,
};

use crate::contract::Triple;
use std::io;

const MAGIC: &[u8; 8] = b"TLPAGE01";
const GRID: &[u8; 8] = b"TLGRID01";
const LAZY: &[u8; 8] = b"TLAXIS02";
const ATLAS: &[u8; 8] = b"TLAXIS01";
const ARITY: usize = 64;
const DESCRIPTOR: usize = 56;
const FOOTER: usize = 28;
const CHECK: usize = 8;

fn checksum(bytes: &[u8]) -> [u8; 8] {
    bytes
        .iter()
        .fold(0xcbf29ce484222325u64, |h, &b| {
            (h ^ u64::from(b)).wrapping_mul(0x100000001b3)
        })
        .to_le_bytes()
}

fn guard(ok: bool) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid page tree",
        ))
    }
}

fn read_word(bytes: &[u8]) -> u64 {
    u64::from_le_bytes(bytes[..8].try_into().unwrap())
}

#[derive(Clone, Copy)]
struct Entry {
    bytes: u64,
    low: Triple,
    high: Triple,
}

impl Entry {
    fn empty() -> Self {
        Self {
            bytes: 0,
            low: [u64::MAX; 3],
            high: [0; 3],
        }
    }

    fn extend(&mut self, triple: Triple) {
        for (i, v) in triple.into_iter().enumerate() {
            self.low[i] = self.low[i].min(v);
            self.high[i] = self.high[i].max(v);
        }
    }

    fn append(&self, out: &mut Vec<u8>) {
        out.extend(self.bytes.to_le_bytes());
        for v in self.low.into_iter().chain(self.high) {
            out.extend(v.to_le_bytes());
        }
    }

    fn read(data: &[u8]) -> io::Result<Self> {
        Self::parse(data).checked()
    }

    fn parse(data: &[u8]) -> Self {
        let bytes = read_word(data);
        let low = std::array::from_fn(|i| read_word(&data[8 * (i + 1)..]));
        let high = std::array::from_fn(|i| read_word(&data[8 * (i + 4)..]));
        Self { bytes, low, high }
    }

    fn checked(self) -> io::Result<Self> {
        guard(self.bytes > 0 && self.low.iter().zip(&self.high).all(|(a, b)| a <= b))?;
        Ok(self)
    }
}
