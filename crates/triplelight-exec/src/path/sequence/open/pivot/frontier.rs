//! Two representations of pending and previously visited active keys.
//! Both hand each posting to the same residual merge exactly once.
use super::{Diagnostics, Entry, TermId, UNBOUND};
use crate::{MemoryBudget, id_hash::FastSet, limits::Reservation};
use std::{cmp::Reverse, mem};

pub(super) enum Postings<'a> {
    All(&'a [TermId]),
    Residual(Vec<Entry>),
}

enum State {
    Queue {
        keys: Vec<TermId>,
        seen: FastSet<TermId>,
        head: usize,
    },
    // Each entry is (key, previous pending key). The top is a key, never
    // an array offset. Sorted insertions therefore preserve every link.
    Linked {
        entries: Vec<Entry>,
        top: TermId,
        shifted: u64,
        max_shifts: u64,
    },
}

pub(super) struct Frontier<'a> {
    state: State,
    limit: usize,
    work: Option<Reservation<'a>>,
    peak_bytes: u64,
    peak_keys: usize,
}

impl<'a> Frontier<'a> {
    pub(super) fn new(
        budget: Option<&'a MemoryBudget>,
        edges: u64,
        compact: bool,
    ) -> Option<(Self, usize)> {
        let mut work = budget.map(|b| b.try_charge(0)).transpose().ok()?;
        let mut limit = edges.min(1 << 16);
        let (state, peak_bytes, heap) = if compact {
            (
                State::Linked {
                    entries: Vec::new(),
                    top: UNBOUND,
                    shifted: 0,
                    max_shifts: edges.saturating_mul(64),
                },
                0,
                0,
            )
        } else {
            // Queue slot, heap entry, plus 40 bytes per ID and fixed
            // slack for the hash table. Reserve before any insertion.
            let bytes = 64;
            let fixed = 256;
            if let Some(b) = budget {
                limit = limit.min(b.available().saturating_sub(fixed) / bytes);
            }
            let peak_bytes = limit * bytes + fixed;
            if let Some(w) = &mut work {
                w.try_resize(peak_bytes).ok()?;
            }
            let n = limit as usize;
            let mut seen = FastSet::default();
            seen.try_reserve(n).ok()?;
            (
                State::Queue {
                    keys: Vec::with_capacity(n),
                    seen,
                    head: 0,
                },
                peak_bytes,
                n,
            )
        };
        Some((
            Self {
                state,
                limit: limit as usize,
                work,
                peak_bytes,
                peak_keys: 0,
            },
            heap,
        ))
    }

    pub(super) fn report_projection(&self, t: &mut Diagnostics) {
        // A failed projection may retry with a new frontier. Preserve the
        // peak of this attempt before any retry resets the main counters.
        t.note("transpose_frontier", self.peak_bytes);
    }

    pub(super) fn report(&self, t: &mut Diagnostics) {
        t.note("pivot_bytes", self.peak_bytes);
        t.note("max_active", self.peak_keys);
        if let State::Linked { shifted, .. } = &self.state {
            t.note("shifted", shifted);
        }
    }

    pub(super) fn reset(
        &mut self,
        root: TermId,
        recycle: impl FnOnce() -> Vec<Entry>,
    ) -> Option<()> {
        match &mut self.state {
            State::Queue { keys, seen, head } => {
                keys.clear();
                seen.clear();
                *head = 0;
            }
            State::Linked { entries, top, .. } => {
                *entries = recycle();
                debug_assert!(entries.is_empty());
                *top = UNBOUND;
            }
        }
        self.admit(root)
    }

    pub(super) fn admit(&mut self, id: TermId) -> Option<()> {
        let count = match &mut self.state {
            State::Queue { keys, seen, .. } => {
                if seen.contains(&id) {
                    return Some(());
                }
                if keys.len() == self.limit {
                    return None;
                }
                seen.insert(id);
                keys.push(id);
                keys.len()
            }
            State::Linked {
                entries,
                top,
                shifted,
                max_shifts,
            } => {
                let Err(i) = locate(entries, id) else {
                    return Some(());
                };
                if entries.len() == self.limit {
                    return None;
                }
                *shifted = shifted.checked_add((entries.len() - i) as u64)?;
                if *shifted > *max_shifts {
                    return None;
                }
                if entries.len() == entries.capacity() {
                    let old = entries.len();
                    let next = (2 * old).max(4).min(self.limit);
                    let bytes = ((old + next) * size_of::<Entry>()) as u64;
                    if let Some(w) = &mut self.work {
                        w.try_resize(bytes).ok()?;
                    }
                    self.peak_bytes = self.peak_bytes.max(bytes);
                    entries.try_reserve_exact(next - old).ok()?;
                    if let Some(w) = &mut self.work {
                        w.try_resize((entries.capacity() * size_of::<Entry>()) as u64)
                            .ok()?;
                    }
                }
                entries.insert(i, Reverse((id, *top)));
                *top = id;
                entries.len()
            }
        };
        self.peak_keys = self.peak_keys.max(count);
        Some(())
    }

    pub(super) fn next(&mut self) -> Option<TermId> {
        match &mut self.state {
            State::Queue { keys, head, .. } => {
                let key = *keys.get(*head)?;
                *head += 1;
                Some(key)
            }
            State::Linked { entries, top, .. } => {
                if *top == UNBOUND {
                    return None;
                }
                let i = locate(entries, *top).expect("pending key is registered");
                let Reverse((id, previous)) = entries[i];
                *top = previous;
                Some(id)
            }
        }
    }

    /// Finish discovery. The queued list can be borrowed. Once the
    /// linked stack drains, transfer its allocation without the pivot.
    pub(super) fn finish(&mut self, pivot: TermId) -> Option<Postings<'_>> {
        match &mut self.state {
            State::Queue { keys, .. } => Some(Postings::All(keys)),
            State::Linked { entries, top, .. } => {
                debug_assert_eq!(*top, UNBOUND);
                let i = locate(entries, pivot).ok()?;
                entries.swap_remove(i);
                Some(Postings::Residual(mem::take(entries)))
            }
        }
    }
}

fn locate(entries: &[Entry], id: TermId) -> Result<usize, usize> {
    entries.binary_search_by_key(&id, |&Reverse((key, _))| key)
}
