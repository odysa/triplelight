//! Opt-in observations for one budget. They do not grant memory or alter
//! spill policy. All workers sharing the budget contribute to one ledger.
use super::MemoryBudget;
use std::backtrace::Backtrace;
use std::sync::{
    Arc, OnceLock,
    atomic::{AtomicBool, AtomicU64, Ordering::Relaxed},
};

/// Working-set and materialization observations since accounting was enabled.
/// Use a fresh budget for a per-query report. Read after joining the workers
/// for a consistent snapshot. Individual fields are atomic during execution.
/// These counters exclude shared caches, allocator overhead and process RSS.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub struct MemoryReport {
    /// Total successful reservation increments, including growth.
    pub admitted_bytes: u64,
    /// Bytes currently held by reservations.
    pub reserved_bytes: u64,
    /// High-water mark of concurrent reservations.
    pub peak_reserved_bytes: u64,
    /// Reservations released while unwinding, including speculative retries.
    pub unwound_bytes: u64,
    /// Number of unsuccessful increments or operator fit checks.
    pub refusals: u64,
    /// Sum of requested increments or sizes at failed checks.
    pub refused_bytes: u64,
    /// Materialized rows at completed graph-pattern boundaries. A row
    /// passed through several operators contributes once at each boundary.
    pub materialized_rows: u64,
    /// Estimated header and term bytes at the same boundaries.
    pub materialized_bytes: u64,
    /// Rows in completed flat basic graph pattern buffers, separately.
    pub flat_rows: u64,
    /// Used term bytes in those buffers.
    pub flat_bytes: u64,
    /// Bytes accepted by scratch run files, including incomplete writes.
    pub spill_bytes: u64,
    /// Run bytes still held or whose cleanup failed.
    pub live_spill_bytes: u64,
    /// Maximum such bytes live at one time, excluding filesystem overhead.
    pub peak_spill_bytes: u64,
    /// Bytes in runs dropped before finalization or during unwinding.
    pub aborted_spill_bytes: u64,
    /// Scratch directories whose cleanup failed.
    pub cleanup_failures: u64,
    /// At least one cumulative counter overflowed and was clamped.
    pub saturated: bool,
}

#[derive(Debug)]
struct Origin {
    threshold: u64,
    hit: OnceLock<(u64, u64, Backtrace)>,
}

#[derive(Debug, Default)]
pub(super) struct Ledger {
    origin: OnceLock<Origin>,
    admitted: AtomicU64,
    high: AtomicU64,
    unwound: AtomicU64,
    refusals: AtomicU64,
    refused: AtomicU64,
    rows: AtomicU64,
    row_bytes: AtomicU64,
    flat_rows: AtomicU64,
    flat_bytes: AtomicU64,
    written: AtomicU64,
    live: AtomicU64,
    peak: AtomicU64,
    aborted: AtomicU64,
    cleanup_failures: AtomicU64,
    saturated: AtomicBool,
}

impl Ledger {
    fn add(&self, counter: &AtomicU64, n: u64) -> u64 {
        let previous = counter
            .try_update(Relaxed, Relaxed, |old| Some(old.saturating_add(n)))
            .expect("infallible update");
        previous.checked_add(n).unwrap_or_else(|| {
            self.saturated.store(true, Relaxed);
            u64::MAX
        })
    }

    pub(super) fn admit(&self, bytes: u64, held: u64) {
        let previous = self.high.fetch_max(held, Relaxed);
        self.add(&self.admitted, bytes);
        // Only an instrumented ledger enters this method. A single atomic
        // high-water update can cross the threshold, even with many clients.
        if previous < held
            && let Some(origin) = self.origin.get()
            && previous < origin.threshold
            && origin.threshold <= held
        {
            let _ = origin
                .hit
                .set((held - bytes, held, Backtrace::force_capture()));
        }
    }

    pub(super) fn refuse(&self, bytes: u64) {
        self.add(&self.refusals, 1);
        self.add(&self.refused, bytes);
    }

    pub(super) fn release(&self, bytes: u64) {
        if std::thread::panicking() {
            self.add(&self.unwound, bytes);
        }
    }
}

