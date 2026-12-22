//! Per-query limits (#110): cancellation and deadlines (`Options::interrupt`) and a memory budget
//! (`Options::memory_budget`). Hitting either ends the query with its own error kind, never a partial answer.
use crate::QueryErrorKind;

mod accounting;
pub(crate) mod chain;
pub use chain::{ChainMode, ChainOutcome, ChainReport};
pub(crate) mod component;
pub use component::{ComponentFlow, ComponentOutcome, ComponentReport};
mod record;
pub use accounting::MemoryReport;
pub(crate) use accounting::Replacement;
pub(crate) mod spill;
#[cfg(test)]
mod tests;

/// Stops a running query from outside it (#110): `cancel()` from any thread, or a deadline. The executor checks it at
/// every operator and every few thousand rows inside the long loops (BGP extends, grouping, sorting, path closures),
/// and a hit ends the query with `QueryErrorKind::Cancelled` or `Timeout`, never with a partial answer. A check is a
/// relaxed atomic load plus, with a deadline, a clock read.
#[derive(Debug, Default)]
pub struct Interrupt {
    cancelled: std::sync::atomic::AtomicBool,
    deadline: Option<std::time::Instant>,
    /// A flag set from outside, for example by a signal handler, that also cancels (`with_flag`).
    flag: Option<std::sync::Arc<std::sync::atomic::AtomicBool>>,
}

impl Interrupt {
    /// Never times out; stops only when cancelled.
    pub fn new() -> Self { Self::default() }
    /// Stops at `deadline` (or when cancelled before).
    pub fn with_deadline(deadline: std::time::Instant) -> Self { Interrupt { deadline: Some(deadline), ..Self::default() } }
    /// Stops `timeout` from now (or when cancelled before).
    pub fn with_timeout(timeout: std::time::Duration) -> Self { Self::with_deadline(std::time::Instant::now() + timeout) }
    /// Also cancelled once `flag` is set. Setting a flag is async-signal-safe, so a signal handler can stop a query
    /// this way (the Python binding's Ctrl-C).
    pub fn with_flag(mut self, flag: std::sync::Arc<std::sync::atomic::AtomicBool>) -> Self { self.flag = Some(flag); self }
    /// Asks the query to stop at its next check; callable from any thread, any number of times.
    pub fn cancel(&self) { self.cancelled.store(true, std::sync::atomic::Ordering::Relaxed) }
    pub fn is_cancelled(&self) -> bool {
        use std::sync::atomic::Ordering::Relaxed;
        self.cancelled.load(Relaxed) || self.flag.as_ref().is_some_and(|f| f.load(Relaxed))
    }
    /// Returns the current interruption reason without unwinding across a host binding.
    #[doc(hidden)]
    pub fn stop_reason(&self) -> Option<QueryErrorKind> {
        if self.is_cancelled() { return Some(QueryErrorKind::Cancelled) }
        self.deadline.is_some_and(|d| std::time::Instant::now() >= d).then_some(QueryErrorKind::Timeout)
    }
    /// Unwinds the query if it was cancelled or is past its deadline.
    pub(crate) fn check(&self) {
        // `resume_unwind`, not `panic!`: a stop is not a bug, so the panic hook (which prints) does not run.
        if let Some(reason) = self.stop_reason() { std::panic::resume_unwind(Box::new(Interrupted(reason))) }
    }
}

/// The panic payload of a stopped query (`Interrupt::check`).
pub(crate) struct Interrupted(pub(crate) QueryErrorKind);

/// Growth rules for the experimental tagged spill output.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum SpillGrowth {
    Together,
    Staged,
    Terminal,
    Certified,
    LengthBits,
    LengthRank,
    Contract,
    Repack { two_moves: bool, credit: bool },
    Tentative { weight: u8 },
    Checkpoint { weight: u8, retain: bool },
    Priced { weight: u8, extra: u16 },
    Observed { weight: u8, extra: u16, value: u8 },
    #[cfg(test)]
    EveryPrice { value: u8 },
    #[cfg(test)]
    PriceFault { weak: bool, step: Option<usize>, tags: bool },
    #[cfg(test)]
    RepackFault { step: usize, tags: bool, trial: bool, checkpoint: bool },
    #[cfg(test)]
    Unguarded { fail: bool },
    #[cfg(test)]
    Uncapped,
    #[cfg(test)]
    Shrink,
    #[cfg(test)]
    DenyRows,
    #[cfg(test)]
    DenyTags,
    #[cfg(test)]
    Smaller,
    #[cfg(test)]
    Eager,
    #[cfg(test)]
    FitsOnly,
    #[cfg(test)]
    CoverageOnly,
    #[cfg(test)]
    RingOnly,
    #[cfg(test)]
    NoGrowth,
}

