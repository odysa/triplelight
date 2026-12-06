use std::io;
use std::ops::Range;
use std::sync::Arc;
use std::sync::atomic::Ordering;

use crate::memory_manager::MemoryManager;
use crate::model::TermId;

use super::io_pool::try_enqueue;
use super::read_ahead::{ReadyRead, ScanReadAhead};
use super::read_window::ReadWindow;
use super::{BLOCK_ROWS, DiskIndex, read_exact_at_traced};

const SCAN_BYTES: usize = 128 * 1024;

/// Lives on the consuming scan thread. Workers hold the open file and a
/// reservation for encoded bytes. Validation and cache lookup stay on demand.
pub(crate) struct ScanPrefetch<'a> {
    index: &'a DiskIndex,
    budget: &'a Arc<MemoryManager>,
    end_block: usize,
    epoch: u64,
    window: Option<ScanReadAhead>,
}


impl<'a> ScanPrefetch<'a> {
    pub(crate) fn new(
        index: &'a DiskIndex,
        range: &Range<u64>,
        budget: &'a Arc<MemoryManager>,
    ) -> Option<Self> {
        let end_block = usize::try_from(range.end.div_ceil(BLOCK_ROWS)).ok()?;
        Some(Self {
            index,
            budget,
            end_block,
            epoch: index.epoch.load(Ordering::Acquire),
            window: Some(ScanReadAhead::new(end_block, SCAN_BYTES)),
        })
    }

    pub(crate) fn block_slice(&mut self, start: u64, end: u64) -> io::Result<Vec<[TermId; 3]>> {
        let block = (start / BLOCK_ROWS) as usize;
        let index = self.index;
        if self.epoch != index.epoch.load(Ordering::Acquire) {
            self.window = None;
        }
        let Some(scan) = self.window.as_mut() else {
            return index.block_slice(start, end);
        };
        let span = |block: usize| index.block_span(block as u64);
        let ready = scan.for_block(block, |first, limit| {
            index.schedule_read(first..self.end_block, limit, self.budget)
        });
        let bytes = ready
            .and_then(|window| window.block_bytes(block, span))
            .map(|bytes| (self.epoch, bytes));
        index.block_slice_with(start, end, bytes)
    }

    /// `block_slice` into one `Vec` per column (`DiskIndex::block_slice_cols`); returns the rows appended.
    pub(crate) fn block_slice_cols(&mut self, start: u64, end: u64, out: &mut [Vec<TermId>; 3]) -> io::Result<usize> {
        let block = (start / BLOCK_ROWS) as usize;
        let index = self.index;
        if self.epoch != index.epoch.load(Ordering::Acquire) {
            self.window = None;
        }
        let Some(scan) = self.window.as_mut() else {
            return index.block_slice_cols(start, end, out);
        };
        let span = |block: usize| index.block_span(block as u64);
        let ready = scan.for_block(block, |first, limit| {
            index.schedule_read(first..self.end_block, limit, self.budget)
        });
        let bytes = ready
            .and_then(|window| window.block_bytes(block, span))
            .map(|bytes| (self.epoch, bytes));
        index.block_slice_cols_with(start, end, bytes, out)
    }
}

impl DiskIndex {
    fn schedule_read(
        &self,
        blocks: Range<usize>,
        byte_limit: usize,
        budget: &Arc<MemoryManager>,
    ) -> Option<super::pending_read::PendingRead<ReadyRead>> {
        self.blocks.last()?;
        let data_end = self.data_end;
        let window = ReadWindow::plan(
            blocks.start,
            blocks.end,
            data_end,
            byte_limit,
            |block| self.block_span(block as u64),
            |block| !self.is_cached_here(block as u64),
        )?;
        let file = Arc::clone(&self.file);
        let slot = self.trace_slot;
        ReadyRead::schedule(window, budget, try_enqueue, move |offset, buf| {
            read_exact_at_traced(&file, buf, offset, slot)
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::memory_manager::Pool;
    use crate::disk_index::write_index;

    #[test]
    fn read_ahead_matches_demand_and_releases_its_window() {
        let path = std::env::temp_dir().join(format!("triplelight-read-ahead-{}", std::process::id()));
        let rows: Vec<_> = (1..=1041).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
        let mut bytes = Vec::new();
        write_index(&mut bytes, rows.iter().copied()).unwrap();
        std::fs::write(&path, &bytes).unwrap();
        let index = DiskIndex::open(&path).unwrap();
        std::fs::remove_file(path).unwrap();

        let range = 7..1031;
        let budget = MemoryManager::new(SCAN_BYTES);
        let mut scan = ScanPrefetch::new(&index, &range, &budget).unwrap();
        assert_eq!(scan.block_slice(7, 13).unwrap(), rows[7..13]);
        assert!(budget.used(Pool::Pipeline) > 0);
        let mut actual = Vec::new();
        let mut pos = range.start;
        while pos < range.end {
            let block = scan.block_slice(pos, (pos + 173).min(range.end)).unwrap();
            pos += block.len() as u64;
            actual.extend(block);
        }
        assert_eq!(actual, rows[7..1031]);
        // The columnar entry point gives the same rows, a column each, over the same read-ahead.
        let mut cols: [Vec<TermId>; 3] = Default::default();
        let mut pos = range.start;
        while pos < range.end { pos += scan.block_slice_cols(pos, (pos + 173).min(range.end), &mut cols).unwrap() as u64 }
        let want: [Vec<TermId>; 3] = std::array::from_fn(|k| rows[7..1031].iter().map(|r| r[k]).collect());
        assert_eq!(cols, want);
        // Short slices (a probe join's few rows) take the row-by-row path and give the same rows.
        let mut short: [Vec<TermId>; 3] = Default::default();
        let mut pos = range.start;
        let mut step = 1;
        while pos < range.end { pos += scan.block_slice_cols(pos, (pos + step).min(range.end), &mut short).unwrap() as u64; step = step % 23 + 1 }
        assert_eq!(short, want);
        drop(scan);
        assert_eq!(budget.used(Pool::Pipeline), 0);

        index.clear_cache().unwrap();
        let epoch = index.epoch.load(Ordering::Acquire);
        let (_, len) = index.block_span(1).unwrap();
        let invalid_bytes = vec![0; len];
        assert_eq!(
            index.block_slice_with(256, 300, Some((epoch, &invalid_bytes))).unwrap(),
            rows[256..300]
        );
        let exhausted = MemoryManager::new(0);
        let mut fallback = ScanPrefetch::new(&index, &range, &exhausted).unwrap();
        assert_eq!(fallback.block_slice(7, 13).unwrap(), rows[7..13]);
        assert_eq!(exhausted.used(Pool::Pipeline), 0);
    }
}
