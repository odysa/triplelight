//! Bounded, second-touch admission for reusable PSO columns. No query text,
//! filters, joins or aggregates survive a request. A busy builder never stalls
//! another query: it can still use the ordinary index.
use crate::disk_index::DiskIndex;
use crate::model::TermId;
use std::io;
use std::sync::{Arc, Mutex};
use triplelight_core::column::FunctionalColumn;

enum State {
    Seen,
    Rejected,
    Ready(Arc<FunctionalColumn>),
}

#[derive(Default)]
struct Directory {
    entries: Vec<(TermId, State)>,
    bytes: usize,
}

pub(super) struct Columns {
    limit: usize,
    directory: Mutex<Directory>,
    builder: Mutex<()>,
}

impl Columns {
    pub(super) fn new(limit: usize) -> Self {
        Self {
            limit,
            directory: Mutex::default(),
            builder: Mutex::default(),
        }
    }

    pub(super) fn get(
        &self,
        index: &DiskIndex,
        predicate: TermId,
        max_rows: u64,
        check: &dyn Fn(),
    ) -> io::Result<Option<Arc<FunctionalColumn>>> {
        const MIN_ROWS: usize = 4096;
        let mut dir = self.directory.lock().unwrap();
        let slot = dir.entries.iter().position(|(id, _)| *id == predicate);
        match slot.map(|i| &dir.entries[i].1) {
            Some(State::Ready(column)) => return Ok(Some(column.clone())),
            Some(State::Rejected) => return Ok(None),
            _ => {}
        }
        // Cancellation can unwind through this exclusive token. The directory
        // is unlocked during I/O and no partially built data is shared.
        let _builder = match self.builder.try_lock() {
            Ok(token) => token,
            Err(std::sync::TryLockError::WouldBlock) => return Ok(None),
            Err(std::sync::TryLockError::Poisoned(e)) => e.into_inner(),
        };
        let available = self.limit - dir.bytes;
        if available < MIN_ROWS * 4 {
            return Ok(None);
        }
        let Some(slot) = slot else {
            // Age out metadata for one-off and rejected probes. The builder
            // token keeps slots stable until the active column is published.
            if dir.entries.len() == 256 {
                let Some(old) = dir
                    .entries
                    .iter()
                    .position(|(_, s)| !matches!(s, State::Ready(_)))
                else {
                    return Ok(None);
                };
                dir.entries.remove(old);
            }
            dir.entries.push((predicate, State::Seen));
            return Ok(None);
        };
        drop(dir);

        let range = index.range(&[predicate])?;
        if range.end - range.start > max_rows {
            return Ok(None);
        }
        let rows = usize::try_from(range.end - range.start).unwrap_or(usize::MAX);
        let column = if rows >= MIN_ROWS && rows <= available / 4 {
            let batches = super::scan_positions(index, range).inspect(|_| check());
            FunctionalColumn::encode(batches, rows, available)?.map(Arc::new)
        } else {
            None
        };
        let mut dir = self.directory.lock().unwrap();
        dir.entries[slot].1 = match &column {
            Some(c) => {
                dir.bytes += c.heap_bytes();
                State::Ready(c.clone())
            }
            None => State::Rejected,
        };
        Ok(column)
    }
}