impl SpillGrowth {
    pub(crate) fn repack(self) -> Option<(bool, bool)> {
        match self {
            Self::Repack { two_moves, credit } => Some((two_moves, credit)),
            _ if self.trial_weight().is_some() => Some((true, true)),
            #[cfg(test)]
            Self::RepackFault { .. } | Self::Unguarded { .. } | Self::Uncapped => Some((true, true)),
            _ => None,
        }
    }

    pub(crate) fn trial_weight(self) -> Option<u8> {
        match self {
            Self::Tentative { weight } | Self::Checkpoint { weight, .. } | Self::Priced { weight, .. }
            | Self::Observed { weight, .. } => Some(weight),
            #[cfg(test)]
            Self::RepackFault { trial: true, .. } | Self::PriceFault { .. } | Self::EveryPrice { .. } => Some(0),
            _ => None,
        }
    }

    pub(crate) fn checkpoint(self) -> Option<bool> {
        match self {
            Self::Checkpoint { retain, .. } => Some(retain),
            _ if self.header_allowance().is_some() => Some(true),
            #[cfg(test)]
            Self::RepackFault { checkpoint: true, .. } => Some(true),
            _ => None,
        }
    }

    pub(crate) fn header_allowance(self) -> Option<(u16, bool)> {
        match self {
            Self::Priced { extra, .. } | Self::Observed { extra, .. } => Some((extra, true)),
            #[cfg(test)]
            Self::EveryPrice { .. } => Some((u16::MAX, true)),
            #[cfg(test)]
            Self::PriceFault { weak, .. } => Some((u16::MAX, !weak)),
            _ => None,
        }
    }

    pub(crate) fn observation(self) -> Option<(u8, bool)> {
        match self {
            Self::Observed { value, .. } => Some((value, true)),
            #[cfg(test)]
            Self::EveryPrice { value } => Some((value, false)),
            _ => None,
        }
    }

    pub(crate) fn replaces_headers(self) -> bool {
        #[cfg(test)]
        if matches!(self, Self::Shrink | Self::DenyRows | Self::DenyTags) { return true; }
        self == Self::Contract || self.repack().is_some()
    }
}

/// Experimental evaluation order for a whole, unary projected
/// intersection. Operand positions at each join remain unchanged.
#[doc(hidden)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProjectionOrder {
    /// Instrumented control matching ordinary evaluation.
    OuterFirst,
    /// Evaluate the nested side first, keeping the bottom pair in source order.
    InnerFirst,
    /// As above, starting the smaller bottom leaf first by exact POS counts.
    SmallerBottom,
}

/// A byte budget for one query's working memory (#110). Operators charge it for the structures they build (BGP
/// intermediate rows, GROUP BY tables, sort keys, join tables, path pair lists) and release on drop; a charge that
/// would exceed the limit ends the query with `QueryErrorKind::ResourceLimit` instead of running the process out of
/// memory. What is bounded is each operator's working set while it runs together with what other operators hold, not
/// every allocation: estimates are per row (`Ctx::row_bytes`), not exact heap sizes. A spilling operator (#111) can ask
/// `available()` to size its runs and write them under `scratch_dir()`.
#[derive(Debug)]
pub struct MemoryBudget {
    limit: u64,
    used: std::sync::atomic::AtomicU64,
    component: Option<Box<component::Policy>>,
    chain: Option<Box<chain::Policy>>,
    scratch_dir: Option<std::path::PathBuf>,
    spill_rows: Option<usize>,
    stream_join_spill: Option<(bool, bool)>,
    spill_encoding: record::Encoding,
    packed_join_index: bool,
    spill_growth: SpillGrowth,
    projection_order: Option<ProjectionOrder>,
    ledger: Option<std::sync::Arc<accounting::Ledger>>,
}

/// A charge of `requested` bytes did not fit: `available` were left.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OverBudget { pub requested: u64, pub available: u64 }

