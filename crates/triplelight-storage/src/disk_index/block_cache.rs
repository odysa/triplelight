//! The block cache of an index file (#105, #144): shards of blocks under CLOCK, alone or in a base's shared byte
//! budget, and for searchable files two tiers (encoded blocks searched in place, a small share kept decoded).
use super::cache_trace::*;
use crate::model::TermId;
use std::collections::{HashMap, VecDeque};
use std::io;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, OnceLock, RwLock};

/// Rows per block.
pub(crate) const BLOCK_ROWS: u64 = 256;
/// Bytes of one uncompressed row of width `N`.
pub(crate) const fn row_bytes(n: usize) -> u64 { n as u64 * 8 }

pub(crate) struct CacheShard<const N: usize> {
    /// Block id -> its cached tiers and CLOCK bits. The bits are atomic so hits need only the shard's read lock.
    pub(crate) entries: HashMap<u64, Entry<N>>,
    /// CLOCK over every entry: eviction drops both tiers.
    pub(crate) clock: VecDeque<u64>,
    /// Two-tier entries holding decoded rows, oldest promotion first (may hold ids since evicted or demoted).
    pub(crate) decoded: VecDeque<u64>,
    /// Bumped by `clear_cache`; a block read from disk is inserted only if no clear happened since its lookup began.
    pub(crate) generation: u64,
}
/// One cached block: decoded rows (D), and for a two-tier cache its verified encoded bytes and layout (E).
pub(crate) struct Entry<const N: usize> {
    pub(crate) rows: Option<Arc<Vec<[TermId; N]>>>,
    pub(crate) encoded: Option<Arc<Encoded<N>>>,
    /// Bytes charged for the tiers held.
    pub(crate) charged: u64,
    /// CLOCK referenced bit, set by every hit.
    pub(crate) referenced: AtomicBool,
    /// An E entry hit once since it was cached or demoted: the next hit may promote it.
    pub(crate) touched: AtomicBool,
    /// Recent hits, either tier (saturating; halved when CLOCK gives the entry a second chance and when it is
    /// demoted): a promotion into a full decoded tier must beat the entry it would demote (#192 admission).
    pub(crate) hits: AtomicU8,
}
impl<const N: usize> Entry<N> {
    /// Counts a hit, returning the new count.
    pub(crate) fn hit(&self) -> u8 { let h = self.hits.load(Ordering::Relaxed).saturating_add(1); self.hits.store(h, Ordering::Relaxed); h }
    pub(crate) fn age(&self) { self.hits.store(self.hits.load(Ordering::Relaxed) / 2, Ordering::Relaxed) }
}
/// A searchable block's verified bytes and its parsed layout, so a hit decodes without a read, a checksum or a
/// header parse.
#[doc(hidden)]
pub struct Encoded<const N: usize> {
    pub(crate) bytes: Box<[u8]>,
    pub(crate) layout: crate::block_codec::v6::Layout<N>,
}

