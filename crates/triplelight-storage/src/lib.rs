//! TripleLight storage: the in-memory and on-disk triple stores, the term dictionary, and the durable store (WAL,
//! overlay, compaction) in `store`.
// Paths used throughout this crate (`crate::model`, `crate::storage::Snapshot`, ...).
pub(crate) use triplelight_core::model;
pub use triplelight_core::storage::{Dictionary, Probe, Snapshot, StorageError};
pub(crate) mod storage { pub use crate::*; }
#[cfg(test)]
pub(crate) use triplelight_exec as exec;
/// The storage crate's test allocator: counts the bytes each thread has requested and not yet freed, and the highest
/// that count reached since `reset_peak`, so a test can compare a charge with the heap it stands for. Requested sizes
/// only: allocator rounding and retained free pages are not seen.
#[cfg(test)]
mod test_heap {
    use std::alloc::{GlobalAlloc, Layout, System};
    use std::cell::Cell;
    thread_local! {
        static NET: Cell<isize> = const { Cell::new(0) };
        static PEAK: Cell<isize> = const { Cell::new(0) };
    }
    pub(crate) struct Counting;
    fn add(n: isize) {
        let _ = NET.try_with(|net| {
            let now = net.get() + n;
            net.set(now);
            let _ = PEAK.try_with(|peak| if now > peak.get() { peak.set(now) });
        });
    }
    unsafe impl GlobalAlloc for Counting {
        unsafe fn alloc(&self, layout: Layout) -> *mut u8 { add(layout.size() as isize); unsafe { System.alloc(layout) } }
        unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 { add(layout.size() as isize); unsafe { System.alloc_zeroed(layout) } }
        unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) { add(-(layout.size() as isize)); unsafe { System.dealloc(ptr, layout) } }
        unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
            add(new_size as isize - layout.size() as isize);
            unsafe { System.realloc(ptr, layout, new_size) }
        }
    }
    #[global_allocator]
    static COUNTING: Counting = Counting;
    /// Bytes this thread holds now (requested less freed).
    pub(crate) fn net() -> isize { NET.with(Cell::get) }
    /// Starts a new peak at the current holding and returns that holding.
    pub(crate) fn reset_peak() -> isize { let now = net(); PEAK.with(|peak| peak.set(now)); now }
    /// The highest holding since the last `reset_peak`.
    pub(crate) fn peak() -> isize { PEAK.with(Cell::get) }
}

pub mod store;
pub use store::wide_tables;

#[cfg(all(test, feature = "rdf-12"))]
mod rdf12_tests;

mod memory;
pub mod process_limit {
    //! The process memory limit (L3, Kaiming 20925391): the one budget every cache, resident structure, overlay and query
    //! operator in this process shares (`process_memory`). The block and dictionary caches take a share of it (by default
    //! at most half; `set_cache_budget_mb` caps the share), and `MemoryManager::limit` is this limit, never the cache's.

    use std::sync::atomic::{AtomicUsize, Ordering};

    /// Taken off a cgroup limit for what the budget does not count (allocator slack, thread stacks, the binary itself):
    /// 64 MiB, or a quarter of the cgroup limit if that is smaller.
    pub const HEADROOM_BYTES: u64 = 64 << 20;

    static MEMORY_MB_OVERRIDE: AtomicUsize = AtomicUsize::new(0);

    /// Sets the process limit (`--memory-mb`) before the first store opens; it then wins over the cgroup and RAM defaults.
    pub fn set_memory_limit_mb(mb: usize) -> std::io::Result<()> {
        if mb == 0 { return Err(std::io::Error::new(std::io::ErrorKind::InvalidInput, "memory limit must be nonzero")) }
        crate::refuse_after_fixed_split("the memory limit")?;
        MEMORY_MB_OVERRIDE.store(mb, Ordering::Relaxed);
        Ok(())
    }

    /// The process limit, where it came from, and the headroom taken off it.
    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub struct ProcessLimit { pub bytes: u64, pub source: &'static str, pub headroom: u64 }

    impl std::fmt::Display for ProcessLimit {
        fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
            write!(f, "memory limit {} MiB ({}, headroom {} MiB)", self.bytes >> 20, self.source, self.headroom >> 20)
        }
    }

