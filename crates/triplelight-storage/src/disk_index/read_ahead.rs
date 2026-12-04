use std::io;
use std::ops::Range;
use std::sync::Arc;

use crate::memory_manager::{MemoryManager, Pool, Reservation};

use super::pending_read::{IoJob, PendingRead};
use super::read_window::ReadWindow;

/// Look ahead on one ordered scan. Resolving a window and peeking in the
/// cache must happen on the scan thread, which owns the index block memo.
pub(super) struct ScanReadAhead {
    end_block: usize,
    window_limit: usize,
    pending: Option<(usize, PendingRead<ReadyRead>)>,
    ready: Option<ReadyRead>,
}

impl ScanReadAhead {
    pub(super) fn new(end_block: usize, byte_limit: usize) -> Self {
        Self {
            end_block,
            // At the last block of a ready window, its successor can run
            // while demand decodes. The two windows share the scan's limit.
            window_limit: byte_limit / 2,
            pending: None,
            ready: None,
        }
    }

    /// `block` advances in order and may repeat when a batch ends within a
    /// block. `schedule` plans a window starting at the supplied block
    /// within the given byte cap. An unavailable window falls through to
    /// the ordinary demand path.
    pub(super) fn for_block(
        &mut self,
        block: usize,
        schedule: impl FnOnce(usize, usize) -> Option<PendingRead<ReadyRead>>,
    ) -> Option<&ReadyRead> {
        if self
            .ready
            .as_ref()
            .is_some_and(|ready| !ready.block_range().contains(&block))
        {
            self.ready = None;
        }
        if self.pending.as_ref().is_some_and(|(first, _)| block >= *first) {
            let (_, pending) = self.pending.take().unwrap();
            self.ready = pending.finish();
        }
        let next = block.checked_add(1)?;
        let present = self.ready.as_ref();
        let current_window_ends_here = present.is_none_or(|ready| ready.block_range().end == next);
        if next < self.end_block && self.pending.is_none() && current_window_ends_here {
            self.pending = schedule(next, self.window_limit).map(|pending| (next, pending));
        }
        present.filter(|ready| ready.block_range().contains(&block))
    }
}

pub(super) struct ReadyRead {
    window: ReadWindow,
    bytes: Box<[u8]>,
    _reservation: Reservation,
}

impl ReadyRead {
    pub(super) fn schedule(
        window: ReadWindow,
        budget: &Arc<MemoryManager>,
        try_enqueue: impl FnOnce(IoJob) -> bool,
        read_at: impl FnOnce(u64, &mut [u8]) -> io::Result<()> + Send + 'static,
    ) -> Option<PendingRead<Self>> {
        let reservation = budget.try_reserve(Pool::Pipeline, window.len())?;
        PendingRead::submit(try_enqueue, move || {
            let mut bytes = vec![0; window.len()].into_boxed_slice();
            read_at(window.offset(), &mut bytes).ok()?;
            Some(Self {
                window,
                bytes,
                _reservation: reservation,
            })
        })
    }

    pub(super) fn block_range(&self) -> Range<usize> {
        self.window.block_range()
    }

    pub(super) fn block_bytes(
        &self,
        block: usize,
        span_at: impl Fn(usize) -> Option<(u64, usize)>,
    ) -> Option<&[u8]> {
        self.window.block_bytes(block, &self.bytes, span_at)
    }
}

#[cfg(test)]
mod tests {
    use super::{MemoryManager, Pool, ReadWindow, ReadyRead, ScanReadAhead, io};

    const SPANS: [(u64, usize); 2] = [(10, 2), (12, 3)];

    fn span_at(block: usize) -> Option<(u64, usize)> {
        SPANS.get(block).copied()
    }

    fn window() -> ReadWindow {
        ReadWindow::plan(0, 2, 15, 5, span_at, |_| true).unwrap()
    }

    #[test]
    fn split_blocks_keep_their_window_and_overlap_stays_within_the_scan_limit() {
        let budget = MemoryManager::new(32);
        let mut scan = ScanReadAhead::new(5, 4);
        let span = |block: usize| Some((block as u64, 1));
        let schedule = |first, limit| {
            let window = ReadWindow::plan(first, 5, 5, limit, span, |_| true)?;
            ReadyRead::schedule(
                window,
                &budget,
                |job| {
                    job();
                    true
                },
                |_, bytes| {
                    bytes.fill(b'x');
                    Ok(())
                },
            )
        };
        assert!(scan.for_block(0, schedule).is_none());
        assert!(scan.for_block(0, |_, _| panic!("already queued")).is_none());
        assert_eq!(scan.for_block(1, schedule).unwrap().block_range(), 1..3);
        assert_eq!(scan.for_block(2, schedule).unwrap().block_range(), 1..3);
        assert_eq!(budget.used(Pool::Pipeline), 4);
        let split = scan.for_block(2, |_, _| panic!("already queued")).unwrap();
        assert_eq!(split.block_bytes(2, span), Some(&b"x"[..]));
        assert_eq!(scan.for_block(3, schedule).unwrap().block_range(), 3..5);
        assert_eq!(budget.used(Pool::Pipeline), 2);
        assert!(scan.for_block(4, |_, _| panic!("past the scan end")).is_some());
        drop(scan);
        assert_eq!(budget.used(Pool::Pipeline), 0);
    }

    #[test]
    fn pressure_skips_the_queue_and_preserves_cache_bytes() {
        let budget = MemoryManager::new(8);
        budget.charge_cache(4).unwrap();
        let pending = ReadyRead::schedule(
            window(),
            &budget,
            |_| panic!("a refused reservation must not enter the queue"),
            |_, _| panic!("a refused reservation must not read"),
        );

        assert!(pending.is_none());
        assert_eq!(budget.used(Pool::Cache), 4);
        assert_eq!(budget.used(Pool::Pipeline), 0);
    }

    #[test]
    fn the_buffer_stays_charged_until_the_scan_drops_it() {
        let budget = MemoryManager::new(8);
        let mut queued = None;
        let pending = ReadyRead::schedule(
            window(),
            &budget,
            |job| {
                queued = Some(job);
                true
            },
            |offset, bytes| {
                assert_eq!(offset, 10);
                bytes.copy_from_slice(b"abcde");
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(budget.used(Pool::Pipeline), 5);

        queued.take().unwrap()();
        let ready = pending.finish().unwrap();
        assert_eq!(ready.block_range(), 0..2);
        assert_eq!(ready.block_bytes(1, span_at), Some(&b"cde"[..]));
        assert_eq!(budget.used(Pool::Pipeline), 5);
        drop(ready);
        assert_eq!(budget.used(Pool::Pipeline), 0);
    }

    #[test]
    fn short_read_releases_the_reservation_for_demand_fallback() {
        let budget = MemoryManager::new(8);
        let pending = ReadyRead::schedule(
            window(),
            &budget,
            |job| {
                job();
                true
            },
            |_, _| Err(io::ErrorKind::UnexpectedEof.into()),
        )
        .unwrap();

        assert!(pending.finish().is_none());
        assert_eq!(budget.used(Pool::Pipeline), 0);
    }
}
