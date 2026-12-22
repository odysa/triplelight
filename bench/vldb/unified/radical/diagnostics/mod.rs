//! Diagnostic-only observation of nominal packed reads. Addresses
//! remain local to this thread and are discarded before returning.
pub(super) mod cache;
use crate::contract::Work;
use cache::{Counts, Tracker};
use std::{cell::RefCell, collections::BTreeMap};

#[derive(Debug, Clone, Copy, Default)]
pub struct Lines {
    pub wire64: u64,
    pub wire4096: u64,
    pub heap64: u64,
    pub heap4096: u64,
}

#[derive(Default)]
struct Trace {
    offsets: BTreeMap<usize, u64>,
    wire: Vec<u64>,
    heap: Vec<u64>,
    tables: Option<[Tracker; 4]>,
    reads: u64,
    count_only: bool,
}
thread_local! {
    static TRACE:RefCell<Option<Trace>>= const { RefCell::new(None) };
}
struct Clear;
impl Drop for Clear {
    fn drop(&mut self) {
        TRACE.with(|cell| {
            cell.take();
        });
    }
}

pub(super) fn record<T>(column: &T, offset: u64, word: &u64) {
    TRACE.with(|cell| {
        if let Some(trace) = cell.borrow_mut().as_mut() {
            if trace.count_only {
                trace.reads += 1;
                return;
            }
            let key = column as *const T as usize;
            let source = trace.offsets[&key] + offset;
            if let Some(tables) = &mut trace.tables {
                trace.reads += 1;
                tables[0].touch(source as usize / 8);
                if source % 64 > 56 {
                    tables[0].touch((source as usize).div_ceil(8));
                }
            } else {
                trace.wire.push(source);
                trace.heap.push(word as *const u64 as usize as u64);
            }
        }
    });
}

/// Opening can build and discard intermediate columns. Count nominal
/// packed reads without requiring a serialized address for each one.
pub(super) fn count<R>(action: impl FnOnce() -> R) -> (R, u64) {
    TRACE.with(|state| {
        let mut guard = state.borrow_mut();
        assert!(guard.is_none(), "nested address trace");
        *guard = Some(Trace {
            count_only: true,
            ..Trace::default()
        });
    });
    let _cleanup = Clear;
    let value = action();
    let trace = TRACE.with(|state| state.take().unwrap());
    (value, 8 * trace.reads)
}

/// Three optional caller arrays modeled independently of packed wire reads.
/// No tag vectors are allocated for ordinary, unobserved calls.
pub(crate) fn arrays(lengths: [usize; 3]) {
    TRACE.with(|state| {
        if let Some(trace) = state.borrow_mut().as_mut() {
            if let Some(tables) = &mut trace.tables {
                for (slot, n) in tables[1..].iter_mut().zip(lengths) {
                    *slot = Tracker::new(n);
                }
            }
        }
    })
}

pub(crate) fn access(table: usize, word: usize) {
    TRACE.with(|state| {
        if let Some(trace) = state.borrow_mut().as_mut() {
            if let Some(tables) = &mut trace.tables {
                tables[table + 1].touch(word);
            }
        }
    })
}

pub(super) fn trace<R>(
    positions: impl Iterator<Item = (usize, u64)>,
    bytes: usize,
    read: impl FnOnce(&mut Work) -> R,
) -> (R, Work, [Counts; 4]) {
    TRACE.with(|state| {
        let mut guard = state.borrow_mut();
        assert!(guard.is_none(), "nested address trace");
        *guard = Some(Trace {
            offsets: positions.collect(),
            tables: Some([bytes, 0, 0, 0].map(Tracker::new)),
            ..Trace::default()
        });
    });
    let _cleanup = Clear;
    let mut w = Work::default();
    let value = read(&mut w);
    let trace = TRACE.with(|state| state.take().unwrap());
    assert_eq!(8 * trace.reads, w.read_bytes);
    (value, w, trace.tables.unwrap().map(Tracker::finish))
}

/// Sorted byte starts allow counting both blocks when an eight-byte
/// access straddles a boundary, including repeated or adjacent reads.
fn blocks(starts: &[u64], size: u64) -> u64 {
    let mut count = 0;
    let mut last = None;
    for &start in starts {
        let a = start / size;
        let b = (start + 7) / size;
        if last.is_none_or(|t| t < a) {
            count += 1;
        }
        if b > a && last.is_none_or(|t| t < b) {
            count += 1;
        }
        last = Some(b);
    }
    count
}

pub(super) fn measure<R>(
    positions: impl Iterator<Item = (usize, u64)>,
    read: impl FnOnce(&mut Work) -> R,
) -> (R, Work, Lines) {
    TRACE.with(|cell| {
        let mut trace = cell.borrow_mut();
        assert!(trace.is_none(), "nested address trace");
        *trace = Some(Trace {
            offsets: positions.collect(),
            ..Trace::default()
        });
    });
    let _cleanup = Clear;
    let mut work = Work::default();
    let value = read(&mut work);
    let mut trace = TRACE.with(|cell| cell.take().unwrap());
    assert_eq!(trace.wire.len(), trace.heap.len());
    assert_eq!(8 * trace.wire.len() as u64, work.read_bytes);
    trace.wire.sort_unstable();
    trace.heap.sort_unstable();
    let lines = Lines {
        wire64: blocks(&trace.wire, 64),
        wire4096: blocks(&trace.wire, 4096),
        heap64: blocks(&trace.heap, 64),
        heap4096: blocks(&trace.heap, 4096),
    };
    (value, work, lines)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn distinct_line_count_handles_every_start_offset_and_repeated_straddle() {
        for size in [64, 4096] {
            for start in 0..size {
                let items = [
                    start,
                    start,
                    start + 1,
                    start + 7,
                    start + 31,
                    size + start,
                    5 * size + start,
                ];
                let oracle = items
                    .into_iter()
                    .flat_map(|x| x..x + 8)
                    .map(|x| x / size)
                    .collect::<BTreeSet<_>>();
                assert_eq!(blocks(&items, size), oracle.len() as u64);
            }
        }
    }
}
