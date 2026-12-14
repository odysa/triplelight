//! Serving SOP and OPS from the orders a disk base keeps (task #73).
//!
//! A base may keep only SPO, PSO, POS and OSP. Every request on SOP or OPS is still answered with the same rows in
//! the same order, so the `Snapshot` contract (and the planner and executor) do not change:
//!
//! - With the first two key columns bound, SOP `[s,o,..]` is OSP `[o,s,..]` and OPS `[o,p,..]` is POS `[p,o,..]`:
//!   the third column is the same and already sorted, so scans, counts and seeks cost what they do on a kept order.
//! - OPS with only the object bound is, for that object, the POS ranges `[p, o]` in ascending `p`: they are read one
//!   predicate at a time (walking POS's first column), already in order, in O(1) memory. Each predicate costs one seek,
//!   so this is chosen only while the base's predicates times log(rows) stay below the object's rows; otherwise the
//!   object's group is regrouped as below. Both give the same rows.
//! - Otherwise the request is read from the kept order with the same first column (SPO for SOP, OSP for OPS),
//!   one first-column group at a time, and each group is sorted by the wanted key. Groups ascend by the shared first
//!   column, so the concatenation is sorted. Memory is one group; time is the rows read plus the group sorts. With
//!   no prefix this reads the whole table.
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::StorageError;

/// Coverage counters for the derived-order paths (pilot 2, task #98). Off unless `TRIPLELIGHT_TRACE_DERIVED` is set;
/// when off, each call costs one relaxed load. Logging only: no answer or plan depends on them.
pub mod trace {
    use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
    use std::sync::OnceLock;
    pub(crate) fn on() -> bool {
        static ON: OnceLock<bool> = OnceLock::new();
        *ON.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_DERIVED").is_some())
    }
    macro_rules! counters { ($($name:ident),*) => {
        $(pub(crate) static $name: AtomicU64 = AtomicU64::new(0);)*
        /// Counter values since the last `take`, then reset (one line per query in the server).
        pub fn take() -> String {
            let mut s = String::new();
            $( s.push_str(&format!("{}={} ", stringify!($name).to_lowercase(), $name.swap(0, Relaxed))); )*
            s.pop(); s
        }
    } }
    counters!(REMAP_CALLS, PREDICATE_MERGES, PREDICATE_PROBES, STREAMED_SEEKS, REGROUP_SCANS, REGROUP_ROWS, REGROUP_GROUPS, MAX_GROUP, MEMO_HITS, MEMO_MISSES, MEMO_ROWS, SORT_NS,
              REGROUP_SPILLS, SPILL_ROWS, PEAK_SPILL_BYTES, GROUP_HITS, GROUP_MISSES);
    pub(crate) fn add(c: &AtomicU64, n: u64) { if on() { c.fetch_add(n, Relaxed); } }
    pub(crate) fn max(c: &AtomicU64, n: u64) { if on() { c.fetch_max(n, Relaxed); } }
    pub fn enabled() -> bool { on() }
}

/// Which path served each derived-order request (W9), counted always: one relaxed add per path decision, never per
/// row. Process-wide, so a reading covers every request since the last `take`. A request holds an `InFlight` guard
/// for its whole run, and each reading reports the most requests in flight since the previous one: only a reading
/// with `inflight_peak=1` is one request's classes, and the W9 reducer rejects every other. Tests count per thread.
pub mod paths {
    use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
    macro_rules! classes { ($($name:ident = $i:expr),* ; $n:expr) => {
        $(pub(crate) const $name: usize = $i;)*
        const NAMES: [&str; $n] = [$(stringify!($name)),*];
    } }
    classes!(REMAP = 0, MERGE_SCAN = 1, MERGE_SEEK = 2, GROUP_HIT = 3, REGROUP_MEM = 4, REGROUP_STREAM = 5, SPILLED_GROUPS = 6,
             PEAK_SPILL_BYTES = 7, MEMO_HIT = 8, MEMO_BUILD = 9, STREAMED_SEEK = 10, POOL_BUFFERS = 11, POOL_WAITS = 12,
             POOL_EXHAUSTED = 13; 14);
    /// The classes, then requests in flight now and their peak since the last `take`.
    const SLOTS: usize = NAMES.len() + 2;
    const INFLIGHT: usize = NAMES.len();
    const PEAK: usize = NAMES.len() + 1;
    #[cfg(not(test))]
    static COUNTS: [AtomicU64; SLOTS] = [const { AtomicU64::new(0) }; SLOTS];
    #[cfg(test)]
    thread_local! { static COUNTS: [AtomicU64; SLOTS] = const { [const { AtomicU64::new(0) }; SLOTS] }; }
    fn with<R>(f: impl FnOnce(&[AtomicU64; SLOTS]) -> R) -> R {
        #[cfg(not(test))]
        { f(&COUNTS) }
        #[cfg(test)]
        { COUNTS.with(f) }
    }
    /// `TRIPLELIGHT_DERIVED_PATHS=off` turns the counters and the line off, for W9's overhead arm (`on` or unset
    /// keeps them). Tests always count.
    pub fn setting() -> Result<bool, String> {
        match std::env::var("TRIPLELIGHT_DERIVED_PATHS").as_deref() {
            Err(_) | Ok("on") => Ok(true),
            Ok("off") => Ok(false),
            Ok(other) => Err(format!("TRIPLELIGHT_DERIVED_PATHS is on or off, not {other:?}")),
        }
    }
    #[cfg(not(test))]
    fn on() -> bool {
        static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        *ON.get_or_init(|| setting().unwrap_or_else(|why| panic!("{why}")))
    }
    #[cfg(test)]
    fn on() -> bool { true }
    pub(crate) fn add(class: usize) { if on() { with(|c| c[class].fetch_add(1, Relaxed)); } }
    pub(crate) fn max(class: usize, n: u64) { if on() { with(|c| c[class].fetch_max(n, Relaxed)); } }
    /// Counts since the last `take`, and the most requests in flight in that time; then resets both (the peak to the
    /// requests in flight now). Take at a request's start to drop what came before it, and at its end for its line.
    /// `None` if no derived path ran in that time.
    pub fn take() -> Option<String> { reading(false) }
    /// `take` for a request's log line: `none inflight_peak=N` when no derived path ran, so a missing line is always
    /// lost data, never "none ran". `None` only when the classes are off.
    pub fn take_line() -> Option<String> { reading(true) }
    fn reading(always: bool) -> Option<String> {
        if !on() { return None }
        with(|c| {
            let peak = c[PEAK].swap(c[INFLIGHT].load(Relaxed), Relaxed);
            let counts: Vec<u64> = (0..NAMES.len()).map(|i| c[i].swap(0, Relaxed)).collect();
            if counts.iter().all(|&n| n == 0) { return always.then(|| format!("none inflight_peak={peak}")) }
            let mut line: Vec<String> = NAMES.iter().zip(&counts).map(|(name, n)| format!("{}={n}", name.to_lowercase())).collect();
            line.push(format!("inflight_peak={peak}"));
            Some(line.join(" "))
        })
    }
    /// One request in flight, from `enter` until dropped (on every exit path).
    pub struct InFlight(());
    pub fn enter() -> InFlight {
        if on() { with(|c| { let now = c[INFLIGHT].fetch_add(1, Relaxed) + 1; c[PEAK].fetch_max(now, Relaxed); }) }
        InFlight(())
    }
    impl Drop for InFlight {
        fn drop(&mut self) { if on() { with(|c| c[INFLIGHT].fetch_sub(1, Relaxed)); } }
    }
}

/// `TRIPLELIGHT_DERIVE_ORDERS`: orders a base serves through the derived paths even when it keeps them (`sop`, `ops`,
/// or `sop,ops`; unset or empty for none). A serving switch for W9's diagnostic arm, so it belongs in a run's metadata.
pub fn derived_by_setting() -> Result<Vec<Perm>, String> {
    let value = std::env::var("TRIPLELIGHT_DERIVE_ORDERS").unwrap_or_default();
    value.split(',').filter(|v| !v.is_empty()).map(|v| match v {
        "sop" => Ok(Perm::Sop),
        "ops" => Ok(Perm::Ops),
        other => Err(format!("TRIPLELIGHT_DERIVE_ORDERS lists sop and ops only, not {other:?}")),
    }).collect()
}
/// Whether the setting has `perm` derived; a bad setting panics (the server checks `derived_by_setting` at startup).
pub(super) fn derive_by_setting(perm: Perm) -> bool {
    static SETTING: std::sync::OnceLock<Vec<Perm>> = std::sync::OnceLock::new();
    SETTING.get_or_init(|| derived_by_setting().unwrap_or_else(|why| panic!("{why}"))).contains(&perm)
}

