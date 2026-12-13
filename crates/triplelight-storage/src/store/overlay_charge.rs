//! The update delta's charge in the process memory budget (L3 `Pool::Overlay`): a commit reserves its delta's
//! estimated bytes before it is appended, and is refused (`ErrorKind::OutOfMemory`, nothing appended) when the
//! budget cannot give them, so a store whose compaction cannot run gets backpressure instead of growing until the
//! process is killed. Compaction releases the charge when it installs the new base.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};

use crate::memory_manager::{MemoryManager, Pool, Reservation};

/// Delta bytes charged per byte of a record's WAL text: the delta holds each change's terms and its row in several
/// orders, about twice the text (a development estimate; the charge only has to bound growth, not match it).
const BYTES_PER_WAL_BYTE: usize = 2;
/// The overlay's share of the budget: past it, the server compacts after an update.
const SHARE_DIVISOR: usize = 4;

pub(crate) struct OverlayCharge {
    memory: Arc<MemoryManager>,
    reservation: Mutex<Option<Reservation>>,
    refused: AtomicU64,
    /// The last compaction was refused because the new base did not fit beside the current one: retrying a commit
    /// will not help until memory is raised or the store shrinks.
    compaction_blocked: AtomicBool,
}

impl OverlayCharge {
    pub(crate) fn new(memory: Arc<MemoryManager>) -> Self {
        let reservation = Mutex::new(memory.try_reserve(Pool::Overlay, 0));
        OverlayCharge { memory, reservation, refused: AtomicU64::new(0), compaction_blocked: AtomicBool::new(false) }
    }

    /// Reserves the delta bytes of a record whose WAL text is `wal_bytes` long, or refuses the commit.
    pub(crate) fn admit(&self, wal_bytes: usize) -> std::io::Result<()> {
        let more = wal_bytes.saturating_mul(BYTES_PER_WAL_BYTE);
        let mut reservation = self.reservation.lock().unwrap_or_else(|e| e.into_inner());
        let Some(r) = reservation.as_mut() else { return Ok(()) };
        r.try_grow(more).map_err(|need| {
            self.refused.fetch_add(1, Ordering::Relaxed);
            let why = if self.swap_refused() {
                "compaction refused: the new base does not fit the memory budget beside the current one; retrying \
                 will not help until memory is raised or the store shrinks"
            } else {
                "overlay full; retry after compaction"
            };
            std::io::Error::new(std::io::ErrorKind::OutOfMemory, format!(
                "{why} (the commit needs {} more bytes, {} available in the memory budget of {} bytes, overlay holds {})",
                need.requested, need.available, self.memory.limit(), r.bytes()
            ))
        })
    }

    /// Charges a record replayed from the WAL at open, as far as the budget allows: the records are already durable,
    /// so the open never fails here, and the server compacts once the overlay is over its share.
    pub(crate) fn admit_replayed(&self, wal_bytes: usize) { let _ = self.admit(wal_bytes); }

    /// Gives back what `admit` reserved for a record that was then not appended (a fence write failed).
    pub(crate) fn release(&self, wal_bytes: usize) {
        let mut reservation = self.reservation.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(r) = reservation.as_mut() { r.shrink(wal_bytes.saturating_mul(BYTES_PER_WAL_BYTE)) }
    }
    /// Notes a failed compaction: one refused for memory (the new base does not fit beside the current one) blocks
    /// compaction until one succeeds (`reset`), and commits refused meanwhile say that retrying will not help.
    pub(crate) fn compaction_failed(&self, e: &std::io::Error) {
        if e.kind() == std::io::ErrorKind::OutOfMemory { self.compaction_blocked.store(true, Ordering::Relaxed) }
    }
    fn swap_refused(&self) -> bool { self.compaction_blocked.load(Ordering::Relaxed) }

    /// After compaction: the new overlay holds only the records carried into the new WAL (`wal_bytes` of text).
    pub(crate) fn reset(&self, wal_bytes: usize) {
        self.compaction_blocked.store(false, Ordering::Relaxed);
        let mut reservation = self.reservation.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(r) = reservation.as_mut() {
            let keep = wal_bytes.saturating_mul(BYTES_PER_WAL_BYTE).min(r.bytes());
            r.shrink(r.bytes() - keep);
        }
    }