    /// The limit this process runs under now (`--memory-mb`, else the cgroup's limit less headroom, else half of physical
    /// memory, else twice the cache budget). Servers log it at startup.
    pub fn process_limit() -> ProcessLimit {
        static MACHINE: std::sync::OnceLock<(Option<u64>, Option<u64>)> = std::sync::OnceLock::new();
        let (cgroup, physical) = *MACHINE.get_or_init(|| (cgroup_limit_bytes(), physical_memory_bytes()));
        // Debug builds only: an exact byte limit, so a CLI test can make a tiny store's directories exceed it.
        #[cfg(debug_assertions)]
        if let Some(bytes) = std::env::var("TRIPLELIGHT_TEST_MEMORY_LIMIT_BYTES").ok().and_then(|v| v.parse::<u64>().ok()) {
            return ProcessLimit { bytes, source: "test override (debug builds only)", headroom: 0 };
        }
        let mb = MEMORY_MB_OVERRIDE.load(Ordering::Relaxed);
        limit_from((mb != 0).then_some(mb as u64), cgroup, physical)
    }

    fn limit_from(override_mb: Option<u64>, cgroup: Option<u64>, physical: Option<u64>) -> ProcessLimit {
        if let Some(mb) = override_mb { return ProcessLimit { bytes: mb << 20, source: "--memory-mb", headroom: 0 } }
        if let Some(raw) = cgroup {
            let headroom = HEADROOM_BYTES.min(raw / 4);
            return ProcessLimit { bytes: raw - headroom, source: "cgroup memory limit", headroom };
        }
        if let Some(total) = physical { return ProcessLimit { bytes: total / 2, source: "half of physical memory", headroom: 0 } }
        ProcessLimit { bytes: 512 << 20, source: "fixed default (no memory information)", headroom: 0 }
    }

    /// The tightest cgroup memory limit on this process (Linux), if any.
    fn cgroup_limit_bytes() -> Option<u64> {
        #[cfg(target_os = "linux")]
        {
            let groups = std::fs::read_to_string("/proc/self/cgroup").ok()?;
            return cgroup_memory_limit(&groups, &|path| std::fs::read_to_string(path).ok());
        }
        #[allow(unreachable_code)]
        None
    }

    /// Memory available to this process in bytes, if it can be determined: macOS `sysctl hw.memsize`; Linux
    /// `/proc/meminfo` `MemTotal`, capped by the process's cgroup memory limit (a container or a `systemd-run` scope), so
    /// the default cache and build budgets fit inside the limit.
    /// Computed once per process. On macOS this spawns `sysctl`, and a child process may briefly share the parent's
    /// open file descriptions until it execs; spawning on every disk open made it likely that a concurrently closed
    /// database's directory lock (flock) outlived its close for a few milliseconds. Caching removes this repeated
    /// source; it does not make immediate reopen race-free against the first call or any other child spawned by the
    /// process.
    pub fn physical_memory_bytes() -> Option<u64> {
        static MEMORY: std::sync::OnceLock<Option<u64>> = std::sync::OnceLock::new();
        *MEMORY.get_or_init(read_physical_memory_bytes)
    }

