//! After filtering any one predicate from SPO or SOP, the remaining keys
//! are strictly increasing (subject, object) pairs, exactly PSO's run for that
//! predicate. Likewise OSP and OPS project to POS's (object, subject) run.
//! One cursor per predicate suffices to compare every row without sorting.

use super::{BLOCK_ROWS, DiskIndex, Key, PARTITION_BLOCKS, TermId, disagree, encode};
use std::{collections::HashMap, io};

// Each cursor holds a block of pairs. Limit their combined storage to the
// same 48 MiB as one compact sort partition, even for wide IDs. Both
// sides of the calculation have the same number of rows per block.
const fn cursor_limit(compact: bool) -> usize {
    let pair = if compact {
        size_of::<[u32; 2]>()
    } else {
        size_of::<[u64; 2]>()
    };
    PARTITION_BLOCKS * size_of::<[u32; 3]>() / pair
}

pub(super) struct Runs(Vec<(TermId, u64)>);

impl Runs {
    /// Record exclusive ends during the mandatory full validation of PSO.
    /// If the directory gets too large, finish verifying every remaining
    /// block and let the caller use the ordinary exact external comparison.
    pub(super) fn read(index: &DiskIndex) -> io::Result<Option<Self>> {
        // More cursors than blocks can duplicate more than an entire pass
        // decoding blocks shared between several short predicate runs.
        let limit = cursor_limit(true).min(index.block_count());
        let mut runs: Vec<(TermId, u64)> = Vec::new();
        let mut end = 0;
        index.visit_uncached(0..index.block_count(), |mut rows| {
            while let Some(&[predicate, _, _]) = rows.first() {
                if runs.len() > limit {
                    break;
                }
                let n = if rows.last().unwrap()[0] == predicate {
                    rows.len()
                } else {
                    rows.partition_point(|row| row[0] == predicate)
                };
                end += n as u64;
                if let Some((last, stop)) = runs.last_mut()
                    && *last == predicate
                {
                    *stop = end;
                } else {
                    runs.push((predicate, end));
                }
                rows = &rows[n..];
            }
            Ok(())
        })?;
        Ok((runs.len() <= limit).then_some(Self(runs)))
    }

    pub(super) fn fits(&self, compact: bool) -> bool {
        self.0.len() <= cursor_limit(compact)
    }

