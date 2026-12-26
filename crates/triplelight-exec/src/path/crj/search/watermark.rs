//! Decide whether to advance the shared opposite search before either
//! delivery. Every selected posting is immutable, sorted, and read from
//! its beginning. The visited cells of any one posting form a prefix.
use super::super::index::Marks;
use super::{Meter, Record, Space, Table, TermId, UNBOUND};

struct Prefix {
    vertex: TermId,
    through: TermId,
}

impl Record for Prefix {
    type Key = TermId;
    fn key(&self) -> TermId {
        self.vertex
    }
}

pub(super) struct Directory(Table<Prefix, Marks>);

impl Directory {
    pub(super) fn new() -> Self {
        Self::with_marks(false)
    }

    pub(super) fn with_marks(packed: bool) -> Self {
        Self(Table::with_marks(packed))
    }

    pub(super) fn mark(&mut self, slot: u32, pending: bool) -> Option<bool> {
        self.0.mark(slot, pending)
    }

    /// Reserve START before scheduling either delivery, exactly where
    /// the cell-wise policy would charge its first lookup.
    fn open(
        &mut self,
        vertex: TermId,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<(u32, Option<TermId>)> {
        let result = self.0.intern(
            Prefix {
                vertex,
                through: UNBOUND,
            },
            space,
        );
        let fresh = result.map(|(_, created)| created);
        meter.posting_open(fresh, self.0.len(), self.0.bytes());
        let (slot, created) = result?;
        let old = (!created).then(|| self.0.get(slot).through);
        Some((slot, old))
    }

    fn commit(
        &mut self,
        slot: u32,
        vertex: TermId,
        old: Option<TermId>,
        through: TermId,
    ) -> Option<()> {
        let record = self.0.edit(slot);
        if record.vertex != vertex || record.through != old.unwrap_or(UNBOUND) {
            return None;
        }
        record.through = through;
        Some(())
    }

    #[cfg(test)]
    fn through(&self, vertex: TermId) -> Option<TermId> {
        self.0.find(vertex).map(|id| self.0.get(id).through)
    }

    /// The predecessor identifies the next cell. A first touch at
    /// UNBOUND (including an empty posting) is distinct from absence.
    /// MAX is a real predecessor when the last edge had maximal ID.
    /// Never look ahead at a neighbor or regress on a shorter revisit.
    pub(super) fn first(
        &mut self,
        (vertex, predecessor): (TermId, TermId),
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<bool> {
        let next = Prefix {
            vertex,
            through: predecessor,
        };
        let fresh = self.0.intern(next, space).map(|(id, inserted)| {
            if inserted {
                return true;
            }
            let through = &mut self.0.edit(id).through;
            let extended = predecessor > *through;
            if extended {
                *through = predecessor;
            }
            extended
        });
        // Refusing a new record can follow a funded hash resize.
        // Observe the allocation even when no cell could be admitted.
        meter.watermark_attempt(fresh, self.0.len(), self.0.bytes());
        fresh
    }
}

/// A rolling search owns at most one live selected posting. Its slot
/// is stable until close. The opposite traversal never uses this table.
#[derive(Default)]
pub(super) struct Visit(Option<Active>);

struct Active {
    vertex: TermId,
    slot: u32,
    old: Option<TermId>,
    // Predecessor *before* the latest delivery, even if it ends a list.
    through: TermId,
}

impl Visit {
    /// Only the last classified cell of a posting may still be unpaid.
    /// Return its stable insertion ordinal when it first comes due again.
    pub(super) fn at_watermark(&self) -> Option<u32> {
        let active = self.0.as_ref()?;
        (active.old == Some(active.through)).then_some(active.slot)
    }

    /// The pending-cell bitmap is indexed by this stable ordinal.
    pub(super) fn ordinal(&self) -> Option<u32> {
        Some(self.0.as_ref()?.slot)
    }

    /// An early opposite delivery can cancel this proposal. No insertion,
    /// ordinal write, visit counter or high-water update is permitted here.
    pub(super) fn quote(
        &self, directory: &Directory, (vertex, predecessor): (TermId, TermId),
    ) -> Option<bool> {
        if let Some(active) = &self.0 {
            if active.vertex != vertex || predecessor <= active.through { return None }
            return Some(active.old.is_none_or(|old| predecessor > old))
        }
        if vertex == UNBOUND || predecessor != UNBOUND { return None }
        Some(directory.0.find(vertex).is_none())
    }

    pub(super) fn classify(
        &mut self,
        directory: &mut Directory,
        vertex: TermId,
        predecessor: TermId,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<bool> {
        if let Some(active) = &mut self.0 {
            // The warm path touches local state only. The cursor's last
            // neighbor is strictly increasing, including the final MAX.
            if vertex != active.vertex || predecessor <= active.through {
                return None;
            }
            active.through = predecessor;
            let fresh = active.old.is_none_or(|old| predecessor > old);
            meter.watermark_repeat_visit(fresh);
            return Some(fresh);
        }
        // No arbitrary seek or continuation detached from its visit.
        if vertex == UNBOUND || predecessor != UNBOUND {
            return None;
        }
        let (slot, old) = directory.open(vertex, meter, space)?;
        self.0 = Some(Active {
            vertex,
            slot,
            old,
            through: predecessor,
        });
        Some(old.is_none())
    }

    /// Complete once at a real or synthetic end, or on an early verdict.
    /// Shorter revisits preserve the longer prefix without another lookup.
    pub(super) fn finish(&mut self, directory: &mut Directory, meter: &mut Meter) -> Option<()> {
        let active = self.0.take()?;
        let extended = active.old.is_none_or(|old| active.through > old);
        if extended {
            directory.commit(active.slot, active.vertex, active.old, active.through)?;
        }
        meter.posting_commit(extended);
        Some(())
    }
}

#[cfg(test)]
mod posting {
    use super::*;

    #[test]
    fn resumed_prefixes_match_the_cellwise_directory_through_maximum() {
        let mut directory = Directory::new();
        let mut reference = Directory::new();
        let mut actual = Meter::default();
        let mut baseline = Meter::default();
        let mut space = Space::new(None, 0, None).unwrap();
        let mut visit = Visit::default();
        let complete = &[0, 30, 31, 100, u64::MAX][..];
        let node = TermId(20);
        // A stop after the returned edge to 100 must remember its
        // predecessor 31. A shorter visit cannot roll this back.
        for (keys, expected) in [
            (&complete[..3], 31),
            (&complete[..1], 31),
            (complete, u64::MAX),
            (complete, u64::MAX),
        ] {
            let before = directory.through(node);
            for &key in keys {
                let prior = TermId(key);
                let fresh = reference
                    .first((node, prior), &mut baseline, &mut space)
                    .unwrap();
                let observed = visit.classify(&mut directory, node, prior, &mut actual, &mut space);
                assert_eq!(observed, Some(fresh));
                // No intermediate high-water write.
                assert_eq!(directory.through(node).unwrap(), before.unwrap_or(UNBOUND));
            }
            visit.finish(&mut directory, &mut actual).unwrap();
            assert_eq!(directory.through(node).unwrap(), TermId(expected));
        }
        // Empty postings pay a START end. A second visit repeats it.
        for first in [true, false] {
            assert_eq!(
                visit.classify(&mut directory, TermId(21), UNBOUND, &mut actual, &mut space),
                Some(first)
            );
            visit.finish(&mut directory, &mut actual).unwrap();
        }
        assert_eq!(actual.posting_counts(), [6, 6, 3]);
    }

    #[test]
    fn detached_or_nonmonotone_posting_continuations_are_refused() {
        let mut table = Directory::new();
        let mut meter = Meter::default();
        let mut space = Space::new(None, 0, None).unwrap();
        let mut visit = Visit::default();
        let x = TermId(7);
        assert_eq!(
            visit.classify(&mut table, x, TermId(3), &mut meter, &mut space),
            None
        );
        assert_eq!(
            visit.classify(&mut table, x, UNBOUND, &mut meter, &mut space),
            Some(true)
        );
        assert_eq!(
            visit.classify(&mut table, x, TermId(3), &mut meter, &mut space),
            Some(true)
        );
        assert_eq!(
            visit.classify(&mut table, x, TermId(3), &mut meter, &mut space),
            None
        );
        assert_eq!(
            visit.classify(&mut table, TermId(9), TermId(4), &mut meter, &mut space),
            None
        );
        assert_eq!(meter.posting_counts(), [1, 0, 0]);
    }
}