    /// The tightest memory limit on the process's cgroups, from `/proc/self/cgroup` (`groups`) and the files `read` returns:
    /// cgroup v2 `memory.max` of the process's group and of each ancestor, or cgroup v1 `memory.limit_in_bytes`. `None` if
    /// there is no numeric limit (`max`, or nothing readable). A v1 "unlimited" value is a huge number, which the caller's
    /// `min` with `MemTotal` makes harmless.
    #[cfg_attr(not(target_os = "linux"), allow(dead_code))]
    fn cgroup_memory_limit(groups: &str, read: &dyn Fn(&str) -> Option<String>) -> Option<u64> {
        let number = |file: String| read(&file).and_then(|t| t.trim().parse::<u64>().ok());
        let mut tightest: Option<u64> = None;
        for line in groups.lines() {
            let mut parts = line.splitn(3, ':');
            let (Some(_), Some(controllers), Some(path)) = (parts.next(), parts.next(), parts.next()) else { continue };
            let path = path.trim_end_matches('/');
            let limits: Vec<u64> = if controllers.is_empty() {
                // v2: "0::/a/b". The group and every ancestor up to the root can carry a limit.
                let mut dir = path.to_string();
                let mut found = Vec::new();
                loop {
                    found.extend(number(format!("/sys/fs/cgroup{dir}/memory.max")));
                    match dir.rfind('/') { Some(i) => dir.truncate(i), None => break }
                }
                found
            } else if controllers.split(',').any(|c| c == "memory") {
                // The group's own path, or, inside a v1 container whose memory mount is its own group, the mount root.
                let own = number(format!("/sys/fs/cgroup/memory{path}/memory.limit_in_bytes"));
                own.or_else(|| number("/sys/fs/cgroup/memory/memory.limit_in_bytes".to_string())).into_iter().collect()
            } else {
                Vec::new()
            };
            for limit in limits { tightest = Some(tightest.map_or(limit, |t| t.min(limit))) }
        }
        tightest
    }

    fn read_physical_memory_bytes() -> Option<u64> {
        #[cfg(target_os = "macos")]
        {
            let out = std::process::Command::new("/usr/sbin/sysctl")
                .args(["-n", "hw.memsize"])
                .output()
                .ok()?;
            if !out.status.success() {
                return None;
            }
            return String::from_utf8_lossy(&out.stdout)
                .trim()
                .parse::<u64>()
                .ok();
        }
        #[cfg(target_os = "linux")]
        {
            let info = std::fs::read_to_string("/proc/meminfo").ok()?;
            let kb: u64 = info
                .lines()
                .find(|l| l.starts_with("MemTotal:"))?
                .split_whitespace()
                .nth(1)?
                .parse()
                .ok()?;
            let total = kb * 1024;
            let groups = std::fs::read_to_string("/proc/self/cgroup").unwrap_or_default();
            let limit = cgroup_memory_limit(&groups, &|path| std::fs::read_to_string(path).ok());
            return Some(limit.map_or(total, |limit| limit.min(total)));
        }
        #[allow(unreachable_code)]
        None
    }

    #[cfg(test)]
    mod tests {
        use super::{HEADROOM_BYTES, cgroup_memory_limit, limit_from};

        #[test]
        fn the_limit_prefers_the_flag_then_the_cgroup_then_half_of_memory() {
            let gib = 1u64 << 30;
            assert_eq!(limit_from(Some(300), Some(gib), Some(16 * gib)).bytes, 300 << 20, "--memory-mb wins");
            let cgroup = limit_from(None, Some(480 << 20), Some(16 * gib));
            assert_eq!((cgroup.bytes, cgroup.headroom), ((480 << 20) - HEADROOM_BYTES, HEADROOM_BYTES), "cgroup less headroom");
            assert_eq!(limit_from(None, Some(128 << 20), None).headroom, 32 << 20, "a small cgroup keeps three quarters");
            assert_eq!(limit_from(None, None, Some(16 * gib)).bytes, 8 * gib, "half of physical memory");
            assert!(limit_from(None, None, None).bytes > 0);
        }
        /// The cgroup limit is the tightest `memory.max` on the group or an ancestor (v2), or the v1 memory controller's
        /// limit; `max` or a missing file means no limit.
        #[test]
        fn cgroup_memory_limit_takes_the_tightest_limit() {
            let files = |entries: &'static [(&'static str, &'static str)]| move |path: &str| {
                entries.iter().find(|(p, _)| *p == path).map(|(_, v)| v.to_string())
            };
            let v2 = files(&[
                ("/sys/fs/cgroup/system.slice/bench.scope/memory.max", "8589934592\n"),
                ("/sys/fs/cgroup/system.slice/memory.max", "max\n"),
                ("/sys/fs/cgroup/memory.max", "max\n"),
            ]);
            assert_eq!(cgroup_memory_limit("0::/system.slice/bench.scope\n", &v2), Some(8 << 30));
            let parent = files(&[("/sys/fs/cgroup/a/memory.max", "4294967296"), ("/sys/fs/cgroup/a/b/memory.max", "max")]);
            assert_eq!(cgroup_memory_limit("0::/a/b", &parent), Some(4 << 30), "an ancestor's limit applies");
            let nested = files(&[("/sys/fs/cgroup/a/memory.max", "4294967296"), ("/sys/fs/cgroup/a/b/memory.max", "8589934592")]);
            assert_eq!(cgroup_memory_limit("0::/a/b", &nested), Some(4 << 30), "the tightest of several limits wins");
            let docker = files(&[("/sys/fs/cgroup/memory.max", "17179869184")]);
            assert_eq!(cgroup_memory_limit("0::/\n", &docker), Some(16 << 30), "a container sees its group as the root");
            assert_eq!(cgroup_memory_limit("0::/x", &files(&[("/sys/fs/cgroup/x/memory.max", "max")])), None);
            let v1 = files(&[("/sys/fs/cgroup/memory/docker/abc/memory.limit_in_bytes", "2147483648")]);
            assert_eq!(cgroup_memory_limit("12:cpu,cpuacct:/docker/abc\n11:memory:/docker/abc\n", &v1), Some(2 << 30));
            let v1_container = files(&[("/sys/fs/cgroup/memory/memory.limit_in_bytes", "1073741824")]);
            assert_eq!(cgroup_memory_limit("11:memory:/docker/abc\n", &v1_container), Some(1 << 30), "a v1 container sees its group at the mount root");
            assert_eq!(cgroup_memory_limit("", &files(&[])), None);
            assert_eq!(cgroup_memory_limit("garbage\n", &files(&[])), None);
        }
    }
}
pub use memory::MemorySnapshot;

