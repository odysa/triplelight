//! One memory budget for the whole process (next-gen L3, `deliverables/nextgen/L3-buffer-manager.md`).
//!
//! Everything live at once is charged to one `MemoryManager`: caches (evictable), store-lifetime residents (block
//! directories, statistics), the update overlay, build/import work, and query operators and pipelines. A query can
//! never push the charged total past the limit: a reservation that does not fit first asks the evictable consumers
//! (caches) to give memory back, and only then fails with `NeedSpill`, which the operator handles where it stands
//! (spill, or shrink its batch). Nothing here ever blocks; waiting happens only at query admission, outside this type.
//!
//! Accounting is per pool and per query, never per row: callers reserve per morsel batch or per pipeline.
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, Weak};

/// What a reservation is for. Reported separately in `/stats` and EXPLAIN ANALYZE.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Pool {
    /// Block and dictionary caches: evictable, registered as `Evictable`.
    Cache,
    /// Directories and statistics: charged at store open, held for the store's life.
    Resident,
    /// The update delta (L4); crossing its share triggers compaction.
    Overlay,
    /// Bulk load, import and compaction (L7/L8/L4b).
    Build,
    /// Operator state: hash tables, sort buffers, aggregate state.
    Operator,
    /// Batches in flight in one pipeline, and its prefetch buffers (L3b).
    Pipeline,
    /// Result buffers being written to the client.
    Output,
}

const POOLS: [Pool; 7] = [Pool::Cache, Pool::Resident, Pool::Overlay, Pool::Build, Pool::Operator, Pool::Pipeline, Pool::Output];
fn slot(p: Pool) -> usize { POOLS.iter().position(|&q| q == p).unwrap() }

/// How the pools share the process budget. One binary runs every arm of the lifecycle ablation (#92); the arm is the
/// `TRIPLELIGHT_MEMORY_POLICY` setting, read once by `Policy::from_env`. Only `Full` is the shipped policy.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Policy {
    /// Pools lend and recall: the dictionary uses cache budget its base's index files leave unclaimed and repays it
    /// when they need it, and a reservation that finds no free bytes takes cache blocks back, down to the cache floor.
    Full,
    /// A static split: the caches hold at most the cache budget, every other pool shares the rest of the limit, and
    /// nothing is lent or recalled between them.
    Fixed,
    /// As `Full`, except the dictionary never borrows past its share, so the index files never recall from it.
    DictRecallOff,
    /// As `Full`, except the index files' block caches never give bytes back to another pool: a reservation that
    /// does not fit in what is free and what the dictionary can give spills instead.
    IndexRecallOff,
}
impl Policy {
    /// `TRIPLELIGHT_MEMORY_POLICY`: unset, `full`, `fixed`, `dict-recall-off` or `index-recall-off`. Any other value
    /// panics, so an arm never runs under the wrong policy (a server checks `try_from_env` first and exits cleanly).
    pub fn from_env() -> Policy {
        static POLICY: std::sync::OnceLock<Policy> = std::sync::OnceLock::new();
        *POLICY.get_or_init(|| Policy::try_from_env().unwrap_or_else(|why| panic!("{why}")))
    }
    /// The setting, or why it is not one.
    pub fn try_from_env() -> Result<Policy, String> {
        let value = std::env::var("TRIPLELIGHT_MEMORY_POLICY").ok();
        Policy::parse(value.as_deref()).map_err(|bad| {
            format!("TRIPLELIGHT_MEMORY_POLICY must be full, fixed, dict-recall-off or index-recall-off, not {bad:?}")
        })
    }
    fn parse(value: Option<&str>) -> Result<Policy, String> {
        match value {
            None | Some("full") => Ok(Policy::Full),
            Some("fixed") => Ok(Policy::Fixed),
            Some("dict-recall-off") => Ok(Policy::DictRecallOff),
            Some("index-recall-off") => Ok(Policy::IndexRecallOff),
            Some(other) => Err(other.to_string()),
        }
    }
    /// The setting's name, for startup logs and receipts.
    pub fn name(self) -> &'static str {
        match self {
            Policy::Full => "full",
            Policy::Fixed => "fixed",
            Policy::DictRecallOff => "dict-recall-off",
            Policy::IndexRecallOff => "index-recall-off",
        }
    }
    /// Whether the dictionary may borrow cache budget its index files leave unclaimed.
    pub fn dictionary_borrows(self) -> bool { matches!(self, Policy::Full | Policy::IndexRecallOff) }
    /// Whether a reservation may take the index files' cache blocks back.
    pub fn index_recalled(self) -> bool { matches!(self, Policy::Full | Policy::DictRecallOff) }
}

