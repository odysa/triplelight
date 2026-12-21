//! This executable alone counts allocation API calls. The three counters
//! include all threads. The fixture runs one synchronous query at a time.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

static CALLS: AtomicU64 = AtomicU64::new(0);
static BYTES: AtomicU64 = AtomicU64::new(0);
static RESIZES: AtomicU64 = AtomicU64::new(0);

struct Counted;

#[global_allocator]
static ALLOCATOR: Counted = Counted;

fn accepted(ptr: *mut u8, bytes: usize, resize: bool) -> *mut u8 {
    if !ptr.is_null() {
        CALLS.fetch_add(1, Relaxed);
        BYTES.fetch_add(bytes as u64, Relaxed);
        if resize {
            RESIZES.fetch_add(1, Relaxed);
        }
    }
    ptr
}

// SAFETY: all calls are forwarded unchanged to the same system allocator.
// The observer only adds to statically initialized atomics. It neither
// allocates nor dereferences any pointer and cannot unwind.
unsafe impl GlobalAlloc for Counted {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: the caller provides a valid, nonzero allocation layout.
        accepted(unsafe { System.alloc(layout) }, layout.size(), false)
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        // SAFETY: the same contract applies to the zeroed allocation.
        accepted(unsafe { System.alloc_zeroed(layout) }, layout.size(), false)
    }

    unsafe fn realloc(&self, ptr: *mut u8, old: Layout, size: usize) -> *mut u8 {
        // SAFETY: this allocator forwards every allocation to System and
        // the caller supplies the original layout and valid new size.
        accepted(unsafe { System.realloc(ptr, old, size) }, size, true)
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        // SAFETY: the caller returns a live allocation with its layout.
        unsafe { System.dealloc(ptr, layout) }
    }
}

pub(super) fn measure<T>(f: impl FnOnce() -> T) -> (T, u64, u64, u64) {
    let before = (
        CALLS.load(Relaxed),
        BYTES.load(Relaxed),
        RESIZES.load(Relaxed),
    );
    let result = f();
    let calls = CALLS.load(Relaxed).checked_sub(before.0).unwrap();
    let bytes = BYTES.load(Relaxed).checked_sub(before.1).unwrap();
    let resized = RESIZES.load(Relaxed).checked_sub(before.2).unwrap();
    (result, calls, bytes, resized)
}
