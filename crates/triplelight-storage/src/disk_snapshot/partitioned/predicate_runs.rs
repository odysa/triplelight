//! After filtering any one predicate from SPO or SOP, the remaining keys
//! are strictly increasing (subject, object) pairs, exactly PSO's run for that
//! predicate. Likewise OSP and OPS project to POS's (object, subject) run.
//! One cursor per predicate suffices to compare every row without sorting.

use super::{BLOCK_ROWS, DiskIndex, Key, TermId, WRITE_BUFFERS, disagree};
use std::{collections::HashMap, io};

// One decoded block per cursor. Leave one eighth of the partitioning budget
// for run boundaries, cursor metadata, lookup and the coalesced input buffer.
// This pass starts only after the external comparison releases its buffers.
const MAX_RUNS: usize = WRITE_BUFFERS / 8 * 7 / (BLOCK_ROWS as usize * size_of::<Key>());

pub(super) struct Runs(Vec<(TermId, u64)>);

impl Runs {
    /// Record exclusive ends during the mandatory full validation of PSO.
    /// If the directory gets too large, finish verifying every remaining
    /// block and let the caller use the ordinary exact external comparison.
    pub(super) fn read(index: &DiskIndex) -> io::Result<Option<Self>> {
        // More cursors than blocks can duplicate more than an entire pass
        // decoding blocks shared between several short predicate runs.
        let limit = MAX_RUNS.min(index.block_count());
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

    /// `input` is ordered by S or O first. P and OTHER select the predicate
    /// and the remaining field. `reference` is the corresponding PSO or POS.
    /// Reusing the PSO run boundaries for POS is safe even if POS is corrupt:
    /// every comparison includes P and each run must be exhausted exactly.
    pub(super) fn compare<const P: usize, const OTHER: usize>(
        &self,
        input: &DiskIndex,
        reference: &DiskIndex,
    ) -> io::Result<()> {
        const { assert!((P == 1 && OTHER == 2) || (P == 2 && OTHER == 1)) };
        let mut lookup = HashMap::with_capacity(self.0.len());
        let mut runs = Vec::with_capacity(self.0.len());
        let mut next = 0;
        for &(predicate, end) in &self.0 {
            lookup.insert(predicate, runs.len());
            runs.push(Cursor {
                predicate,
                next,
                end,
                rows: Vec::new(),
            });
            next = end;
        }
        if input.len() != next || reference.len() != next {
            return Err(disagree());
        }
        let mut current = 0;
        input.visit_uncached(0..input.block_count(), |rows| {
            for row in rows {
                if runs[current].predicate != row[P] {
                    current = *lookup.get(&row[P]).ok_or_else(disagree)?;
                }
                runs[current].compare(reference, [row[P], row[0], row[OTHER]])?;
            }
            Ok(())
        })?;
        if runs.iter().any(|run| run.next != run.end) {
            return Err(disagree());
        }
        Ok(())
    }
}

struct Cursor {
    predicate: TermId,
    next: u64,
    end: u64,
    rows: Vec<Key>,
}

impl Cursor {
    fn compare(&mut self, reference: &DiskIndex, row: Key) -> io::Result<()> {
        if self.next == self.end {
            return Err(disagree());
        }
        let offset = (self.next % BLOCK_ROWS) as usize;
        if self.rows.is_empty() || offset == 0 {
            reference.read_block_into(self.next / BLOCK_ROWS, &mut self.rows)?;
        }
        if self.rows.get(offset) != Some(&row) {
            return Err(disagree());
        }
        self.next += 1;
        Ok(())
    }
}