/// Returned when a reservation cannot be granted even after the caches gave back what they could.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NeedSpill { pub requested: usize, pub available: usize }

/// `MemoryManager::read_headroom`: reading threads' buffers held inside the limit for the life of the bases sharing
/// it, so a block read the cap refuses otherwise (cache full of pinned or floor bytes) is read within it.
#[derive(Debug)]
pub struct ReadHeadroom {
    slots: usize,
    /// Each thread's slot per class of read (index, dictionary), payload only.
    class_bytes: [usize; 2],
    /// Each thread's decompression context, beside its slots.
    context: usize,
    uses: AtomicUsize,
    use_bytes: AtomicUsize,
    /// Slots of each class in use now, never more than `slots` (the count fixed at open): a thread beyond it (a read
    /// pool grown after open) is refused a slot rather than reading past what was reserved.
    active: [AtomicUsize; 2],
    _hold: Reservation,
}
impl ReadHeadroom {
    /// The reading threads this headroom was reserved for (fixed at open).
    pub fn slots(&self) -> usize { self.slots }
    /// Takes one slot of `class` if fewer than `slots` are in use; `false` when every reserved slot is.
    pub fn acquire(&self, class: usize) -> bool {
        self.active[class].fetch_update(Ordering::AcqRel, Ordering::Acquire, |n| (n < self.slots).then_some(n + 1)).is_ok()
    }
    /// Returns a slot `acquire` took.
    pub fn release(&self, class: usize) { self.active[class].fetch_sub(1, Ordering::AcqRel); }
    /// The bytes held for it: every thread's slots and context.
    pub fn bytes(&self) -> usize { self.slots * self.per_thread() }
    /// One thread's share: a slot per class and its decompression context.
    pub fn per_thread(&self) -> usize { self.class_bytes[0] + self.class_bytes[1] + self.context }
    /// One thread's slot payload for read class `class` (0 index, 1 dictionary).
    pub fn class_bytes(&self, class: usize) -> usize { self.class_bytes[class] }
    /// One thread's decompression context allowance.
    pub fn context_bytes(&self) -> usize { self.context }
    /// Counts one read through the headroom of `bytes`.
    pub fn record(&self, bytes: usize) {
        self.uses.fetch_add(1, Ordering::Relaxed);
        self.use_bytes.fetch_add(bytes, Ordering::Relaxed);
    }
    /// Reads through the headroom so far, and their bytes.
    pub fn uses(&self) -> (usize, usize) { (self.uses.load(Ordering::Relaxed), self.use_bytes.load(Ordering::Relaxed)) }
}

/// A consumer that can give memory back under pressure (the caches). `release` frees at least as much as it can up to
/// `target` bytes and returns what it freed; it must not call back into the manager while holding its own locks in a
/// way that could reserve.
pub trait Evictable: Send + Sync {
    fn release(&self, target_bytes: usize) -> usize;
    fn held(&self) -> usize;
}

pub struct MemoryManager {
    limit: usize,
    /// Eviction never takes the caches below this, so a large query cannot evict every block (default limit / 10).
    cache_floor: usize,
    /// Every pool's bytes, caches included: the one counter all admission claims against, by compare-and-swap, so a
    /// cache insert and a reservation can never both take the same free bytes (#187).
    total: AtomicUsize,
    used: [AtomicUsize; 7],
    evictable: Mutex<Vec<Weak<dyn Evictable>>>,
    policy: Policy,
    /// Under `Policy::Fixed`, the caches' fixed share; every other pool together stays within `limit` less this.
    fixed_cache: Option<usize>,
    /// Resident bytes `hold_resident` counted past the limit (or the fixed share) because nothing could be evicted.
    forced: AtomicUsize,
    /// Charges that evicted cache bytes and were still refused (the caches freed less than `reclaimable` said: pinned
    /// blocks). Counted, so a gate run shows how often it happens.
    evicted_then_refused: AtomicUsize,
    /// What those evictions freed in all (0 when every one found only pinned or floor bytes).
    evicted_then_refused_bytes: AtomicUsize,
    /// The I/O headroom the open bases share (`read_headroom`), while any of them holds it.
    headroom: Mutex<Weak<ReadHeadroom>>,
}

/// Bytes held from one pool; released on drop. `Send`, so a worker can grow a reservation the query thread created.
#[derive(Debug)]
pub struct Reservation {
    mm: Arc<MemoryManager>,
    pool: Pool,
    bytes: usize,
}

