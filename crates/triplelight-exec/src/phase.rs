//! Per-query phase timing for the evaluation's "where the time goes" breakdown (plan amendment 1, S6, task #100).
//! Off unless `TRIPLELIGHT_TRACE_PHASES` is set or an EXPLAIN request installs a thread-local capture. Logging only: no
//! answer or plan depends on it. Process-global counters are exact for single-client trace runs; EXPLAIN captures are
//! request-scoped and remain exact when the server handles concurrent requests.
//! `exec` (in the server's line) includes `parse`. A count-shortcut attempt that declines (falls back to evaluation)
//! still counts its attempt as `count` time.
//! BGP time is measured only at the outermost BGP call on a thread. The new filter, extend and join counters skip work
//! inside a BGP, so pushed filters remain BGP time and stay comparable with the earlier phase traces. A BGP evaluated
//! from an outer group, sort, filter or extend may still overlap that outer phase; consumers must not sum the fields.
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::sync::OnceLock;
use std::time::Instant;

const PARSE: usize = 0;
const BGP: usize = 1;
const GROUP: usize = 2;
const COUNT: usize = 3;
const SORT: usize = 4;
const FILTER: usize = 5;
const EXTEND: usize = 6;
const JOIN: usize = 7;
const PHASES: usize = 8;

pub fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_PHASES").is_some())
}

pub(crate) static PARSE_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static BGP_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static GROUP_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static COUNT_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static SORT_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static FILTER_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static EXTEND_NS: AtomicU64 = AtomicU64::new(0);
pub(crate) static JOIN_NS: AtomicU64 = AtomicU64::new(0);
/// Bytes written to disk by spilling operators (#111); counted whether or not tracing is on, read by `take_spilled`.
static SPILLED_BYTES: AtomicU64 = AtomicU64::new(0);

/// Records `bytes` written by a spilling operator.
pub(crate) fn spilled(bytes: u64) { SPILLED_BYTES.fetch_add(bytes, Relaxed); }

/// Bytes spilled since the last call, then reset (the server's `spill_bytes=`).
pub fn take_spilled() -> u64 { SPILLED_BYTES.swap(0, Relaxed) }

thread_local! {
    static BGP_DEPTH: std::cell::Cell<u32> = const { std::cell::Cell::new(0) };
    static CAPTURE: std::cell::RefCell<Option<[u128; PHASES]>> = const { std::cell::RefCell::new(None) };
}

fn active() -> bool { enabled() || CAPTURE.with(|capture| capture.borrow().is_some()) }

fn record(slot: usize, counter: &AtomicU64, ns: u128) {
    if enabled() { counter.fetch_add(ns as u64, Relaxed); }
    CAPTURE.with(|capture| {
        if let Some(totals) = capture.borrow_mut().as_mut() { totals[slot] += ns; }
    });
}

/// Times `f` into `counter` when tracing is on.
fn timed<T>(slot: usize, counter: &AtomicU64, f: impl FnOnce() -> T) -> T {
    if !active() { return f() }
    let t = Instant::now();
    let out = f();
    record(slot, counter, t.elapsed().as_nanos());
    out
}

fn timed_outside_bgp<T>(slot: usize, counter: &AtomicU64, f: impl FnOnce() -> T) -> T {
    if BGP_DEPTH.with(|depth| depth.get() > 0) { return f() }
    timed(slot, counter, f)
}

pub(crate) fn parse<T>(f: impl FnOnce() -> T) -> T { timed(PARSE, &PARSE_NS, f) }
pub(crate) fn group<T>(f: impl FnOnce() -> T) -> T { timed(GROUP, &GROUP_NS, f) }
pub(crate) fn count<T>(f: impl FnOnce() -> T) -> T { timed(COUNT, &COUNT_NS, f) }
pub(crate) fn sort<T>(f: impl FnOnce() -> T) -> T { timed(SORT, &SORT_NS, f) }
pub(crate) fn filter<T>(f: impl FnOnce() -> T) -> T { timed_outside_bgp(FILTER, &FILTER_NS, f) }
pub(crate) fn extend<T>(f: impl FnOnce() -> T) -> T { timed_outside_bgp(EXTEND, &EXTEND_NS, f) }
pub(crate) fn join<T>(f: impl FnOnce() -> T) -> T { timed_outside_bgp(JOIN, &JOIN_NS, f) }

/// Times an outermost BGP evaluation on this thread; nested ones run untimed.
pub(crate) fn bgp<T>(f: impl FnOnce() -> T) -> T {
    if !active() { return f() }
    struct DepthGuard;
    impl Drop for DepthGuard {
        fn drop(&mut self) { BGP_DEPTH.with(|depth| depth.set(depth.get() - 1)); }
    }
    let outer = BGP_DEPTH.with(|depth| { let value = depth.get(); depth.set(value + 1); value == 0 });
    let guard = DepthGuard;
    let started = outer.then(Instant::now);
    let out = f();
    if let Some(started) = started { record(BGP, &BGP_NS, started.elapsed().as_nanos()); }
    drop(guard);
    out
}

static RANGES: std::sync::Mutex<Vec<(bool, f64)>> = std::sync::Mutex::new(Vec::new());

/// Records one range-pushdown decision (`bgp/range.rs`) when tracing is on: whether the range was pushed and the
/// fraction of the predicate's triples it covers (a lower bound once it exceeds the gate, where counting stops).
pub(crate) fn range_decision(pushed: bool, frac: f64) {
    if enabled() && let Ok(mut r) = RANGES.lock() { r.push((pushed, frac)) }
}

