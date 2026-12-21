//! A meeting proof needs a common positive literal, irrespective of the
//! order in which we look for it. Pay once for first-arrival order, then
//! probe the smaller prefix in a deterministic direction on every restart.
use super::{Budget, Failure, Reuse, Stats};
use std::{collections::HashSet, mem::size_of};

const WORD: usize = size_of::<u64>();

#[derive(Default, Debug)]
pub struct History {
    now: [usize; 3],
    pub peak_bytes: usize,
    pub peak_capacity_bytes: usize,
    pub transient_bytes: usize,
    pub peak_header_bytes: usize,
    pub pushes: u64,
    pub grows: u64,
    pub copy_bound_words: u64,
    pub restarts: u64,
    pub probes: u64,
    pub hits: u64,
}

enum Trail {
    Unordered,
    Oldest(Vec<u64>),
    Newest(Vec<u64>),
}

impl Trail {
    fn words(&self) -> (usize, usize) {
        match self {
            Self::Unordered => (0, 0),
            Self::Oldest(v) | Self::Newest(v) => (v.len(), v.capacity()),
        }
    }
}

pub(super) struct Literals {
    keys: HashSet<u64>,
    trail: Trail,
}

impl Literals {
    pub(super) fn open(mode: Option<Reuse>, h: &mut History) -> Self {
        let trail = match mode {
            Some(Reuse::Oldest) => Trail::Oldest(Vec::new()),
            Some(Reuse::Newest) => Trail::Newest(Vec::new()),
            _ => Trail::Unordered,
        };
        if !matches!(trail, Trail::Unordered) {
            h.now[2] += size_of::<Trail>();
            h.peak_header_bytes = h.peak_header_bytes.max(h.now[2]);
        }
        Self {
            keys: HashSet::new(),
            trail,
        }
    }

    pub(super) fn release(&self, h: &mut History) {
        if !matches!(self.trail, Trail::Unordered) {
            let (len, capacity) = self.trail.words();
            h.now[0] -= len * WORD;
            h.now[1] -= capacity * WORD;
            h.now[2] -= size_of::<Trail>();
        }
    }

    pub(super) fn contains(&self, k: u64) -> bool {
        self.keys.contains(&k)
    }

    pub(super) fn records(&self) -> usize {
        self.keys.len() + self.trail.words().0
    }

    pub(super) fn capacity_bytes(&self) -> usize {
        (self.keys.capacity() + self.trail.words().1) * WORD
    }

    pub(super) fn insert(
        &mut self,
        id: u64,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Result<bool, Failure> {
        if self.contains(id) {
            return Ok(false);
        }
        let slots = 1 + usize::from(!matches!(self.trail, Trail::Unordered));
        budget.add(slots, stats)?;
        self.keys.insert(id);
        if let Trail::Oldest(v) | Trail::Newest(v) = &mut self.trail {
            let h = &mut stats.history;
            let old = v.capacity();
            v.push(id);
            h.pushes += 1;
            h.now[0] += WORD;
            h.peak_bytes = h.peak_bytes.max(h.now[0]);
            if old < v.capacity() {
                h.grows += 1;
                // A realloc may extend in place. Bound the move and account
                // for simultaneous old and new storage if it does not.
                h.copy_bound_words += old as u64;
                h.now[1] += (v.capacity() - old) * WORD;
                h.peak_capacity_bytes = h.peak_capacity_bytes.max(h.now[1]);
                h.transient_bytes = h.transient_bytes.max(h.now[1] + old * WORD);
                stats.tables.grow(old, old);
            }
        }
        Ok(true)
    }

    pub(super) fn overlaps(&self, other: &Self, stats: &mut Stats) -> bool {
        let (small, large) = if self.keys.len() <= other.keys.len() {
            (self, other)
        } else {
            (other, self)
        };
        let before = stats.tables.probes;
        let mut found = |id: &u64| {
            stats.tables.probes += 1;
            large.contains(*id)
        };
        let hit = match &small.trail {
            Trail::Unordered => return small.keys.iter().any(found),
            Trail::Oldest(v) => v.iter().any(&mut found),
            Trail::Newest(v) => v.iter().rev().any(&mut found),
        };
        let h = &mut stats.history;
        h.restarts += 1;
        h.probes += stats.tables.probes - before;
        h.hits += u64::from(hit);
        hit
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tied_prefixes_probe_forward_and_each_literal_is_charged_once() {
        for (mode, count) in [(Reuse::Oldest, 1), (Reuse::Newest, 5)] {
            let mut s = Stats::default();
            let mut f = Literals::open(Some(mode), &mut s.history);
            let mut r = Literals::open(Some(mode), &mut s.history);
            let mut b = Budget { used: 0, limit: 19 };
            assert!(!f.overlaps(&r, &mut s));
            for k in [0, 1, 2, 3, u64::MAX] {
                assert_eq!(f.insert(k, &mut b, &mut s), Ok(true));
            }
            for k in [4, 5, 6, 7] {
                assert_eq!(r.insert(k, &mut b, &mut s), Ok(true));
            }
            assert_eq!(r.insert(0, &mut b, &mut s), Err(Failure::Budget));
            assert_eq!(r.insert(5, &mut b, &mut s), Ok(false));
            assert_eq!(f.records() + r.records(), 18);
            assert_eq!(b.used, 18);
            assert!(!f.overlaps(&r, &mut s));
            assert_eq!(s.history.probes, 4);
            b.limit += 1;
            assert_eq!(r.insert(0, &mut b, &mut s), Ok(true));
            assert!(f.overlaps(&r, &mut s));
            assert_eq!(s.history.restarts, 3);
            assert_eq!(s.history.probes, 4 + count);
            assert_eq!(s.history.hits, 1);
            assert_eq!(s.history.pushes, 10);
            assert_eq!(s.history.peak_bytes, 80);
            assert!(s.history.peak_capacity_bytes >= 80);
            assert!(s.history.transient_bytes >= s.history.peak_capacity_bytes);
            f.release(&mut s.history);
            r.release(&mut s.history);
            assert_eq!(s.history.now, [0; 3]);
        }
    }
}
