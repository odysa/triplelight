//! Replay matching middle terms in BGP order, including repeated inputs.
use super::{FastMap, Snapshot, TermId, Walk, Witnesses};
use crate::limits::Reservation;
use crate::path::star::SourcePairs;
use crate::sparql::TriplePattern;
use crate::Ctx;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Keep either the restricted pairs or the ordinary flat buffer
    /// charged until the consumer has replayed the final source.
    pub(in crate::path) fn replay_sources<G: Snapshot + ?Sized>(
        &self, patterns: &[TriplePattern], slot: usize, graph: &G, walk: &Walk, proof: Witnesses,
        emit: impl FnMut(&[TermId], TermId),
    ) -> Option<()> {
        let _work = self.reserve(proof.workspace());
        proof.select(graph, walk, slot, || self.check(), |keys, keep| {
            if let Some(pairs) = self.source_pairs(graph, patterns, slot, keys) {
                return Selected::Pairs(pairs)
            }
            let flat = self.select_bgp_keys(patterns, slot, keep);
            let live = self.reserve(flat.capacity() as u64 * 8);
            Selected::Flat { flat, width: self.vars.len(), _live: live }
        }, emit)
    }
}

enum Selected<'a> {
    Pairs(SourcePairs<'a>),
    Flat { flat: Vec<TermId>, width: usize, _live: Option<Reservation<'a>> },
}

impl Witnesses {
    /// Choosing the input is a read-only phase. The sparse producer
    /// borrows a stream of keys and the ordinary producer gets an exact
    /// predicate. Neither can inspect or retain the witness labels. Only
    /// after both borrows end can replay spend the remaining walk budget.
    fn select<'a, G: Snapshot + ?Sized>(
        self, graph: &G, walk: &Walk, slot: usize, check: impl Fn(),
        select: impl FnOnce(&mut dyn ExactSizeIterator<Item = TermId>, &mut dyn FnMut(TermId) -> bool) -> Selected<'a>,
        emit: impl FnMut(&[TermId], TermId),
    ) -> Option<()> {
        if self.labels.is_empty() { return Some(()) }
        let input = select(&mut self.labels.keys().copied(), &mut self.membership(&check));
        self.replay(graph, walk, slot, check, input, emit)
    }

    fn membership(&self, check: impl Fn()) -> impl FnMut(TermId) -> bool {
        let mut checked = 0usize;
        move |x| {
            if checked.is_multiple_of(4096) { check() }
            checked += 1;
            self.labels.contains_key(&x)
        }
    }

    /// A product can revisit ambiguous sources in alternating order. Keep
    /// short replays within the per-source workspace and emit each distinct
    /// middle binding once for every surviving input mapping.
    fn replay<G: Snapshot + ?Sized>(
        mut self, graph: &G, walk: &Walk, slot: usize, check: impl Fn(),
        input: Selected<'_>, mut emit: impl FnMut(&[TermId], TermId),
    ) -> Option<()> {
        let mut answers = Replays::new(self.labels.len());
        let replay = |row: &[TermId]| {
            check();
            let x = row[slot];
            let keys = answers.get(x, |ids| {
                self.emit(graph, walk, x, &check, |key| ids.push(key))
            })?;
            for (i, &key) in keys.iter().enumerate() {
                if i.is_multiple_of(4096) { check() }
                emit(row, key);
            }
            Some(())
        };
        match input {
            Selected::Pairs(pairs) => pairs.visit(graph, &check, replay),
            Selected::Flat { flat, width, _live } => flat.chunks_exact(width).try_for_each(replay),
        }
    }
}

/// Pack only ambiguous answers. Two retained IDs per label bound the
/// directory to one entry per source. One active answer fits alongside
/// the retained ones. Overflow is replayed and never partially cached.
struct Replays {
    ranges: FastMap<TermId, (usize, usize)>,
    ids: Vec<TermId>,
    saved: usize,
    limit: usize,
}

impl Replays {
    fn new(sources: usize) -> Self {
        Self { ranges: FastMap::default(), ids: Vec::new(), saved: 0, limit: 2 * sources }
    }

    fn get(&mut self, x: TermId, replay: impl FnOnce(&mut Vec<TermId>) -> Option<()>) -> Option<&[TermId]> {
        if let Some(&(a, b)) = self.ranges.get(&x) { return Some(&self.ids[a..b]) }
        let start = self.saved;
        self.ids.truncate(start);
        replay(&mut self.ids)?;
        let end = self.ids.len();
        if end > start + 1 && end <= self.limit {
            self.ranges.insert(x, (start, end));
            self.saved = end;
        }
        Some(&self.ids[start..])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_complete_ambiguous_runs_are_saved() {
        let mut r = Replays::new(2);
        let fill = |xs: &'static [u64]| move |v: &mut Vec<TermId>| {
            v.extend(xs.iter().copied().map(TermId));
            Some(())
        };
        let x = TermId(1);
        let y = TermId(2);
        let z = TermId(3);
        assert_eq!(r.get(x, fill(&[3, 2])), Some(&[z, y][..]));
        assert_eq!(r.get(y, fill(&[2])), Some(&[y][..]));
        assert_eq!(r.get(z, fill(&[2, 1, 3])), Some(&[y, x, z][..]));
        assert_eq!(r.get(x, |_| None), Some(&[z, y][..]));
        assert!(r.get(y, |_| None).is_none());
        assert!(r.get(z, |_| None).is_none());
        assert_eq!(r.get(y, fill(&[2, 3])), Some(&[y, z][..]));
        assert_eq!(r.get(x, |_| None), Some(&[z, y][..]));
        assert_eq!(r.get(y, |_| None), Some(&[y, z][..]));
    }
}