    /// Bytes the overlay holds in the budget.
    pub(crate) fn bytes(&self) -> usize {
        self.reservation.lock().unwrap_or_else(|e| e.into_inner()).as_ref().map_or(0, Reservation::bytes)
    }
    /// Commits refused because the overlay could not grow.
    pub(crate) fn refused(&self) -> u64 { self.refused.load(Ordering::Relaxed) }
    /// Whether the overlay holds more than its share of the budget.
    pub(crate) fn over_share(&self) -> bool { self.bytes() > self.memory.limit() / SHARE_DIVISOR }
}

impl super::Store {
    /// Bytes the update delta holds in the process memory budget (L3), for the server's stats.
    pub fn overlay_bytes(&self) -> usize { self.overlay_charge.bytes() }
    /// Commits refused because the memory budget could not hold their delta (backpressure), for the server's stats.
    pub fn refused_commits(&self) -> u64 { self.overlay_charge.refused() }
    /// Whether the delta holds more than its share of the memory budget: the server compacts after an update then.
    pub fn overlay_over_share(&self) -> bool { self.overlay_charge.over_share() }
    /// Whether the last compaction was refused because the new base did not fit beside the current one: a commit
    /// refused for memory then will not succeed on retry (the server sends no Retry-After).
    pub fn compaction_refused_for_memory(&self) -> bool { self.overlay_charge.swap_refused() }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_full_budget_refuses_and_a_reset_releases() {
        let memory = MemoryManager::new(1000);
        let charge = OverlayCharge::new(Arc::clone(&memory));
        charge.admit(200).unwrap();
        assert_eq!((charge.bytes(), memory.used(Pool::Overlay)), (400, 400));
        assert!(charge.over_share());
        let err = charge.admit(400).unwrap_err();
        assert_eq!(err.kind(), std::io::ErrorKind::OutOfMemory);
        assert!(err.to_string().contains("overlay full; retry"), "{err}");
        assert_eq!((charge.bytes(), charge.refused()), (400, 1), "a refused commit charges nothing");
        charge.compaction_failed(&std::io::Error::from(std::io::ErrorKind::OutOfMemory));
        let err = charge.admit(400).unwrap_err();
        assert!(err.to_string().contains("retrying will not help"), "{err}");
        charge.release(100);
        assert_eq!(charge.bytes(), 200, "a record not appended gives its bytes back");
        charge.reset(10);
        assert_eq!((charge.bytes(), memory.used(Pool::Overlay), charge.swap_refused()), (20, 20, false));
        drop(charge);
        assert_eq!(memory.total(), 0);
    }

    /// Backpressure end to end: a commit the overlay's budget cannot hold is refused whole (nothing visible, nothing
    /// appended), and compaction releases the charge so commits are accepted again.
    #[test]
    fn a_store_refuses_what_its_overlay_cannot_hold_until_compaction() {
        use super::super::{Change, Store, Triple};
        use triplelight_rdf::NamedNode;
        let dir = std::env::temp_dir().join(format!("rdf-overlay-charge-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let mut store = Store::open(&dir, None, 1).unwrap();
        let memory = MemoryManager::new(4096);
        store.overlay_charge = OverlayCharge::new(Arc::clone(&memory));
        let t = |k: u32| Triple::new(NamedNode::new(format!("urn:s{k}")).unwrap(), NamedNode::new("urn:p").unwrap(), NamedNode::new("urn:o").unwrap());
        store.commit(&[(Change::Insert, t(0))]).unwrap();
        assert!(store.overlay_bytes() > 0);
        let many: Vec<_> = (1..200).map(|k| (Change::Insert, t(k))).collect();
        let err = store.commit(&many).unwrap_err();
        assert_eq!(err.kind(), std::io::ErrorKind::OutOfMemory);
        assert_eq!((store.snapshot().delta_len(), store.refused_commits()), (1, 1), "the refused commit left no trace");
        store.compact().unwrap();
        assert_eq!((store.overlay_bytes(), memory.used(Pool::Overlay)), (0, 0), "compaction releases the overlay");
        store.commit(&[(Change::Insert, t(1))]).unwrap();
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
