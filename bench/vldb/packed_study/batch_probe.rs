//! Standalone process diagnostic only. Copy to an isolated storage example
//! to build. No allocator replacement is linked into ordinary targets.
use std::{
    alloc::{GlobalAlloc, Layout, System},
    hint::black_box,
    sync::atomic::{AtomicUsize, Ordering::Relaxed},
};
use triplelight_core::model::{Perm, TermId};
use triplelight_rdf::{NamedNode, Term};
use triplelight_storage::{Dictionary, DiskSnapshot, Snapshot, disk_index};

struct Observed;
#[global_allocator]
static ALLOCATOR: Observed = Observed;
static LIVE: AtomicUsize = AtomicUsize::new(0);
static HIGH: AtomicUsize = AtomicUsize::new(0);
static REQUESTED: AtomicUsize = AtomicUsize::new(0);

fn allocation(size: usize) {
    REQUESTED.fetch_add(size, Relaxed);
    let previous = LIVE.fetch_add(size, Relaxed);
    HIGH.fetch_max(previous.wrapping_add(size), Relaxed);
}

// SAFETY: Every pointer, layout and length is forwarded unchanged to the
// same System allocator. The counters only perform nonpanicking atomic
// operations and never inspect the pointer's contents.
unsafe impl GlobalAlloc for Observed {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        // SAFETY: Inherit the caller's GlobalAlloc layout contract.
        let result = unsafe { System.alloc(layout) };
        if !result.is_null() {
            allocation(layout.size());
        }
        result
    }

    unsafe fn alloc_zeroed(&self, layout: Layout) -> *mut u8 {
        // SAFETY: Same valid layout, preserving zero initialization.
        let result = unsafe { System.alloc_zeroed(layout) };
        if !result.is_null() {
            allocation(layout.size());
        }
        result
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        // SAFETY: The original allocation also came from System.
        unsafe { System.dealloc(ptr, layout) };
        LIVE.fetch_sub(layout.size(), Relaxed);
    }

    unsafe fn realloc(&self, ptr: *mut u8, old: Layout, size: usize) -> *mut u8 {
        // SAFETY: Unchanged allocation and requested size from the caller.
        let result = unsafe { System.realloc(ptr, old, size) };
        if !result.is_null() {
            LIVE.fetch_sub(old.size(), Relaxed);
            allocation(size);
        }
        result
    }
}

type Key = (Perm, [TermId; 2]);

fn run(snapshot: &DiskSnapshot, keys: &[Key], expected: &[TermId], mode: &str) {
    eprintln!("probe_begin mode={mode}");
    let mut output = Vec::new();
    let mut observed = 0;
    let mut callback_peak = 0;
    let base = LIVE.load(Relaxed);
    HIGH.store(base, Relaxed);
    REQUESTED.store(0, Relaxed);
    let mut visit = |value: TermId| {
        assert_eq!(value, expected[observed]);
        observed += 1;
        if mode == "collect" {
            output.push(value);
        }
        callback_peak = callback_peak.max(LIVE.load(Relaxed).saturating_sub(base));
    };
    let send = (mode == "stream" || mode == "collect").then_some(&mut visit as &mut dyn FnMut(_));
    let answer = snapshot.intersect_tails(keys, &|| {}, send).unwrap();
    let high = HIGH.load(Relaxed).checked_sub(base).unwrap();
    let requested = REQUESTED.load(Relaxed);
    let at_end = LIVE.load(Relaxed);
    let capacity = output.capacity() * size_of::<TermId>();
    if let Some(n) = answer {
        assert_eq!(n as usize, expected.len());
        if mode == "stream" || mode == "collect" {
            assert_eq!(observed, expected.len());
        }
        if mode == "collect" {
            assert_eq!(black_box(&output), expected);
        }
    } else {
        assert!(output.is_empty() && observed == 0);
    }
    drop(output);
    let final_live = LIVE.load(Relaxed);
    let net = |n: usize| n as i128 - base as i128;
    println!(
        "probe mode={mode} accepted={} count={} callbacks={observed} output={capacity} peak={high} requested={requested} callback_peak={callback_peak} end={} final={}",
        u8::from(answer.is_some()),
        answer.unwrap_or(0),
        net(at_end),
        net(final_live),
    );
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    let [_, root, cache, size, case] = args.as_slice() else {
        panic!("expected STORE CACHE_MIB SOURCE_ROWS CASE");
    };
    let n: u64 = size.parse().unwrap();
    disk_index::set_cache_budget_mb(cache.parse().unwrap()).unwrap();
    let snapshot = DiskSnapshot::open(root).unwrap();
    let term = |name: &str| {
        let iri = NamedNode::new(format!("urn:{name}")).unwrap();
        snapshot.lookup(&Term::from(iri)).unwrap().unwrap()
    };
    let key = |name: &str, count: u64| {
        let ids = [term(name), term("tag")];
        assert_eq!(snapshot.count(Perm::Pos, &ids).unwrap(), count);
        (Perm::Pos, ids)
    };
    let mut keys = vec![key(&format!("source{n}"), n)];
    match case.as_str() {
        "first" => keys.push(key("first", 16777)),
        "all" => keys.push(key("all", 65537)),
        "three" | "empty" => {
            keys.push(key("all", 65537));
            keys.push(if case == "three" {
                key("first", 16777)
            } else {
                key("odd", 32768)
            });
        }
        _ => panic!("unknown order"),
    }
    // Independently resolve each expected term before the probe. Validate the
    // physical word spacing, including checks on the empty intersection.
    let values: Vec<_> = (0..n).map(|i| term(&format!("k{:05}", 64 * i))).collect();
    assert!(values.windows(2).all(|w| w[0].0 + 64 == w[1].0));
    let expected = match case.as_str() {
        "first" | "three" => &values[..values.len().min(263)],
        "all" => &values[..],
        _ => &values[..0],
    };
    for mode in ["warm", "count", "stream", "collect"] {
        run(&snapshot, &keys, expected, mode);
    }
}