impl<const N: usize> Encoded<N> {
    /// Bytes an E entry is charged: its block bytes, its layout, and the entry, map and CLOCK slots around it.
    pub(crate) fn charged(&self) -> u64 { (self.bytes.len() + std::mem::size_of::<Self>() + 16 + ENTRY_OVERHEAD) as u64 }
    pub(crate) fn decode(&self) -> io::Result<Vec<[TermId; N]>> { self.layout.view(&self.bytes).decode() }
}
/// Map entry, CLOCK slot and `Arc` header around a cached block, charged to an E entry (a decoded block's
/// charge has always been its rows only).
pub(crate) const ENTRY_OVERHEAD: usize = 96;
/// The share of a shared budget that decoded rows of two-tier caches may hold, over all files (the simulator's
/// 10%, #143/#144). `TRIPLELIGHT_DECODED_SHARE` (a percentage, 1-100) overrides it for experiments.
pub(crate) fn decoded_share_percent() -> u64 {
    static P: OnceLock<u64> = OnceLock::new();
    *P.get_or_init(|| std::env::var("TRIPLELIGHT_DECODED_SHARE").ok().and_then(|v| v.parse().ok()).filter(|p| (1..=100).contains(p)).unwrap_or(10))
}
/// How E entries are promoted to decoded (#144, #192 admission), from `TRIPLELIGHT_PROMOTE` (diagnostics until the
/// gate picks one): `0` never (every E hit is searched in place or decoded for that read only); `lfu` into a full
/// decoded tier only with more recent hits than the entry it would demote; anything else, the default (Kaiming
/// #192 75ad1e84), `free`: only into free decoded room, never demoting (gate N's dictionary rule, `6d96f4a9`).
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Promote { Never, FreeRoom, Frequency }
pub(crate) fn promote_mode() -> Promote {
    static MODE: OnceLock<Promote> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TRIPLELIGHT_PROMOTE").as_deref() {
        Ok("0") => Promote::Never,
        Ok("lfu") => Promote::Frequency,
        _ => Promote::FreeRoom,
    })
}
/// Two tiers for searchable files in a shared budget; `TRIPLELIGHT_TWO_TIER=0` keeps them decoded only.
pub(crate) fn two_tier_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| !matches!(std::env::var("TRIPLELIGHT_TWO_TIER").as_deref(), Ok("0")))
}

