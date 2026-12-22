//! Verify the canonical shortcut columns by walking each permutation
//! cycle once. The only per-slot state is a temporary visited bit.
use super::{bit, invalid, rank, Column, Shortcuts, Work, STRIDE};
use std::io;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CycleCheck {
    /// Recompute and compare the packed shortcut columns.
    Rebuild,
    /// Verify mark positions and their predecessor links in place.
    Walk,
}

#[derive(Debug, PartialEq, Eq)]
pub struct SampleAudit {
    pub method: CycleCheck,
    pub count: usize,
    pub packed_bytes: u64,
    pub workspace: u64,
}

impl Shortcuts {
    /// Temporary vector lengths, excluding allocator overhead. The plain
    /// builder drops its visited bitmap before building prefixes. Its
    /// raw marks, prefixes and predecessors survive through compression.
    pub(in super::super) fn receipt(&self, method: CycleCheck) -> SampleAudit {
        let packed_bytes = self.columns().into_iter().map(Column::bytes).sum::<u64>();
        let words = self.marked.len() as u64;
        let count = self.previous.len();
        let workspace = match method {
            CycleCheck::Rebuild => 16 * words + 8 * count as u64 + packed_bytes,
            CycleCheck::Walk => 8 * words,
        };
        SampleAudit {
            method,
            count,
            packed_bytes,
            workspace,
        }
    }

    /// First verify the rank support, cardinality and canonical column
    /// envelopes. If links are correct, their multiset is precisely the
    /// set of marked positions. Its extrema are known from this pass.
    fn directory(&self, n: usize, work: &mut Work) -> io::Result<usize> {
        let words = n.div_ceil(64);
        if self.marked.len() != words || self.prefix.len() != words {
            return Err(invalid());
        }
        let (mut count, mut before) = (0usize, 0usize);
        let (mut smallest, mut largest) = (u64::MAX, 0);
        let (mut first, mut last) = (None, 0);
        for i in 0..words {
            let mask = self.marked.get(i, work);
            smallest = smallest.min(mask);
            largest = largest.max(mask);
            before = count;
            if self.prefix.get(i, work) != before as u64 {
                return Err(invalid());
            }
            if mask != 0 {
                first.get_or_insert(64 * i + mask.trailing_zeros() as usize);
                last = 64 * i + 63 - mask.leading_zeros() as usize;
                if last >= n {
                    return Err(invalid());
                }
                count += mask.count_ones() as usize;
            }
        }
        if self.previous.len() != count
            || !self.marked.canonical(smallest, largest)
            || !self.prefix.canonical(0, before as u64)
            || !self
                .previous
                .canonical(first.unwrap_or(0) as u64, last as u64)
        {
            return Err(invalid());
        }
        Ok(count)
    }

    /// Called once per *expected* mark. Distinctness follows from the
    /// independent visited test. Checking the total then rules out extras.
    fn link(&self, slot: usize, prior: usize, work: &mut Work) -> io::Result<()> {
        let mask = self.marked.get(slot / 64, work);
        if mask & bit(slot) == 0 {
            return Err(invalid());
        }
        let i = rank(self.prefix.get(slot / 64, work), mask, slot);
        if self.previous.get(i, work) != prior as u64 {
            return Err(invalid());
        }
        Ok(())
    }

    pub(super) fn verify(&self, permutation: &Column) -> io::Result<()> {
        let n = permutation.len();
        if n > 1 && permutation.bytes() == 0 {
            return Err(invalid());
        }
        let mut work = Work::default();
        let marks = self.directory(n, &mut work)?;
        let mut seen = vec![0_u64; n.div_ceil(64)];
        let mut checked = 0;
        for start in 0..n {
            if seen[start / 64] & bit(start) != 0 {
                continue;
            }
            let mut slot = start;
            let mut prior = start;
            let mut steps = 0;
            loop {
                if slot >= n || seen[slot / 64] & bit(slot) != 0 {
                    return Err(invalid());
                }
                seen[slot / 64] |= bit(slot);
                if steps > 0 && steps % STRIDE == 0 {
                    self.link(slot, prior, &mut work)?;
                    checked += 1;
                    prior = slot;
                }
                steps += 1;
                slot = usize::try_from(permutation.get(slot, &mut work)).map_err(|_| invalid())?;
                if slot == start {
                    break;
                }
            }
            if steps > STRIDE {
                self.link(start, prior, &mut work)?;
                checked += 1;
            }
        }
        if checked != marks {
            return Err(invalid());
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