impl MemoryManager {
    pub fn new(limit: usize) -> Arc<Self> { Self::with_policy(limit, Policy::Full, 0) }
    /// A budget of `limit` bytes run under `policy`; `cache_bytes` is the caches' share that `Policy::Fixed` fixes.
    pub fn with_policy(limit: usize, policy: Policy, cache_bytes: usize) -> Arc<Self> {
        Arc::new(MemoryManager {
            limit, cache_floor: limit / 10, total: AtomicUsize::new(0), used: Default::default(), evictable: Mutex::new(Vec::new()),
            policy, fixed_cache: (policy == Policy::Fixed).then(|| cache_bytes.min(limit)), forced: AtomicUsize::new(0), evicted_then_refused: AtomicUsize::new(0), evicted_then_refused_bytes: AtomicUsize::new(0), headroom: Mutex::new(Weak::new()),
        })
    }
    pub fn policy(&self) -> Policy { self.policy }
    /// The caches' fixed share under `Policy::Fixed`.
    pub fn fixed_cache(&self) -> Option<usize> { self.fixed_cache }
    /// Resident bytes held past the limit (under `Policy::Fixed`, past the other pools' share) so far, by
    /// `hold_resident`: a receipt shows when the split was forced.
    pub fn forced_resident(&self) -> usize { self.forced.load(Ordering::Acquire) }
    /// Charges refused after evicting (see the field), so far.
    pub fn evicted_then_refused(&self) -> (usize, usize) {
        (self.evicted_then_refused.load(Ordering::Relaxed), self.evicted_then_refused_bytes.load(Ordering::Relaxed))
    }
    pub fn limit(&self) -> usize { self.limit }
    pub fn used(&self, pool: Pool) -> usize { self.used[slot(pool)].load(Ordering::Acquire) }
    pub fn total(&self) -> usize { self.total.load(Ordering::Acquire) }

    /// Takes `bytes` from the shared total if it stays within the limit; the only way any pool gains bytes.
    fn claim(&self, pool: Pool, bytes: usize) -> bool {
        let mut cur = self.total.load(Ordering::Acquire);
        loop {
            let Some(next) = cur.checked_add(bytes).filter(|&n| n <= self.limit) else { return false };
            if self.over_fixed_share(pool, bytes, next) { return false }
            match self.total.compare_exchange_weak(cur, next, Ordering::AcqRel, Ordering::Acquire) {
                Ok(_) => { self.used[slot(pool)].fetch_add(bytes, Ordering::AcqRel); return true }
                Err(seen) => cur = seen,
            }
        }
    }
    /// Whether claiming `bytes` for `pool`, for a total of `next`, would pass that side's fixed share (`Policy::Fixed`):
    /// the caches' share, or the rest of the limit for every other pool. The caches' bytes are read beside the total,
    /// not with it; the caches also stay within their own budgets.
    fn over_fixed_share(&self, pool: Pool, bytes: usize, next: usize) -> bool {
        let Some(cache) = self.fixed_cache else { return false };
        let cached = self.used(Pool::Cache);
        if pool == Pool::Cache { cached + bytes > cache } else { next.saturating_sub(cached) > self.limit - cache }
    }
    fn release(&self, pool: Pool, bytes: usize) {
        let pool_before = self.used[slot(pool)].fetch_sub(bytes, Ordering::AcqRel);
        let total_before = self.total.fetch_sub(bytes, Ordering::AcqRel);
        // Releasing more than was charged would wrap the totals (every later charge then overflows or is refused).
        debug_assert!(pool_before >= bytes && total_before >= bytes, "{pool:?}: released {bytes} of {pool_before} charged ({total_before} in all)");
    }

    /// Registers a cache. Caches charge their own bytes to `Pool::Cache` through `charge_cache`/`uncharge_cache`.
    pub fn register(&self, e: &Arc<dyn Evictable>) { self.evictable.lock().unwrap().push(Arc::downgrade(e)); }

    /// Reserves `bytes` from `pool`, evicting cache memory if needed. Never blocks.
    pub fn reserve(self: &Arc<Self>, pool: Pool, bytes: usize) -> Result<Reservation, NeedSpill> {
        self.charge(pool, bytes)?;
        Ok(Reservation { mm: Arc::clone(self), pool, bytes })
    }

