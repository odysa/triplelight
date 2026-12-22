//! Opt-in observations for one budget. They do not grant memory or alter
//! spill policy. All workers sharing the budget contribute to one ledger.
use super::MemoryBudget;
use std::sync::{
    Arc,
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
    /// Build files passing the byte gate before workspace reservation.
    pub packed_index_selections: u64,
    /// Build files examined but ineligible for packed retention.
    pub packed_index_fallbacks: u64,
    /// Cumulative bytes of fully loaded, validated packed build files.
    pub packed_index_bytes: u64,
    /// Bytes requested for replacement spill output headers. An
    /// interrupted move can leave its request without an outcome.
    pub spill_replacement_requested_bytes: u64,
    /// Replacement header bytes successfully installed.
    pub spill_replacement_committed_bytes: u64,
    /// Header bytes of replacements refused by the query's budget.
    /// The actual reservation increment in `refused_bytes` can differ
    /// when reserving future payload or reusing empty ID slots.
    pub spill_replacement_denied_bytes: u64,
    /// Admitted replacement requests abandoned because a vector
    /// allocation failed or yielded excess capacity.
    pub spill_replacement_failed_bytes: u64,
    /// Final spill pairs opened with fixed output capacity.
    pub spill_trials: u64,
    /// Overflowed trials rolled back, even if cancelled before replay.
    pub spill_rewinds: u64,
    /// Tentative rows dropped on rollback, excluding the overflow row.
    pub spill_discarded_rows: u64,
    /// Decoded records in fixed-capacity trials.
    pub spill_trial_records: u64,
    /// Bytes consumed from the reader in fixed-capacity trials.
    pub spill_trial_consumed_bytes: u64,
    /// Bytes read into userspace, including prefetch in fixed-capacity trials.
    pub spill_trial_fetched_bytes: u64,
    /// Decoded records in restarted final pairs.
    pub spill_replay_records: u64,
    /// Bytes consumed from the reader in restarted final pairs.
    pub spill_replay_consumed_bytes: u64,
    /// Bytes read into userspace, including prefetch in restarted final pairs.
    pub spill_replay_fetched_bytes: u64,
    /// Tentative rows kept through a probe restart.
    pub spill_checkpoint_rows: u64,
    /// Whole probe records skipped by restarted readers.
    pub spill_skipped_probe_records: u64,
    /// Encoded bytes of those skipped records.
    pub spill_skipped_probe_bytes: u64,
    /// Already delivered partners in the first restarted probe record.
    pub spill_checkpoint_matches: u64,
    /// Saved probe positions discarded after budget changes.
    pub spill_checkpoint_invalidations: u64,
    /// Candidate positions examined in adaptive spill trials,
    /// including those observed before a success or cancellation.
    pub spill_price_positions: u64,
    /// Actual price comparisons after grouping positions in a probe.
    pub spill_price_evaluations: u64,
    /// Candidates becoming best, including the first observation.
    pub spill_price_selections: u64,
    /// Trials sealing their choice early by an upper bound.
    pub spill_price_certificates: u64,
    /// Explicit POS count requests to choose the bottom order, including failed reads.
    pub projection_counts: u64,
    /// Materialized pairs entering the optional projection scheduler's joins.
    pub projection_joins: u64,
    /// Most waiting rows while the scheduler evaluates a sibling.
    pub peak_projection_held_rows: u64,
    /// Largest payload capacity in bytes of waiting vectors at those boundaries.
    pub peak_projection_held_bytes: u64,
    /// Most rows live in all completed input vectors at a scheduled join's entry.
    pub peak_projection_input_rows: u64,
    /// Largest total payload capacity in bytes of those live vectors.
    pub peak_projection_input_bytes: u64,
    /// Largest payload capacity in bytes of a local scheduled pair, excluding ancestors.
    pub peak_projection_pair_bytes: u64,
    /// Scratch directories whose cleanup failed.
    pub cleanup_failures: u64,
    /// At least one cumulative counter overflowed and was clamped.
    pub saturated: bool,
}