/// The orders a base serves directly. A base implements this; the free functions answer every order from it.
pub(super) trait KeptOrders {
    fn has(&self, perm: Perm) -> bool;
    fn scan_kept<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>;
    fn count_kept(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError>;
    fn seek_kept(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError>;
    /// The memo for one-column-prefix seeks on a derived order.
    fn seek_memo(&self) -> &SeekMemo;
    /// Where a large regroup spills (the store's directory).
    fn scratch_dir(&self) -> &std::path::Path;
    /// The process budget the derived paths charge: their sort buffers to `Pool::Operator`, their caches to
    /// `Pool::Cache`.
    fn memory(&self) -> &Arc<MemoryManager>;
    /// The spill buffers reserved for this base when the budget can grant no other.
    fn spill_pool(&self) -> &Arc<SpillPool>;
}
use crate::memory_manager::{MemoryManager, Pool, Reservation};
use std::sync::Arc;

/// The sorted distinct second-column values of the last group a one-column-prefix seek on a derived order read.
/// A leapfrog join seeks one group many times with rising targets, so without it each seek would rescan the group
/// (quadratic in the group size); with it, a group is read once and each seek is a binary search.
///
/// It also keeps the last few *regrouped* groups of one-column-prefix scans on a derived order (most recent last).
/// Repeated probes on one key, such as many requests on one class object through OPS, then sort the group once
/// instead of once per probe. Bounded in total rows by `spill_rows()` (the in-memory sort limit) and in entries.
///
/// Both are a cache in the process budget: their bytes are charged to `Pool::Cache`, and it is registered there, so
/// a reservation that finds no free bytes takes entries back. An entry a cursor is still reading (its `Arc` is
/// shared) is never taken or dropped, so its bytes stay charged while they live. An insert the budget refuses is
/// skipped, and the next request recomputes: the answer never depends on what is cached.
#[derive(Default)]
pub(super) struct SeekMemo {
    cache: Arc<MemoCache>,
    /// The base's distinct predicates and rows, counted once, for choosing the predicate merge (`merge_predicates`).
    shape: std::sync::OnceLock<(u64, u64)>,
    /// The last object the choice was made for, and the choice: a Leapfrog loop seeks one object many times.
    last_choice: std::sync::Mutex<Option<(TermId, bool)>>,
}
type MemoValues = (Perm, TermId, Arc<Vec<TermId>>, usize);
type MemoGroup = (Perm, TermId, Arc<Vec<[TermId; 3]>>, usize);
#[derive(Default)]
struct MemoCache {
    values: std::sync::Mutex<Option<MemoValues>>,
    groups: std::sync::Mutex<std::collections::VecDeque<MemoGroup>>,
    /// The budget the entries are charged to, set (and this cache registered there) by the first insert.
    memory: std::sync::OnceLock<Arc<MemoryManager>>,
    held: std::sync::atomic::AtomicUsize,
}
/// The most groups the regrouped-group cache holds, whatever their size.
const GROUP_CACHE_ENTRIES: usize = 8;
/// What a cached entry is charged beyond its rows: the `Arc` and the entry itself.
const ENTRY_BYTES: usize = 64;
impl MemoCache {
    /// Charges `bytes` for a new entry, registering with `memory` first if this is the first; false if refused.
    fn charge(self: &Arc<Self>, memory: &Arc<MemoryManager>, bytes: usize) -> bool {
        if self.memory.set(Arc::clone(memory)).is_ok() {
            let evictable: Arc<dyn crate::memory_manager::Evictable> = self.clone();
            memory.register(&evictable);
        }
        let memory = self.memory.get().expect("set above");
        if memory.charge_cache(bytes).is_err() { return false }
        self.held.fetch_add(bytes, std::sync::atomic::Ordering::AcqRel);
        true
    }
    fn uncharge(&self, bytes: usize) {
        if bytes == 0 { return }
        self.held.fetch_sub(bytes, std::sync::atomic::Ordering::AcqRel);
        if let Some(memory) = self.memory.get() { memory.uncharge_cache(bytes) }
    }
}
/// Under pressure, the least recent groups no cursor is reading go first, then the memoized values.
impl crate::memory_manager::Evictable for MemoCache {
    fn release(&self, target: usize) -> usize {
        let mut freed = 0;
        {
            let mut groups = self.groups.lock().unwrap();
            let mut i = 0;
            while freed < target && i < groups.len() {
                if Arc::strong_count(&groups[i].2) == 1 { freed += groups.remove(i).expect("in range").3 } else { i += 1 }
            }
        }
        if freed < target {
            let mut values = self.values.lock().unwrap();
            if values.as_ref().is_some_and(|v| Arc::strong_count(&v.2) == 1) { freed += values.take().expect("checked").3 }
        }
        self.uncharge(freed);
        freed
    }
    fn held(&self) -> usize { self.held.load(std::sync::atomic::Ordering::Acquire) }
}
/// What the entries still hold leaves the budget with the cache.
impl Drop for MemoCache {
    fn drop(&mut self) {
        let held = *self.held.get_mut();
        self.uncharge(held);
    }
}
impl SeekMemo {
    /// Bytes its entries have charged to the memory budget.
    pub(super) fn held(&self) -> usize { self.cache.held.load(std::sync::atomic::Ordering::Acquire) }
    /// The base's distinct predicates and rows: `count` once, then remembered.
    fn shape(&self, count: impl FnOnce() -> Result<(u64, u64), StorageError>) -> Result<(u64, u64), StorageError> {
        if let Some(&shape) = self.shape.get() { return Ok(shape) }
        let shape = count()?;
        Ok(*self.shape.get_or_init(|| shape))
    }
    /// The merge-or-group choice made for `object`, if it was the last object asked about.
    fn choice_for(&self, object: TermId) -> Option<bool> {
        self.last_choice.lock().unwrap().filter(|(last, _)| *last == object).map(|(_, choice)| choice)
    }
    fn remember_choice(&self, object: TermId, choice: bool) { *self.last_choice.lock().unwrap() = Some((object, choice)) }
    fn values(&self, perm: Perm, key: TermId) -> Option<Arc<Vec<TermId>>> { self.cache.values(perm, key) }
    fn remember_values(&self, memory: &Arc<MemoryManager>, perm: Perm, key: TermId, values: Arc<Vec<TermId>>) {
        self.cache.remember_values(memory, perm, key, values)
    }
    fn group(&self, perm: Perm, key: TermId) -> Option<Arc<Vec<[TermId; 3]>>> { self.cache.group(perm, key) }
    fn insert_group(&self, memory: &Arc<MemoryManager>, perm: Perm, key: TermId, rows: Arc<Vec<[TermId; 3]>>, limit: usize) -> bool {
        self.cache.insert_group(memory, perm, key, rows, limit)
    }
}
impl MemoCache {
    /// The memoized distinct second-column values of `key`'s group on `perm`, if that is the group last read.
    fn values(&self, perm: Perm, key: TermId) -> Option<Arc<Vec<TermId>>> {
        self.values.lock().unwrap().as_ref().filter(|(p, g, ..)| *p == perm && *g == key).map(|(_, _, v, _)| Arc::clone(v))
    }
    /// Remembers `values` if the budget admits them; the previous entry is replaced either way.
    fn remember_values(self: &Arc<Self>, memory: &Arc<MemoryManager>, perm: Perm, key: TermId, values: Arc<Vec<TermId>>) {
        let bytes = values.capacity() * std::mem::size_of::<TermId>() + ENTRY_BYTES;
        let old = self.values.lock().unwrap().take();
        self.uncharge(old.map_or(0, |o| o.3));
        if self.charge(memory, bytes) { *self.values.lock().unwrap() = Some((perm, key, values, bytes)) }
    }
    fn group(&self, perm: Perm, key: TermId) -> Option<Arc<Vec<[TermId; 3]>>> {
        let mut groups = self.groups.lock().unwrap();
        let i = groups.iter().position(|(p, k, ..)| *p == perm && *k == key)?;
        let entry = groups.remove(i).expect("position is in range");
        let rows = Arc::clone(&entry.2);
        groups.push_back(entry);
        Some(rows)
    }
    /// Caches `rows` if room can be made from groups no cursor reads (least recent first) and the budget admits them;
    /// returns whether it did. `charge_cache` only claims and never evicts, so holding `groups` across it cannot
    /// re-enter `MemoCache::release`: keep it that way.
    fn insert_group(self: &Arc<Self>, memory: &Arc<MemoryManager>, perm: Perm, key: TermId, rows: Arc<Vec<[TermId; 3]>>, limit: usize) -> bool {
        let mut groups = self.groups.lock().unwrap();
        if groups.iter().any(|(p, k, ..)| *p == perm && *k == key) { return false }
        let mut total = rows.len() + groups.iter().map(|g| g.2.len()).sum::<usize>();
        let mut i = 0;
        while i < groups.len() && (total > limit || groups.len() >= GROUP_CACHE_ENTRIES) {
            if Arc::strong_count(&groups[i].2) == 1 {
                let gone = groups.remove(i).expect("in range");
                total -= gone.2.len();
                self.uncharge(gone.3);
            } else {
                i += 1;
            }
        }
        if total > limit || groups.len() >= GROUP_CACHE_ENTRIES { return false }
        let bytes = rows.capacity() * 24 + ENTRY_BYTES;
        if !self.charge(memory, bytes) { return false }
        groups.push_back((perm, key, rows, bytes));
        true
    }
    /// Tests: how many groups are cached.
    #[cfg(test)]
    fn group_count(&self) -> usize { self.groups.lock().unwrap().len() }
}

/// Batches of up to 4096 rows from a shared, already sorted group.
/// `hold` keeps the rows' bytes charged while they are read when they are not in the cache.
fn group_batches(rows: Arc<Vec<[TermId; 3]>>, hold: Option<Reservation>) -> impl Iterator<Item = Result<TripleBatch, StorageError>> {
    let mut pos = 0;
    std::iter::from_fn(move || {
        let _hold = &hold;
        if pos >= rows.len() { return None }
        let end = (pos + 4096).min(rows.len());
        let mut batch = TripleBatch::with_capacity(end - pos);
        for row in &rows[pos..end] { for (col, v) in batch.cols.iter_mut().zip(row) { col.push(*v) } }
        pos = end;
        Some(Ok(batch))
    })
}

/// Sorted rows of one group, and the reservation holding them when the cache did not take them.
type MemGroup = (Arc<Vec<[TermId; 3]>>, Option<Reservation>);
/// One group of `perm` (first column `key`) regrouped from `sibling` and sorted in memory, with its bytes reserved in
/// `Pool::Operator` first; `None` if the group is larger than `limit` rows or the budget refuses it (it then goes
/// through `Regroup`, which spills). If the cache takes the rows, they are charged there instead; otherwise the
/// returned reservation holds them while they are read.
fn regroup_in_memory<O: KeptOrders>(o: &O, perm: Perm, sibling: Perm, key: TermId, limit: usize) -> Result<Option<MemGroup>, StorageError> {
    let n = o.count_kept(sibling, &[key])?;
    if n > limit as u64 { return Ok(None) }
    let Ok(hold) = o.memory().reserve(Pool::Operator, n as usize * 24) else { return Ok(None) };
    let t = trace::on().then(std::time::Instant::now);
    let mut rows = Vec::with_capacity(n as usize);
    for batch in o.scan_kept(sibling, &[key]) {
        let b = batch?;
        rows.extend((0..b.len()).map(|i| [b.cols[0][i], b.cols[2][i], b.cols[1][i]]));
    }
    rows.sort_unstable();
    trace::add(&trace::REGROUP_GROUPS, 1);
    trace::add(&trace::REGROUP_ROWS, rows.len() as u64);
    trace::max(&trace::MAX_GROUP, rows.len() as u64);
    if let Some(t) = t { trace::add(&trace::SORT_NS, t.elapsed().as_nanos() as u64) }
    let rows = Arc::new(rows);
    let cached = o.seek_memo().insert_group(o.memory(), perm, key, Arc::clone(&rows), limit);
    Ok(Some((rows, (!cached).then_some(hold))))
}

/// Whether OPS with only object `o` bound is served by merging POS over predicates: while its predicate seeks (one
/// per predicate, each about log2(rows) steps; a successor seek takes up to two per predicate, a next and a probe)
/// cost less than reading the object's `group` rows.
/// `merge_predicates` for `object`, remembering the last object's choice.
fn merge_object<O: KeptOrders>(o: &O, object: TermId) -> Result<bool, StorageError> {
    #[cfg(test)]
    if let Some(forced) = MERGE_ON_THIS_THREAD.with(|c| c.get()) { return Ok(forced) }
    let memo = o.seek_memo();
    if let Some(choice) = memo.choice_for(object) { return Ok(choice) }
    let choice = merge_predicates(o, o.count_kept(Perm::Osp, &[object])?)?;
    memo.remember_choice(object, choice);
    Ok(choice)
}
fn merge_predicates<O: KeptOrders>(o: &O, group: u64) -> Result<bool, StorageError> {
    let (predicates, rows) = o.seek_memo().shape(|| {
        let (mut n, mut p) = (0u64, o.seek_kept(Perm::Pos, &[], TermId(0))?);
        while let Some(id) = p {
            n += 1;
            p = match id.0.checked_add(1) { Some(next) => o.seek_kept(Perm::Pos, &[], TermId(next))?, None => None };
        }
        Ok((n, o.count_kept(Perm::Pos, &[])?))
    })?;
    let steps = u64::from(u64::BITS - rows.leading_zeros()).max(1);
    Ok(predicates.saturating_mul(steps) < group)
}

/// The predicate after `p` in POS's first column, or `None` past the last.
fn next_predicate<O: KeptOrders>(o: &O, p: TermId) -> Result<Option<TermId>, StorageError> {
    trace::add(&trace::PREDICATE_PROBES, 1);
    match p.0.checked_add(1) { Some(next) => o.seek_kept(Perm::Pos, &[], TermId(next)), None => Ok(None) }
}

/// OPS rows of one object: its POS range `[p, o]` for each predicate `p` in ascending order, with the first two
/// columns swapped back. Each range is already sorted by subject, so the concatenation is in OPS order.
struct PredicateMerge<'a, O: KeptOrders> {
    o: &'a O,
    object: TermId,
    /// The predicate whose range is being read, and that range; `None` once past the last predicate.
    predicate: Option<TermId>,
    range: Option<Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>>,
}
impl<O: KeptOrders> Iterator for PredicateMerge<'_, O> {
    type Item = Result<TripleBatch, StorageError>;
    fn next(&mut self) -> Option<Self::Item> {
        loop {
            if let Some(range) = &mut self.range {
                match range.next() {
                    Some(Ok(mut b)) => { b.cols.swap(0, 1); return Some(Ok(b)) }
                    Some(Err(e)) => { self.predicate = None; self.range = None; return Some(Err(e)) }
                    None => {
                        self.range = None;
                        match self.predicate.map(|p| next_predicate(self.o, p)).transpose() {
                            Ok(next) => self.predicate = next.flatten(),
                            Err(e) => { self.predicate = None; return Some(Err(e)) }
                        }
                    }
                }
            }
            let p = self.predicate?;
            self.range = Some(self.o.scan_kept(Perm::Pos, &[p, self.object]));
        }
    }
}

