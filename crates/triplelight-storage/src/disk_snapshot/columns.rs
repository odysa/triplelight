//! Bounded admission for exact PSO projections. Only predicate
//! metadata and complete columns survive a request. Other readers keep using
//! the index while one caller stages a prospective replacement.
//!
//! Scores halve at shared 64-probe boundaries. Within an epoch, two touches
//! can fill free space. A replacement needs at least three and strictly
//! higher recent demand. Equal scores protect residents from repeated
//! rebuilding. Among eligible victims, evict the least recently used first.
//! Eviction is per predicate. A caller holding the first half of a pair
//! pins that projection while looking up the second half.
use crate::disk_index::DiskIndex;
use crate::model::TermId;
use std::io;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use triplelight_core::column::PredicateColumn;

const MIN_ROWS: usize = 4096;
const MAX_RESIDENT: usize = 256;
// Keep room for probation even if every resident slot is in use.
const MAX_ENTRIES: usize = 2 * MAX_RESIDENT;
const MAX_HEAT: u8 = 15;
const EPOCH: u64 = 64;

enum State {
    Candidate,
    // A failed direct proof still allows one attempt with pages enabled.
    Rejected {
        segmented: bool,
    },
    Ready {
        column: Arc<PredicateColumn>,
        direct: bool,
    },
}

struct Entry {
    predicate: TermId,
    state: State,
    last: u64,
    heat: u8,
    rows: u64,
    // Remember a staged payload's exact size even if a pin delayed admission.
    bytes: usize,
}

impl Entry {
    fn score(&self, now: u64) -> u8 {
        // Age all entries at the same probe boundaries, evaluated lazily.
        // A single hit cannot restart a whole period for an old resident.
        self.heat >> (now / EPOCH - self.last / EPOCH).min(4)
    }

    fn touch(&mut self, now: u64) {
        self.heat = (self.score(now) + 1).min(MAX_HEAT);
        self.last = now;
    }

    fn trace(&self, status: &str, resident: usize, reason: &str) {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        if *ENABLED.get_or_init(|| std::env::var_os("TRIPLELIGHT_TRACE_PLAN").is_some()) {
            eprintln!(
                "column_cache status={status} predicate={} bytes={} resident={resident} rows={} reason={reason}",
                self.predicate.0, self.bytes, self.rows
            );
        }
    }
}

#[derive(Default)]
struct Directory {
    entries: Vec<Entry>,
    clock: u64,
    resident: usize,
    bytes: usize,
}

enum Probe {
    Hit(Arc<PredicateColumn>),
    Build(usize),
    Miss,
}

impl Directory {
    fn probe(&mut self, predicate: TermId, segmented: bool, busy: bool) -> Probe {
        self.clock = self.clock.saturating_add(1);
        let Some(slot) = self.entries.iter().position(|e| e.predicate == predicate) else {
            let entry = Entry {
                predicate,
                state: State::Candidate,
                last: self.clock,
                heat: 1,
                rows: 0,
                bytes: 0,
            };
            if busy {
                entry.trace("busy", self.bytes, "builder");
                return Probe::Miss;
            }
            if self.entries.len() == MAX_ENTRIES {
                let oldest = self
                    .entries
                    .iter()
                    .enumerate()
                    .filter(|(_, e)| !matches!(e.state, State::Ready { .. }))
                    .min_by_key(|(_, e)| e.last)
                    .expect("room reserved for probation")
                    .0;
                self.entries.swap_remove(oldest);
            }
            entry.trace("seen", self.bytes, "first");
            self.entries.push(entry);
            return Probe::Miss;
        };
        let entry = &mut self.entries[slot];
        match &entry.state {
            State::Ready { column, direct } => {
                let hit = column.clone();
                // A point probe cannot use a paged column. Return the complete
                // projection but do not count that lookup as evidence of reuse.
                if *direct || segmented {
                    entry.touch(self.clock);
                    entry.trace("hit", self.bytes, "resident");
                } else {
                    entry.trace("hit", self.bytes, "point_fallback");
                }
                return Probe::Hit(hit);
            }
            State::Rejected { segmented: tried } if *tried || !segmented => {
                entry.trace("rejected", self.bytes, "cached");
                return Probe::Miss;
            }
            _ => {}
        }
        if busy {
            entry.trace("busy", self.bytes, "builder");
            return Probe::Miss;
        }
        entry.touch(self.clock);
        if entry.heat < 2 {
            entry.trace("seen", self.bytes, "cold");
            return Probe::Miss;
        }
        Probe::Build(slot)
    }

