//! Replay matching middle terms in BGP order, including repeated inputs.
use super::{FastMap, Snapshot, TermId, Walk, Witnesses};
use crate::limits::Reservation;
use crate::sparql::TriplePattern;
use crate::{Ctx, model::Perm, pattern::Slot, triple_term_free};

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Require a bound source and a genuinely new middle column. Limit
    /// speculation by the narrowest incident predicate range. A failed
    /// propagation can spend up to 16 edge visits per admitted label.
    pub(in crate::path::sequence) fn source_limit(&self, patterns: &[TriplePattern], slot: usize, fresh: usize) -> Option<usize> {
        if !triple_term_free(patterns) { return None }
        let mut rows = None;
        for t in patterns {
            let pat = self.slots(t);
            if pat.contains(&Slot::Var(fresh)) { return None }
            let [s, Slot::Const(Some(p)), o] = pat else { continue };
            let (order, other) = if s == Slot::Var(slot) {
                (Perm::Pos, o)
            } else if o == Slot::Var(slot) {
                (Perm::Pso, s)
            } else { continue };
            let n = match other {
                Slot::Const(None) => return None,
                Slot::Const(Some(x)) => self.count(order, &[p, x]),
                Slot::Var(_) => self.count(Perm::Pso, &[p]),
            };
            rows = Some(rows.map_or(n, |old: u64| old.min(n)));
        }
        // The retained proof uses 256 bytes per label. Leave at least
        // seven eighths of the budget for producer and answer buffers.
        let limit = (rows? / 16).min(1 << 20);
        Some(self.budget.map_or(limit, |b| limit.min(b.available() / 2048)) as usize)
    }

    /// The BGP owns access paths and output ordering. Keep its flat
    /// buffer charged until the consumer has replayed the final source.
    pub(in crate::path::sequence) fn replay_sources<G: Snapshot + ?Sized>(
        &self, patterns: &[TriplePattern], slot: usize, graph: &G, walk: &Walk, proof: Witnesses,
        emit: impl FnMut(&[TermId], TermId),
    ) -> Option<()> {
        let _work = self.reserve(proof.workspace());
        proof.select(graph, walk, || self.check(), |keep| {
            let flat = self.select_bgp_keys(patterns, slot, keep);
            let live = self.reserve(flat.capacity() as u64 * 8);
            Selected { flat, slot, width: self.vars.len(), _live: live }
        }, emit)
    }
}

struct Selected<'a> {
    flat: Vec<TermId>,
    slot: usize,
    width: usize,
    _live: Option<Reservation<'a>>,
}

impl Witnesses {
    /// A product can revisit ambiguous sources in alternating order. Keep
    /// short replays within the per-source workspace and emit each distinct
    /// middle binding once for every surviving input mapping.
    fn select<'a, G: Snapshot + ?Sized>(
        mut self, graph: &G, walk: &Walk, check: impl Fn(),
        select: impl FnOnce(&mut dyn FnMut(TermId) -> bool) -> Selected<'a>,
        mut emit: impl FnMut(&[TermId], TermId),
    ) -> Option<()> {
        if self.labels.is_empty() { return Some(()) }
        let mut checked = 0usize;
        let input = select(&mut |x| {
            if checked.is_multiple_of(4096) { check() }
            checked += 1;
            self.labels.contains_key(&x)
        });
        let mut answers = Replays::new(self.labels.len());
        for row in input.flat.chunks_exact(input.width) {
            check();
            let x = row[input.slot];
            let keys = answers.get(x, |ids| {
                self.emit(graph, walk, x, &check, |key| ids.push(key))
            })?;
            for (i, &key) in keys.iter().enumerate() {
                if i.is_multiple_of(4096) { check() }
                emit(row, key);
            }
        }
        Some(())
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
