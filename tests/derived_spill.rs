//! A derived-order read feeding a spilling GROUP BY, on one process memory limit (#243). The operator's spill (its
//! partition writers and per-partition groups) is charged to the query's operator budget; it never draws on the
//! storage spill pool, whose buffers are sized for storage's own nesting only (a derived-order regroup's rows plus
//! its spill sorter). Its own test binary: the derived-path counters are process-wide.
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

use triplelight::exec::{MemoryBudget, Options, QueryResult, query_with};
use triplelight::storage::memory_manager::MemoryManager;
use triplelight::storage::{DiskSnapshot, MemorySnapshot, derived_paths, write_disk_snapshot};

/// The count for `class` in a derived-path reading (`name=N ...`), 0 when it is absent.
fn class(line: &str, name: &str) -> u64 {
    line.split(' ').find_map(|kv| kv.strip_prefix(name)?.strip_prefix('=')?.parse().ok()).unwrap_or(0)
}

fn sorted_rows(r: QueryResult) -> Vec<String> {
    let QueryResult::Solutions { rows, .. } = r else { panic!("expected solutions") };
    let mut out: Vec<String> = rows.iter().map(|r| format!("{r:?}")).collect();
    out.sort();
    out
}

#[test]
fn a_derived_order_read_feeding_a_spilling_group_by_takes_no_storage_pool_buffer() {
    // Every subject has `a` and one of five `b` predicates, both with the same object: the second pattern is probed
    // with subject and object bound, which reads the SOP order, derived on a default (four-order) base. Without the
    // worst-case-optimal join the plan is that probe for certain, so the derived read is the operator's input.
    let n = 6000u32;
    let mut nt = String::new();
    for i in 0..n {
        let o = format!("\"{}\"^^<http://www.w3.org/2001/XMLSchema#integer>", i % 97);
        nt.push_str(&format!("<urn:s{i}> <urn:a> {o} .\n<urn:s{i}> <urn:b{}> {o} .\n", i % 5));
    }
    let memory = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let dir = std::env::temp_dir().join(format!("triplelight-derived-spill-{}", std::process::id()));
    let scratch = std::env::temp_dir().join(format!("triplelight-derived-spill-scratch-{}", std::process::id()));
    for d in [&dir, &scratch] { let _ = std::fs::remove_dir_all(d); }
    std::fs::create_dir_all(&scratch).unwrap();
    write_disk_snapshot(&dir, &memory).unwrap();

    const LIMIT: usize = 64 << 20;
    let mm = MemoryManager::new(LIMIT);
    let disk = DiskSnapshot::open_with_memory(&dir, Arc::clone(&mm)).unwrap();
    let q = "SELECT ?p (SUM(?o) AS ?t) (COUNT(?s) AS ?n) WHERE { ?s <urn:a> ?o . ?s ?p ?o } GROUP BY ?p";
    let want = sorted_rows(triplelight::exec::query(&memory, q).unwrap());
    assert_eq!(want.len(), 6, "a and the five b predicates: {want:?}");

    // The process total, sampled while the query runs.
    let (stop, peak) = (Arc::new(AtomicBool::new(false)), Arc::new(AtomicUsize::new(0)));
    let sampler = {
        let (mm, stop, peak) = (Arc::clone(&mm), Arc::clone(&stop), Arc::clone(&peak));
        std::thread::spawn(move || while !stop.load(Ordering::Acquire) { peak.fetch_max(mm.total(), Ordering::AcqRel); std::hint::spin_loop() })
    };
    let budget = MemoryBudget::in_process(LIMIT as u64, &mm).with_scratch_dir(&scratch).with_spill_rows(100);
    derived_paths::take();
    triplelight::exec::phase::take_spilled();
    let got = query_with(&disk, q, &Options { memory_budget: Some(&budget), wcoj: false, ..Default::default() }).unwrap();
    let spilled = triplelight::exec::phase::take_spilled();
    let line = derived_paths::take().unwrap_or_default();
    stop.store(true, Ordering::Release);
    sampler.join().unwrap();
    peak.fetch_max(mm.total(), Ordering::AcqRel);

    assert_eq!(sorted_rows(got), want, "exact answers");
    assert!(spilled > 0, "the GROUP BY spilled");
    let derived: u64 = ["remap", "merge_scan", "merge_seek", "group_hit", "regroup_mem", "regroup_stream", "memo_hit", "memo_build", "streamed_seek"]
        .iter().map(|c| class(&line, c)).sum();
    assert!(derived > 0, "the second pattern read a derived order: {line:?}");
    assert_eq!(class(&line, "pool_buffers"), 0, "the operator's spill took no storage pool buffer: {line}");
    assert_eq!(class(&line, "pool_exhausted"), 0, "{line}");
    let peak = peak.load(Ordering::Acquire);
    assert!(peak <= LIMIT, "process total {peak} within the limit {LIMIT}");
    assert_eq!(budget.used(), 0);
    eprintln!("derived spill: {line}; operator spilled {spilled} bytes; peak total {peak} of {LIMIT}");
    drop(disk);
    for d in [&dir, &scratch] { let _ = std::fs::remove_dir_all(d); }
}
