//! Per-query limits (#110): cancellation and deadlines (`Options::interrupt`) and a memory budget
//! (`Options::memory_budget`). Hitting either ends the query with its own error kind, never a partial answer.
use crate::QueryErrorKind;

pub(crate) mod spill;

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
    /// Cancelled by `cancel` or by the flag (`with_flag`); `stop_reason` is the one question callers ask.
    fn is_cancelled(&self) -> bool {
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

/// A byte budget for one query's working memory (#110). Operators charge it for the structures they build (BGP
/// intermediate rows, GROUP BY tables, sort keys, join tables, path pair lists) and release on drop; a charge that
/// would exceed the limit ends the query with `QueryErrorKind::ResourceLimit` instead of running the process out of
/// memory. What is bounded is each operator's working set while it runs together with what other operators hold, not
/// every allocation: estimates are per row (`Ctx::row_bytes`), not exact heap sizes. A spilling operator (#111) can ask
/// `available()` to size its runs and write them under `scratch_dir()`.
///
/// A budget can also draw on the process memory budget (L3, `in_process`): every charge then claims the same bytes from
/// its `Pool::Operator`, which first takes cache bytes back, so queries and caches share one limit, and a charge
/// neither can give fails here (spill or `ResourceLimit`) instead of running the process out of memory.
#[derive(Debug)]
pub struct MemoryBudget {
    limit: u64,
    used: std::sync::atomic::AtomicU64,
    /// The largest `used` ever reached (`peak`): what tests check against the limit.
    peak: std::sync::atomic::AtomicU64,
    scratch_dir: Option<std::path::PathBuf>,
    spill_rows: Option<usize>,
    /// The process-wide claim (`in_process`): grown and shrunk with `used`.
    process: Option<std::sync::Mutex<triplelight_core::memory::Reservation>>,
}

/// A charge of `requested` bytes did not fit: `available` were left.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OverBudget { pub requested: u64, pub available: u64 }

impl MemoryBudget {
    pub fn new(limit_bytes: u64) -> Self {
        MemoryBudget { limit: limit_bytes, used: Default::default(), peak: Default::default(), scratch_dir: None, spill_rows: None, process: None }
    }
    /// A budget of `limit_bytes` that also charges every byte to `memory`'s `Pool::Operator` (L3): a charge fits only if
    /// this query's limit and the process budget (after the caches give back what they can) both have room.
    pub fn in_process(limit_bytes: u64, memory: &std::sync::Arc<triplelight_core::memory::MemoryManager>) -> Self {
        let mut budget = Self::new(limit_bytes);
        budget.process = memory.try_reserve(triplelight_core::memory::Pool::Operator, 0).map(std::sync::Mutex::new);
        budget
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
    /// The most bytes ever held at once against this budget. Never above `limit`; for tests and measurements.
    #[doc(hidden)]
    pub fn peak(&self) -> u64 { self.peak.load(std::sync::atomic::Ordering::Relaxed) }
    /// What a charge can still take: this query's room, and with `in_process` no more than the process budget has free.
    pub fn available(&self) -> u64 {
        let own = self.limit.saturating_sub(self.used());
        match &self.process {
            Some(p) => own.min(p.lock().unwrap_or_else(|e| e.into_inner()).grow_room() as u64),
            None => own,
        }
    }
    pub fn scratch_dir(&self) -> Option<&std::path::Path> { self.scratch_dir.as_deref() }
    /// Reserves `bytes`, released when the reservation drops. Safe from any thread.
    pub fn try_charge(&self, bytes: u64) -> Result<Reservation<'_>, OverBudget> {
        self.take(bytes)?;
        Ok(Reservation { budget: self, bytes })
    }
    fn take(&self, bytes: u64) -> Result<(), OverBudget> {
        use std::sync::atomic::Ordering::Relaxed;
        let mut cur = self.used.load(Relaxed);
        loop {
            let next = cur.saturating_add(bytes);
            if next > self.limit { return Err(OverBudget { requested: bytes, available: self.limit.saturating_sub(cur) }) }
            match self.used.compare_exchange_weak(cur, next, Relaxed, Relaxed) { Ok(_) => break, Err(c) => cur = c }
        }
        let Some(process) = &self.process else {
            self.peak.fetch_max(cur.saturating_add(bytes), Relaxed);
            return Ok(());
        };
        let grown = process.lock().unwrap_or_else(|e| e.into_inner()).try_grow(bytes as usize);
        grown.map(|()| { self.peak.fetch_max(cur.saturating_add(bytes), Relaxed); }).map_err(|need| {
            self.used.fetch_sub(bytes, Relaxed);
            OverBudget { requested: bytes, available: need.available as u64 }
        })
    }
    fn give_back(&self, bytes: u64) {
        self.used.fetch_sub(bytes, std::sync::atomic::Ordering::Relaxed);
        if let Some(process) = &self.process { process.lock().unwrap_or_else(|e| e.into_inner()).shrink(bytes as usize) }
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

#[cfg(test)]
mod process_budget_tests {
    use super::MemoryBudget;
    use triplelight_core::memory::{MemoryManager, Pool};

    /// A query budget drawing on the process budget (L3): a charge fits only if both have room, and every byte it
    /// takes or gives back moves `Pool::Operator` with it.
    #[test]
    fn a_query_charge_needs_room_in_the_process_budget_too() {
        let memory = MemoryManager::new(1000);
        let budget = MemoryBudget::in_process(10_000, &memory);
        assert_eq!(budget.available(), 1000, "the process budget is the tighter limit");
        let mut held = budget.try_charge(600).unwrap();
        assert_eq!(memory.used(Pool::Operator), 600);
        let refused = budget.try_charge(600).unwrap_err();
        assert_eq!((refused.requested, budget.used()), (600, 600), "a refused charge takes nothing from either");
        held.try_resize(200).unwrap();
        assert_eq!(memory.used(Pool::Operator), 200);
        drop(held);
        assert_eq!((budget.used(), memory.total()), (0, 0));
    }

    /// A cache standing in for the block caches: holds `held` bytes charged to the cache pool and gives back what it is
    /// asked for, down to nothing.
    struct Cache { memory: std::sync::Arc<MemoryManager>, held: std::sync::atomic::AtomicUsize }
    impl triplelight_core::memory::Evictable for Cache {
        fn release(&self, target: usize) -> usize {
            let freed = target.min(self.held.load(std::sync::atomic::Ordering::Acquire));
            self.held.fetch_sub(freed, std::sync::atomic::Ordering::AcqRel);
            self.memory.uncharge_cache(freed);
            freed
        }
        fn held(&self) -> usize { self.held.load(std::sync::atomic::Ordering::Acquire) }
    }

    /// With the caches holding most of the process budget, a query charge that the free bytes cannot cover takes cache
    /// bytes back instead of going over the limit: queries and caches share the one cap.
    #[test]
    fn a_query_charge_takes_cache_bytes_back_rather_than_exceed_the_cap() {
        let memory = MemoryManager::new(1000);
        memory.charge_cache(800).unwrap();
        let cache: std::sync::Arc<dyn triplelight_core::memory::Evictable> =
            std::sync::Arc::new(Cache { memory: std::sync::Arc::clone(&memory), held: 800.into() });
        memory.register(&cache);
        let budget = MemoryBudget::in_process(10_000, &memory);
        let held = budget.try_charge(600).unwrap();
        assert_eq!(memory.used(Pool::Operator), 600);
        assert!(memory.total() <= 1000, "the cap holds: {}", memory.total());
        assert!(cache.held() <= 400, "the cache gave back what the query needed: {}", cache.held());
        drop(held);
    }

    /// A spilling budget drawing on the process budget spills when the process budget, not its own limit, is the one
    /// that cannot hold the input; on its own (`spilling`) the same input would stay in memory past the cap.
    #[test]
    fn a_pooled_budget_spills_when_the_process_budget_is_the_tighter_limit() {
        let memory = MemoryManager::new(1000);
        let dir = std::env::temp_dir();
        let pooled = MemoryBudget::in_process(10_000, &memory).with_scratch_dir(&dir);
        assert_eq!(pooled.spill_dir_for(10, 2000), Some(dir.as_path()));
        assert_eq!(pooled.spill_dir_for(10, 500), None, "what fits the process budget stays in memory");
        assert_eq!(MemoryBudget::spilling(10_000).spill_dir_for(10, 2000), None, "unpooled, only its own limit counts");
    }
}
