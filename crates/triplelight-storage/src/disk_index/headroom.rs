//! The I/O headroom of the bases sharing a memory manager (moved here from `triplelight_core::memory`, its only
//! user being storage). The manager keeps it in its per-manager `storage_slot`.
use crate::memory_manager::{MemoryManager, NeedSpill, Pool, Reservation};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;

/// `ReadHeadroom::reserve`: reading threads' buffers held inside the limit for the life of the bases sharing
/// it, so a block read the cap refuses otherwise (cache full of pinned or floor bytes) is read within it.
#[derive(Debug)]
pub(crate) struct ReadHeadroom {
    slots: usize,
    /// Each thread's slot per class of read (index, dictionary), payload only.
    class_bytes: [usize; 2],
    /// Each thread's decompression context, beside its slots.
    context: usize,
    /// Tests: reads through the headroom so far, and their bytes.
    #[cfg(test)]
    uses: AtomicUsize,
    #[cfg(test)]
    use_bytes: AtomicUsize,
    /// Slots of each class in use now, never more than `slots` (the count fixed at open): a thread beyond it (a read
    /// pool grown after open) is refused a slot rather than reading past what was reserved.
    active: [AtomicUsize; 2],
    _hold: Reservation,
}
impl ReadHeadroom {
    /// The I/O headroom for reads the cap refuses otherwise: `slots` buffers of `slot_bytes`, one per thread that can
    /// read, charged inside the limit (`Pool::Pipeline`) when the first base opens, before its directories, caches or
    /// any operator, and shared by every later base on this manager (a larger request replaces it for later opens).
    /// A thread holds at most one block read through it at a time (such a block is never cached or kept by a
    /// cursor), so the headroom is never passed and nobody waits for it. Refused when the limit cannot hold it.
    pub(crate) fn reserve(memory: &Arc<MemoryManager>, slots: usize, class_bytes: [usize; 2], context: usize) -> Result<Arc<ReadHeadroom>, NeedSpill> {
        // The manager's slot keeps the headroom for every base on it. The reservation runs outside the slot's lock
        // (two opens racing both charge theirs, each released with its bases).
        memory.storage_slot_or_insert(
            |h: &ReadHeadroom| {
                h.slots >= slots && h.class_bytes[0] >= class_bytes[0] && h.class_bytes[1] >= class_bytes[1] && h.context >= context
            },
            || {
                let per_thread = class_bytes[0] + class_bytes[1] + context;
                let hold = memory.reserve(Pool::Pipeline, slots * per_thread)?;
                eprintln!("memory: I/O headroom {} bytes ({slots} reading threads x (index {} + dictionary {} + zstd context {context})), inside the limit of {}",
                    slots * per_thread, class_bytes[0], class_bytes[1], memory.limit());
                Ok(Arc::new(ReadHeadroom {
                    slots,
                    class_bytes,
                    context,
                    #[cfg(test)]
                    uses: AtomicUsize::new(0),
                    #[cfg(test)]
                    use_bytes: AtomicUsize::new(0),
                    active: [AtomicUsize::new(0), AtomicUsize::new(0)],
                    _hold: hold,
                }))
            },
        )
    }
    /// The reading threads this headroom was reserved for (fixed at open).
    pub fn slots(&self) -> usize { self.slots }
    /// Takes one slot of `class` if fewer than `slots` are in use; `false` when every reserved slot is.
    pub fn acquire(&self, class: usize) -> bool {
        self.active[class].try_update(Ordering::AcqRel, Ordering::Acquire, |n| (n < self.slots).then_some(n + 1)).is_ok()
    }
    /// Returns a slot `acquire` took.
    pub fn release(&self, class: usize) { self.active[class].fetch_sub(1, Ordering::AcqRel); }
    /// The bytes held for it: every thread's slots and context.
    pub fn bytes(&self) -> usize { self.slots * self.per_thread() }
    /// One thread's share: a slot per class and its decompression context.
    pub fn per_thread(&self) -> usize { self.class_bytes[0] + self.class_bytes[1] + self.context }
    /// One thread's slot payload for read class `class` (0 index, 1 dictionary).
    pub fn class_bytes(&self, class: usize) -> usize { self.class_bytes[class] }
    /// Tests: counts one read through the headroom of `bytes`.
    #[cfg(test)]
    pub fn record(&self, bytes: usize) {
        self.uses.fetch_add(1, Ordering::Relaxed);
        self.use_bytes.fetch_add(bytes, Ordering::Relaxed);
    }
    /// Tests: reads through the headroom so far, and their bytes.
    #[cfg(test)]
    pub fn uses(&self) -> (usize, usize) { (self.uses.load(Ordering::Relaxed), self.use_bytes.load(Ordering::Relaxed)) }
}