/// The smallest predicate `>= target` with a POS row `[p, object]`: OPS's successor with only the object bound.
fn seek_predicate<O: KeptOrders>(o: &O, object: TermId, target: TermId) -> Result<Option<TermId>, StorageError> {
    trace::add(&trace::PREDICATE_PROBES, 1);
    paths::add(paths::MERGE_SEEK);
    #[cfg(test)]
    count_path(true);
    let mut p = o.seek_kept(Perm::Pos, &[], target)?;
    while let Some(id) = p {
        if o.seek_kept(Perm::Pos, &[id], object)? == Some(object) { return Ok(Some(id)) }
        p = next_predicate(o, id)?;
    }
    Ok(None)
}

/// How a missing order is served: `twin` holds the same rows with its first two key columns swapped; `sibling`
/// shares the first key column, and the other two are swapped.
fn route(perm: Perm) -> (Perm, Perm) {
    match perm {
        Perm::Sop => (Perm::Osp, Perm::Spo),
        Perm::Ops => (Perm::Pos, Perm::Osp),
        _ => unreachable!("only SOP and OPS are derived; a base keeps {perm:?}"),
    }
}

fn swapped(prefix: &[TermId], a: usize, b: usize) -> Vec<TermId> {
    let mut key = prefix.to_vec();
    if b < key.len() { key.swap(a, b) }
    key
}

