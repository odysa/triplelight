//! A monotone inner scan for many short, already ordered outer runs.
//! Keep only one input batch and one bounded adjacency. On a large
//! group or a long gap, release the cursor before retrying that key by
//! rank. A storage error is final, never a reason to change access.
use crate::bgp::PROBE_ROWS;
use crate::{
    MemoryBudget, Reservation, Snapshot, StorageError, TermId, UNBOUND, model::TripleBatch,
    storage_failure,
};

const BATCH: usize = 4096;
const BATCH_BYTES: u64 = (BATCH * size_of::<[TermId; 3]>()) as u64;
const SHORT: usize = PROBE_ROWS as usize;
const START: usize = BATCH.div_ceil(SHORT);

// Use the joiner's existing price in scanned rows per prefix probe.
// First establish that there are enough distinct groups to amortize
// the initial batch. This is only a cost decision.
fn candidate(keys: &[TermId], demand: usize, first_degree: u64) -> bool {
    if demand < START || keys.len() < START || first_degree > PROBE_ROWS {
        return false;
    }
    let mut seen = 0;
    let mut height = 0;
    for run in keys.chunk_by(|a, b| a == b) {
        if run.len() > SHORT {
            return false;
        }
        seen += 1;
        height += run.len();
        if seen == START {
            // Discount short slices likely to stop inside the sample.
            return demand >= height * first_degree.max(1) as usize;
        }
    }
    false
}

pub(super) struct Cursor<'a> {
    stream: Option<Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>>,
    batch: TripleBatch,
    at: usize,
    remaining: u64,
    charge: Option<Reservation<'a>>,
    credit: usize,
    key: Option<TermId>,
    tails: [TermId; SHORT],
    len: usize,
    runs: u64,
    rows: u64,
}

impl<'a> Cursor<'a> {
    pub(super) fn open<S: Snapshot + ?Sized>(
        snap: &'a S,
        edge: super::Edge,
        (keys, demand, degree): (&[TermId], usize, u64),
        sizes: impl FnOnce() -> [u64; 2],
        max_cells: usize,
        budget: Option<&'a MemoryBudget>,
        output: &mut Option<Reservation<'a>>,
    ) -> Option<Self> {
        if !candidate(keys, demand, degree) {
            return None;
        }
        let [outer, inner] = sizes();
        if inner > outer.saturating_mul(PROBE_ROWS) || inner == 0 {
            return None;
        }
        // Leave room for the entire output page, even if only a few IDs
        // ultimately survive. Small budgets keep the existing rank route.
        let charge = if let Some(budget) = budget {
            Some(super::page_workspace(
                budget,
                output,
                max_cells,
                BATCH_BYTES,
            )?)
        } else {
            None
        };
        Some(Self {
            stream: Some(snap.scan(edge.by_center, &[edge.predicate])),
            batch: TripleBatch::default(),
            at: 0,
            remaining: inner,
            charge,
            credit: BATCH,
            key: None,
            tails: [UNBOUND; SHORT],
            len: 0,
            runs: 0,
            rows: 0,
        })
    }

    // The same outer key can straddle an arbitrary number of input
    // batches. Reuse its complete adjacency until the key changes.
    pub(super) fn lookup(
        &mut self,
        key: TermId,
        height: usize,
        check: &impl Fn(),
        retire: impl FnOnce(),
    ) -> Option<&[TermId]> {
        self.stream.as_ref()?;
        if height > SHORT || (self.key != Some(key) && !self.find(key, check)) {
            self.stream = None;
            self.batch = TripleBatch::default();
            self.charge = None;
            retire();
            return None;
        }
        self.key = Some(key);
        self.runs += 1;
        Some(&self.tails[..self.len])
    }

    fn find(&mut self, key: TermId, check: &impl Fn()) -> bool {
        self.len = 0;
        loop {
            if self.at == self.batch.len() && self.remaining == 0 {
                break;
            }
            // Each answered distinct key pays for at most one point
            // probe's worth of sequential advances. Bound the accumulated
            // allowance so a later gap cannot consume a long dense prefix.
            if self.credit == 0 {
                return false;
            }
            if self.at == self.batch.len() {
                if !self.refill(check) {
                    return false;
                }
                continue;
            }
            let next = self.batch.cols[1][self.at];
            if next > key {
                break;
            }
            if next == key {
                if self.len == SHORT {
                    return false;
                }
                self.tails[self.len] = self.batch.cols[2][self.at];
                self.len += 1;
            }
            self.at += 1;
            self.credit -= 1;
        }
        self.credit = BATCH.min(self.credit + SHORT);
        true
    }

    fn refill(&mut self, check: &impl Fn()) -> bool {
        check();
        self.batch = TripleBatch::default();
        let Some(batch) = self.stream.as_mut().unwrap().next() else {
            storage_failure(StorageError::other("short page merge scan"));
        };
        let batch = batch.unwrap_or_else(|e| storage_failure(e));
        check();
        let n = batch.len();
        super::check_columns(&batch);
        if n as u64 > self.remaining {
            storage_failure(StorageError::other("invalid page merge batch"));
        }
        self.rows += n as u64;
        if batch.cols.iter().any(|col| col.capacity() > BATCH) {
            return false;
        }
        self.remaining -= n as u64;
        self.batch = batch;
        self.at = 0;
        true
    }

    pub(super) fn stats(&self) -> (u64, u64, bool) {
        (self.runs, self.rows, self.stream.is_none())
    }
}