#[cfg(unix)]
pub mod disk_index;

#[cfg(unix)]
mod base_format;

#[cfg(unix)]
mod block_codec;

/// The v6 block codec's own encode, parse, decode and seek, for the #177 round 5 microbenchmark
/// (`rdf-faults/blockproto`): it times the code the product runs, not a copy. Off by default; not a public API.
#[cfg(all(unix, feature = "bench"))]
pub mod bench_v6 {
    use crate::model::TermId;
    use crate::block_codec::v6;
    /// One encoded block with its parsed layout, as the block cache keeps it.
    pub struct Block { pub bytes: Vec<u8>, layout: v6::Layout<3> }
    impl Block {
        /// The block's tag: 0 FOR, 1 runs, 2 dictionary.
        pub fn tag(&self) -> u8 { self.bytes[0] }
        /// Every row, fully checked (the product's `View::decode`).
        pub fn decode(&self) -> Vec<[TermId; 3]> { self.layout.view(&self.bytes).decode().expect("bench block decodes") }
        /// The first row `>= key` (the product's `View::lower_bound`).
        pub fn lower_bound(&self, key: &[TermId]) -> usize { self.layout.view(&self.bytes).lower_bound(key) }
    }
    /// Every layout of `rows` (sorted, unique, 1-256 rows), tag-rotated as the writer does: `[FOR, runs, dictionary]`.
    pub fn encode_each(rows: &[[TermId; 3]]) -> [Option<Block>; 3] {
        v6::encode_each(rows, true).expect("bench rows encode").map(|b| b.map(|bytes| {
            let layout = v6::Layout::parse(&bytes, rows.len()).expect("bench block parses");
            Block { bytes, layout }
        }))
    }
}

#[cfg(unix)]
mod term_block_codec;

#[cfg(unix)]
mod lazy_dictionary;

#[cfg(unix)]
mod external_sort;

#[cfg(unix)]
mod fixed_sort;

#[cfg(unix)]
pub mod external_build;
#[cfg(all(test, unix))]
mod external_build_tests;

#[cfg(unix)]
mod derived_order;
#[cfg(unix)]
pub use derived_order::trace as derived_trace;
#[cfg(unix)]
pub use derived_order::{derived_by_setting, paths as derived_paths};

