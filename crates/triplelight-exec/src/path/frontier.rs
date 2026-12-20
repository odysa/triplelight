//! Single-anchor expansions. A scan appends its newly discovered IDs in
//! order. Treat the maximal increasing prefix of the BFS answer as a
//! read-only membership index. Only discoveries after the first inversion
//! need a hash table. In particular, a wide first layer needs no set.
use super::{Endpoint, FastSet, Links, P, PathBuffer, Perm, Reservation, Snapshot, TermId, UNBOUND};
use super::{links::MAX_ARMS, oriented, over_budget, storage_failure};
use crate::storage::Probe;

pub(super) struct Expansion {
    anchor: TermId,
    zero: bool,
    once: bool,
    links: Links,
}

impl Expansion {
    pub(super) fn compile(s: Endpoint, p: &P, o: Endpoint) -> Option<(usize, Self)> {
        let (slot, anchor, reverse) = match (s, o) {
            (Endpoint::Term(x), Endpoint::Column(k)) => (k, x, false),
            (Endpoint::Column(k), Endpoint::Term(x)) => (k, x, true),
            _ => return None,
        };
        let (path, reverse) = oriented(p, reverse);
        let (P::Star(q) | P::Plus(q) | P::Opt(q)) = path else { return None };
        let links = Links::compile(q, reverse)?;
        let zero = !matches!(path, P::Plus(_));
        Some((slot, Self { anchor, zero, once: matches!(path, P::Opt(_)), links }))
    }

    pub(super) fn walk<'a, S: Snapshot + ?Sized>(
        &self, graph: &S, ids: PathBuffer<'a, TermId>, memory: Option<Reservation<'a>>, check: impl Fn(),
    ) -> PathBuffer<'a, TermId> {
        let mut q = Queue { ids, memory, start: usize::from(self.zero), sorted: 0, tail: FastSet::default() };
        if self.zero { q.ids.push(self.anchor); }
        let mut head = q.start;
        let mut source = self.anchor;
        let mut forward = graph.probe(Perm::Pso);
        let mut backward = graph.probe(Perm::Pos);
        let mut hints = [Hint::default(); MAX_ARMS];
        loop {
            check();
            // Unlike existence tests, output must respect arm order.
            for (&(p, rev), hint) in self.links.arms().iter().zip(&mut hints) {
                let probe = if rev { &mut *backward } else { &mut *forward };
                hint.visit(probe, p, source, &mut q, &check);
            }
            if self.once { break }
            // A cycle under '+' emits the anchor once without revisiting it.
            if q.ids.get(head) == Some(&self.anchor) { head += 1; }
            let Some(&next) = q.ids.get(head) else { break };
            source = next;
            head += 1;
        }
        check();
        q.ids
    }
}

struct Queue<'a> {
    ids: PathBuffer<'a, TermId>,
    memory: Option<Reservation<'a>>,
    // An initial zero-length identity does not have to be in ID order.
    start: usize,
    sorted: usize,
    tail: FastSet<TermId>,
}

impl Queue<'_> {
    fn discover(&mut self, x: TermId) {
        if self.start != 0 && self.ids[0] == x { return }
        let end = self.start + self.sorted;
        let prefix = &self.ids[self.start..end];
        if prefix.last().is_none_or(|&last| last < x) {
            if end == self.ids.len() {
                self.sorted += 1;
                self.ids.push(x);
                return;
            }
        } else if prefix[0] <= x && prefix.binary_search(&x).is_ok() { return }

        // Reserve before a rehash, including load-factor headroom. A
        // duplicate at the growth boundary requires no additional space.
        if let Some(mem) = &mut self.memory && self.tail.len() == self.tail.capacity() {
            if self.tail.contains(&x) { return }
            let slots = (self.tail.len() as u64 + 1).max(4);
            mem.try_resize(slots.saturating_mul(32)).unwrap_or_else(|e| over_budget(e));
        }
        if self.tail.insert(x) { self.ids.push(x) }
    }

    /// If the sorted run (optionally plus the anchor) proves every ID in
    /// a range seen, an adjacency wholly inside it cannot add anything.
    fn interval(&self) -> Option<(TermId, TermId)> {
        let run = &self.ids[self.start..self.start + self.sorted];
        let (lo, hi) = (*run.first()?, *run.last()?);
        let width = hi.0 - lo.0;
        if width == run.len() as u64 - 1 { return Some((lo, hi)) }
        if self.start != 0 && self.ids[0] > lo && self.ids[0] < hi && width == run.len() as u64 {
            return Some((lo, hi));
        }
        None
    }
}

#[derive(Clone, Copy)]
struct Hint {
    gap: (TermId, TermId),
    redundant: bool,
}

impl Default for Hint {
    fn default() -> Self { Self { gap: (UNBOUND, UNBOUND), redundant: false } }
}

impl Hint {
    fn visit(&mut self, probe: &mut dyn Probe, p: TermId, x: TermId, q: &mut Queue<'_>, check: &impl Fn()) {
        if self.gap.0 <= x && x <= self.gap.1 { return }
        if self.redundant && let Some((lo, hi)) = q.interval() {
            let first = probe.seek(&[p, x], UNBOUND).unwrap_or_else(|e| storage_failure(e));
            if first.is_some_and(|y| lo <= y && y <= hi)
                && hi.0.checked_add(1).is_none_or(|from| {
                    probe.seek(&[p, x], TermId(from)).unwrap_or_else(|e| storage_failure(e)).is_none()
                })
            {
                return;
            }
        }
        let before = q.ids.len();
        let mut n = 0usize;
        probe.visit(&[p, x], &mut |y| {
            n += 1;
            if n.is_multiple_of(4096) { check() }
            q.discover(y);
        }).unwrap_or_else(|e| storage_failure(e));
        // A previous redundant list longer than the two proof seeks
        // makes an interval test worth attempting on the next source.
        self.redundant = n > 2 && q.ids.len() == before;
        if n == 0 && let Some(from) = x.0.checked_add(1) {
            let next = probe.seek(&[p], TermId(from)).unwrap_or_else(|e| storage_failure(e));
            self.gap = (x, next.map_or(TermId(u64::MAX), |y| TermId(y.0 - 1)));
        }
    }
}