pub(super) fn scan<'a, O: KeptOrders>(o: &'a O, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
    if o.has(perm) { return o.scan_kept(perm, prefix) }
    let (twin, sibling) = route(perm);
    if prefix.len() >= 2 {
        trace::add(&trace::REMAP_CALLS, 1);
        paths::add(paths::REMAP);
        return Box::new(o.scan_kept(twin, &swapped(prefix, 0, 1)).map(|b| b.map(|mut b| { b.cols.swap(0, 1); b })));
    }
    if let [key] = *prefix {
        if let Some(rows) = o.seek_memo().group(perm, key) {
            trace::add(&trace::GROUP_HITS, 1);
            paths::add(paths::GROUP_HIT);
            #[cfg(test)]
            if perm == Perm::Ops { count_path(false) }
            return Box::new(group_batches(rows, None));
        }
        if perm == Perm::Ops {
            match merge_object(o, key) {
                Ok(true) => {
                    trace::add(&trace::PREDICATE_MERGES, 1);
                    paths::add(paths::MERGE_SCAN);
                    #[cfg(test)]
                    count_path(true);
                    return match o.seek_kept(Perm::Pos, &[], TermId(0)) {
                        Ok(predicate) => Box::new(PredicateMerge { o, object: key, predicate, range: None }),
                        Err(e) => Box::new(std::iter::once(Err(e))),
                    };
                }
                Ok(false) => {}
                Err(e) => return Box::new(std::iter::once(Err(e))),
            }
        }
        trace::add(&trace::REGROUP_SCANS, 1);
        trace::add(&trace::GROUP_MISSES, 1);
        match regroup_in_memory(o, perm, sibling, key, spill_rows()) {
            Ok(Some((rows, hold))) => { paths::add(paths::REGROUP_MEM); return Box::new(group_batches(rows, hold)) }
            Ok(None) => {}
            Err(e) => return Box::new(std::iter::once(Err(e))),
        }
    } else {
        trace::add(&trace::REGROUP_SCANS, 1);
    }
    paths::add(paths::REGROUP_STREAM);
    Box::new(Regroup::new(o.scan_kept(sibling, prefix), spill_dir(o.scratch_dir()), o.memory(), o.spill_pool()))
}

pub(super) fn count<O: KeptOrders>(o: &O, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
    if o.has(perm) { return o.count_kept(perm, prefix) }
    let (twin, sibling) = route(perm);
    if prefix.len() >= 2 { trace::add(&trace::REMAP_CALLS, 1); paths::add(paths::REMAP); o.count_kept(twin, &swapped(prefix, 0, 1)) } else { o.count_kept(sibling, prefix) }
}

pub(super) fn seek<O: KeptOrders>(o: &O, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
    if o.has(perm) { return o.seek_kept(perm, prefix, target) }
    let (twin, sibling) = route(perm);
    match prefix.len() {
        // The first key column is the sibling's first column.
        0 => o.seek_kept(sibling, prefix, target),
        // The second key column is the sibling's third: the smallest value >= target in the group (memoized).
        1 => {
            let memo = o.seek_memo();
            let cached = memo.values(perm, prefix[0]);
            let values = match cached {
                Some(v) => { trace::add(&trace::MEMO_HITS, 1); paths::add(paths::MEMO_HIT); v }
                // A memoized object was regrouped once; otherwise a small object or many predicates read the group.
                None if perm == Perm::Ops && memo.group(perm, prefix[0]).is_none() && merge_object(o, prefix[0])? => {
                    return seek_predicate(o, prefix[0], target)
                }
                None => if let Some(rows) = o.seek_memo().group(perm, prefix[0]) {
                    // The regrouped group is cached: its second column is already sorted.
                    trace::add(&trace::GROUP_HITS, 1);
                    paths::add(paths::GROUP_HIT);
                    #[cfg(test)]
                    if perm == Perm::Ops { count_path(false) }
                    let mut v: Vec<TermId> = rows.iter().map(|r| r[1]).collect();
                    v.dedup();
                    let v = Arc::new(v);
                    memo.remember_values(o.memory(), perm, prefix[0], Arc::clone(&v));
                    v
                } else {
                    // Distinct values only, collected as they come: memory is the number of distinct second-column
                    // values (an object's predicates for OPS, a subject's objects for SOP), not the group's rows. The
                    // set is reserved in `Pool::Operator` as it grows; if the budget refuses, it is dropped and the
                    // seek streams the group for its answer alone (the smallest value >= target), remembering nothing.
                    let (mut set, mut rows, mut room) = (std::collections::BTreeSet::new(), 0u64, 0usize);
                    let mut hold = o.memory().reserve(Pool::Operator, 0).ok();
                    let mut best: Option<TermId> = None;
                    for batch in o.scan_kept(sibling, prefix) {
                        let batch = batch?;
                        rows += batch.len() as u64;
                        for &v in &batch.cols[2] {
                            if v >= target && best.is_none_or(|b| v < b) { best = Some(v) }
                            let Some(h) = &mut hold else { continue };
                            if set.insert(v) && set.len() > room {
                                if h.try_grow(VALUE_STEP * VALUE_BYTES).is_ok() { room += VALUE_STEP } else { hold = None; set = Default::default() }
                            }
                        }
                    }
                    trace::add(&trace::MEMO_ROWS, rows);
                    trace::max(&trace::MAX_GROUP, rows);
                    if hold.is_none() { trace::add(&trace::STREAMED_SEEKS, 1); paths::add(paths::STREAMED_SEEK); return Ok(best) }
                    trace::add(&trace::MEMO_MISSES, 1);
                    paths::add(paths::MEMO_BUILD);
                    let v: Vec<TermId> = set.into_iter().collect();
                    let v = Arc::new(v);
                    memo.remember_values(o.memory(), perm, prefix[0], Arc::clone(&v));
                    v
                }
            };
            Ok(values.get(values.partition_point(|&v| v < target)).copied())
        }
        _ => { trace::add(&trace::REMAP_CALLS, 1); paths::add(paths::REMAP); o.seek_kept(twin, &swapped(prefix, 0, 1), target) }
    }
}

