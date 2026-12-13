//! Persistent reader threads for batched probe prefetch.
//!
//! The caller of [`run`] blocks on a plain condition variable while the readers work. It must not be a Rayon wait:
//! a Rayon worker of another pool that waits on a cross-pool latch keeps running jobs stolen from its own pool, and
//! each stolen executor morsel can prefetch again, nesting on one stack until it overflows.

use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex, OnceLock, mpsc};
use std::thread;

/// Upper bound on reads in flight for one batch, and the number of reader threads.
pub(super) const MAX_DEPTH: usize = 64;

type Job = Box<dyn FnOnce() + Send + 'static>;

static QUEUE: OnceLock<Option<Mutex<mpsc::Sender<Job>>>> = OnceLock::new();

fn queue() -> Option<&'static Mutex<mpsc::Sender<Job>>> {
    QUEUE
        .get_or_init(|| {
            let (tx, rx) = mpsc::channel::<Job>();
            let rx = Arc::new(Mutex::new(rx));
            for i in 0..MAX_DEPTH {
                let rx = Arc::clone(&rx);
                let spawned = thread::Builder::new().name(format!("triplelight-prefetch-{i}")).spawn(move || loop {
                    let job = match rx.lock() {
                        Ok(rx) => rx.recv(),
                        Err(_) => return,
                    };
                    match job {
                        Ok(job) => job(),
                        Err(_) => return,
                    }
                });
                if spawned.is_err() && i == 0 { return None }
            }
            Some(Mutex::new(tx))
        })
        .as_ref()
}

/// Counts helpers still running; the caller sleeps until it reaches zero.
struct Latch {
    left: Mutex<usize>,
    zero: Condvar,
}

impl Latch {
    fn done(&self) {
        let mut left = self.left.lock().unwrap_or_else(|e| e.into_inner());
        *left -= 1;
        if *left == 0 { self.zero.notify_all() }
    }
    fn wait(&self) {
        let mut left = self.left.lock().unwrap_or_else(|e| e.into_inner());
        while *left > 0 { left = self.zero.wait(left).unwrap_or_else(|e| e.into_inner()) }
    }
}

/// Calls `read(i)` once for every `i` in `0..len`, with up to `depth` calls in flight: the caller and up to
/// `depth - 1` reader threads take indices from a shared counter. Returns after every call has finished.
pub(super) fn run(len: usize, depth: usize, read: &(dyn Fn(usize) + Sync)) {
    if len == 0 { return }
    let next = AtomicUsize::new(0);
    let drain = || {
        loop {
            let i = next.fetch_add(1, Ordering::Relaxed);
            if i >= len { break }
            let _ = catch_unwind(AssertUnwindSafe(|| read(i)));
        }
    };
    let helpers = depth.clamp(1, MAX_DEPTH).min(len) - 1;
    let Some(queue) = queue().filter(|_| helpers > 0) else { return drain() };
    let latch = Arc::new(Latch { left: Mutex::new(helpers), zero: Condvar::new() });
    let drain_ref: &(dyn Fn() + Sync) = &drain;
    // SAFETY: every job submitted below ends with `latch.done()` (also when the read panics, which `drain` catches),
    // and this function does not return before `latch.wait()` sees all of them, so `drain` and what it borrows outlive
    // every use by a reader thread. A job that cannot be submitted is counted down here instead.
    let drain_static: &'static (dyn Fn() + Sync) = unsafe { std::mem::transmute(drain_ref) };
    {
        let tx = queue.lock().unwrap_or_else(|e| e.into_inner());
        for _ in 0..helpers {
            let latch_job = Arc::clone(&latch);
            let job: Job = Box::new(move || {
                drain_static();
                latch_job.done();
            });
            if tx.send(job).is_err() { latch.done() }
        }
    }
    drain();
    latch.wait();
}

#[cfg(test)]
mod tests {
    use std::sync::atomic::{AtomicUsize, Ordering};

    use super::run;

    #[test]
    fn every_index_is_read_once() {
        let hits: Vec<AtomicUsize> = (0..1000).map(|_| AtomicUsize::new(0)).collect();
        run(hits.len(), 32, &|i| {
            hits[i].fetch_add(1, Ordering::Relaxed);
        });
        assert!(hits.iter().all(|h| h.load(Ordering::Relaxed) == 1));
    }

    #[test]
    fn a_panicking_read_does_not_hang_or_skip_the_rest() {
        let hits = AtomicUsize::new(0);
        run(100, 8, &|i| {
            if i == 7 { panic!("read failed") }
            hits.fetch_add(1, Ordering::Relaxed);
        });
        assert_eq!(hits.load(Ordering::Relaxed), 99);
    }

    /// The q9 overflow: many small morsels of an outer Rayon pool, each prefetching, on small stacks. A Rayon
    /// cross-pool wait nested the morsels on one stack; a plain blocking wait never runs another morsel.
    #[test]
    fn prefetch_from_many_rayon_morsels_does_not_nest() {
        use rayon::prelude::*;
        let outer = rayon::ThreadPoolBuilder::new().num_threads(2).stack_size(256 * 1024).build().unwrap();
        let total = AtomicUsize::new(0);
        outer.install(|| (0..20_000).into_par_iter().with_max_len(1).for_each(|_| morsel(&total)));
        assert_eq!(total.load(Ordering::Relaxed), 80_000);
    }

    /// One morsel: 16 KiB of stack held across the prefetch, so nested morsels overflow the 256 KiB stack. Not
    /// inlined: inlined into Rayon's recursive splitter, the pad would be reserved at every split level in release
    /// builds and overflow without any nesting.
    #[inline(never)]
    fn morsel(total: &AtomicUsize) {
        let pad = [0u8; 16 * 1024];
        std::hint::black_box(&pad);
        run(4, 4, &|_| {
            total.fetch_add(1, Ordering::Relaxed);
        });
        std::hint::black_box(&pad);
    }
}