    /// Holds memory a store cannot open without (index and dictionary directories) in `Pool::Resident`, for as long
    /// as the returned guard lives. Always succeeds: the caches give back what they can, and the rest is counted even
    /// over the limit, so `free()` and `cache_room()` shrink by exactly these bytes and the caches fit around them.
    pub fn hold_resident(self: &Arc<Self>, bytes: usize) -> Reservation {
        if !self.claim(Pool::Resident, bytes) {
            self.evict(self.total().saturating_add(bytes).saturating_sub(self.limit));
            self.used[slot(Pool::Resident)].fetch_add(bytes, Ordering::AcqRel);
            let total = self.total.fetch_add(bytes, Ordering::AcqRel) + bytes;
            // Past the limit, or under `Policy::Fixed` past the other pools' share.
            let over = match self.fixed_cache {
                Some(cache) => total.saturating_sub(self.used(Pool::Cache)).saturating_sub(self.limit - cache),
                None => total.saturating_sub(self.limit),
            };
            self.forced.fetch_add(over.min(bytes), Ordering::AcqRel);
        }
        Reservation { mm: Arc::clone(self), pool: Pool::Resident, bytes }
    }

    /// The I/O headroom for reads the cap refuses otherwise: `slots` buffers of `slot_bytes`, one per thread that can
    /// read, charged inside the limit (`Pool::Pipeline`) when the first base opens, before its directories, caches or
    /// any operator, and shared by every later base on this manager (a larger request replaces it for later opens).
    /// A thread holds at most one block read through it at a time (such a block is never cached or kept by a
    /// cursor), so the headroom is never passed and nobody waits for it. Refused when the limit cannot hold it.
    pub fn read_headroom(self: &Arc<Self>, slots: usize, class_bytes: [usize; 2], context: usize) -> Result<Arc<ReadHeadroom>, NeedSpill> {
        // Nothing that can panic runs under the registry lock: it is taken to look, released for the reservation,
        // and taken again to record the new headroom (two opens racing both charge theirs, each released with its
        // bases).
        if let Some(h) = self.headroom.lock().unwrap().upgrade()
            && h.slots >= slots && h.class_bytes[0] >= class_bytes[0] && h.class_bytes[1] >= class_bytes[1] && h.context >= context
        {
            return Ok(h);
        }
        let per_thread = class_bytes[0] + class_bytes[1] + context;
        let hold = self.reserve(Pool::Pipeline, slots * per_thread)?;
        eprintln!("memory: I/O headroom {} bytes ({slots} reading threads x (index {} + dictionary {} + zstd context {context})), inside the limit of {}",
            slots * per_thread, class_bytes[0], class_bytes[1], self.limit);
        let h = Arc::new(ReadHeadroom {
            slots, class_bytes, context, uses: AtomicUsize::new(0), use_bytes: AtomicUsize::new(0),
            active: [AtomicUsize::new(0), AtomicUsize::new(0)], _hold: hold,
        });
        let mut current = self.headroom.lock().unwrap();
        *current = Arc::downgrade(&h);
        Ok(h)
    }

    /// Reserves `bytes` only if they are free now: never evicts a cache entry. For speculative work (L3b read-ahead)
    /// that should fall back to the demand path under pressure rather than displace blocks a scan may still use.
    pub fn try_reserve(self: &Arc<Self>, pool: Pool, bytes: usize) -> Option<Reservation> {
        debug_assert!(pool != Pool::Cache, "caches use charge_cache");
        self.claim(pool, bytes).then(|| Reservation { mm: Arc::clone(self), pool, bytes })
    }

    /// Caches account for their own entries (they are freed by eviction, not by a guard). Fails if the bytes are not
    /// free: the cache then evicts within itself (`cache_room` says how much it may hold).
    pub fn charge_cache(&self, bytes: usize) -> Result<(), NeedSpill> {
        if self.claim(Pool::Cache, bytes) { return Ok(()) }
        Err(NeedSpill { requested: bytes, available: self.limit.saturating_sub(self.total()) })
    }
    pub fn uncharge_cache(&self, bytes: usize) { self.release(Pool::Cache, bytes) }
    /// Records cache bytes already admitted by a cache's own budget check (`free() >= need` just before). Such a
    /// cache allows a bounded overshoot of one block per concurrent miss, so this adds without the cap; every other
    /// claimant still goes through `claim`, which counts these bytes.
    pub fn charge_cache_admitted(&self, bytes: usize) {
        self.used[slot(Pool::Cache)].fetch_add(bytes, Ordering::AcqRel);
        self.total.fetch_add(bytes, Ordering::AcqRel);
    }
    /// Bytes not charged to any pool now.
    pub fn free(&self) -> usize { self.limit.saturating_sub(self.total()) }

    /// How many bytes the caches may hold right now: what they hold plus what is free.
    pub fn cache_room(&self) -> usize {
        let room = self.limit.saturating_sub(self.total()) + self.used(Pool::Cache);
        self.fixed_cache.map_or(room, |cache| room.min(cache))
    }