/// The block caches of one base's index files, sharing one byte budget (#105). Each file keeps a floor, half the
/// fixed share it had before, so a scan of one file cannot starve another; above the floors the budget goes to
/// whichever file's blocks stay hot. Room is made by one global CLOCK hand: it visits the files above their floor in
/// turn and advances that file's CLOCK one entry (a referenced block loses its bit, an unreferenced one is evicted),
/// so idle files' cold blocks go first and a hot file keeps its working set. The global hand is the expensive path
/// (a member upgrade and a `try_write` per step), so a file above its floor evicts from its own shard, under the lock
/// its insert holds, on all but every `GLOBAL_EVERY`th miss; a file at its floor always uses the global hand. Every shard is taken with `try_write`
/// only, never waiting, so no two caches can wait on each other; a busy shard is skipped. Concurrent misses can
/// overshoot the budget by a block each, as they already could.
pub(crate) struct SharedBlockBudget {
    pub(crate) capacity: u64,
    pub(crate) used: AtomicU64,
    /// The files registered so far; frozen into `sealed` once the base has opened them all.
    pub(crate) members: std::sync::Mutex<Vec<std::sync::Weak<dyn ClockMember>>>,
    /// The member list after `seal`: read on every miss at a full budget, with no lock and no allocation.
    pub(crate) sealed: OnceLock<Box<[std::sync::Weak<dyn ClockMember>]>>,
    pub(crate) hand: AtomicUsize,
    /// Decoded bytes of two-tier caches (part of `used`), and their cap (`decoded_share_percent` of `capacity`):
    /// read and charged only through `decoded_fits`, `decoded_over` and `charge_decoded`.
    decoded: AtomicU64,
    decoded_cap: u64,
}
/// A cache that `SharedBlockBudget` can take room from.
pub(crate) trait ClockMember: Send + Sync {
    /// Bytes this cache holds, and the floor below which it gives none.
    fn used(&self) -> u64;
    fn floor(&self) -> u64;
    /// Advances one shard's CLOCK by one entry, if that shard can be locked without waiting: the bytes evicted
    /// (0 when the entry kept a second chance), or `None` for a busy or empty shard.
    fn clock_step(&self) -> Option<u64>;
}
impl SharedBlockBudget {
    pub(crate) fn new(capacity: u64) -> Arc<Self> {
        Arc::new(SharedBlockBudget {
            capacity,
            used: AtomicU64::new(0),
            members: Default::default(),
            sealed: OnceLock::new(),
            hand: AtomicUsize::new(0),
            decoded: AtomicU64::new(0),
            decoded_cap: capacity / 100 * decoded_share_percent(),
        })
    }
    /// Counts `bytes` in (positive) or out.
    pub(crate) fn charge(&self, bytes: i64) {
        if bytes >= 0 { self.used.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.used.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
    }
    /// Counts decoded bytes of a two-tier cache in (positive) or out of the decoded tier (already in `charge`).
    pub(crate) fn charge_decoded(&self, bytes: i64) {
        if bytes >= 0 { self.decoded.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.decoded.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
    }
    /// Whether `more` decoded bytes fit under the decoded tier's cap.
    pub(crate) fn decoded_fits(&self, more: u64) -> bool { self.decoded.load(Ordering::Relaxed) + more <= self.decoded_cap }
    /// Whether the decoded tier holds more than its cap (a promotion then demotes).
    pub(crate) fn decoded_over(&self) -> bool { !self.decoded_fits(0) }
    /// Decoded bytes held now, and the decoded tier's cap (tests).
    #[cfg(test)]
    pub(crate) fn decoded_level(&self) -> (u64, u64) { (self.decoded.load(Ordering::Relaxed), self.decoded_cap) }
    /// Bytes charged now.
    #[cfg(test)]
    pub(crate) fn used(&self) -> u64 { self.used.load(Ordering::Relaxed) }
    pub(crate) fn register(&self, member: std::sync::Weak<dyn ClockMember>) {
        self.members.lock().unwrap_or_else(|p| p.into_inner()).push(member);
    }
    /// Freezes the member list once every file is registered, so `make_room` reads it without a lock. Called by the
    /// base after it has opened its index files; files registered later are not members.
    pub(crate) fn seal(&self) {
        let members = std::mem::take(&mut *self.members.lock().unwrap_or_else(|p| p.into_inner()));
        let _ = self.sealed.set(members.into_boxed_slice());
    }
    /// Evicts until `need` more bytes fit, or gives up after a bounded number of steps (busy shards, every file at
    /// its floor): the caller inserts anyway, a bounded overshoot. Before `seal` there is no room-making (the base is
    /// still opening, and nothing is cached yet).
    pub(crate) fn make_room(&self, need: u64) {
        if self.fits(need) { return }
        let Some(members) = self.sealed.get() else { return };
        if members.is_empty() { return }
        let trace = cache_trace_enabled();
        if trace { ROOM[0].fetch_add(1, Ordering::Relaxed); }
        // Two full CLOCK passes over every shard of every file at most (a second chance costs one pass).
        let steps = members.len() * CACHE_SHARDS * 2 * 64;
        for _ in 0..steps {
            if self.fits(need) { return }
            if trace { ROOM[1].fetch_add(1, Ordering::Relaxed); }
            let Some(m) = members[self.hand.fetch_add(1, Ordering::Relaxed) % members.len()].upgrade() else { continue };
            if m.used() <= m.floor() { continue }
            m.clock_step();
        }
    }
    /// Whether `need` more bytes fit now. Before `seal` everything fits (no room-making while the base opens).
    pub(crate) fn fits(&self, need: u64) -> bool {
        self.sealed.get().is_none() || self.used.load(Ordering::Relaxed) + need <= self.capacity
    }
}
/// Shards per index cache.
pub(crate) const CACHE_SHARDS: usize = 16;
/// In a full shared budget, a file above its floor takes room through the global hand on one miss in this many and
/// from its own shard on the rest (#144: the global hand on every miss cost BI's churn queries 4-7%).
const GLOBAL_EVERY: u64 = 8;
pub(crate) fn poisoned() -> io::Error { io::Error::other("index cache lock poisoned") }

/// One index file's block cache: shards of decoded blocks under CLOCK, alone (at most `shard_capacity` blocks per
/// shard) or in a base's `SharedBlockBudget` (`shared`: the budget and this file's floor in bytes).
/// One index file's block cache: shards under CLOCK, alone (at most `shard_capacity` blocks per shard, decoded) or in
/// a base's `SharedBlockBudget` (`shared`: the budget and this file's floor in bytes).
///
/// Two tiers (#144), for searchable (`RDFIDX06`) files in a shared budget: a miss caches the block's verified
/// encoded bytes and its parsed `v6::Layout` (E), at 0.6-1.9 KB per block instead of 6.1 KB decoded. A hit on an E
/// entry decodes it from memory (no read, no checksum); the second such hit promotes it, keeping the decoded rows
/// too (D, inclusive). D is capped at `DECODED_SHARE` of the budget over all files and demotes its oldest entries
/// in the inserting shard first, so the decoded working set stays small and hot. Evicting an entry drops both
/// tiers. Other files keep one tier, decoded, as before.
pub(crate) struct BlockCache<const N: usize> {
    pub(crate) shards: Vec<RwLock<CacheShard<N>>>,
    /// Bytes charged, over all shards and both tiers.
    pub(crate) bytes: AtomicU64,
    pub(crate) shared: Option<(Arc<SharedBlockBudget>, u64)>,
    /// Two tiers: the file is searchable and in a shared budget.
    pub(crate) encoded: bool,
    /// The shard `clock_step` visits next.
    pub(crate) hand: AtomicUsize,
    /// Inserts at a full shared budget while above the floor, for `GLOBAL_EVERY`.
    pub(crate) full_inserts: AtomicU64,
    pub(crate) trace_slot: Option<usize>,
}
/// A cache hit: decoded rows (D), or an encoded block (E) to decode, and whether this hit promotes it.
pub(crate) enum Hit<const N: usize> {
    Rows(Arc<Vec<[TermId; N]>>),
    Encoded(Arc<Encoded<N>>, bool),
}
impl<const N: usize> BlockCache<N> {
    /// Bytes one decoded block is charged.
    pub(crate) const BLOCK_BYTES: u64 = BLOCK_ROWS * row_bytes(N);
    pub(crate) fn new(shared: Option<(Arc<SharedBlockBudget>, u64)>, encoded: bool, trace_slot: Option<usize>) -> Self {
        BlockCache {
            shards: (0..CACHE_SHARDS).map(|_| RwLock::new(CacheShard { entries: HashMap::new(), clock: VecDeque::new(), decoded: VecDeque::new(), generation: 0 })).collect(),
            bytes: AtomicU64::new(0),
            encoded: encoded && shared.is_some() && two_tier_enabled(),
            shared,
            hand: AtomicUsize::new(0),
            full_inserts: AtomicU64::new(0),
            trace_slot,
        }
    }
    /// Counts `bytes` in (> 0) or out, here and in the shared budget.
    pub(crate) fn charge(&self, bytes: i64) {
        if bytes >= 0 { self.bytes.fetch_add(bytes as u64, Ordering::Relaxed); } else { self.bytes.fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        // A level for the trace only: kept while tracing (fixed per process), so it costs nothing otherwise.
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
        if let Some((budget, _)) = &self.shared { budget.charge(bytes) }
    }
    /// Counts decoded bytes of the two-tier cache in or out of the budget's D tier (already in `charge`).
    pub(crate) fn charge_decoded(&self, bytes: i64) {
        if let Some((budget, _)) = &self.shared { budget.charge_decoded(bytes) }
        if cache_trace_enabled() && let Some(i) = self.trace_slot {
            if bytes >= 0 { RESIDENT_DECODED[i].fetch_add(bytes as u64, Ordering::Relaxed); } else { RESIDENT_DECODED[i].fetch_sub(bytes.unsigned_abs(), Ordering::Relaxed); }
        }
    }
    pub(crate) fn shard(&self, id: u64) -> &RwLock<CacheShard<N>> { &self.shards[(id as usize) % self.shards.len()] }
    /// Whether block `id` is cached, in either tier (tests).
    #[cfg(test)]
    pub(crate) fn cache_holds(&self, id: u64) -> bool { self.shard(id).read().unwrap().entries.contains_key(&id) }
    /// Whether block `id` is cached decoded (tests).
    #[cfg(test)]
    pub(crate) fn holds_decoded(&self, id: u64) -> bool { self.shard(id).read().unwrap().entries.get(&id).is_some_and(|e| e.rows.is_some()) }
    /// A hit (shared read lock only, so concurrent readers of hot blocks don't serialize), or the shard's
    /// generation for the miss's later `insert`. An E hit marks the entry touched; a hit on an already touched E
    /// entry asks for promotion if it is admitted (`admits`).
    pub(crate) fn lookup(&self, id: u64) -> io::Result<Result<Hit<N>, u64>> {
        let cache = self.shard(id).read().map_err(|_| poisoned())?;
        if let Some(entry) = cache.entries.get(&id) {
            entry.referenced.store(true, Ordering::Relaxed);
            let hits = entry.hit();
            if let Some(rows) = &entry.rows {
                if cache_trace_enabled() && let Some(i) = self.trace_slot { HITS[i].fetch_add(1, Ordering::Relaxed); }
                return Ok(Ok(Hit::Rows(Arc::clone(rows))));
            }
            if let Some(encoded) = &entry.encoded {
                if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[0][i].fetch_add(1, Ordering::Relaxed); }
                let promote = entry.touched.swap(true, Ordering::Relaxed) && self.admits(&cache, hits);
                return Ok(Ok(Hit::Encoded(Arc::clone(encoded), promote)));
            }
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot { MISSES[i].fetch_add(1, Ordering::Relaxed); }
        Ok(Err(cache.generation))
    }
    /// Whether an E entry with `hits` recent hits may be promoted (#192 admission, scan resistance): always while the
    /// decoded tier has room; when it is full, only if it has more recent hits than the entry its promotion would
    /// demote (this shard's oldest decoded entry). Without this, a working set larger than the decoded tier
    /// decodes and demotes a block on nearly every second touch (q9: 105k pairs per request) while an in-place
    /// search of the encoded block would have served it.
    pub(crate) fn admits(&self, cache: &CacheShard<N>, hits: u8) -> bool {
        let mode = promote_mode();
        if mode == Promote::Never { return false }
        let Some((budget, _)) = &self.shared else { return true };
        if budget.decoded_fits(Self::BLOCK_BYTES) { return true }
        if mode == Promote::FreeRoom { return false }
        let victim = cache.decoded.iter().take(4).find_map(|v| cache.entries.get(v).filter(|e| e.rows.is_some()));
        victim.is_none_or(|v| hits > v.hits.load(Ordering::Relaxed))
    }
    /// Makes room for `need` bytes before inserting into shard `id`, as the shared budget asks: true if the caller
    /// should evict from its own shard, under the lock it takes (a file above its floor, on all but every
    /// `GLOBAL_EVERY`th such miss); otherwise the global hand made room already.
    pub(crate) fn room(&self, need: u64) -> bool {
        let Some((budget, floor)) = &self.shared else { return false };
        if budget.fits(need) { return false }
        let local = self.used() > *floor && !self.full_inserts.fetch_add(1, Ordering::Relaxed).is_multiple_of(GLOBAL_EVERY);
        if !local { budget.make_room(need) }
        local
    }
    /// Evicts from `cache` (this file's shard, write lock held) until `need` more bytes fit the budget, within two
    /// CLOCK passes: whether anything was evicted.
    pub(crate) fn evict_local(&self, cache: &mut CacheShard<N>, need: u64) -> bool {
        let Some((budget, _)) = &self.shared else { return false };
        let mut evicted = false;
        for _ in 0..=2 * cache.clock.len() {
            if budget.fits(need) { break }
            match self.step_locked(cache) { Some(true) => evicted = true, Some(false) => {} None => break }
        }
        if evicted && cache_trace_enabled() { ROOM[2].fetch_add(1, Ordering::Relaxed); }
        evicted
    }
    /// Caches a block read on a miss that saw `generation`: decoded `rows` for a one-tier cache, or `encoded` (E
    /// only) for a two-tier one. Alone, a full shard (`capacity` blocks) evicts its own cold blocks; in a shared
    /// budget, room is made as `room` says. A block another miss inserted meanwhile wins; a clear since
    /// `generation` leaves it uncached. Returns the rows the caller should use.
    pub(crate) fn insert(&self, id: u64, rows: Arc<Vec<[TermId; N]>>, encoded: Option<Encoded<N>>, generation: u64, capacity: usize) -> io::Result<Arc<Vec<[TermId; N]>>> {
        let encoded = encoded.filter(|_| self.encoded);
        // D on miss (#144 report): the miss already decoded the rows to validate the block, so while D is under its
        // cap they are kept as D straight away, with E beside them (inclusive, as after a promotion). Otherwise the
        // block's first two hits each decode it again (E hit, then the promoting hit), which a fresh server pays on
        // every block a query touches. Once D is full, misses go to E only, as before.
        let d_on_miss = encoded.is_some()
            && self.shared.as_ref().is_some_and(|(b, _)| b.decoded_fits(Self::BLOCK_BYTES));
        let bytes = encoded.as_ref().map_or(Self::BLOCK_BYTES, Encoded::charged) + if d_on_miss { Self::BLOCK_BYTES } else { 0 };
        let local = self.room(bytes);
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        if let Some(entry) = cache.entries.get(&id) {
            entry.referenced.store(true, Ordering::Relaxed);
            if let Some(cached) = &entry.rows { return Ok(Arc::clone(cached)) }
            return Ok(rows);
        }
        if cache.generation != generation { return Ok(rows) }
        if self.shared.is_none() {
            while cache.entries.len() >= capacity {
                if self.step_locked(&mut cache).is_none() { break }
            }
        }
        let evicted = local && self.evict_local(&mut cache, bytes);
        let entry = match encoded {
            Some(e) if d_on_miss => Entry { rows: Some(Arc::clone(&rows)), encoded: Some(Arc::new(e)), charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(true), hits: AtomicU8::new(1) },
            Some(e) => Entry { rows: None, encoded: Some(Arc::new(e)), charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false), hits: AtomicU8::new(1) },
            None => Entry { rows: Some(Arc::clone(&rows)), encoded: None, charged: bytes, referenced: AtomicBool::new(true), touched: AtomicBool::new(false), hits: AtomicU8::new(1) },
        };
        cache.entries.insert(id, entry);
        cache.clock.push_back(id);
        if d_on_miss { cache.decoded.push_back(id) }
        self.charge(bytes as i64);
        if d_on_miss {
            self.charge_decoded(Self::BLOCK_BYTES as i64);
            if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[1][i].fetch_add(1, Ordering::Relaxed); }
        }
        drop(cache);
        // This shard had nothing to give (empty, or emptied by the pass): take the room globally instead.
        if local && !evicted && let Some((budget, _)) = &self.shared { budget.make_room(0) }
        Ok(rows)
    }
    /// Keeps `rows`, decoded from E entry `id` by a promoting hit, as its D tier, then demotes this shard's oldest
    /// decoded entries while D is over its share. Two threads promoting one entry decode it twice; the first keeps
    /// its rows, the other's are only returned.
    pub(crate) fn promote(&self, id: u64, rows: &Arc<Vec<[TermId; N]>>) -> io::Result<()> {
        let Some((budget, _)) = &self.shared else { return Ok(()) };
        let mut cache = self.shard(id).write().map_err(|_| poisoned())?;
        let Some(entry) = cache.entries.get_mut(&id) else { return Ok(()) };
        if entry.rows.is_some() { return Ok(()) }
        entry.rows = Some(Arc::clone(rows));
        entry.charged += Self::BLOCK_BYTES;
        cache.decoded.push_back(id);
        self.charge(Self::BLOCK_BYTES as i64);
        self.charge_decoded(Self::BLOCK_BYTES as i64);
        if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[1][i].fetch_add(1, Ordering::Relaxed); }
        // Demote oldest-promoted first (FIFO: D is small and refilled by second touches), never the block just kept.
        let mut passes = cache.decoded.len();
        while budget.decoded_over() && passes > 0 {
            passes -= 1;
            let Some(old) = cache.decoded.pop_front() else { break };
            if old == id { cache.decoded.push_back(old); continue }
            if let Some(e) = cache.entries.get_mut(&old) && e.rows.take().is_some() {
                e.charged -= Self::BLOCK_BYTES;
                e.touched.store(false, Ordering::Relaxed);
                e.age();
                self.charge(-(Self::BLOCK_BYTES as i64));
                self.charge_decoded(-(Self::BLOCK_BYTES as i64));
                if cache_trace_enabled() && let Some(i) = self.trace_slot { TIER[2][i].fetch_add(1, Ordering::Relaxed); }
            }
        }
        // Making room for the decoded copy: as for an insert.
        if !budget.fits(0) {
            let local = self.room(0);
            if local { self.evict_local(&mut cache, 0); }
        }
        Ok(())
    }
    /// Empties every shard and bumps its generation, returning the blocks' bytes to the budget.
    pub(crate) fn clear(&self) -> io::Result<()> {
        for shard in &self.shards {
            let mut cache = shard.write().map_err(|_| poisoned())?;
            let (mut bytes, mut decoded) = (0u64, 0u64);
            for entry in cache.entries.values() {
                bytes += entry.charged;
                if entry.rows.is_some() && entry.encoded.is_some() { decoded += Self::BLOCK_BYTES }
            }
            self.charge(-(bytes as i64));
            self.charge_decoded(-(decoded as i64));
            cache.entries.clear();
            cache.clock.clear();
            cache.decoded.clear();
            cache.generation += 1;
        }
        Ok(())
    }
    /// One CLOCK step on `cache` (its write lock held): `Some(true)` evicted (both tiers), `Some(false)` a second
    /// chance.
    pub(crate) fn step_locked(&self, cache: &mut CacheShard<N>) -> Option<bool> {
        let old = cache.clock.pop_front()?;
        let referenced = cache.entries.get(&old).is_some_and(|e| { let r = e.referenced.swap(false, Ordering::Relaxed); if r { e.age() } r });
        if referenced {
            cache.clock.push_back(old);
            return Some(false);
        }
        if let Some(entry) = cache.entries.remove(&old) {
            self.charge(-(entry.charged as i64));
            if entry.rows.is_some() && entry.encoded.is_some() { self.charge_decoded(-(Self::BLOCK_BYTES as i64)) }
        }
        if cache_trace_enabled() && let Some(i) = self.trace_slot { EVICTIONS[i].fetch_add(1, Ordering::Relaxed); }
        Some(true)
    }
}
impl<const N: usize> ClockMember for BlockCache<N> {
    fn used(&self) -> u64 { self.bytes.load(Ordering::Relaxed) }
    fn floor(&self) -> u64 { self.shared.as_ref().map_or(0, |(_, floor)| *floor) }
    fn clock_step(&self) -> Option<u64> {
        let shard = &self.shards[self.hand.fetch_add(1, Ordering::Relaxed) % self.shards.len()];
        let mut cache = shard.try_write().ok()?;
        let before = self.bytes.load(Ordering::Relaxed);
        self.step_locked(&mut cache).map(|_| before.saturating_sub(self.bytes.load(Ordering::Relaxed)))
    }
}