impl MemoryBudget {
    pub fn new(limit_bytes: u64) -> Self {
        MemoryBudget { limit: limit_bytes, used: Default::default(), component: None, chain: None, scratch_dir: None, spill_rows: None, stream_join_spill: None, spill_encoding: record::Encoding::Raw, packed_join_index: false, spill_growth: SpillGrowth::Together, projection_order: None, ledger: None }
    }
    /// A budget whose blocking operators spill to `TRIPLELIGHT_SCRATCH_DIR`, else the system temporary directory, instead
    /// of failing when their input does not fit (#111). The servers use this one; embedded callers opt in with
    /// `with_scratch_dir`.
    pub fn spilling(limit_bytes: u64) -> Self { Self::new(limit_bytes).with_scratch_dir(Self::default_scratch_dir()) }
    /// Where `spilling` budgets write: `TRIPLELIGHT_SCRATCH_DIR`, else the system temporary directory.
    pub fn default_scratch_dir() -> std::path::PathBuf {
        std::env::var_os("TRIPLELIGHT_SCRATCH_DIR").map(std::path::PathBuf::from).unwrap_or_else(std::env::temp_dir)
    }
    /// Where a spilling operator may write its runs (none: it cannot spill).
    pub fn with_scratch_dir(mut self, dir: impl Into<std::path::PathBuf>) -> Self { self.scratch_dir = Some(dir.into()); self }
    /// Spills every blocking input of more than `rows` rows when a scratch directory is set, even if it would fit; the
    /// budget's limit still applies to everything else. For tests and measurements that compare the spilled path with
    /// the in-memory one on the same data.
    #[doc(hidden)]
    pub fn with_spill_rows(mut self, rows: usize) -> Self { self.spill_rows = Some(rows); self }
    /// Schedule only validated chains of unary identity projections.
    /// Does not enable spilling or accounting. Absent by default.
    #[doc(hidden)]
    #[must_use]
    pub fn with_projection_order(mut self, order: ProjectionOrder) -> Self {
        self.projection_order = Some(order);
        self
    }
    pub(crate) fn projection_order(&self) -> Option<ProjectionOrder> { self.projection_order }
    /// Experimental: in a spilled compatible-mapping join, index the smaller
    /// partition and stream the other input. Does not force or enable spilling.
    #[doc(hidden)]
    #[must_use]
    pub fn with_streaming_join_spill(mut self) -> Self {
        self.stream_join_spill.get_or_insert((false, false));
        self
    }
    /// Experimental streaming join with independently reusable reader and
    /// merge workspaces. Neither option changes the charged row capacities.
    #[doc(hidden)]
    #[must_use]
    pub fn with_streaming_join_scratch(mut self, reader: bool, merge: bool) -> Self {
        self.stream_join_spill = Some((reader, merge));
        self
    }
    pub(crate) fn streams_join_spill(&self) -> bool { self.stream_join_spill.is_some() }
    pub(crate) fn join_scratch(&self) -> (bool, bool) { self.stream_join_spill.unwrap_or_default() }
    /// Experimental: store temporary run records in the shortest common
    /// whole-byte width after rotating each term's tag to the low bits.
    #[doc(hidden)]
    #[must_use]
    pub fn with_packed_spills(mut self) -> Self { self.spill_encoding = record::Encoding::Tagged; self }
    /// As above, rotating the inline string length together with the tag.
    #[doc(hidden)]
    #[must_use]
    pub fn with_inline_packed_spills(mut self) -> Self { self.spill_encoding = record::Encoding::Inline; self }
    /// Experimental. For a streaming join with a packed run codec, retain
    /// the build file verbatim only if it fits the flat ID array's charge.
    /// This switch alone neither requests a spill nor changes its encoding.
    #[doc(hidden)]
    #[must_use]
    pub fn with_packed_join_index(mut self) -> Self { self.packed_join_index = true; self }
    pub(crate) fn try_packed_index(&self) -> bool { self.packed_join_index }
    /// Experimental. Charge tagged output moves in their actual sequence
    /// in a streaming spilled join. Other operators and direct-order
    /// output keep their original reservation policies.
    #[doc(hidden)]
    #[must_use]
    pub fn with_staged_spill_growth(mut self) -> Self {
        if self.spill_growth == SpillGrowth::Together { self.spill_growth = SpillGrowth::Staged; }
        self
    }
    /// Experimental. Choose the largest reachable capacity before the
    /// last opportunity to reserve it. Set `future_pairs` to also allow
    /// a larger step when the remaining file counts certify safety.
    /// Includes staged output accounting, without enabling spilling.
    #[doc(hidden)]
    #[must_use]
    pub fn with_certified_spill_growth(mut self, future_pairs: bool) -> Self {
        self.spill_growth = if future_pairs { SpillGrowth::Certified } else { SpillGrowth::Terminal };
        self
    }
    /// Experimental. Tighten future table bounds with the lengths of
    /// packed join runs. Select either a running residual (false) or
    /// an enumerative rank (true). Requires streaming and packed
    /// retention to be enabled independently.
    #[doc(hidden)]
    #[must_use]
    pub fn with_spill_length_growth(mut self, enumerative: bool) -> Self {
        self.spill_growth = if enumerative { SpillGrowth::LengthRank } else { SpillGrowth::LengthBits };
        self
    }
    /// Experimental. Before opening the last contributing partition,
    /// replace the two tagged header arrays only when doing so admits
    /// a longer result. Includes staged growth and residual lengths
    /// where supported. Does not enable spilling, streaming or a codec.
    #[doc(hidden)]
    #[must_use]
    pub fn with_contracting_spill_growth(mut self) -> Self {
        self.spill_growth = SpillGrowth::Contract;
        self
    }
    /// Experimental. Permit a smaller or larger tagged output at the
    /// final spill boundary. At most double the original capacity.
    /// Independently allow a safe intermediate capacity and credit for
    /// IDs whose output slots are still empty. Requires streaming.
    #[doc(hidden)]
    #[must_use]
    pub fn with_repacking_spill_growth(mut self, two_moves: bool, credit: bool) -> Self {
        self.spill_growth = SpillGrowth::Repack { two_moves, credit };
        self
    }
    /// Experimental streaming join. Before a feasible final replacement
    /// try the old slots if `weight` times the two file lengths is at
    /// most the new header bytes. Zero always tries. An overflow undoes
    /// the private suffix and replays both files once. Includes credited
    /// two-step replacement. Does not turn on spilling or streaming.
    #[doc(hidden)]
    #[must_use]
    pub fn with_tentative_spill_growth(mut self, weight: u8) -> Self {
        self.spill_growth = SpillGrowth::Tentative { weight };
        self
    }
    /// Experimental. Seek to the first missing probe record on a
    /// tentative restart. When `retain` is true keep the longest
    /// prefix that fits the same replacement path and header price.
    /// The build restarts at zero. Weight has the same meaning as
    /// in `with_tentative_spill_growth`. Requires streaming.
    #[doc(hidden)]
    #[must_use]
    pub fn with_checkpoint_spill_growth(mut self, weight: u8, retain: bool) -> Self {
        self.spill_growth = SpillGrowth::Checkpoint { weight, retain };
        self
    }
    /// Experimental. Retain the largest trial prefix within an extra
    /// allowance for header allocations, preserving completion after
    /// each installation. The allowance never raises the query memory
    /// limit or the reference price used by the trial entry gate.
    /// Requires a streaming spill. Zero recovers fixed-price retention.
    #[doc(hidden)]
    #[must_use]
    pub fn with_priced_checkpoint_spill_growth(mut self, weight: u8, extra_bytes: u16) -> Self {
        self.spill_growth = SpillGrowth::Priced { weight, extra: extra_bytes };
        self
    }
    /// Experimental. Choose the probe checkpoint during the trial.
    /// One skipped encoded probe byte is worth `value` new header
    /// bytes. Both prices are logical. Zero keeps the fixed-price
    /// prefix. Requires streaming and explicit spill configuration.
    #[doc(hidden)]
    #[must_use]
    pub fn with_observed_checkpoint_spill_growth(mut self, weight: u8, extra_bytes: u16, value: u8) -> Self {
        self.spill_growth = SpillGrowth::Observed { weight, extra: extra_bytes, value };
        self
    }
    pub(crate) fn spill_growth(&self) -> SpillGrowth { self.spill_growth }
    #[cfg(test)]
    pub(crate) fn test_spill_growth(mut self, policy: SpillGrowth) -> Self { self.spill_growth = policy; self }
    /// A workspace could not be represented by the allocator or byte ledger.
    /// Record one sentinel refusal even if the nominal budget is u64::MAX.
    pub(crate) fn oversized_workspace(&self) -> ! {
        if let Some(log) = &self.ledger { log.refuse(u64::MAX) }
        over_budget(OverBudget { requested: u64::MAX, available: self.available() })
    }
    /// Whether a blocking input of `rows` rows must spill whatever it needs (`with_spill_rows`, with a scratch directory).
    pub(crate) fn forces_spill(&self, rows: usize) -> bool { self.scratch_dir.is_some() && self.spill_rows.is_some_and(|n| rows > n) }
    /// Where a blocking input of `rows` rows whose working set needs `bytes` should spill, if it should: when the budget
    /// has a scratch directory and either the input is forced to spill or `bytes` do not fit what is free. The one spill
    /// decision every spilling operator asks.
    pub(crate) fn spill_dir_for(&self, rows: usize, bytes: u64) -> Option<&std::path::Path> {
        let dir = self.scratch_dir.as_deref()?;
        (self.forces_spill(rows) || bytes > self.available()).then_some(dir)
    }
    pub fn limit(&self) -> u64 { self.limit }
    pub fn used(&self) -> u64 { self.used.load(std::sync::atomic::Ordering::Relaxed) }
    pub fn available(&self) -> u64 { self.limit.saturating_sub(self.used()) }
    pub fn scratch_dir(&self) -> Option<&std::path::Path> { self.scratch_dir.as_deref() }
    /// Reserves `bytes`, released when the reservation drops. Safe from any thread.
    pub fn try_charge(&self, bytes: u64) -> Result<Reservation<'_>, OverBudget> {
        self.take(bytes)?;
        Ok(Reservation { budget: self, bytes })
    }
    fn proposed(&self, used: u64, requested: u64) -> Result<u64, OverBudget> {
        // Check the remaining space before adding. Saturating addition can
        // silently grant more than a u64::MAX limit and wrap on release.
        let available = self.limit - used;
        if requested > available {
            if let Some(log) = &self.ledger { log.refuse(requested) }
            return Err(OverBudget { requested, available })
        }
        Ok(used + requested)
    }

    pub(crate) fn check_fit(&self, bytes: u64) -> Result<(), OverBudget> {
        self.proposed(self.used(), bytes).map(|_| ())
    }

    fn take(&self, bytes: u64) -> Result<(), OverBudget> {
        use std::sync::atomic::Ordering::Relaxed;
        let mut cur = self.used.load(Relaxed);
        loop {
            let next = self.proposed(cur, bytes)?;
            match self.used.compare_exchange_weak(cur, next, Relaxed, Relaxed) {
                Ok(_) => {
                    if let Some(log) = &self.ledger { log.admit(bytes, next) }
                    return Ok(())
                }
                Err(c) => cur = c,
            }
        }
    }

    fn give_back(&self, bytes: u64) {
        self.used.fetch_sub(bytes, std::sync::atomic::Ordering::Relaxed);
        if let Some(log) = &self.ledger { log.release(bytes) }
    }
}