    fn charge(&self, pool: Pool, bytes: usize) -> Result<(), NeedSpill> {
        debug_assert!(pool != Pool::Cache, "caches use charge_cache");
        if self.claim(pool, bytes) { return Ok(()) }
        // Not free: ask the caches for the shortfall, then claim again (another claimant may have taken the room). A
        // shortfall the caches cannot cover is refused before anything is evicted: evicting warm blocks for a request
        // that fails anyway only makes the next query read them again.
        let shortfall = self.total().saturating_add(bytes).saturating_sub(self.limit);
        if shortfall > self.reclaimable() {
            // What could be granted: the limit plus what the caches could give back, less what is counted now (which
            // may already pass the limit, by forced resident bytes).
            return Err(NeedSpill { requested: bytes, available: self.limit.saturating_add(self.reclaimable()).saturating_sub(self.total()) });
        }
        let freed = self.evict(shortfall);
        if self.claim(pool, bytes) { return Ok(()) }
        self.evicted_then_refused.fetch_add(1, Ordering::Relaxed);
        self.evicted_then_refused_bytes.fetch_add(freed, Ordering::Relaxed);
        Err(NeedSpill { requested: bytes, available: self.limit.saturating_sub(self.total()) })
    }

    /// For a cache that made what room it could within its own entries and still cannot fit `need` more bytes in the
    /// limit: asks every registered cache (other bases' included, each skipping what a reader pins) for the shortfall,
    /// but only when they can cover all of it above the floor, so nothing is evicted for a block that would not fit
    /// anyway. Returns whether `need` fits now; when it does not, the caller must not admit the block.
    pub fn make_cache_room(&self, need: usize) -> bool {
        let shortfall = self.total().saturating_add(need).saturating_sub(self.limit);
        if shortfall == 0 { return true }
        if shortfall > self.reclaimable() { return false }
        let freed = self.evict(shortfall);
        let fits = self.total() + need <= self.limit;
        if !fits {
            self.evicted_then_refused.fetch_add(1, Ordering::Relaxed);
            self.evicted_then_refused_bytes.fetch_add(freed, Ordering::Relaxed);
        }
        fits
    }

    /// What `evict` could free now: the caches' bytes above the floor (only the registered caches' under
    /// `Policy::IndexRecallOff`), nothing under a fixed cache.
    fn reclaimable(&self) -> usize {
        if self.fixed_cache.is_some() { return 0 }
        let above_floor = self.used(Pool::Cache).saturating_sub(self.cache_floor);
        if self.policy == Policy::IndexRecallOff { above_floor.min(self.recallable()) } else { above_floor }
    }
    /// What the registered caches hold: all a reservation can take back from them, before the floor.
    fn recallable(&self) -> usize {
        self.evictable.lock().unwrap().iter().filter_map(Weak::upgrade).map(|c| c.held()).sum()
    }
    /// Asks the caches to give back up to `target` bytes, never below the cache floor. Returns what they freed. Under
    /// `Policy::Fixed` the caches give nothing back.
    fn evict(&self, target: usize) -> usize {
        if self.fixed_cache.is_some() { return 0 }
        let above_floor = self.used(Pool::Cache).saturating_sub(self.cache_floor);
        let mut want = target.min(above_floor);
        let mut freed = 0;
        let caches: Vec<Arc<dyn Evictable>> = {
            let mut list = self.evictable.lock().unwrap();
            list.retain(|w| w.strong_count() > 0);
            list.iter().filter_map(Weak::upgrade).collect()
        };
        for c in caches {
            if want == 0 { break }
            let f = c.release(want);
            freed += f;
            want = want.saturating_sub(f);
        }
        freed
    }
}

impl std::fmt::Debug for MemoryManager {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("MemoryManager").field("limit", &self.limit).field("total", &self.total()).finish()
    }
}