/// Rows of the sibling order (first column shared), regrouped: within each first-column group, sorted by the wanted
/// key (the sibling's columns 0, 2, 1), with columns 1 and 2 swapped back into the wanted key order.
///
/// Memory is bounded: a group is sorted in memory up to `spill_rows()` rows; a larger one (one very common object,
/// such as a class on `rdf:type`) is pushed through the build's fixed-width external sorter (#90) in a private scratch
/// directory under the system temporary directory (`TMPDIR`), removed when the group is done or the iterator is dropped,
/// and streamed back in order. The output is the same either way.
struct Regroup<'a> {
    rows: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>,
    /// Finished groups in output order: runs of in-memory groups, and spilled groups between them.
    out: std::collections::VecDeque<Segment>,
    /// Rows in `out` (in-memory segments only), to know when 4096 are ready without counting.
    ready: usize,
    /// The first column of the current group, and its rows while it fits in memory.
    key: Option<TermId>,
    group: Vec<[TermId; 3]>,
    /// The current group once it outgrew memory: its rows go to the external sorter (with its buffer's reservation,
    /// if the budget granted one) instead of `group`.
    spill: Option<(super::fixed_sort::FixedSort<24>, u64, SorterBytes)>,
    spill_limit: usize,
    spill_dir: std::path::PathBuf,
    memory: Arc<MemoryManager>,
    pool: Arc<SpillPool>,
    /// A spill-pool buffer holding in-memory rows once the budget refused to reserve more (`room_for_one`).
    pooled: Option<PooledBuffer>,
    /// The in-memory rows (`group` and the ready segments) reserved in `Pool::Operator`, and how many rows it covers.
    hold: Option<Reservation>,
    held_rows: usize,
    done: bool,
}
/// Finished, sorted rows: in memory (returned from `pos` on), or a spilled group streamed from the sorter's output (the
/// sorter owns the scratch, removed when the segment is dropped).
enum Segment {
    Mem(Vec<[TermId; 3]>, usize),
    // The sorter is kept for its scratch, and its buffer's reservation with it.
    Spilled(#[allow(dead_code)] super::fixed_sort::FixedSort<24>, std::io::BufReader<std::fs::File>, #[allow(dead_code)] SorterBytes),
}
/// The external sorter's own budget for one spilled group, and the least it is given when the budget is short.
const SPILL_SORT_BYTES: usize = 64 * 1024 * 1024;
pub(super) const SPILL_SORT_FLOOR: usize = 1024 * 1024;
/// The spilled group's read buffer, taken out of the sorter's bytes so it is inside the same charge.
const SPILL_READ_BUFFER: usize = 64 * 1024;
/// A seek's distinct-value set is reserved this many values at a time, at this many bytes per value (a B-tree entry
/// with its share of the node).
const VALUE_STEP: usize = 4096;
const VALUE_BYTES: usize = 32;
/// An in-memory regroup is reserved this many rows at a time, at twice a row's 24 bytes (vector growth).
const RESERVE_ROWS: usize = 64 * 1024;
const RESERVED_ROW_BYTES: usize = 48;
/// Spill buffers of `SPILL_SORT_FLOOR` bytes, reserved in `Pool::Operator` when a base that derives an order opens,
/// for a spill the budget can grant nothing else: so a spill never allocates outside the budget. A base whose budget
/// cannot spare them at open gets an empty pool, and such a spill fails with a budget error instead.
pub(super) struct SpillPool {
    _hold: Option<Reservation>,
    /// Buffers it holds (`spill_pool_slots` at open; 0 for a base that derives nothing).
    slots: usize,
    free: std::sync::Mutex<usize>,
    returned: std::sync::Condvar,
}
/// How long a spill waits for a pool buffer to come back before failing: another scan may be about to finish.
const POOL_WAIT: std::time::Duration = std::time::Duration::from_secs(2);
/// Buffers in a base's spill pool: `SPILL_BUFFERS_PER_READER` per reading thread (`crate::reading_threads`, the same
/// count as the I/O headroom slots, fixed at open). A thread holds at most that many at a time, so this is the
/// concurrency limit, and a spill never waits on another thread's buffer.
pub(super) fn spill_pool_slots() -> usize { crate::reading_threads().max(1) * SPILL_BUFFERS_PER_READER }
/// The most spill pool buffers one reading thread holds at once: a regroup keeps its in-memory rows in one
/// (`Regroup::room_for_one`) while its spill sorter takes another (`sorter_budget`). Operator spills (GROUP BY,
/// ORDER BY) never draw on this pool; they are charged to the query's operator budget.
pub(super) const SPILL_BUFFERS_PER_READER: usize = 2;
thread_local! {
    /// How many spill pool buffers this thread holds now (at most `SPILL_BUFFERS_PER_READER`). Shared through an
    /// `Arc` so a loan returns its borrower's count wherever it is dropped.
    static HOLDS_SPILL_BUFFER: Arc<std::sync::atomic::AtomicUsize> = Arc::new(std::sync::atomic::AtomicUsize::new(0));
}
/// Spill buffer loans refused because the borrowing thread already held `SPILL_BUFFERS_PER_READER` (the debug
/// assertion's case; release builds refuse the deeper loan the same way and count it).
pub(crate) static NESTED_SPILL_LOANS: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
impl SpillPool {
    /// The pool a base that derives an order reserves at open: its spilling sorts' guaranteed minimum (a spill can
    /// always make progress). Refused, with the budget's breakdown, when the limit cannot hold it beside what the
    /// open already charged; the open then fails rather than leave spills to fail later.
    pub(super) fn new(memory: &Arc<MemoryManager>) -> std::io::Result<Arc<Self>> {
        let slots = spill_pool_slots();
        let bytes = slots * SPILL_SORT_FLOOR;
        let hold = memory.reserve(Pool::Operator, bytes).map_err(|need| std::io::Error::new(std::io::ErrorKind::OutOfMemory, format!(
            "the derived-order spill pool ({slots} reading threads x {SPILL_SORT_FLOOR} bytes) does not fit the memory budget of {} bytes beside \
             resident {}, pipeline {} (I/O headroom) and operator {} ({need:?}): open refused",
            memory.limit(), memory.used(Pool::Resident), memory.used(Pool::Pipeline), memory.used(Pool::Operator))))?;
        Ok(Arc::new(SpillPool { _hold: Some(hold), slots, free: std::sync::Mutex::new(slots), returned: Default::default() }))
    }
    /// A pool with no buffers, for a base that derives no order.
    pub(super) fn empty() -> Arc<Self> { Arc::new(SpillPool { _hold: None, slots: 0, free: std::sync::Mutex::new(0), returned: Default::default() }) }
    /// The bytes it holds in the budget: none for a pool that never had any (a spill then never waits on it).
    pub(super) fn bytes(&self) -> usize { self._hold.as_ref().map_or(0, Reservation::bytes) }
    /// This thread's claim on a loan, taken before the pool's lock and its capacity are touched: refused (and
    /// counted) past `SPILL_BUFFERS_PER_READER`, so a deeper nesting never takes another thread's slot or waits.
    fn claim_thread() -> Option<Arc<std::sync::atomic::AtomicUsize>> {
        use std::sync::atomic::Ordering;
        let held = HOLDS_SPILL_BUFFER.with(Arc::clone);
        if held.try_update(Ordering::AcqRel, Ordering::Acquire, |n| (n < SPILL_BUFFERS_PER_READER).then_some(n + 1)).is_err() {
            NESTED_SPILL_LOANS.fetch_add(1, Ordering::Relaxed);
            debug_assert!(false, "a reading thread holds at most {SPILL_BUFFERS_PER_READER} spill pool buffers");
            return None;
        }
        Some(held)
    }
    /// One buffer, returned to the pool when the guard drops; `None` if all are in use.
    fn take(self: &Arc<Self>) -> Option<PooledBuffer> {
        if *self.free.lock().unwrap_or_else(std::sync::PoisonError::into_inner) == 0 { return None }
        let held = Self::claim_thread()?;
        let mut free = self.free.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        if *free == 0 { drop(free); held.fetch_sub(1, std::sync::atomic::Ordering::AcqRel); return None }
        *free -= 1;
        paths::add(paths::POOL_BUFFERS);
        Some(PooledBuffer(Arc::clone(self), held))
    }
    /// `take`, waiting up to `POOL_WAIT` for a buffer in use to come back (a pool holding none never waits).
    fn take_waiting(self: &Arc<Self>) -> Option<PooledBuffer> {
        if self.bytes() == 0 { return None }
        if let Some(buffer) = self.take() { return Some(buffer) }
        let held = Self::claim_thread()?;
        paths::add(paths::POOL_WAITS);
        let free = self.free.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        let (mut free, _) = self.returned.wait_timeout_while(free, POOL_WAIT, |free| *free == 0).unwrap_or_else(std::sync::PoisonError::into_inner);
        if *free == 0 { drop(free); held.fetch_sub(1, std::sync::atomic::Ordering::AcqRel); return None }
        *free -= 1;
        paths::add(paths::POOL_BUFFERS);
        Some(PooledBuffer(Arc::clone(self), held))
    }
    /// Buffers not on loan now.
    fn free_now(&self) -> usize { *self.free.lock().unwrap_or_else(std::sync::PoisonError::into_inner) }
    /// Returns one buffer and wakes a waiting spill (safe while unwinding: a poisoned lock is still updated).
    fn give_back(&self) {
        *self.free.lock().unwrap_or_else(std::sync::PoisonError::into_inner) += 1;
        self.returned.notify_one();
    }
}
/// Tests: buffers of `o`'s spill pool not on loan now.
#[cfg(test)]
pub(crate) fn spill_pool_free<O: KeptOrders>(o: &O) -> usize { o.spill_pool().free_now() }
/// Tests: one buffer of `o`'s spill pool, held until the guard drops; `None` once none is free.
#[cfg(test)]
pub(crate) fn take_spill_buffer<O: KeptOrders>(o: &O) -> Option<PooledBuffer> { o.spill_pool().take() }
/// A spill buffer taken from a `SpillPool`, with its borrower's count (returned on drop, on whatever thread).
pub(crate) struct PooledBuffer(Arc<SpillPool>, Arc<std::sync::atomic::AtomicUsize>);
impl Drop for PooledBuffer {
    fn drop(&mut self) {
        // Safe while unwinding: the borrower's count and the pool's capacity are returned even if a panic poisoned
        // the pool's lock.
        self.1.fetch_sub(1, std::sync::atomic::Ordering::AcqRel);
        self.0.give_back();
    }
}
/// Where a spilled group's sorter buffer is charged: its own reservation, or a buffer of the base's spill pool.
enum SorterBytes {
    Reserved(#[allow(dead_code)] Reservation),
    Pooled(#[allow(dead_code)] PooledBuffer),
}
/// The sorter's buffer for one spilled group: the largest of 64 MiB, halving down to 1 MiB, the budget grants, else
/// a buffer of the spill pool, else a budget error (nothing is allocated outside the budget).
fn sorter_budget(memory: &Arc<MemoryManager>, pool: &Arc<SpillPool>) -> Result<(usize, SorterBytes), StorageError> {
    let mut bytes = SPILL_SORT_BYTES;
    while bytes >= SPILL_SORT_FLOOR {
        if let Ok(hold) = memory.reserve(Pool::Operator, bytes) { return Ok((bytes, SorterBytes::Reserved(hold))) }
        bytes /= 2;
    }
    pool.take_waiting().map(|buffer| (SPILL_SORT_FLOOR, SorterBytes::Pooled(buffer))).ok_or_else(|| {
        paths::add(paths::POOL_EXHAUSTED);
        std::io::Error::new(std::io::ErrorKind::OutOfMemory, format!(
            "derived order: the memory budget and the spill pool are exhausted (on thread {:?}, of {} configured reading threads; sorter minimum {SPILL_SORT_FLOOR}; pool {} bytes, {} of \
             {} slots on loan after {:?}; limit {}, total {}, resident {}, pipeline {}, operator {}, cache {}, \
             evicted-then-refused {:?})",
            std::thread::current().name().unwrap_or("unnamed"), crate::reading_threads(),
            pool.bytes(), pool.slots - pool.free_now(), pool.slots, POOL_WAIT, memory.limit(), memory.total(),
            memory.used(Pool::Resident), memory.used(Pool::Pipeline), memory.used(Pool::Operator), memory.used(Pool::Cache),
            memory.evicted_then_refused()))
    })
}
/// The smallest group that may spill: below this, sorting in memory is cheap whatever the budget.
const SPILL_FLOOR_ROWS: usize = 1 << 20;
#[cfg(test)]
thread_local! {
    static SPILL_ROWS_ON_THIS_THREAD: std::cell::Cell<Option<usize>> = const { std::cell::Cell::new(None) };
    static SPILL_DIR_ON_THIS_THREAD: std::cell::RefCell<Option<std::path::PathBuf>> = const { std::cell::RefCell::new(None) };
}
#[cfg(test)]
thread_local! {
    static MERGE_ON_THIS_THREAD: std::cell::Cell<Option<bool>> = const { std::cell::Cell::new(None) };
    /// Predicate merges and OPS regrouped-group cache hits on this thread (tests read which path served).
    static PATHS_ON_THIS_THREAD: std::cell::Cell<(u64, u64)> = const { std::cell::Cell::new((0, 0)) };
}
#[cfg(test)]
fn count_path(merge: bool) { PATHS_ON_THIS_THREAD.with(|c| { let (m, g) = c.get(); c.set(if merge { (m + 1, g) } else { (m, g + 1) }) }) }
/// Tests: the predicate merges and group-cache hits on this thread since the last call, then reset.
#[cfg(test)]
pub(super) fn take_paths_on_this_thread() -> (u64, u64) { PATHS_ON_THIS_THREAD.with(|c| c.replace((0, 0))) }
/// Tests: serve every one-object OPS request by the predicate merge (`Some(true)`), by the group (`Some(false)`), or
/// by cost (`None`).
#[cfg(test)]
pub(crate) fn merge_predicates_on_this_thread(forced: Option<bool>) { MERGE_ON_THIS_THREAD.with(|c| c.set(forced)) }
/// Tests: spill every group of more than `rows` rows that regroups on this thread, into `dir` (default: TMPDIR).
#[cfg(test)]
pub(super) fn spill_on_this_thread(rows: Option<usize>, dir: Option<std::path::PathBuf>) {
    SPILL_ROWS_ON_THIS_THREAD.with(|c| c.set(rows));
    SPILL_DIR_ON_THIS_THREAD.with(|c| *c.borrow_mut() = dir);
}
/// Where a group spills, given the base directory: the store's `scratch/` directory beside its bases (on the store's
/// device and inside the tree S3 samples; bases themselves stay immutable), created on demand and emptied by
/// `Store::open`. A base opened on its own (no store around it), or a store whose root is read-only, falls back to
/// `TRIPLELIGHT_SCRATCH_DIR` (always for a store opened read-only, which never writes under its root), then to the system temporary directory (often a tmpfs, whose pages a cgroup charges as
/// memory, so it is the last resort), logged once. The query never fails for lack of a place to spill.
#[cfg(test)]
pub(crate) fn spill_dir_for_test(base: &std::path::Path) -> std::path::PathBuf { spill_dir(base) }

fn spill_dir(base: &std::path::Path) -> std::path::PathBuf {
    #[cfg(test)]
    if let Some(d) = SPILL_DIR_ON_THIS_THREAD.with(|c| c.borrow().clone()) { return d }
    if let Some(root) = base.parent().filter(|r| r.join("CURRENT").is_file() && !crate::store::is_read_only_root(r)) {
        let scratch = root.join(crate::store::SCRATCH_DIR);
        if std::fs::create_dir_all(&scratch).is_ok() { return scratch }
    }
    static LOGGED: std::sync::Once = std::sync::Once::new();
    let fallback = std::env::var_os("TRIPLELIGHT_SCRATCH_DIR").map(std::path::PathBuf::from).unwrap_or_else(std::env::temp_dir);
    LOGGED.call_once(|| eprintln!("derived orders: no store scratch directory for {}; large regroups spill to {}", base.display(), fallback.display()));
    fallback
}
/// The largest group sorted in memory: a quarter of the block-cache budget in rows, so one group never needs more than
/// a fraction of what the store may use, and never less than `SPILL_FLOOR_ROWS`.
fn spill_rows() -> usize {
    #[cfg(test)]
    if let Some(rows) = SPILL_ROWS_ON_THIS_THREAD.with(|c| c.get()) { return rows }
    // Measurement override: `TRIPLELIGHT_REGROUP_SPILL_ROWS=n` (e.g. a huge n to compare with no spill at the same budget).
    if let Some(n) = std::env::var("TRIPLELIGHT_REGROUP_SPILL_ROWS").ok().and_then(|v| v.parse().ok()) { return n }
    let budget = super::disk_index::cache_budget_mb().saturating_mul(1 << 20);
    (budget / 4 / 24).max(SPILL_FLOOR_ROWS)
}
fn encode(row: [TermId; 3]) -> [u8; 24] {
    let mut r = [0u8; 24];
    for (k, id) in row.iter().enumerate() { r[k * 8..k * 8 + 8].copy_from_slice(&id.0.to_be_bytes()) }
    r
}
fn decode(r: &[u8; 24]) -> [TermId; 3] {
    let id = |k: usize| TermId(u64::from_be_bytes(r[k * 8..k * 8 + 8].try_into().unwrap()));
    [id(0), id(1), id(2)]
}
impl<'a> Regroup<'a> {
    fn new(rows: Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a>, spill_dir: std::path::PathBuf, memory: &Arc<MemoryManager>, pool: &Arc<SpillPool>) -> Self {
        let hold = memory.reserve(Pool::Operator, 0).ok();
        Self {
            rows, out: Default::default(), ready: 0, key: None, group: Vec::new(), spill: None, spill_limit: spill_rows(), spill_dir,
            memory: Arc::clone(memory), pool: Arc::clone(pool), pooled: None, hold, held_rows: 0, done: false,
        }
    }
    /// Whether the in-memory rows plus one more are reserved, growing the reservation a step if not, or else taking
    /// one spill-pool buffer for them (once).
    fn room_for_one(&mut self) -> bool {
        if self.group.len() + self.ready < self.held_rows { return true }
        if let Some(hold) = &mut self.hold && hold.try_grow(RESERVE_ROWS * RESERVED_ROW_BYTES).is_ok() {
            self.held_rows += RESERVE_ROWS;
            return true
        }
        if self.pooled.is_some() { return false }
        let Some(buffer) = self.pool.take() else { return false };
        self.pooled = Some(buffer);
        self.held_rows += SPILL_SORT_FLOOR / RESERVED_ROW_BYTES;
        true
    }
    /// Gives back reserved steps the in-memory rows no longer need, keeping one step of slack.
    fn shrink_hold(&mut self) {
        let Some(hold) = &mut self.hold else { return };
        let pooled = if self.pooled.is_some() { SPILL_SORT_FLOOR / RESERVED_ROW_BYTES } else { 0 };
        while self.held_rows - pooled >= 2 * RESERVE_ROWS && self.group.len() + self.ready + RESERVE_ROWS < self.held_rows - RESERVE_ROWS {
            hold.shrink(RESERVE_ROWS * RESERVED_ROW_BYTES);
            self.held_rows -= RESERVE_ROWS;
        }
    }
    fn add(&mut self, row: [TermId; 3]) -> Result<(), StorageError> {
        if let Some((sort, n, _)) = &mut self.spill { *n += 1; return sort.push(encode(row)) }
        // Spill when the group passes the in-memory limit or nothing is left to hold one more row: the output is the
        // same.
        if self.group.len() >= self.spill_limit || !self.room_for_one() {
            // Outgrew memory: move what is buffered to the external sorter and keep pushing there.
            let (bytes, sort_hold) = sorter_budget(&self.memory, &self.pool)?;
            let mut sort = super::fixed_sort::FixedSort::<24>::new(&self.spill_dir, bytes - SPILL_READ_BUFFER)?;
            let n = self.group.len() as u64 + 1;
            for row in self.group.drain(..) { sort.push(encode(row))? }
            sort.push(encode(row))?;
            self.group = Vec::new();
            self.spill = Some((sort, n, sort_hold));
            self.shrink_hold();
            return Ok(())
        }
        self.group.push(row);
        Ok(())
    }
    /// Ends the current group: an in-memory group is sorted onto the last in-memory segment; a spilled one is finished
    /// and queued as its own segment, so groups come out in order.
    fn close_group(&mut self) -> Result<(), StorageError> {
        if self.key.take().is_none() { return Ok(()) }
        let t = trace::on().then(std::time::Instant::now);
        trace::add(&trace::REGROUP_GROUPS, 1);
        if let Some((mut sort, n, sort_hold)) = self.spill.take() {
            trace::add(&trace::REGROUP_ROWS, n);
            trace::max(&trace::MAX_GROUP, n);
            trace::add(&trace::REGROUP_SPILLS, 1);
            trace::add(&trace::SPILL_ROWS, n);
            trace::max(&trace::PEAK_SPILL_BYTES, n * 24);
            paths::add(paths::SPILLED_GROUPS);
            paths::max(paths::PEAK_SPILL_BYTES, n * 24);
            let path = sort.finish()?;
            let reader = std::io::BufReader::with_capacity(SPILL_READ_BUFFER, std::fs::File::open(path)?);
            self.out.push_back(Segment::Spilled(sort, reader, sort_hold));
        } else {
            trace::add(&trace::REGROUP_ROWS, self.group.len() as u64);
            trace::max(&trace::MAX_GROUP, self.group.len() as u64);
            self.group.sort_unstable();
            self.ready += self.group.len();
            match self.out.back_mut() {
                Some(Segment::Mem(rows, _)) => rows.append(&mut self.group),
                _ => self.out.push_back(Segment::Mem(std::mem::take(&mut self.group), 0)),
            }
        }
        if let Some(t) = t { trace::add(&trace::SORT_NS, t.elapsed().as_nanos() as u64) }
        Ok(())
    }
    /// Up to 4096 rows from the front segment; `None` when nothing is ready.
    fn batch(&mut self) -> Result<Option<TripleBatch>, StorageError> {
        let mut batch = TripleBatch::default();
        while let Some(seg) = self.out.front_mut() {
            match seg {
                Segment::Mem(rows, pos) => {
                    let n = (rows.len() - *pos).min(4096);
                    for row in &rows[*pos..*pos + n] {
                        for (col, v) in batch.cols.iter_mut().zip(row) { col.push(*v) }
                    }
                    *pos += n;
                    self.ready -= n;
                    if *pos == rows.len() { self.out.pop_front(); }
                    // Later groups keep being appended to this segment while it is read, so drop the consumed front
                    // once it is the larger half (amortized O(1) per row; the segment never holds the whole scan).
                    else if *pos > rows.len() / 2 { rows.drain(..*pos); *pos = 0 }
                }
                Segment::Spilled(_, reader, _) => {
                    let mut r = [0u8; 24];
                    while batch.len() < 4096 && super::fixed_sort::read_fixed(reader, &mut r)? {
                        for (col, v) in batch.cols.iter_mut().zip(decode(&r)) { col.push(v) }
                    }
                    if batch.is_empty() { self.out.pop_front(); continue } // drops the sorter and its scratch
                }
            }
            if !batch.is_empty() { self.shrink_hold(); return Ok(Some(batch)) }
        }
        Ok(None)
    }
}
impl Iterator for Regroup<'_> {
    type Item = Result<TripleBatch, StorageError>;
    fn next(&mut self) -> Option<Self::Item> {
        loop {
        // Read until 4096 rows are ready, a spilled group is queued, or the input ends.
        while self.ready < 4096 && !self.done && !self.out.iter().any(|s| matches!(s, Segment::Spilled(..))) {
            let step = match self.rows.next() {
                None => { self.done = true; self.close_group() }
                Some(Err(e)) => Err(e),
                Some(Ok(b)) => (|| {
                    for i in 0..b.len() {
                        let row = [b.cols[0][i], b.cols[2][i], b.cols[1][i]];
                        if self.key.is_some_and(|k| k != row[0]) { self.close_group()? }
                        self.key = Some(row[0]);
                        self.add(row)?;
                    }
                    Ok(())
                })(),
            };
            if let Err(e) = step { self.fail(); return Some(Err(e)) }
        }
        match self.batch() {
            Ok(Some(b)) => return Some(Ok(b)),
            // A spilled group was emptied with input left to read: read on.
            Ok(None) if !self.done => continue,
            Ok(None) => return None,
            Err(e) => { self.fail(); return Some(Err(e)) }
        }
        }
    }
}
impl Regroup<'_> {
    /// After an error: nothing more is returned (and dropping the sorters removes their scratch).
    fn fail(&mut self) {
        self.done = true;
        self.out.clear();
        self.ready = 0;
        self.group.clear();
        self.spill = None;
    }
}

#[cfg(test)]
mod group_cache_tests {
    use super::*;
    use crate::memory_manager::Policy;
    fn rows(n: usize) -> Arc<Vec<[TermId; 3]>> { Arc::new(vec![[TermId(1), TermId(2), TermId(3)]; n]) }
    fn bytes(n: usize) -> usize { n * 24 + ENTRY_BYTES }
    #[test]
    fn the_group_cache_is_bounded_in_rows_and_entries_and_least_recent_goes_first() {
        let mm = MemoryManager::new(1 << 30);
        let memo = SeekMemo::default();
        memo.insert_group(&mm, Perm::Ops, TermId(1), rows(40), 100);
        memo.insert_group(&mm, Perm::Ops, TermId(2), rows(40), 100);
        assert!(memo.group(Perm::Ops, TermId(1)).is_some(), "a hit makes key 1 the most recent");
        memo.insert_group(&mm, Perm::Ops, TermId(3), rows(40), 100); // 120 > 100: evicts key 2, the least recent
        assert!(memo.group(Perm::Ops, TermId(2)).is_none());
        assert!(memo.group(Perm::Ops, TermId(1)).is_some() && memo.group(Perm::Ops, TermId(3)).is_some());
        assert!(memo.group(Perm::Sop, TermId(1)).is_none(), "keyed by order as well as by value");
        assert_eq!(mm.used(Pool::Cache), 2 * bytes(40), "what the cache holds is charged");
        for k in 10..10 + GROUP_CACHE_ENTRIES as u64 + 3 { memo.insert_group(&mm, Perm::Sop, TermId(k), rows(1), 1000); }
        assert_eq!(memo.cache.group_count(), GROUP_CACHE_ENTRIES);
        // A group as large as the limit evicts everything else and is kept alone (callers never insert a larger one:
        // they check the limit first).
        memo.insert_group(&mm, Perm::Ops, TermId(99), rows(5), 5);
        assert_eq!(memo.cache.group_count(), 1);
        assert_eq!(mm.used(Pool::Cache), bytes(5));
        drop(memo);
        assert_eq!(mm.used(Pool::Cache), 0, "the cache's bytes leave the budget with it");
    }

