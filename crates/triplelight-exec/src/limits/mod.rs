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
    scratch_dir: Option<std::path::PathBuf>,
    spill_rows: Option<usize>,
    /// The process-wide claim (`in_process`): grown and shrunk with `used`.
    process: Option<std::sync::Mutex<triplelight_core::memory::Reservation>>,
    /// The process limit in bytes and the process budget itself (`in_process`), for the resident check
    /// (`with_resident_probe`), which asks the caches to give back what a refusal is short of.
    process_limit: u64,
    manager: Option<std::sync::Arc<triplelight_core::memory::MemoryManager>>,
    /// The process's resident anonymous bytes as the operating system counts them, and an optional way to hand freed
    /// pages back before a refusal (`with_resident_probe`).
    resident: Option<(fn() -> Option<u64>, Option<fn()>)>,
}

/// A charge of `requested` bytes did not fit: `available` were left.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OverBudget { pub requested: u64, pub available: u64 }

impl MemoryBudget {
    pub fn new(limit_bytes: u64) -> Self {
        MemoryBudget { limit: limit_bytes, used: Default::default(), scratch_dir: None, spill_rows: None, process: None, process_limit: 0, manager: None, resident: None }
    }
    /// Also charges every byte to `memory`'s `Pool::Operator` (L3): a charge fits only if this query's limit and the
    /// process budget (after the caches give back what they can) both have room.
    pub fn in_process(mut self, memory: &std::sync::Arc<triplelight_core::memory::MemoryManager>) -> Self {
        self.process = memory.try_reserve(triplelight_core::memory::Pool::Operator, 0).map(std::sync::Mutex::new);
        self.process_limit = memory.limit() as u64;
        self.manager = Some(std::sync::Arc::clone(memory));
        self
    }
    /// With `in_process`, every charge also checks `resident` (the process's resident anonymous bytes) against the process
    /// limit (#192 option b, opt-in). Reservations count live bytes only; an allocator that keeps freed pages resident is
    /// outside them, so a capped process can be killed while every budget still has room. A charge whose bytes would take
    /// the resident set past the limit is refused instead (spill, or `ResourceLimit` and HTTP 503). With `reclaim`, a
    /// charge that does not fit first has the caches give back the shortfall and asks the allocator to return the pages
    /// it kept, then reads the probe again, so only memory that is really in use refuses; that work falls on this path only.
    pub fn with_resident_probe(mut self, resident: fn() -> Option<u64>, reclaim: Option<fn()>) -> Self {
        self.resident = Some((resident, reclaim));
        self
    }
    /// Room under the process limit by the resident probe; `None` without one (or outside `in_process`).
    fn resident_room(&self) -> Option<u64> {
        if self.process.is_none() { return None }
        Some(self.process_limit.saturating_sub(self.resident?.0()?))
    }
    /// Whether `bytes` fit under the resident probe, after one reclaim if they did not at first. `Err` carries the room.
    fn fits_resident(&self, bytes: u64) -> Result<(), u64> {
        let Some(room) = self.resident_room() else { return Ok(()) };
        if bytes <= room { return Ok(()) }
        let cache = |m: &Option<std::sync::Arc<triplelight_core::memory::MemoryManager>>| {
            m.as_ref().map_or(0, |m| m.used(triplelight_core::memory::Pool::Cache))
        };
        let resident = || self.resident.and_then(|(probe, _)| probe()).unwrap_or(0);
        let before = resident();
        let Some((_, Some(reclaim))) = self.resident else {
            eprintln!("resident_refusal requested={bytes} resident={before} limit={} cache_pool={} retry=none", self.process_limit, cache(&self.manager));
            return Err(room)
        };
        let cache_before = cache(&self.manager);
        let evicted = self.manager.as_ref().map_or(0, |m| m.evict((bytes - room) as usize));
        reclaim();
        let after = self.resident_room();
        let refused = matches!(after, Some(r) if bytes > r);
        // One line per refusal-path charge (never on a charge that fits at once), so each refusal can be split into
        // cache that eviction freed and pages the allocator still kept (#192).
        eprintln!("resident_refusal requested={bytes} resident_before={before} resident_after={} limit={} cache_pool_before={cache_before} cache_pool_after={} evicted={evicted} refused={refused}",
            resident(), self.process_limit, cache(&self.manager));
        if refused { Err(after.unwrap_or(0)) } else { Ok(()) }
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
    /// What a charge can still take: this query's room, and with `in_process` no more than the process budget has free.
    pub fn available(&self) -> u64 {
        let own = self.limit.saturating_sub(self.used());
        match &self.process {
            Some(p) => own.min(p.lock().unwrap_or_else(|e| e.into_inner()).grow_room() as u64).min(self.resident_room().unwrap_or(u64::MAX)),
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
        let Some(process) = &self.process else { return Ok(()) };
        if let Err(room) = self.fits_resident(bytes) {
            self.used.fetch_sub(bytes, Relaxed);
            return Err(OverBudget { requested: bytes, available: room });
        }
        let grown = process.lock().unwrap_or_else(|e| e.into_inner()).try_grow(bytes as usize);
        grown.map_err(|need| {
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

    /// With a resident probe, a charge that fits every reservation is still refused when the process's resident bytes
    /// would pass the limit (memory an allocator kept after it was freed), and `available` reports that smaller room.
    #[test]
    fn a_resident_probe_refuses_what_the_reservations_would_allow() {
        let memory = MemoryManager::new(10_000);
        let budget = MemoryBudget::new(10_000).in_process(&memory).with_resident_probe(|| Some(9_000), None);
        assert_eq!(budget.available(), 1_000);
        assert!(budget.try_charge(1_000).is_ok());
        let refused = budget.try_charge(1_001).unwrap_err();
        assert_eq!((refused.requested, refused.available), (1_001, 1_000));
        assert_eq!(budget.used(), 0, "a refused charge leaves nothing held");
        let unprobed = MemoryBudget::new(10_000).with_resident_probe(|| Some(9_000), None);
        assert!(unprobed.try_charge(5_000).is_ok(), "the probe applies only to a budget drawn from the process budget");
    }

    /// A charge refused by the resident probe reclaims once and is granted when the probe then shows room.
    #[test]
    fn a_resident_refusal_reclaims_once_before_refusing() {
        use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
        static RESIDENT: AtomicU64 = AtomicU64::new(9_500);
        let memory = MemoryManager::new(10_000);
        let budget = MemoryBudget::new(10_000).in_process(&memory)
            .with_resident_probe(|| Some(RESIDENT.load(Relaxed)), Some(|| RESIDENT.store(4_000, Relaxed)));
        assert!(budget.try_charge(1_000).is_ok(), "the reclaim brought the resident set down to 4,000");
        assert!(budget.try_charge(7_000).is_err(), "still over after the reclaim: refused");
    }

    /// A query budget drawing on the process budget (L3): a charge fits only if both have room, and every byte it
    /// takes or gives back moves `Pool::Operator` with it.
    #[test]
    fn a_query_charge_needs_room_in_the_process_budget_too() {
        let memory = MemoryManager::new(1000);
        let budget = MemoryBudget::new(10_000).in_process(&memory);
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
}