impl Reservation {
    pub fn bytes(&self) -> usize { self.bytes }
    pub fn pool(&self) -> Pool { self.pool }
    /// How many more bytes `try_grow` could get now: what is free, plus what the caches hold above their floor.
    pub fn grow_room(&self) -> usize {
        let mm = &self.mm;
        let above_floor = mm.used(Pool::Cache).saturating_sub(mm.cache_floor);
        match (mm.fixed_cache, mm.policy) {
            (Some(cache), _) => mm.free().min((mm.limit - cache).saturating_sub(mm.total().saturating_sub(mm.used(Pool::Cache)))),
            // Only the registered caches give bytes back: the index files' are not among them under this policy.
            (None, Policy::IndexRecallOff) => mm.free() + above_floor.min(mm.recallable()),
            (None, _) => mm.free() + above_floor,
        }
    }
    /// Grows the reservation by `more`; never blocks. On `NeedSpill` the reservation is unchanged.
    pub fn try_grow(&mut self, more: usize) -> Result<(), NeedSpill> {
        self.mm.charge(self.pool, more)?;
        self.bytes += more;
        Ok(())
    }
    /// Hands these bytes to the caches (`Pool::Cache`) without releasing them first, so no other claimant can take
    /// them in between: a miss's read buffer whose block a cache then keeps. Refused (the reservation comes back
    /// unchanged) when it would pass the caches' fixed share under `Policy::Fixed`.
    pub fn into_cache(mut self) -> Result<usize, Reservation> {
        if let Some(cache) = self.mm.fixed_cache && self.mm.used(Pool::Cache) + self.bytes > cache { return Err(self) }
        let bytes = std::mem::take(&mut self.bytes);
        self.mm.used[slot(self.pool)].fetch_sub(bytes, Ordering::AcqRel);
        self.mm.used[slot(Pool::Cache)].fetch_add(bytes, Ordering::AcqRel);
        Ok(bytes)
    }
    /// Gives back `less` bytes (for example after an operator spilled a partition).
    pub fn shrink(&mut self, less: usize) {
        let less = less.min(self.bytes);
        self.mm.release(self.pool, less);
        self.bytes -= less;
    }
}

impl Drop for Reservation {
    fn drop(&mut self) { self.mm.release(self.pool, self.bytes) }
}