    // No state changes until a complete, unpinned victim set has been found.
    // Check a cheap lower bound before scanning and the exact size afterwards,
    // since readers can acquire pins or warm a victim while the builder runs.
    fn victims(&self, slot: usize, need: usize, limit: usize) -> Result<Vec<usize>, &'static str> {
        let mut room = limit - self.bytes;
        if room >= need && self.resident < MAX_RESIDENT {
            return Ok(Vec::new());
        }
        let candidate = &self.entries[slot];
        let heat = candidate.score(self.clock);
        if heat <= 2 {
            return Err("probation");
        }
        let mut candidates = Vec::new();
        let mut pinned = 0;
        for (i, e) in self.entries.iter().enumerate() {
            let State::Ready { column, .. } = &e.state else {
                continue;
            };
            let score = e.score(self.clock);
            if Arc::strong_count(column) != 1 || column.pinned() {
                pinned += e.bytes;
            } else if e.last < candidate.last && score < heat {
                // Recency protects a newly active partner that has not yet
                // accumulated as many hits as a previous working set.
                candidates.push((e.last, i));
            }
        }
        candidates.sort_unstable();
        let mut victims = Vec::new();
        for (_, i) in candidates {
            room += self.entries[i].bytes;
            victims.push(i);
            if room >= need {
                return Ok(victims);
            }
        }
        Err(if limit - pinned < need {
            "pinned"
        } else {
            "frequency"
        })
    }

    fn prepare(&mut self, slot: usize, rows: u64, max_rows: u64, limit: usize) -> Option<usize> {
        let entry = &mut self.entries[slot];
        entry.rows = rows;
        if rows > max_rows {
            entry.trace("cap", self.bytes, "work");
            return None;
        }
        if rows < MIN_ROWS as u64 || rows > (limit / 4) as u64 {
            entry.state = State::Rejected { segmented: true };
            let reason = if rows < MIN_ROWS as u64 {
                "small"
            } else {
                "size"
            };
            entry.trace("rejected", self.bytes, reason);
            return None;
        }
        let rows = rows as usize;
        let need = entry.bytes.max(rows * 4);
        if let Err(reason) = self.victims(slot, need, limit) {
            self.entries[slot].trace("budget", self.bytes, reason);
            return None;
        }
        Some(rows)
    }

    fn finish(
        &mut self,
        slot: usize,
        staged: Option<(Arc<PredicateColumn>, usize)>,
        segmented: bool,
        limit: usize,
    ) -> Option<Arc<PredicateColumn>> {
        let Some((column, bytes)) = staged else {
            self.entries[slot].state = State::Rejected { segmented };
            let reason = if segmented { "encoding" } else { "direct" };
            self.entries[slot].trace("rejected", self.bytes, reason);
            return None;
        };
        self.entries[slot].bytes = bytes;
        let victims = match self.victims(slot, bytes, limit) {
            Ok(v) => v,
            Err(reason) => {
                self.entries[slot].trace("budget", self.bytes, reason);
                return None;
            }
        };
        for i in victims {
            let old = &mut self.entries[i];
            old.state = State::Candidate;
            old.heat = 0;
            self.resident -= 1;
            self.bytes -= old.bytes;
            old.trace("evict", self.bytes, "replacement");
        }
        self.bytes += bytes;
        self.resident += 1;
        let direct = column.functional().is_some();
        self.entries[slot].state = State::Ready {
            column: column.clone(),
            direct,
        };
        self.entries[slot].trace("ready", self.bytes, if direct { "direct" } else { "paged" });
        Some(column)
    }
}

// The directory mutex serializes acquisition. Release on all exits, including
// cancellation, without holding a lock through a range lookup or scan.
struct Builder<'a>(&'a AtomicBool);

impl Drop for Builder<'_> {
    fn drop(&mut self) {
        self.0.store(false, Ordering::Release);
    }
}

pub(super) struct Columns {
    limit: usize,
    directory: Mutex<Directory>,
    building: AtomicBool,
}

impl Columns {
    pub(super) fn new(limit: usize) -> Self {
        Self {
            limit,
            directory: Mutex::default(),
            building: AtomicBool::new(false),
        }
    }

