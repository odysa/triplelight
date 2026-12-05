//! Process memory pressure (#192): a watchdog outside the executor samples what the process holds and, when it is over
//! the process limit after the caches and the allocator gave back what they could, picks the running query with the
//! largest live reservation. That query stops at its next interrupt check with `ResourceLimit` (HTTP 503); the others
//! continue. Budgets drawn from the process budget register here (`MemoryBudget::in_process`).
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex, Weak};

static NEXT_ID: AtomicU64 = AtomicU64::new(1);
/// The query asked to stop (0: none).
static VICTIM: AtomicU64 = AtomicU64::new(0);
static LIVE: Mutex<Vec<(u64, Weak<AtomicU64>)>> = Mutex::new(Vec::new());

/// Registers a running query's live-byte counter; returns the id its checks compare with `VICTIM`.
pub(crate) fn register(used: &Arc<AtomicU64>) -> u64 {
    let id = NEXT_ID.fetch_add(1, Relaxed);
    let mut live = LIVE.lock().unwrap_or_else(|e| e.into_inner());
    live.retain(|(_, w)| w.strong_count() > 0);
    live.push((id, Arc::downgrade(used)));
    id
}

/// Asks the running query with the most live bytes to stop, unless an earlier victim is still running. Returns the
/// victim's id and live bytes, or `None` when no query is running.
pub fn stop_largest() -> Option<(u64, u64)> {
    let live = LIVE.lock().unwrap_or_else(|e| e.into_inner());
    let running = |id: u64| live.iter().any(|(i, w)| *i == id && w.strong_count() > 0);
    let current = VICTIM.load(Relaxed);
    if current != 0 && running(current) { return None }
    let (id, bytes) = live.iter().filter_map(|(id, w)| w.upgrade().map(|u| (*id, u.load(Relaxed)))).max_by_key(|&(_, b)| b)?;
    VICTIM.store(id, Relaxed);
    Some((id, bytes))
}

/// The process is back under its limit: nobody needs to stop.
pub fn clear() { VICTIM.store(0, Relaxed) }

/// Whether the query with `id` was asked to stop.
pub(crate) fn is_victim(id: u64) -> bool { id != 0 && VICTIM.load(Relaxed) == id }

#[cfg(test)]
mod tests {
    use super::*;

    /// The largest running query is picked, and a second call keeps that victim while it runs. (Picking again after
    /// it finishes is not tested here: other tests' budgets run in this process and could be picked.)
    #[test]
    fn the_largest_running_query_is_stopped_first() {
        let (small, large) = (Arc::new(AtomicU64::new(10)), Arc::new(AtomicU64::new(1 << 40)));
        let (s, l) = (register(&small), register(&large));
        assert_eq!(stop_largest(), Some((l, 1 << 40)));
        assert!(is_victim(l) && !is_victim(s));
        assert_eq!(stop_largest(), None, "the victim is still running");
        clear();
        assert!(!is_victim(l) && !is_victim(s));
        drop((small, large));
    }
}