/// Optional tagged output replacement. Byte counts refer to the
/// two new header arrays together. Existing payloads stay in place.
pub(crate) enum Replacement {
    Requested,
    Committed,
    Denied,
    Failed,
}

#[derive(Debug, Default)]
pub(super) struct Ledger {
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
    selected: AtomicU64,
    fallback: AtomicU64,
    retained: AtomicU64,
    replacement_requested: AtomicU64,
    replacement_committed: AtomicU64,
    replacement_denied: AtomicU64,
    replacement_failed: AtomicU64,
    trials: AtomicU64,
    rewinds: AtomicU64,
    discarded_rows: AtomicU64,
    trial_records: AtomicU64,
    trial_consumed_bytes: AtomicU64,
    trial_fetched_bytes: AtomicU64,
    replay_records: AtomicU64,
    replay_consumed_bytes: AtomicU64,
    replay_fetched_bytes: AtomicU64,
    checkpoint_rows: AtomicU64,
    skipped_probe_records: AtomicU64,
    skipped_probe_bytes: AtomicU64,
    checkpoint_matches: AtomicU64,
    checkpoint_invalidations: AtomicU64,
    price_positions: AtomicU64,
    price_evaluations: AtomicU64,
    price_selections: AtomicU64,
    price_certificates: AtomicU64,
    projection_counts: AtomicU64,
    projection_joins: AtomicU64,
    peak_projection_held_rows: AtomicU64,
    peak_projection_held_bytes: AtomicU64,
    peak_projection_input_rows: AtomicU64,
    peak_projection_input_bytes: AtomicU64,
    peak_projection_pair_bytes: AtomicU64,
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
        self.high.fetch_max(held, Relaxed);
        self.add(&self.admitted, bytes);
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
            packed_index_selections: log.selected.load(Relaxed),
            packed_index_fallbacks: log.fallback.load(Relaxed),
            packed_index_bytes: log.retained.load(Relaxed),
            spill_replacement_requested_bytes: log.replacement_requested.load(Relaxed),
            spill_replacement_committed_bytes: log.replacement_committed.load(Relaxed),
            spill_replacement_denied_bytes: log.replacement_denied.load(Relaxed),
            spill_replacement_failed_bytes: log.replacement_failed.load(Relaxed),
            spill_trials: log.trials.load(Relaxed),
            spill_rewinds: log.rewinds.load(Relaxed),
            spill_discarded_rows: log.discarded_rows.load(Relaxed),
            spill_trial_records: log.trial_records.load(Relaxed),
            spill_trial_consumed_bytes: log.trial_consumed_bytes.load(Relaxed),
            spill_trial_fetched_bytes: log.trial_fetched_bytes.load(Relaxed),
            spill_replay_records: log.replay_records.load(Relaxed),
            spill_replay_consumed_bytes: log.replay_consumed_bytes.load(Relaxed),
            spill_replay_fetched_bytes: log.replay_fetched_bytes.load(Relaxed),
            spill_checkpoint_rows: log.checkpoint_rows.load(Relaxed),
            spill_skipped_probe_records: log.skipped_probe_records.load(Relaxed),
            spill_skipped_probe_bytes: log.skipped_probe_bytes.load(Relaxed),
            spill_checkpoint_matches: log.checkpoint_matches.load(Relaxed),
            spill_checkpoint_invalidations: log.checkpoint_invalidations.load(Relaxed),
            spill_price_positions: log.price_positions.load(Relaxed),
            spill_price_evaluations: log.price_evaluations.load(Relaxed),
            spill_price_selections: log.price_selections.load(Relaxed),
            spill_price_certificates: log.price_certificates.load(Relaxed),
            projection_counts: log.projection_counts.load(Relaxed),
            projection_joins: log.projection_joins.load(Relaxed),
            peak_projection_held_rows: log.peak_projection_held_rows.load(Relaxed),
            peak_projection_held_bytes: log.peak_projection_held_bytes.load(Relaxed),
            peak_projection_input_rows: log.peak_projection_input_rows.load(Relaxed),
            peak_projection_input_bytes: log.peak_projection_input_bytes.load(Relaxed),
            peak_projection_pair_bytes: log.peak_projection_pair_bytes.load(Relaxed),
            cleanup_failures: log.cleanup_failures.load(Relaxed),
            saturated: log.saturated.load(Relaxed),
        })
    }

    pub(crate) fn accounting_enabled(&self) -> bool {
        self.ledger.is_some()
    }

    pub(crate) fn projection_count(&self) {
        if let Some(log) = &self.ledger {
            log.add(&log.projection_counts, 1);
        }
    }

    pub(crate) fn projection_wait(&self, rows: u64, bytes: u64) {
        if let Some(log) = &self.ledger {
            log.peak_projection_held_rows.fetch_max(rows, Relaxed);
            log.peak_projection_held_bytes.fetch_max(bytes, Relaxed);
        }
    }

    pub(crate) fn projection_pair(&self, rows: u64, bytes: u64, pair: u64) {
        if let Some(log) = &self.ledger {
            log.add(&log.projection_joins, 1);
            log.peak_projection_input_rows.fetch_max(rows, Relaxed);
            log.peak_projection_input_bytes.fetch_max(bytes, Relaxed);
            log.peak_projection_pair_bytes.fetch_max(pair, Relaxed);
        }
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

    pub(crate) fn index_decision(&self, selected: bool) {
        if let Some(log) = &self.ledger {
            log.add(
                if selected {
                    &log.selected
                } else {
                    &log.fallback
                },
                1,
            );
        }
    }

    pub(crate) fn retained_index(&self, bytes: u64) {
        if let Some(log) = &self.ledger {
            log.add(&log.retained, bytes);
        }
    }

    pub(crate) fn replacement(&self, event: Replacement, bytes: u64) {
        if let Some(log) = &self.ledger {
            let counter = match event {
                Replacement::Requested => &log.replacement_requested,
                Replacement::Committed => &log.replacement_committed,
                Replacement::Denied => &log.replacement_denied,
                Replacement::Failed => &log.replacement_failed,
            };
            log.add(counter, bytes);
        }
    }

    pub(super) fn trial_opened(&self) {
        if let Some(log) = &self.ledger {
            log.add(&log.trials, 1);
        }
    }

    pub(super) fn trial_rewound(&self, rows: usize) {
        if let Some(log) = &self.ledger {
            log.add(&log.rewinds, 1);
            log.add(&log.discarded_rows, rows as u64);
        }
    }

    pub(super) fn trial_scan(&self, repeat: bool, records: u64, consumed: u64, fetched: u64) {
        if let Some(log) = &self.ledger {
            let (rows, used, read) = if repeat {
                (
                    &log.replay_records,
                    &log.replay_consumed_bytes,
                    &log.replay_fetched_bytes,
                )
            } else {
                (
                    &log.trial_records,
                    &log.trial_consumed_bytes,
                    &log.trial_fetched_bytes,
                )
            };
            log.add(rows, records);
            log.add(used, consumed);
            log.add(read, fetched);
        }
    }

    pub(super) fn use_checkpoint(&self, kept: usize, records: u64, bytes: u64, matches: u64) {
        if let Some(log) = &self.ledger {
            log.add(&log.checkpoint_rows, kept as u64);
            log.add(&log.skipped_probe_records, records);
            log.add(&log.skipped_probe_bytes, bytes);
            log.add(&log.checkpoint_matches, matches);
        }
    }

    pub(super) fn observed_prices(
        &self,
        positions: usize,
        evaluations: usize,
        wins: usize,
        stopped: bool,
    ) {
        if let Some(log) = &self.ledger {
            log.add(&log.price_positions, positions as u64);
            log.add(&log.price_evaluations, evaluations as u64);
            log.add(&log.price_selections, wins as u64);
            log.add(&log.price_certificates, u64::from(stopped));
        }
    }

    pub(super) fn discard_checkpoint(&self, rows: usize) {
        if let Some(log) = &self.ledger {
            log.add(&log.discarded_rows, rows as u64);
            log.add(&log.checkpoint_invalidations, 1);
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