    pub(super) fn get(
        &self,
        index: &DiskIndex,
        predicate: TermId,
        max_rows: u64,
        check: &dyn Fn(),
        segmented: bool,
    ) -> io::Result<Option<Arc<PredicateColumn>>> {
        let mut dir = self.directory.lock().unwrap();
        let busy = self.building.load(Ordering::Acquire);
        let slot = match dir.probe(predicate, segmented, busy) {
            Probe::Hit(column) => return Ok(Some(column)),
            Probe::Miss => return Ok(None),
            Probe::Build(slot) => slot,
        };
        self.building.store(true, Ordering::Relaxed);
        let _builder = Builder(&self.building);
        drop(dir);

        let range = index.range(&[predicate])?;
        let rows = self.directory.lock().unwrap().prepare(
            slot,
            range.end - range.start,
            max_rows,
            self.limit,
        );
        let Some(rows) = rows else { return Ok(None) };

        // One unpublished candidate may temporarily use up to one additional
        // allowance plus encoder scratch. Charge retained payloads, including
        // pinned columns, against the original limit. Never evict on failure.
        let batches = super::scan_positions(index, range).inspect(|_| check());
        let staged = PredicateColumn::encode(batches, rows, self.limit, segmented)?.map(|column| {
            let bytes = column.heap_bytes();
            (Arc::new(column), bytes)
        });
        check();
        Ok(self
            .directory
            .lock()
            .unwrap()
            .finish(slot, staged, segmented, self.limit))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ONE: usize = MIN_ROWS * 4 + 2 * 8;
    const DOUBLE: u64 = 5;
    const WIDE: u64 = 6;
    const MULTI: u64 = 7;

    fn index(name: &str) -> DiskIndex {
        let path = std::env::temp_dir().join(format!("columns-{name}-{}", std::process::id()));
        let mut rows = Vec::new();
        for p in 1..=MULTI {
            let count = if p == DOUBLE { MIN_ROWS * 2 } else { MIN_ROWS };
            for s in 1..=count as u64 {
                let value = if p == WIDE { s } else { 1 };
                rows.push([TermId(p), TermId(s), TermId(value)]);
            }
        }
        rows.push([TermId(MULTI), TermId(MIN_ROWS as u64), TermId(2)]);
        let mut bytes = Vec::new();
        crate::disk_index::write_index(&mut bytes, rows.into_iter()).unwrap();
        std::fs::write(&path, bytes).unwrap();
        let index = DiskIndex::open(&path).unwrap();
        std::fs::remove_file(path).unwrap();
        index
    }

    fn no_scan() {
        panic!("unexpected scan")
    }

    fn probe(cache: &Columns, index: &DiskIndex, p: u64) -> Option<Arc<PredicateColumn>> {
        cache.get(index, TermId(p), u64::MAX, &|| {}, true).unwrap()
    }

    fn warm(cache: &Columns, index: &DiskIndex, p: u64) -> Arc<PredicateColumn> {
        for _ in 1..4 {
            probe(cache, index, p);
        }
        probe(cache, index, p).unwrap()
    }

    fn residents(cache: &Columns) -> Vec<u64> {
        let dir = cache.directory.lock().unwrap();
        let mut ids = Vec::new();
        let mut total = 0;
        for e in &dir.entries {
            if let State::Ready { column, .. } = &e.state {
                ids.push(e.predicate.0);
                total += column.heap_bytes();
            }
        }
        assert_eq!(dir.bytes, total);
        assert!(total <= cache.limit);
        assert_eq!(dir.resident, ids.len());
        assert!(dir.entries.len() <= MAX_ENTRIES);
        ids.sort_unstable();
        ids
    }

    #[test]
    fn burst_resistance_then_working_set_shift() {
        let index = index("shift");
        let cache = Columns::new(2 * ONE);
        warm(&cache, &index, 1);
        warm(&cache, &index, 2);
        for p in [3, 4] {
            for _ in 0..2 {
                assert!(
                    cache
                        .get(&index, TermId(p), u64::MAX, &no_scan, true)
                        .unwrap()
                        .is_none()
                );
            }
        }
        assert_eq!(residents(&cache), [1, 2]);
        warm(&cache, &index, 3);
        warm(&cache, &index, 4);
        assert_eq!(residents(&cache), [3, 4]);
        // Metadata churn cannot evict a resident. Its popularity does age.
        for p in 10..(MAX_ENTRIES + 20) as u64 {
            assert!(probe(&cache, &index, p).is_none());
        }
        assert_eq!(residents(&cache), [3, 4]);
        assert!(probe(&cache, &index, 1).is_none());
        assert!(probe(&cache, &index, 1).is_none());
        assert!(probe(&cache, &index, 1).is_some());
        assert_eq!(residents(&cache), [1, 4]);
    }

    fn pair(cache: &Columns, index: &DiskIndex, p: u64) -> bool {
        let key = probe(cache, index, 1);
        let link = probe(cache, index, p);
        key.is_some() && link.is_some()
    }

    #[test]
    fn balanced_cycles_do_not_repeatedly_rebuild_residents() {
        let index = index("balanced");
        let cache = Columns::new(2 * ONE);
        for _ in 0..16 {
            pair(&cache, &index, 2);
        }
        // A competitor reaching the same heat as a resident stays on
        // probation. Neither predicate is repeatedly rebuilt.
        for _ in 0..128 {
            assert!(!pair(&cache, &index, 3));
            assert!(pair(&cache, &index, 2));
        }
        assert_eq!(residents(&cache), [1, 2]);

        // Reversing the order lets predicate 3 take a one-touch lead at
        // probe 128. The new resident must then enjoy the same tie protection.
        let cache = Columns::new(2 * ONE);
        for _ in 0..16 {
            pair(&cache, &index, 2);
        }
        for i in 1..=128 {
            assert_eq!(pair(&cache, &index, 2), i <= 24);
            assert_eq!(pair(&cache, &index, 3), i >= 24);
        }
        assert_eq!(residents(&cache), [1, 3]);
    }

    #[test]
    fn first_probe_immediately_before_an_epoch_can_age_away() {
        let index = index("cold-epoch");
        let cache = Columns::new(ONE);
        for p in 10..72 {
            assert!(probe(&cache, &index, p).is_none());
        }
        assert!(probe(&cache, &index, 1).is_none()); // probe 63
        assert!(probe(&cache, &index, 1).is_none()); // probe 64
        assert!(probe(&cache, &index, 1).is_some());
    }

    #[test]
    fn a_rare_revisit_does_not_reset_a_saturated_residents_age() {
        let index = index("interleave");
        let cache = Columns::new(2 * ONE);
        for _ in 0..16 {
            pair(&cache, &index, 2);
        }
        let mut available = 0;
        for _ in 0..4 {
            for _ in 0..20 {
                available += usize::from(pair(&cache, &index, 3));
            }
            assert!(!pair(&cache, &index, 2));
        }
        // At probe 64 the candidate gains its first strict lead. The
        // incumbent would otherwise stay saturated under this 20:1 mix.
        assert_eq!(available, 65);
        assert_eq!(residents(&cache), [1, 3]);
    }

    #[test]
    fn epoch_boundary_between_pair_probes_preserves_pins() {
        let index = index("pair-epoch");
        let cache = Columns::new(2 * ONE);
        for _ in 0..15 {
            pair(&cache, &index, 2);
        }
        let old = probe(&cache, &index, 2).unwrap();
        probe(&cache, &index, 1);
        for _ in 0..15 {
            assert!(!pair(&cache, &index, 3));
        }
        let key = probe(&cache, &index, 1).unwrap(); // probe 63
        assert!(
            cache
                .get(&index, TermId(3), u64::MAX, &no_scan, true)
                .unwrap()
                .is_none()
        );
        assert_eq!(residents(&cache), [1, 2]);
        drop(old);
        assert!(probe(&cache, &index, 3).is_some());
        assert!(Arc::ptr_eq(&key, &probe(&cache, &index, 1).unwrap()));
        assert_eq!(residents(&cache), [1, 3]);
    }

    #[test]
    fn a_shift_retains_the_recently_admitted_half_of_a_pair() {
        let index = index("pair");
        let cache = Columns::new(3 * ONE);
        warm(&cache, &index, 1);
        warm(&cache, &index, 2);
        // Only predicate 3 fits without eviction. As DOUBLE earns admission
        // it should displace the old pair, even though 3 has one fewer hit.
        for _ in 1..5 {
            assert!(probe(&cache, &index, DOUBLE).is_none());
            probe(&cache, &index, 3);
        }
        assert_eq!(residents(&cache), [1, 2, 3]);
        assert!(probe(&cache, &index, DOUBLE).is_some());
        assert_eq!(residents(&cache), [3, DOUBLE]);
    }

    #[test]
    fn outer_point_lookup_and_overlay_handles_pin_their_payloads() {
        let index = index("pins");
        let cache = Columns::new(2 * ONE);
        let direct = warm(&cache, &index, 1).functional().unwrap();
        let outer = warm(&cache, &index, 2);
        for _ in 0..5 {
            assert!(
                cache
                    .get(&index, TermId(3), u64::MAX, &no_scan, true)
                    .unwrap()
                    .is_none()
            );
        }
        let patched = outer
            .patched(&[[TermId(2), TermId(1), TermId(2)]], &[], &|| {})
            .unwrap();
        drop(outer);
        assert!(
            cache
                .get(&index, TermId(3), u64::MAX, &no_scan, true)
                .unwrap()
                .is_none()
        );
        drop(patched);
        assert!(probe(&cache, &index, 3).is_some());
        assert_eq!(residents(&cache), [1, 3]);
        assert_eq!(direct.get(TermId(1)), Some(TermId(1)));
        drop(direct);
        probe(&cache, &index, 4);
        warm(&cache, &index, 4);
        assert_eq!(residents(&cache), [3, 4]);
    }

    #[test]
    fn failed_build_and_late_pin_do_not_evict_a_partial_victim_set() {
        let index = index("late-pin");
        let cache = Columns::new(2 * ONE);
        warm(&cache, &index, 1);
        warm(&cache, &index, 2);
        // The code array fits but the value dictionary does not.
        for _ in 0..5 {
            assert!(probe(&cache, &index, WIDE).is_none());
        }
        assert_eq!(residents(&cache), [1, 2]);
        for _ in 1..5 {
            assert!(probe(&cache, &index, DOUBLE).is_none());
        }
        let pin = OnceLock::new();
        let check = || {
            pin.get_or_init(|| {
                // While the scan is running, a reader can use either victim.
                // Another builder gets the ordinary PSO fallback immediately.
                assert!(probe(&cache, &index, DOUBLE).is_none());
                probe(&cache, &index, 1).unwrap()
            });
        };
        assert!(
            cache
                .get(&index, TermId(DOUBLE), u64::MAX, &check, true)
                .unwrap()
                .is_none()
        );
        assert!(pin.get().is_some());
        assert_eq!(residents(&cache), [1, 2]);
        drop(pin);
        assert!(probe(&cache, &index, DOUBLE).is_some());
        assert_eq!(residents(&cache), [DOUBLE]);
    }

    #[test]
    fn cancellation_after_staging_preserves_the_previous_working_set() {
        let index = index("cancel");
        let cache = Columns::new(ONE);
        warm(&cache, &index, 1);
        for _ in 1..5 {
            assert!(probe(&cache, &index, 2).is_none());
        }
        let checked = std::cell::Cell::new(false);
        let interrupt = || {
            if checked.replace(true) {
                panic!("cancel after the one-batch scan");
            }
        };
        let cancelled = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            cache.get(&index, TermId(2), u64::MAX, &interrupt, true)
        }));
        assert!(cancelled.is_err());
        assert_eq!(residents(&cache), [1]);
        assert!(probe(&cache, &index, 2).is_some());
        assert_eq!(residents(&cache), [2]);
    }

    #[test]
    fn a_direct_rejection_allows_one_paged_upgrade() {
        let index = index("upgrade");
        let cache = Columns::new(2 * ONE);
        let p = TermId(MULTI);
        assert!(
            cache
                .get(&index, p, u64::MAX, &no_scan, false)
                .unwrap()
                .is_none()
        );
        assert!(
            cache
                .get(&index, p, u64::MAX, &|| {}, false)
                .unwrap()
                .is_none()
        );
        assert!(
            cache
                .get(&index, p, u64::MAX, &no_scan, false)
                .unwrap()
                .is_none()
        );
        assert!(cache.get(&index, p, 1, &no_scan, true).unwrap().is_none());
        let paged = probe(&cache, &index, MULTI).unwrap();
        assert!(paged.functional().is_none());
        let hit = cache.get(&index, p, 0, &no_scan, false).unwrap().unwrap();
        assert!(Arc::ptr_eq(&paged, &hit));
        assert_eq!(residents(&cache), [MULTI]);
    }
}
