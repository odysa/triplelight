//! Process memory pressure (#192): a watchdog outside the executor samples what the process holds resident and reports
//! each sample here (`report`). Over the limit after the caches and the allocator gave back what they could, or when a
//! running query has needed that relief twice, the running query with the most live bytes is asked to stop: it unwinds
//! at its next interrupt check with `ResourceLimit` (HTTP 503) and the others continue. Process-drawn budgets register
//! their live counters here (`MemoryBudget::in_process`).
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::{Arc, Mutex, Weak};

/// What one watchdog sample found.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Pressure {
    /// At or under the stop threshold.
    Under,
    /// Was over it, and eviction plus the allocator's release brought the process back under.
    Relieved,
    /// Still over it after both.
    Over,
}

/// The query asked to stop (0: none).
static VICTIM: AtomicU64 = AtomicU64::new(0);
static NEXT_ID: AtomicU64 = AtomicU64::new(1);
/// Running queries: id, live-byte counter, and how many reliefs they have lived through.
static LIVE: Mutex<Vec<(u64, Weak<AtomicU64>, u32)>> = Mutex::new(Vec::new());

/// Registers a running query's live-byte counter; returns the id its checks compare with the victim.
pub(crate) fn register(used: &Arc<AtomicU64>) -> u64 {
    let id = NEXT_ID.fetch_add(1, Relaxed);
    let mut live = LIVE.lock().unwrap_or_else(|e| e.into_inner());
    live.retain(|(_, w, _)| w.strong_count() > 0);
    live.push((id, Arc::downgrade(used), 0));
    id
}

/// Records one watchdog sample. `Over`, or a second `Relieved` within some running query's lifetime, asks the running
/// query with the most live bytes to stop (unless an earlier victim is still running); `Under` clears the request.
/// Returns the victim chosen by this sample, with its live bytes.
pub fn report(pressure: Pressure) -> Option<(u64, u64)> {
    let mut live = LIVE.lock().unwrap_or_else(|e| e.into_inner());
    live.retain(|(_, w, _)| w.strong_count() > 0);
    let repeated = match pressure {
        Pressure::Under => { VICTIM.store(0, Relaxed); return None }
        Pressure::Relieved => live.iter_mut().fold(false, |any, (_, _, reliefs)| { *reliefs += 1; any || *reliefs >= 2 }),
        Pressure::Over => true,
    };
    let current = VICTIM.load(Relaxed);
    if !repeated || (current != 0 && live.iter().any(|(id, _, _)| *id == current)) { return None }
    let (id, bytes) = live.iter().filter_map(|(id, w, _)| w.upgrade().map(|u| (*id, u.load(Relaxed)))).max_by_key(|&(_, b)| b)?;
    VICTIM.store(id, Relaxed);
    Some((id, bytes))
}

/// Whether the query with `id` was asked to stop.
pub(crate) fn is_victim(id: u64) -> bool { id != 0 && VICTIM.load(Relaxed) == id }

#[cfg(test)]
mod tests {
    use super::*;

    /// One relief alone stops nothing; a second relief while the same query runs stops the largest query, and a later
    /// sample keeps that victim while it runs. (Victims are not re-picked here: other tests' budgets share the process.)
    #[test]
    fn a_second_relief_stops_the_largest_running_query() {
        let (small, large) = (Arc::new(AtomicU64::new(10)), Arc::new(AtomicU64::new(1 << 40)));
        let (s, l) = (register(&small), register(&large));
        assert_eq!(report(Pressure::Relieved), None, "one relief: the query may still fit");
        assert_eq!(report(Pressure::Relieved), Some((l, 1 << 40)));
        assert!(is_victim(l) && !is_victim(s));
        assert_eq!(report(Pressure::Over), None, "the victim is still running");
        report(Pressure::Under);
        assert!(!is_victim(l));
        drop((small, large));
    }
}