    /// A reservation takes back cached groups no cursor reads, but never the one a cursor is draining: those rows
    /// stay intact and charged until the cursor is done, and are taken back after.
    #[test]
    fn eviction_mid_drain_skips_the_group_being_read() {
        let mm = MemoryManager::new(4 * bytes(10_000));
        let memo = SeekMemo::default();
        let read: Arc<Vec<[TermId; 3]>> = Arc::new((0..10_000u64).map(|i| [TermId(7), TermId(i), TermId(i)]).collect());
        assert!(memo.insert_group(&mm, Perm::Sop, TermId(7), Arc::clone(&read), 1 << 20));
        assert!(memo.insert_group(&mm, Perm::Sop, TermId(8), rows(10_000), 1 << 20));
        drop(read);
        let mut cursor = group_batches(memo.group(Perm::Sop, TermId(7)).expect("cached"), None);
        let first = cursor.next().unwrap().unwrap();
        // 3.5 groups' worth of operator bytes needs both groups back (the floor, a tenth of the limit, leaves 1.6 groups
        // reclaimable, so the request is coverable and eviction runs); only the unread one can go, so it still fails.
        let want = 7 * bytes(10_000) / 2;
        let operator = mm.reserve(Pool::Operator, want);
        assert!(operator.is_err(), "the group being read was not taken");
        assert!(memo.group(Perm::Sop, TermId(8)).is_none(), "the unread group was taken back");
        assert_eq!(mm.used(Pool::Cache), bytes(10_000), "the group being read stays charged");
        assert!(mm.total() <= mm.limit(), "within the limit: {} of {}", mm.total(), mm.limit());
        let mut seen = first.len();
        for b in cursor.by_ref() { let b = b.unwrap(); assert_eq!(b.cols[1][0], TermId(seen as u64)); seen += b.len() }
        assert_eq!(seen, 10_000, "the drained group was whole");
        drop(cursor);
        let operator = mm.reserve(Pool::Operator, want);
        assert!(operator.is_ok(), "once read, the group can go too");
        assert_eq!(mm.used(Pool::Cache), 0);
        assert!(mm.total() <= mm.limit(), "within the limit: {} of {}", mm.total(), mm.limit());
    }

