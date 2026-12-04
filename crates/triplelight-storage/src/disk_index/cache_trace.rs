//! Block-cache and storage-read counters for the traces (`TRIPLELIGHT_TRACE_BLOCK_CACHE`, `TRIPLELIGHT_TRACE_PHASES`):
//! process-wide, logging only, nothing reads them to answer a query. Shared by the index files' block cache and the
//! dictionary.
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, OnceLock};

// Instrumentation branch only: counters are process-wide and include concurrent
// work; a single-query run after background statistics has finished isolates it.
pub(crate) static TRACE_ENABLED: OnceLock<bool> = OnceLock::new();
pub(crate) static HITS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub(crate) static MISSES: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub(crate) static READS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub(crate) static BYTES: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub(crate) static EVICTIONS: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
pub fn cache_trace_enabled() -> bool {
    *TRACE_ENABLED.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_BLOCK_CACHE").is_some())
}
pub(crate) fn trace_dictionary(slot: usize, metric: usize, value: u64) {
    if !cache_trace_enabled() {
        return;
    }
    let counters = match metric {
        0 => &HITS,
        1 => &MISSES,
        2 => &READS,
        3 => &BYTES,
        4 => &EVICTIONS,
        _ => unreachable!(),
    };
    counters[slot].fetch_add(value, Ordering::Relaxed);
}
/// Trace slots: 0-5 the triple orders (`Perm::ALL`), 6 and 7 the dictionary lookups (by term, by ID), 8 the six
/// graph-first quad orders of a named-graph base together.
pub const TRACE_SLOTS: usize = 9;
/// The trace slot shared by the quad orders.
pub const QUAD_TRACE_SLOT: usize = 8;
/// Storage-read share for the phase trace (`TRIPLELIGHT_TRACE_PHASES`): time spent reading, checksumming, decoding
/// and validating blocks on a cache miss, [index blocks, dictionary blocks]. Cache hits are not counted. Process-wide
/// and summed over threads, so a parallel scan can exceed wall time; logging only, no answer depends on it.
pub(crate) static READ_NS: [AtomicU64; 2] = [const { AtomicU64::new(0) }; 2];
pub(crate) const READ_INDEX: usize = 0;
pub(crate) const READ_DICTIONARY: usize = 1;
pub(crate) fn read_share_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_PHASES").is_some())
}
/// Times one block read into `READ_NS[kind]` when the phase trace is on.
pub(crate) fn timed_read<T>(kind: usize, f: impl FnOnce() -> T) -> T {
    if !read_share_enabled() { return f() }
    let t = std::time::Instant::now();
    let out = f();
    READ_NS[kind].fetch_add(t.elapsed().as_nanos() as u64, Ordering::Relaxed);
    out
}
/// Block-read totals in microseconds since the last call, then reset: `[index, dictionary]`.
pub fn take_read_share() -> [u64; 2] { READ_NS.each_ref().map(|c| c.swap(0, Ordering::Relaxed) / 1000) }
/// Decoded index-block bytes cached now, per trace slot (index files only), over every open base: a level, not a
/// count, for the block-cache trace.
pub(crate) static RESIDENT: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
/// Block reads answered by a thread's memo (`block`), per trace slot, which the shard counters never see. With
/// `HITS` they give every block access a query makes, the count an encoded cache would decode on (#144). The memo hit
/// is the hottest path there is, so each thread counts on its own cache line and the trace sums them when it prints:
/// no shared atomic per hit, and nothing at all with tracing off.
pub(crate) type MemoHits = [AtomicU64; TRACE_SLOTS];
pub(crate) static MEMO_HIT_THREADS: std::sync::Mutex<Vec<Arc<MemoHits>>> = std::sync::Mutex::new(Vec::new());
thread_local! {
    pub(crate) static MEMO_HITS: Arc<MemoHits> = {
        let mine = Arc::new([const { AtomicU64::new(0) }; TRACE_SLOTS]);
        MEMO_HIT_THREADS.lock().unwrap_or_else(|p| p.into_inner()).push(Arc::clone(&mine));
        mine
    };
}
/// Memo hits over every thread since the last call, then reset.
pub fn take_memo_hits() -> [u64; TRACE_SLOTS] {
    let threads = MEMO_HIT_THREADS.lock().unwrap_or_else(|p| p.into_inner());
    std::array::from_fn(|i| threads.iter().map(|t| t[i].swap(0, Ordering::Relaxed)).sum())
}
/// Room-making in a shared budget, for the block-cache trace (#144): `[global calls, global CLOCK steps, local
/// evictions]` since the last call, then reset. Counted only while tracing.
pub(crate) static ROOM: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
/// Two-tier cache events per trace slot, for the block-cache trace: `[E hits, promotions, demotions]`.
pub(crate) static TIER: [[AtomicU64; TRACE_SLOTS]; 3] = [const { [const { AtomicU64::new(0) }; TRACE_SLOTS] }; 3];
/// Decoded bytes held by two-tier caches now, per trace slot (part of `RESIDENT`).
pub(crate) static RESIDENT_DECODED: [AtomicU64; TRACE_SLOTS] = [const { AtomicU64::new(0) }; TRACE_SLOTS];
/// Two-tier events since the last call, then reset: `[E hits, promotions, demotions]` per trace slot.
pub fn take_tier_trace() -> [[u64; TRACE_SLOTS]; 3] { TIER.each_ref().map(|t| t.each_ref().map(|c| c.swap(0, Ordering::Relaxed))) }
/// Decoded bytes of two-tier caches now, per trace slot.
pub fn cache_resident_decoded_bytes() -> [u64; TRACE_SLOTS] { RESIDENT_DECODED.each_ref().map(|c| c.load(Ordering::Relaxed)) }
pub fn take_room_trace() -> [u64; 3] { ROOM.each_ref().map(|c| c.swap(0, Ordering::Relaxed)) }
pub fn cache_resident_bytes() -> [u64; TRACE_SLOTS] { RESIDENT.each_ref().map(|c| c.load(Ordering::Relaxed)) }
pub fn cache_trace_snapshot() -> [[u64; 5]; TRACE_SLOTS] {
    std::array::from_fn(|i| {
        [
            HITS[i].load(Ordering::Relaxed),
            MISSES[i].load(Ordering::Relaxed),
            READS[i].load(Ordering::Relaxed),
            BYTES[i].load(Ordering::Relaxed),
            EVICTIONS[i].load(Ordering::Relaxed),
        ]
    })
}

