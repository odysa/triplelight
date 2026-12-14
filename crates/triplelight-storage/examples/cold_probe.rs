//! #192 I/O lane, development measurement only: what a scan and point probes cost when blocks come from the device.
//!   cold_probe <store> [probes]
//! Run with `TRIPLELIGHT_EVICT=1` (each phase starts with the store's pages evicted, so reads come from the device),
//! optionally `TRIPLELIGHT_COLD_READS=1` (reads also stop filling the page cache) and `TRIPLELIGHT_TRACE_BLOCK_CACHE=1` (read
//! counters); `TRIPLELIGHT_SCAN_READ_AHEAD=1` turns scan read-ahead on. Prints one JSON line per phase:
//!   scan    — the rdf:type range of PSO (23 M rows on LUBM-1000), as in #187's development scan;
//!   random  — `probes` SPO prefix counts for subjects sampled across that range, in random order, on a fresh open;
//!   sorted  — the same probes in subject order, on a fresh open (what batching a join's probes would give).
#[path = "common/evict.rs"]
mod evict;
use std::io::{self, ErrorKind};
use std::time::Instant;

use triplelight_core::model::{Perm, TermId};
use triplelight_rdf::{NamedNode, Term};
use triplelight_storage::disk_index::{cache_resident_bytes, cache_trace_snapshot, cold_reads, set_cache_budget_mb, take_room_trace};
use triplelight_storage::{Dictionary, DiskSnapshot, Snapshot};

// libproc exists only on macOS; elsewhere the footprint line reports "unavailable".
#[cfg(target_os = "macos")]
unsafe extern "C" {
    fn proc_pid_rusage(pid: i32, flavor: i32, buffer: *mut u64) -> i32;
    fn proc_reset_footprint_interval(pid: i32) -> i32;
}

/// macOS (current physical footprint, its maximum since the last interval reset), from `rusage_info_v4`.
#[cfg(target_os = "macos")]
fn footprint() -> Option<(u64, u64)> {
    let mut info = [0u64; 48];
    // SAFETY: the buffer is larger than `rusage_info_v4` (flavor 4); after the 16-byte UUID its fields are u64s:
    // `ri_phys_footprint` is word 9 and `ri_interval_max_phys_footprint` word 35.
    if unsafe { proc_pid_rusage(std::process::id() as i32, 4, info.as_mut_ptr()) } != 0 { return Some((0, 0)) }
    Some((info[9], info[35]))
}
#[cfg(not(target_os = "macos"))]
fn footprint() -> Option<(u64, u64)> { None }

/// Starts a new footprint interval (macOS only).
fn reset_footprint() {
    // SAFETY: plain libproc call on this process.
    #[cfg(target_os = "macos")]
    unsafe { proc_reset_footprint_interval(std::process::id() as i32) };
}

fn counters() -> (u64, u64) {
    let t = cache_trace_snapshot();
    (t.iter().map(|s| s[2]).sum(), t.iter().map(|s| s[3]).sum())
}

/// Hits, misses and evictions over all trace slots (traced runs only).
fn cache_events() -> [u64; 3] {
    let t = cache_trace_snapshot();
    [0, 1, 4].map(|c| t.iter().map(|s| s[c]).sum())
}