    /// Across bases (#228): a new base's cache that asks the manager for room (`make_cache_room`) takes back the old
    /// base's unread group but never the one a cursor there is draining, and the total stays within the limit.
    #[test]
    fn cross_base_room_skips_the_group_being_read() {
        let mm = MemoryManager::new(4 * bytes(10_000));
        let old = SeekMemo::default();
        let read: Arc<Vec<[TermId; 3]>> = Arc::new((0..10_000u64).map(|i| [TermId(7), TermId(i), TermId(i)]).collect());
        assert!(old.insert_group(&mm, Perm::Sop, TermId(7), Arc::clone(&read), 1 << 20));
        assert!(old.insert_group(&mm, Perm::Sop, TermId(8), rows(10_000), 1 << 20));
        drop(read);
        let mut cursor = group_batches(old.group(Perm::Sop, TermId(7)).expect("cached"), None);
        let first = cursor.next().unwrap().unwrap();
        // The new base holds 1.5 groups' worth (an operator stands in for its other pools), then a miss needs one more
        // group: the shortfall is half a group, which only the old base's unread group can cover.
        let _new_base = mm.reserve(Pool::Operator, 3 * bytes(10_000) / 2).unwrap();
        assert!(mm.make_cache_room(bytes(10_000)), "the unread group covers the shortfall");
        assert!(old.group(Perm::Sop, TermId(8)).is_none(), "the old base's unread group was taken back");
        assert_eq!(mm.used(Pool::Cache), bytes(10_000), "the group being read stays charged");
        assert!(mm.total() + bytes(10_000) <= mm.limit(), "the miss fits: {} + {} of {}", mm.total(), bytes(10_000), mm.limit());
        // Asking for more than the unpinned caches hold evicts nothing and says no.
        assert!(!mm.make_cache_room(3 * bytes(10_000)), "the drained group cannot be taken");
        assert_eq!(mm.used(Pool::Cache), bytes(10_000));
        let mut seen = first.len();
        for b in cursor.by_ref() { let b = b.unwrap(); assert_eq!(b.cols[1][0], TermId(seen as u64)); seen += b.len() }
        assert_eq!(seen, 10_000, "the drained group was whole");
        assert!(mm.total() <= mm.limit());
    }