#[cfg(unix)]
mod disk_snapshot;
/// One memory budget for caches and query work (next-gen L3).
pub use triplelight_core::memory as memory_manager;
/// The process's one memory budget (L3), sized by the process limit (`process_limit`) when first used: every store
/// opened with `DiskSnapshot::open` holds its directories and charges its caches here, and overlays and query operators
/// charge it too, so everything in the process shares one limit. Set `process_limit::set_memory_limit_mb` (and, to cap
/// the caches' share, `set_cache_budget_mb`) before the first open. `TRIPLELIGHT_MEMORY_POLICY` picks the policy
/// (`memory_manager::Policy`).
/// Threads that can read a block at once in this process (query workers, request and response threads, the spill
/// reader), which sizes the I/O headroom and the spill pool a base charges at open. Set once at startup by the server
/// from its own thread counts; an embedder that never sets it gets the effective Rayon pool's workers plus its
/// calling thread, since queries fan out over that pool.
///
/// A count below the threads that can actually read (the Rayon pool's workers plus the caller) is raised to that
/// count, and the raise is logged: the reservations must cover every thread that reads. An embedder that wants the
/// one-reader minimum runs its reads on a one-thread Rayon pool.
pub fn set_reading_threads(threads: usize) {
    let effective = rayon::current_num_threads() + 1;
    if threads < effective {
        eprintln!("storage: reading threads raised from {threads} to {effective} (the Rayon pool's {} workers and the caller read)", effective - 1);
    }
    READING_THREADS.store(threads.max(effective), std::sync::atomic::Ordering::Relaxed)
}
/// `set_reading_threads` for a server with `request_threads` request threads: the effective Rayon pool's workers
/// (whatever it was configured to), those request threads, the response writer and the spill reader.
pub fn set_reading_threads_for_server(request_threads: usize) {
    set_reading_threads(rayon::current_num_threads() + request_threads + 2)
}
static READING_THREADS: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
pub(crate) fn reading_threads() -> usize {
    // Never below the threads that can read now (a pool resized after the setting).
    READING_THREADS.load(std::sync::atomic::Ordering::Relaxed).max(rayon::current_num_threads() + 1)
}
#[cfg(test)]
mod reading_threads_tests {
    /// A reader count below the Rayon pool's workers plus the caller is raised to cover them (the effective count
    /// equals the default, so this leaves other tests' sizing unchanged).
    #[test]
    fn a_reader_count_below_the_reading_threads_is_raised() {
        super::set_reading_threads(1);
        assert_eq!(super::reading_threads(), rayon::current_num_threads() + 1);
    }
}
pub fn process_memory() -> std::sync::Arc<crate::memory_manager::MemoryManager> {
    std::sync::Arc::clone(PROCESS_MEMORY.get_or_init(|| {
        let limit = usize::try_from(process_limit::process_limit().bytes).unwrap_or(usize::MAX);
        let policy = crate::memory_manager::Policy::from_env();
        #[cfg(unix)]
        let cache_bytes = crate::disk_index::cache_budget_bytes();
        #[cfg(not(unix))]
        let cache_bytes = 0;
        crate::memory_manager::MemoryManager::with_policy(limit, policy, cache_bytes)
    }))
}
static PROCESS_MEMORY: std::sync::OnceLock<std::sync::Arc<crate::memory_manager::MemoryManager>> = std::sync::OnceLock::new();
/// Refuses a change to the limit or the cache budget once `Policy::Fixed` has fixed the split from them, so an arm
/// never runs a split other than the one its settings name.
fn refuse_after_fixed_split(what: &str) -> std::io::Result<()> {
    if PROCESS_MEMORY.get().is_some_and(|memory| memory.fixed_cache().is_some()) {
        return Err(std::io::Error::new(std::io::ErrorKind::InvalidInput, format!("{what} is set after the fixed memory split was taken; set it before the first store opens")))
    }
    Ok(())
}
#[cfg(unix)]
pub use base_format::{ALL_ORDERS, REQUIRED_ORDERS};
#[cfg(unix)]
pub use disk_snapshot::{DiskBase, DiskGraph, DiskSnapshot, PersistedStats, StatsProducer, build_disk_snapshot, build_disk_snapshot_with_workers, set_stats_producer, write_disk_dataset, write_disk_snapshot};