fn report(phase: &str, items: usize, start: Instant, before: (u64, u64)) {
    let ns = start.elapsed().as_nanos();
    let after = counters();
    println!(
        "{{\"phase\":\"{phase}\",\"cold\":{},\"items\":{items},\"elapsed_ns\":{ns},\"ns_per_item\":{},\"reads\":{},\"bytes\":{}}}",
        cold_reads(), ns / items.max(1) as u128, after.0 - before.0, after.1 - before.1
    );
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args_os().skip(1);
    let path = args.next().ok_or_else(|| io::Error::new(ErrorKind::InvalidInput, "pass a store"))?;
    let probes: usize = args.next().map_or(Ok(2000), |a| a.to_string_lossy().parse())?;
    set_cache_budget_mb(1024)?;
    let cold = std::env::var_os("TRIPLELIGHT_EVICT").is_some();
    if cold { eprintln!("evicted, residency {:.4}", evict::evict(std::path::Path::new(&path))?) }
    let snapshot = DiskSnapshot::open(&path)?;
    let rdf_type = Term::from(NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type")?);
    let predicate = snapshot.lookup(&rdf_type)?.ok_or_else(|| io::Error::new(ErrorKind::NotFound, "no rdf:type"))?;

    let before = counters();
    let start = Instant::now();
    let mut rows = 0;
    let mut subjects: Vec<TermId> = Vec::new();
    for batch in snapshot.scan(Perm::Pso, &[predicate]) {
        let batch = batch?;
        rows += batch.len();
        // The subject column: the one that varies inside the bound-predicate range.
        let col = (0..3).find(|&c| batch.cols[c].first() != batch.cols[c].last() || batch.cols[c].len() < 2).unwrap_or(0);
        let col = if batch.cols[col].windows(2).all(|w| w[0] == w[1]) { (0..3).max_by_key(|&c| batch.cols[c].windows(2).filter(|w| w[0] != w[1]).count()).unwrap() } else { col };
        subjects.extend(batch.cols[col].iter().copied());
    }
    report("scan", rows, start, before);

    // Subjects spread evenly across the range, deduplicated, then a fixed shuffle.
    let step = (subjects.len() / probes.max(1)).max(1);
    let mut sample: Vec<TermId> = subjects.iter().step_by(step).copied().collect();
    sample.dedup();
    drop(subjects);
    let mut x = 0x9e37_79b9_7f4a_7c15_u64;
    for i in (1..sample.len()).rev() {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        sample.swap(i, (x % (i as u64 + 1)) as usize);
    }
    drop(snapshot);
    let mut total = 0u64;
    for (phase, order) in [("random", sample.clone()), ("sorted", { let mut s = sample.clone(); s.sort_unstable(); s })] {
        // A fresh open: empty caches, so each probe's block comes from the file (and from the device when evicted).
        if cold { eprintln!("evicted, residency {:.4}", evict::evict(std::path::Path::new(&path))?) }
        let snapshot = DiskSnapshot::open(&path)?;
        let before = counters();
        let start = Instant::now();
        for s in &order {
            total += snapshot.count(Perm::Spo, &[*s])?;
        }
        report(phase, order.len(), start, before);
    }
    // Batched: the same probes, their blocks first read `TRIPLELIGHT_PROBE_DEPTH` (default 32) at a time.
    let depth: usize = std::env::var("TRIPLELIGHT_PROBE_DEPTH").ok().and_then(|v| v.parse().ok()).unwrap_or(32);
    if cold { eprintln!("evicted, residency {:.4}", evict::evict(std::path::Path::new(&path))?) }
    let snapshot = DiskSnapshot::open(&path)?;
    reset_footprint();
    let at_start = footprint().map(|f| f.0);
    let before = counters();
    let start = Instant::now();
    let prefixes: Vec<[TermId; 1]> = sample.iter().map(|s| [*s]).collect();
    let probes: Vec<(Perm, &[TermId])> = prefixes.iter().map(|p| (Perm::Spo, p.as_slice())).collect();
    let events = cache_events();
    let read = snapshot.prefetch(&probes, depth);
    let after_prefetch = (counters(), cache_events());
    let resident_after_prefetch = cache_resident_bytes();
    let room_after_prefetch = take_room_trace();
    for s in &sample {
        total += snapshot.count(Perm::Spo, &[*s])?;
    }
    report(&format!("batched_d{depth}_read{read}"), sample.len(), start, before);
    let end = cache_events();
    println!(
        "{{\"phase\":\"batched_events\",\"prefetch_reads\":{},\"prefetch_hits_misses_evictions\":{:?},\"probe_hits_misses_evictions\":{:?},\"resident_after_prefetch\":{:?},\"resident_end\":{:?},\"room_prefetch\":{:?},\"room_probes\":{:?}}}",
        after_prefetch.0.0 - before.0,
        [0, 1, 2].map(|c| after_prefetch.1[c] - events[c]),
        [0, 1, 2].map(|c| end[c] - after_prefetch.1[c]),
        resident_after_prefetch, cache_resident_bytes(), room_after_prefetch, take_room_trace(),
    );
    match (at_start, footprint()) {
        (Some(at_start), Some((now, peak))) => println!("{{\"phase\":\"batched_footprint\",\"depth\":{depth},\"start_bytes\":{at_start},\"peak_bytes\":{peak},\"end_bytes\":{now}}}"),
        _ => println!("{{\"phase\":\"batched_footprint\",\"depth\":{depth},\"footprint\":\"unavailable\"}}"),
    }
    std::hint::black_box(total);
    Ok(())
}