    pub(super) fn ranges(&self) -> impl Iterator<Item = (TermId, std::ops::Range<u64>)> + '_ {
        self.0.iter().scan(0, |start, &(predicate, end)| {
            let range = *start..end;
            *start = end;
            Some((predicate, range))
        })
    }

    /// `input` is ordered by S or O first. P selects its predicate column
    /// and 3 - P the other endpoint. The reference is PSO or POS.
    /// Reusing the PSO run boundaries for POS is safe even if POS is corrupt:
    /// every comparison includes P and each run must be exhausted exactly.
    pub(super) fn compare<const W: usize, const P: usize>(
        &self,
        input: &DiskIndex,
        reference: &DiskIndex,
        buffer: &mut Vec<u8>,
    ) -> io::Result<()> {
        const { assert!(P == 1 || P == 2) };
        let total = self.0.last().map_or(0, |&(_, end)| end);
        if input.len() != total || reference.len() != total {
            return Err(disagree());
        }
        // With only one predicate the two orders align block for block.
        // Check both predicate columns and both raw endpoints in place.
        if let &[(predicate, _)] = self.0.as_slice() {
            let mut block = Vec::new();
            let mut next = 0;
            return input.visit_uncached(0..input.block_count(), |rows| {
                reference.read_block_into(next, &mut block)?;
                next += 1;
                if rows.len() != block.len()
                    || rows.iter().zip(&block).any(|(row, &[p, a, b])| {
                        p != predicate || row[P] != predicate || row[0] != a || row[3 - P] != b
                    })
                {
                    return Err(disagree());
                }
                Ok(())
            });
        }
        let bytes = self.0.len() * BLOCK_ROWS as usize * W;
        if buffer.len() < bytes {
            buffer
                .try_reserve_exact(bytes - buffer.len())
                .map_err(io::Error::other)?;
            buffer.resize(bytes, 0);
        }
        let (pairs, _) = buffer[..bytes].as_chunks_mut::<W>();
        // The checked PSO directory is strictly increasing. Its endpoint
        // distance proves contiguity exactly, without an ID-sized table.
        let first = self.0.first().map_or(0, |&(p, _)| p.0);
        let dense = self
            .0
            .last()
            .is_some_and(|&(p, _)| p.0 - first == (self.0.len() - 1) as u64);
        let mut lookup = HashMap::with_capacity(if dense { 0 } else { self.0.len() });
        let mut runs = Vec::with_capacity(self.0.len());
        let mut next = 0;
        let (blocks, _) = pairs.as_chunks_mut::<{ BLOCK_ROWS as usize }>();
        for (&(predicate, end), rows) in self.0.iter().zip(blocks) {
            if !dense {
                lookup.insert(predicate, runs.len());
            }
            runs.push(Cursor {
                predicate,
                next,
                end,
                loaded: next,
                rows,
            });
            next = end;
        }
        let mut current = 0;
        let mut block = Vec::new();
        input.visit_uncached(0..input.block_count(), |rows| {
            for row in rows {
                if runs[current].predicate != row[P] {
                    current = if dense {
                        let slot = row[P].0.wrapping_sub(first);
                        if slot >= runs.len() as u64 {
                            return Err(disagree());
                        }
                        slot as usize
                    } else {
                        *lookup.get(&row[P]).ok_or_else(disagree)?
                    };
                }
                runs[current].compare(
                    reference,
                    &mut block,
                    encode::<W, 2>([row[0], row[3 - P]])?,
                )?;
            }
            Ok(())
        })?;
        if runs.iter().any(|run| run.next != run.end) {
            return Err(disagree());
        }
        Ok(())
    }
}

struct Cursor<'a, const W: usize> {
    predicate: TermId,
    next: u64,
    end: u64,
    loaded: u64,
    rows: &'a mut [[u8; W]],
}

impl<const W: usize> Cursor<'_, W> {
    fn compare(
        &mut self,
        reference: &DiskIndex,
        block: &mut Vec<Key>,
        row: [u8; W],
    ) -> io::Result<()> {
        if self.next == self.end {
            return Err(disagree());
        }
        let offset = (self.next % BLOCK_ROWS) as usize;
        if self.next == self.loaded {
            reference.read_block_into(self.next / BLOCK_ROWS, block)?;
            // Runs may start or end inside a block. Verify the predicate
            // of every covered reference row before storing just its pair.
            let take = (self.end - self.next).min(BLOCK_ROWS - offset as u64) as usize;
            let slice = block.get(offset..offset + take).ok_or_else(disagree)?;
            for (&[p, a, b], slot) in slice.iter().zip(&mut self.rows[offset..]) {
                if p != self.predicate {
                    return Err(disagree());
                }
                *slot = encode::<W, 2>([a, b])?;
            }
            self.loaded += take as u64;
        }
        if self.rows.get(offset) != Some(&row) {
            return Err(disagree());
        }
        self.next += 1;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_more_predicate_exceeds_the_same_pair_budget_in_both_widths() {
        let budget = PARTITION_BLOCKS * BLOCK_ROWS as usize * size_of::<[u32; 3]>();
        for (compact, width) in [(true, 8), (false, 16)] {
            let count = budget / (BLOCK_ROWS as usize * width);
            let mut runs = Runs(
                (1..=count as u64)
                    .map(|p| (TermId(p), p * BLOCK_ROWS))
                    .collect(),
            );
            assert!(runs.fits(compact));
            let next = count as u64 + 1;
            runs.0.push((TermId(next), next * BLOCK_ROWS));
            assert!(!runs.fits(compact));
        }
    }
}