/// Bytes held against a `MemoryBudget`; released on drop (also when a stopped query unwinds).
#[derive(Debug)]
pub struct Reservation<'a> { budget: &'a MemoryBudget, bytes: u64 }

impl Reservation<'_> {
    pub fn bytes(&self) -> u64 { self.bytes }
    /// Grows the reservation to `total` bytes (a table that doubled); shrinking is free and never fails.
    pub fn try_resize(&mut self, total: u64) -> Result<(), OverBudget> {
        if total > self.bytes { self.budget.take(total - self.bytes)?; } else { self.budget.give_back(self.bytes - total); }
        self.bytes = total;
        Ok(())
    }
}

impl Drop for Reservation<'_> {
    fn drop(&mut self) { self.budget.give_back(self.bytes) }
}

/// The panic payload of a query whose charge did not fit (`Ctx::charge`), turned into `ResourceLimit`.
pub(crate) struct OverBudgetStop(pub(crate) OverBudget);

/// Unwinds the query with `ResourceLimit` (no panic hook output, as for `Interrupt`).
pub(crate) fn over_budget(e: OverBudget) -> ! { std::panic::resume_unwind(Box::new(OverBudgetStop(e))) }

/// The limits of one query, for APIs that take them together (`Database::query_with_limits`).
#[derive(Debug, Clone, Copy, Default)]
pub struct QueryLimits<'a> { pub interrupt: Option<&'a Interrupt>, pub memory: Option<&'a MemoryBudget> }
