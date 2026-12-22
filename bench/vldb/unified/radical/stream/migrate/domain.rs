//! Map an RDF subject ID back to its rank. Dense domains pay at most
//! sixteen membership bits and eight rank bits per subject. Sparse ID
//! spaces search the packed catalog and need no universe-sized table.
use super::{mismatch, Column, Work};
use std::io;

enum Ranks {
    Consecutive(u64),
    Dense(u64, Vec<u64>, Vec<u32>),
    Sparse,
}
pub(super) struct Domain {
    subjects: Column,
    ranks: Ranks,
    giants: Vec<u32>,
}
impl Domain {
    pub fn build(ids: Vec<u64>, giants: Vec<u32>, index: bool) -> Self {
        let subjects = Column::increasing(&ids);
        if !index {
            return Self {
                subjects,
                ranks: Ranks::Sparse,
                giants: Vec::new(),
            };
        }
        let ranks = match ids.as_slice() {
            [] => Ranks::Sparse,
            [first, ..] if subjects.bytes() == 0 => Ranks::Consecutive(*first),
            [first, ..] if ids[ids.len() - 1] - *first < 16 * ids.len() as u64 => {
                let n = (ids[ids.len() - 1] - *first) as usize + 1;
                let mut bits = vec![0u64; n.div_ceil(64)];
                for &id in &ids {
                    let i = (id - *first) as usize;
                    bits[i / 64] |= 1u64 << (i % 64);
                }
                let mut before = 0u32;
                let prefix = bits
                    .iter()
                    .map(|word| {
                        let count = before;
                        before += word.count_ones();
                        count
                    })
                    .collect();
                Ranks::Dense(*first, bits, prefix)
            }
            _ => Ranks::Sparse,
        };
        Self {
            subjects,
            ranks,
            giants,
        }
    }
    pub fn bytes(&self) -> usize {
        let index = match &self.ranks {
            Ranks::Dense(_, bits, prefix) => 8 * bits.len() + 4 * prefix.len(),
            _ => 0,
        };
        index + 4 * self.giants.len()
    }
    pub fn rank(&self, id: u64, w: &mut Work) -> io::Result<usize> {
        let index = match &self.ranks {
            Ranks::Consecutive(base) => {
                let rank = id.checked_sub(*base).ok_or_else(mismatch)?;
                if rank >= self.subjects.len() as u64 {
                    return Err(mismatch());
                }
                rank as usize
            }
            Ranks::Dense(base, bits, prefix) => {
                let rank = id.checked_sub(*base).ok_or_else(mismatch)?;
                let at = usize::try_from(rank / 64).map_err(|_| mismatch())?;
                let word = *bits.get(at).ok_or_else(mismatch)?;
                let mask = 1u64 << (rank % 64);
                if word & mask == 0 {
                    return Err(mismatch());
                }
                (prefix[at] + (word & (mask - 1)).count_ones()) as usize
            }
            Ranks::Sparse => {
                let mut lo = 0;
                let mut hi = self.subjects.len();
                while lo < hi {
                    let mid = lo + (hi - lo) / 2;
                    if self.subjects.at(mid, w) < id {
                        lo = mid + 1;
                    } else {
                        hi = mid;
                    }
                }
                if lo == self.subjects.len() || self.subjects.at(lo, w) != id {
                    return Err(mismatch());
                }
                lo
            }
        };
        Ok(index)
    }
    pub fn separated(&self, rank: usize) -> bool {
        self.giants.binary_search(&(rank as u32)).is_ok()
    }
    pub fn finish(self) -> Column {
        self.subjects
    }
}