/// Planner statistics persisted in a base (an `RDFSNAP8` stats file) and their bytes, held in the base's memory budget
/// (`Pool::Resident`) for as long as this value lives. The base reads the payload under `cap` (limit/8 of its budget);
/// the loader decodes it, calls `hold_decoded` with the decoded statistics' heap bytes, and keeps this value beside
/// them. Defined here so it can cross the `Snapshot` trait with its hold.
#[derive(Debug)]
pub struct PersistedStats {
    payload: Vec<u8>,
    /// The payload's bytes, then (after `hold_decoded`) up to the decoded statistics' bytes.
    hold: Reservation,
    /// Decoded bytes beyond the payload's; `hold_resident`, because a grow could fail on a full budget.
    extra: Option<Reservation>,
    /// The cap the payload was read under; the decoded statistics must fit it too.
    cap: u64,
}
impl PersistedStats {
    /// `payload` read under `cap`, with `hold` holding its bytes in `Pool::Resident`.
    pub fn new(payload: Vec<u8>, hold: Reservation, cap: u64) -> Self {
        debug_assert_eq!(hold.pool(), Pool::Resident);
        PersistedStats { payload, hold, extra: None, cap }
    }
    /// The stats file's payload, as read from the base.
    pub fn payload(&self) -> &[u8] { &self.payload }
    /// Bytes held in the budget for these statistics now.
    pub fn held(&self) -> usize { self.hold.bytes() + self.extra.as_ref().map_or(0, Reservation::bytes) }
    /// Reserve the peak decode footprint while retaining the encoded payload. The reservation always covers that
    /// payload; a refusal leaves both payload and charge unchanged.
    #[must_use]
    pub fn hold_for_decode(&mut self, bytes: usize) -> bool {
        bytes >= self.payload.len() && self.resize_hold(bytes)
    }
    /// Hold exactly the decoded statistics' `heap_bytes` and discard the encoded payload. Returns false, changing
    /// nothing, when they pass the cap the payload was read under: the loader then drops the decoded statistics and
    /// this value (releasing every hold), logs once and computes the statistics, as for an oversized file.
    #[must_use]
    pub fn hold_decoded(&mut self, heap_bytes: usize) -> bool {
        if heap_bytes as u64 > self.cap { return false }
        self.payload = Vec::new();
        self.resize_hold(heap_bytes)
    }
    fn resize_hold(&mut self, heap_bytes: usize) -> bool {
        if heap_bytes as u64 > self.cap { return false }
        self.extra = None;
        let held = self.hold.bytes();
        if heap_bytes > held {
            self.extra = Some(self.hold.mm.hold_resident(heap_bytes - held));
        } else {
            self.hold.shrink(held - heap_bytes);
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    struct FakeCache { mm: Arc<MemoryManager>, held: AtomicUsize }
    impl Evictable for FakeCache {
        fn release(&self, target: usize) -> usize {
            let h = self.held.load(Ordering::Acquire);
            let f = target.min(h);
            self.held.fetch_sub(f, Ordering::AcqRel);
            self.mm.uncharge_cache(f);
            f
        }
        fn held(&self) -> usize { self.held.load(Ordering::Acquire) }
    }

    #[test]
    fn reservations_never_exceed_the_limit() {
        let mm = MemoryManager::new(1000);
        let a = mm.reserve(Pool::Operator, 600).unwrap();
        assert!(mm.reserve(Pool::Operator, 500).is_err());
        let mut b = mm.reserve(Pool::Pipeline, 400).unwrap();
        assert_eq!(mm.total(), 1000);
        assert!(b.try_grow(1).is_err());
        assert_eq!(b.bytes(), 400, "a failed grow leaves the reservation unchanged");
        drop(a);
        b.try_grow(500).unwrap();
        assert_eq!(mm.total(), 900);
        b.shrink(900);
        assert_eq!(mm.total(), 0);
    }

    #[test]
    fn operators_evict_caches_down_to_the_floor_then_spill() {
        let mm = MemoryManager::new(1000);
        let cache = Arc::new(FakeCache { mm: Arc::clone(&mm), held: AtomicUsize::new(0) });
        mm.charge_cache(800).unwrap();
        cache.held.store(800, Ordering::Release);
        let e: Arc<dyn Evictable> = cache.clone();
        mm.register(&e);
        // 500 bytes need 300 back from the cache.
        let r = mm.reserve(Pool::Operator, 500).unwrap();
        assert_eq!(cache.held(), 500);
        assert_eq!(mm.total(), 1000);
        // The floor (100) stops the cache from going lower, so 450 more cannot be granted: refused without evicting.
        let err = mm.reserve(Pool::Operator, 450).unwrap_err();
        assert_eq!((err.requested, err.available), (450, 400));
        assert_eq!(cache.held(), 500, "a request the caches cannot cover evicts nothing");
        // 400 is coverable: the cache gives back down to its floor.
        let r2 = mm.reserve(Pool::Operator, 400).unwrap();
        assert_eq!(cache.held(), 100);
        drop((r, r2));
    }

    #[test]
    fn try_reserve_never_evicts() {
        let mm = MemoryManager::new(1000);
        let cache = Arc::new(FakeCache { mm: Arc::clone(&mm), held: AtomicUsize::new(0) });
        mm.charge_cache(800).unwrap();
        cache.held.store(800, Ordering::Release);
        let e: Arc<dyn Evictable> = cache.clone();
        mm.register(&e);
        assert!(mm.try_reserve(Pool::Pipeline, 300).is_none(), "would need eviction: refused");
        assert_eq!(cache.held(), 800, "the cache was not touched");
        let r = mm.try_reserve(Pool::Pipeline, 200).expect("fits in free budget");
        assert_eq!(mm.total(), 1000);
        drop(r);
        assert_eq!(mm.total(), 800);
    }

    #[test]
    fn caches_and_reservations_never_share_free_bytes() {
        // Racing cache inserts and read-ahead reservations against one cap (#187): the total never passes it.
        let mm = MemoryManager::new(100);
        let peak = Arc::new(AtomicUsize::new(0));
        let workers: Vec<_> = (0..8).map(|t| {
            let (mm, peak) = (Arc::clone(&mm), Arc::clone(&peak));
            std::thread::spawn(move || {
                let mut held = Vec::new();
                for i in 0..20_000 {
                    if t % 2 == 0 {
                        if mm.charge_cache(7).is_ok() {
                            peak.fetch_max(mm.total(), Ordering::AcqRel);
                            mm.uncharge_cache(7)
                        }
                    } else if let Some(r) = mm.try_reserve(Pool::Pipeline, 13) {
                        held.push(r);
                        if held.len() > 3 || i % 7 == 0 { held.clear() }
                    }
                    peak.fetch_max(mm.total(), Ordering::AcqRel);
                }
            })
        }).collect();
        for w in workers { w.join().unwrap() }
        assert!(peak.load(Ordering::Acquire) <= 100, "peak {}", peak.load(Ordering::Acquire));
        assert_eq!(mm.total(), 0);
        assert_eq!(mm.used(Pool::Cache) + mm.used(Pool::Pipeline), 0);
    }

    #[test]
    fn cache_room_respects_other_pools_and_the_floor() {
        let mm = MemoryManager::new(1000);
        let _r = mm.reserve(Pool::Resident, 950).unwrap();
        assert_eq!(mm.cache_room(), 50, "what the other pools leave");
        assert!(mm.charge_cache(50).is_ok());
        assert!(mm.charge_cache(1).is_err(), "the cap holds for caches too");
    }

    #[test]
    fn policy_settings_parse_and_unknown_ones_are_refused() {
        assert_eq!(Policy::parse(None), Ok(Policy::Full));
        for p in [Policy::Full, Policy::Fixed, Policy::DictRecallOff, Policy::IndexRecallOff] {
            assert_eq!(Policy::parse(Some(p.name())), Ok(p));
        }
        assert!(Policy::parse(Some("fixed-split")).is_err());
        assert!(Policy::parse(Some("")).is_err());
    }

    #[test]
    fn a_fixed_split_neither_lends_nor_recalls() {
        let mm = MemoryManager::with_policy(1000, Policy::Fixed, 400);
        let cache = Arc::new(FakeCache { mm: Arc::clone(&mm), held: AtomicUsize::new(0) });
        mm.charge_cache(300).unwrap();
        cache.held.store(300, Ordering::Release);
        let e: Arc<dyn Evictable> = cache.clone();
        mm.register(&e);
        // The other pools share 600 bytes, though 700 are free: the caches' unused 100 are not lent.
        let mut r = mm.reserve(Pool::Operator, 500).unwrap();
        assert_eq!(r.grow_room(), 100);
        r.try_grow(100).unwrap();
        assert_eq!(r.grow_room(), 0);
        assert_eq!(mm.reserve(Pool::Pipeline, 1).unwrap_err().requested, 1);
        assert!(mm.try_reserve(Pool::Output, 1).is_none());
        assert_eq!(cache.held(), 300, "nothing was recalled from the caches");
        // The caches may fill their share and no more, though the limit has room after the operator shrinks.
        r.shrink(200);
        assert_eq!(mm.cache_room(), 400);
        assert!(mm.charge_cache(100).is_ok());
        assert!(mm.charge_cache(1).is_err());
        assert_eq!(mm.total(), 800);
    }

    #[test]
    fn without_index_recall_grow_room_counts_only_what_can_be_taken_back() {
        let mm = MemoryManager::with_policy(1000, Policy::IndexRecallOff, 0);
        // 500 cache bytes no one can recall (index blocks, unregistered) and 300 a registered cache can give back.
        mm.charge_cache(500).unwrap();
        let cache = Arc::new(FakeCache { mm: Arc::clone(&mm), held: AtomicUsize::new(0) });
        mm.charge_cache(300).unwrap();
        cache.held.store(300, Ordering::Release);
        let e: Arc<dyn Evictable> = cache.clone();
        mm.register(&e);
        let mut r = mm.reserve(Pool::Operator, 100).unwrap();
        let room = r.grow_room();
        assert_eq!(room, 400, "the 100 free and the registered cache's 300, not the unregistered 500");
        r.try_grow(room).unwrap();
        assert!(r.try_grow(1).is_err(), "grow_room was all try_grow could get");
        assert_eq!((cache.held(), mm.used(Pool::Cache)), (0, 500));
    }

    #[test]
    fn resident_holds_past_the_limit_are_counted() {
        let mm = MemoryManager::with_policy(1000, Policy::Fixed, 400);
        let a = mm.hold_resident(700);
        assert_eq!(mm.forced_resident(), 100, "600 fit the other pools' share, 100 were forced past it");
        let b = mm.hold_resident(50);
        assert_eq!(mm.forced_resident(), 150);
        drop((a, b));
        let full = MemoryManager::new(1000);
        let c = full.hold_resident(1200);
        assert_eq!(full.forced_resident(), 200, "past the limit");
        drop(c);
    }

    #[test]
    fn resident_holds_always_succeed_and_shrink_the_cache() {
        let mm = MemoryManager::new(1000);
        let cache = Arc::new(FakeCache { mm: Arc::clone(&mm), held: AtomicUsize::new(0) });
        mm.charge_cache(800).unwrap();
        cache.held.store(800, Ordering::Release);
        let e: Arc<dyn Evictable> = cache.clone();
        mm.register(&e);
        // 400 resident bytes take 200 back from the cache.
        let dirs = mm.hold_resident(400);
        assert_eq!((cache.held(), mm.used(Pool::Resident), mm.total()), (600, 400, 1000));
        // Past what the cache can give (floor 100), the hold still succeeds and is counted over the limit.
        let more = mm.hold_resident(700);
        assert_eq!((cache.held(), mm.total()), (100, 1200));
        assert_eq!((mm.free(), mm.cache_room()), (0, 100), "nothing new is admitted while over");
        drop((dirs, more));
        assert_eq!((mm.used(Pool::Resident), mm.total()), (0, 100));
    }
}