/// The range-pushdown decisions since the last call, then reset: `on:0.031,off:0.150` in decision order, `-` if none.
pub fn take_ranges() -> String {
    let r = RANGES.lock().map(|mut r| std::mem::take(&mut *r)).unwrap_or_default();
    if r.is_empty() { return "-".into() }
    r.iter().map(|(on, f)| format!("{}:{f:.3}", if *on { "on" } else { "off" })).collect::<Vec<_>>().join(",")
}

/// Phase totals in microseconds since the last call, then reset:
/// `parse bgp group count sort filter extend join`.
pub fn take() -> [u64; 8] {
    [&PARSE_NS, &BGP_NS, &GROUP_NS, &COUNT_NS, &SORT_NS, &FILTER_NS, &EXTEND_NS, &JOIN_NS]
        .map(|c| c.swap(0, Relaxed) / 1000)
}

/// Request-local phase totals in microseconds. Unlike the process counters, these are safe under concurrent EXPLAIN.
pub(crate) fn capture<T>(f: impl FnOnce() -> T) -> (T, [u64; PHASES]) {
    struct Scope(Option<[u128; PHASES]>);
    impl Drop for Scope {
        fn drop(&mut self) { CAPTURE.with(|capture| *capture.borrow_mut() = self.0.take()); }
    }
    let previous = CAPTURE.with(|capture| capture.borrow_mut().replace([0; PHASES]));
    let mut scope = Scope(previous);
    let out = f();
    let totals = CAPTURE.with(|capture| capture.borrow_mut().take().expect("active phase capture"));
    CAPTURE.with(|capture| *capture.borrow_mut() = scope.0.take());
    (out, totals.map(|ns| (ns / 1000) as u64))
}

/// Leapfrog intersection counters (#236 q9 floor; `TRIPLELIGHT_TRACE_LEAPFROG`): `[seeks, emitted values, member
/// probes]`. A member probe is one list's confirmation of one emitted value: any correct intersection must look each
/// emitted value up in every list, so `member probes` is a lower bound on the seeks of the emitted part, and
/// `seeks - member probes` is the work spent proving the values that were not emitted. Process-wide; logging only.
static LEAPFROG: [AtomicU64; 3] = [const { AtomicU64::new(0) }; 3];
pub fn leapfrog_trace_enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_LEAPFROG").is_some())
}
pub(crate) fn leapfrog_add(seeks: u64, emitted: u64, lists: u64) {
    LEAPFROG[0].fetch_add(seeks, Relaxed);
    LEAPFROG[1].fetch_add(emitted, Relaxed);
    LEAPFROG[2].fetch_add(emitted * lists, Relaxed);
}
/// The leapfrog counters since the last call, then reset.
pub fn take_leapfrog() -> [u64; 3] { LEAPFROG.each_ref().map(|c| c.swap(0, Relaxed)) }

/// Per-(variable, pattern) leapfrog seek split (#236/#235, Kaiming b8fa7061; same switch). Every seek of `leap_with` is
/// classed by what it did: `align` (a list's first seek in the call, which only positions its cursor at the start of the
/// prefix range), `confirm` (landed on the candidate), `reject` (landed past it: this list ruled the candidate out and
/// raised it) or `end` (the list ran out, ending the call). Per call it also records each list's size in its prefix
/// range (a snapshot count, trace only), which list leads the rounds (the first in pattern order), and which is smallest.
/// Values per (v, j): `[align, confirm, reject, end, calls, lead, smallest, size_sum]`; the per-variable row (j =
/// usize::MAX) holds `[calls, candidates, emitted, lead_was_smallest, min_size_sum, 0, 0, 0]`. Logging only.
pub type LeapSplit = std::collections::BTreeMap<(usize, usize), (Option<crate::model::Perm>, [u64; 8])>;
static LEAP_SPLIT: std::sync::Mutex<LeapSplit> = std::sync::Mutex::new(std::collections::BTreeMap::new());
static LEAP_ORDER: std::sync::Mutex<std::collections::BTreeMap<String, u64>> = std::sync::Mutex::new(std::collections::BTreeMap::new());
pub(crate) fn leap_split_add(rows: &[((usize, usize), Option<crate::model::Perm>, [u64; 8])]) {
    let mut m = LEAP_SPLIT.lock().unwrap_or_else(|e| e.into_inner());
    for &(key, perm, ref v) in rows {
        let e = m.entry(key).or_insert((perm, [0; 8]));
        for (a, b) in e.1.iter_mut().zip(v) { *a += b }
    }
}
/// Each distinct leapfrog plan (variable order, per-pattern permutation) with how many times it ran (trace only).
pub(crate) fn leap_order_set(text: String) { *LEAP_ORDER.lock().unwrap_or_else(|e| e.into_inner()).entry(text).or_insert(0) += 1 }
/// The split and the distinct plans since the last call, then reset.
pub fn take_leap_split() -> (LeapSplit, std::collections::BTreeMap<String, u64>) {
    (std::mem::take(&mut *LEAP_SPLIT.lock().unwrap_or_else(|e| e.into_inner())), std::mem::take(&mut *LEAP_ORDER.lock().unwrap_or_else(|e| e.into_inner())))
}
