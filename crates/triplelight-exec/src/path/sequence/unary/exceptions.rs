//! A surviving mapping has passed the positivity test on its key. If
//! that key never caused a nonunit exception, its weight must be one.
//! Only a complete table may use this rule. Refusal at any point
//! discards the entire table, leaving point evaluation available.
use super::{PathBuffer, Scope, Snapshot, TermId};

type Entry = (TermId, usize);

pub(super) struct Capture<'a> {
    entries: Option<PathBuffer<'a, Entry>>,
    cap: usize,
}

impl<'a> Capture<'a> {
    pub(super) fn new<S: Snapshot + ?Sized>(scope: &Scope<'a, S>, enabled: bool) -> Self {
        let cap = scope
            .budget
            .map_or(1 << 17, |b| (b.available() / 256).min(1 << 17) as usize);
        Self {
            entries: enabled.then(|| scope.list(size_of::<Entry>() as u64)),
            cap,
        }
    }

    pub(super) fn observe(&mut self, id: TermId, weight: u128) {
        if weight < 2 {
            return;
        }
        let Some(entries) = &mut self.entries else {
            return;
        };
        if entries.last().is_some_and(|&(prior, _)| prior == id) {
            return;
        }
        let Ok(copies) = usize::try_from(weight) else {
            self.entries = None;
            return;
        };
        if entries.len() == self.cap || entries.stage(|| (id, copies)).is_none() {
            self.entries = None;
        }
    }

    pub(super) fn finish(self, check: impl Fn()) -> Option<Index<'a>> {
        let mut entries = self.entries?;
        let mut work = 0usize;
        let mut tick = || {
            if work.is_multiple_of(4096) {
                check()
            }
            work += 1;
        };
        entries.values.sort_unstable_by_key(|e| {
            tick();
            e.0
        });
        // A key may recur arbitrarily far from its earlier appearance.
        // Multiplicity is a function of the key on a single snapshot.
        entries.values.dedup_by_key(|e| {
            tick();
            e.0
        });
        check();
        Some(Index { entries })
    }
}

pub(super) struct Index<'a> {
    entries: PathBuffer<'a, Entry>,
}

impl Index<'_> {
    pub(super) fn keys(&self) -> usize {
        self.entries.len()
    }

    pub(super) fn weight(&self, id: TermId) -> usize {
        self.entries
            .binary_search_by_key(&id, |e| e.0)
            .map_or(1, |i| self.entries[i].1)
    }

    pub(super) fn total(
        &self,
        flat: &[TermId],
        width: usize,
        key: usize,
        check: impl Fn(),
    ) -> Option<usize> {
        let mut n = 0usize;
        for (i, row) in flat.chunks_exact(width).enumerate() {
            if i.is_multiple_of(4096) {
                check()
            }
            n = n.checked_add(self.weight(row[key]))?;
        }
        Some(n)
    }
}