impl MemoryBudget {
    /// Enable query-local working-set, output-batch and scratch-run counters.
    /// Counters accumulate if the same budget is used for multiple queries.
    #[must_use]
    pub fn with_accounting(mut self) -> Self {
        self.ledger.get_or_insert_with(Arc::default);
        self
    }

    /// Arm one diagnostic trace before using an accounted budget. A
    /// successful reservation that raises the observed high-water mark
    /// across the threshold records its stack. Failed charges do not.
    /// Returns false if disabled, already armed, used or threshold is zero.
    /// Use only for untimed diagnostics. The trace can include local paths.
    #[must_use]
    pub fn trace_reservations_at(&mut self, threshold: u64) -> bool {
        let Some(log) = &self.ledger else {
            return false;
        };
        threshold != 0
            && log.high.load(Relaxed) == 0
            && log
                .origin
                .set(Origin {
                    threshold,
                    hit: OnceLock::new(),
                })
                .is_ok()
    }

    /// Before and after reservation totals and the private stack at the
    /// threshold crossing, if any. Read after joining the query workers.
    pub fn reservation_trace(&self) -> Option<(u64, u64, &Backtrace)> {
        let (before, after, trace) = self.ledger.as_ref()?.origin.get()?.hit.get()?;
        Some((*before, *after, trace))
    }

    /// Read the counters without resetting them, or `None` when disabled.
    pub fn report(&self) -> Option<MemoryReport> {
        let log = self.ledger.as_ref()?;
        Some(MemoryReport {
            admitted_bytes: log.admitted.load(Relaxed),
            reserved_bytes: self.used(),
            peak_reserved_bytes: log.high.load(Relaxed),
            unwound_bytes: log.unwound.load(Relaxed),
            refusals: log.refusals.load(Relaxed),
            refused_bytes: log.refused.load(Relaxed),
            materialized_rows: log.rows.load(Relaxed),
            materialized_bytes: log.row_bytes.load(Relaxed),
            flat_rows: log.flat_rows.load(Relaxed),
            flat_bytes: log.flat_bytes.load(Relaxed),
            spill_bytes: log.written.load(Relaxed),
            live_spill_bytes: log.live.load(Relaxed),
            peak_spill_bytes: log.peak.load(Relaxed),
            aborted_spill_bytes: log.aborted.load(Relaxed),
            cleanup_failures: log.cleanup_failures.load(Relaxed),
            saturated: log.saturated.load(Relaxed),
        })
    }

    pub(crate) fn row_batch(&self, rows: usize, bytes: u64) {
        if let Some(log) = &self.ledger {
            log.add(&log.rows, rows as u64);
            log.add(&log.row_bytes, bytes);
        }
    }

    pub(crate) fn flat_batch(&self, ids: usize, width: usize) {
        if let Some(log) = &self.ledger {
            log.add(
                &log.flat_rows,
                ids.checked_div(width).unwrap_or_default() as u64,
            );
            log.add(
                &log.flat_bytes,
                (ids * size_of::<crate::model::TermId>()) as u64,
            );
        }
    }

    pub(super) fn track_spill(&self) -> Option<Run> {
        Some(Run {
            log: self.ledger.clone()?,
            bytes: AtomicU64::new(0),
            complete: false,
        })
    }
}

/// Follows the directory lifetime, including failed writes. Accounting
/// happens below buffering so a partial write counts exactly once.
pub(super) struct Run {
    log: Arc<Ledger>,
    bytes: AtomicU64,
    complete: bool,
}

impl Run {
    pub(super) fn wrote(&self, n: usize) {
        let n = n as u64;
        self.log.add(&self.bytes, n);
        self.log.add(&self.log.written, n);
        let live = self.log.add(&self.log.live, n);
        self.log.peak.fetch_max(live, Relaxed);
    }

    pub(super) fn finish(&mut self) {
        self.complete = true;
    }

    pub(super) fn removed(&self, success: bool) {
        let n = self.bytes.load(Relaxed);
        if !self.complete || std::thread::panicking() {
            self.log.add(&self.log.aborted, n);
        }
        if success {
            self.log.live.fetch_sub(n, Relaxed);
        } else {
            self.log.add(&self.log.cleanup_failures, 1);
        }
    }
}