    /// The per-row and per-value reservation constants cover what the structures they reserve for really request
    /// (the allocator's count, peak included): a regroup's row vector grown by push, and a seek's distinct-value set
    /// filled in arbitrary order, each reserved in its steps.
    #[test]
    fn reservation_constants_cover_measured_heap() {
        use crate::test_heap as requested;
        let rows = 1usize << 20;
        let base = requested::reset_peak();
        let mut group: Vec<[TermId; 3]> = Vec::new();
        for i in 0..rows as u64 { group.push([TermId(i), TermId(i), TermId(i)]) }
        let peak = (requested::peak() - base) as usize;
        let reserved = rows.div_ceil(RESERVE_ROWS) * RESERVE_ROWS * RESERVED_ROW_BYTES;
        assert!(peak <= reserved, "row vector peak {peak} over its reservation {reserved}");
        drop(group);
        let values = 1usize << 20;
        let base = requested::reset_peak();
        let mut set = std::collections::BTreeSet::new();
        let mut x = 0x9e37_79b9_7f4a_7c15u64;
        while set.len() < values {
            x ^= x << 13; x ^= x >> 7; x ^= x << 17;
            set.insert(TermId(x));
        }
        let peak = (requested::peak() - base) as usize;
        let reserved = values.div_ceil(VALUE_STEP) * VALUE_STEP * VALUE_BYTES;
        assert!(peak <= reserved, "value set peak {peak} over its reservation {reserved}");
    }

    /// An insert the budget refuses (here a fixed split with a small cache share) is skipped, and nothing is charged.
    #[test]
    fn a_refused_insert_is_skipped() {
        let mm = MemoryManager::with_policy(1 << 20, Policy::Fixed, bytes(100));
        let memo = SeekMemo::default();
        assert!(!memo.insert_group(&mm, Perm::Ops, TermId(1), rows(200), 1 << 20));
        assert!(memo.group(Perm::Ops, TermId(1)).is_none());
        memo.remember_values(&mm, Perm::Ops, TermId(1), Arc::new(vec![TermId(1); 1000]));
        assert!(memo.values(Perm::Ops, TermId(1)).is_none());
        assert_eq!(mm.used(Pool::Cache), 0);
        assert!(memo.insert_group(&mm, Perm::Ops, TermId(2), rows(50), 1 << 20), "a group that fits the share is kept");
        assert_eq!(mm.used(Pool::Cache), bytes(50));
    }
}
