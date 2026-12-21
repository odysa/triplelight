//! Every strict interior vertex has an incoming edge. Compute the
//! inverse image of a target only inside that domain. The first hop
//! from a BGP source is evaluated separately and never adds a vertex.
use super::plan::{Link, Test};
use super::{
    FastSet, Links, PathBuffer, Perm, Probe, Scope, Snapshot, TermId, UNBOUND, storage_failure,
};
use crate::storage::StorageError;

pub(super) struct Edges<'a> {
    forward: Box<dyn Probe + 'a>,
    backward: Box<dyn Probe + 'a>,
}

impl<'a> Edges<'a> {
    pub(super) fn new(g: &'a (impl Snapshot + ?Sized)) -> Self {
        Self {
            forward: g.probe(Perm::Pso),
            backward: g.probe(Perm::Pos),
        }
    }

    fn probe(&mut self, back: bool) -> &mut dyn Probe {
        if back {
            &mut *self.backward
        } else {
            &mut *self.forward
        }
    }

    pub(super) fn visit(&mut self, (id, reverse): Link, x: TermId, f: &mut dyn FnMut(TermId)) {
        self.probe(reverse)
            .visit(&[id, x], f)
            .unwrap_or_else(|e| storage_failure(e));
    }

    pub(super) fn incoming(
        &mut self,
        (p, reverse): Link,
        x: TermId,
    ) -> impl Iterator<Item = TermId> + '_ {
        let reader = self.probe(!reverse);
        let mut last = UNBOUND;
        std::iter::from_fn(move || {
            let next = TermId(last.0.checked_add(1)?);
            let id = reader
                .seek(&[p, x], next)
                .unwrap_or_else(|e| storage_failure(e))?;
            if id < next {
                storage_failure(StorageError::other("nonmonotone inverse posting"))
            }
            last = id;
            Some(id)
        })
    }

    fn previous(&mut self, links: Links, x: Option<TermId>, from: TermId) -> Option<TermId> {
        let id = links.seek(&mut *self.backward, &mut *self.forward, x, from)?;
        if id == UNBOUND || id < from {
            storage_failure(StorageError::other("invalid reverse path seek"));
        }
        Some(id)
    }
}

pub(super) struct Support<'a> {
    target: TermId,
    links: Option<Links>,
    inner: PathBuffer<'a, TermId>,
    edges: Edges<'a>,
    probes: usize,
}

const KEY_LIMIT: usize = 1 << 17;
const PROBE_LIMIT: usize = 1 << 20;

impl<'a> Support<'a> {
    pub(super) fn build<S: Snapshot + ?Sized>(
        scope: &Scope<'a, S>,
        target: TermId,
        plan: &super::Plan,
    ) -> Option<Self> {
        let mut support = Self {
            target,
            links: plan.steps(),
            // Queue slot and hash set entry, including rehash headroom.
            inner: scope.list(64),
            edges: Edges::new(scope.graph),
            probes: 0,
        };
        if let Some(steps) = plan.closure()
            && !steps.arms().is_empty()
        {
            let cap = scope
                .budget
                .map_or(KEY_LIMIT, |b| KEY_LIMIT.min((b.available() / 192) as usize));
            let mut domain = Edges::new(scope.graph);
            support.discover(steps, cap, &mut domain, || scope.check())?;
        }
        Some(support)
    }

    fn discover(
        &mut self,
        steps: Links,
        cap: usize,
        domain: &mut Edges<'_>,
        check: impl Fn(),
    ) -> Option<()> {
        if cap == 0 {
            return None;
        }
        let mut seen = FastSet::default();
        let queue = &mut self.inner;
        queue.stage(|| self.target)?;
        seen.try_reserve(1).ok()?;
        seen.insert(self.target);
        let mut head = 0;
        let mut rounds = 0usize;
        let work = PROBE_LIMIT / steps.arms().len();
        while head < queue.len() {
            let v = queue[head];
            head += 1;
            let mut from = TermId(1);
            loop {
                if rounds.is_multiple_of(128) {
                    check()
                }
                rounds += 1;
                if self.probes + 2 > work {
                    return None;
                }
                // Intersect the predecessors of v with the set of all
                // possible step destinations. Seek over complete gaps.
                self.probes += 1;
                let Some(x) = self.edges.previous(steps, Some(v), from) else {
                    break;
                };
                self.probes += 1;
                let Some(y) = domain.previous(steps, None, x) else {
                    break;
                };
                if y != x {
                    from = y;
                    continue;
                }
                if !seen.contains(&x) {
                    if queue.len() == cap {
                        return None;
                    }
                    queue.stage(|| x)?;
                    seen.try_reserve(1).ok()?;
                    seen.insert(x);
                }
                let Some(next) = x.0.checked_add(1) else {
                    break;
                };
                from = TermId(next);
            }
        }
        // Keep only the sorted vector while BGP rows and output are live.
        drop(seen);
        let mut comparisons = 0usize;
        queue.values.sort_unstable_by(|a, b| {
            if comparisons.is_multiple_of(4096) {
                check()
            }
            comparisons += 1;
            a.cmp(b)
        });
        if let Some(r) = &mut queue.charge {
            r.try_resize(queue.values.capacity() as u64 * size_of::<TermId>() as u64)
                .ok()?;
        }
        check();
        Some(())
    }

    pub(super) fn size(&self) -> usize {
        self.inner.len()
    }
    pub(super) fn probes(&self) -> usize {
        self.probes
    }

    /// The target itself is seeded even for plus, so it must still
    /// take a real step to witness a nonempty cycle.
    pub(super) fn accepts(&mut self, x: TermId, test: Test, check: &impl Fn()) -> bool {
        let t = self.target;
        if let Test::Edge((id, back)) = test {
            return self
                .edges
                .probe(back)
                .seek(&[id, x], t)
                .unwrap_or_else(|e| storage_failure(e))
                == Some(t);
        }
        if x == t && matches!(test, Test::Star | Test::Once) {
            return true;
        }
        let links = self.links.expect("a terminal closure has directed steps");
        if links.arms().is_empty() {
            return false;
        }
        let Edges { forward, backward } = &mut self.edges;
        if matches!(test, Test::Once) || self.inner.len() == 1 {
            return links.seek(&mut **forward, &mut **backward, Some(x), t) == Some(t);
        }
        if x != t && self.inner.binary_search(&x).is_ok() {
            return true;
        }
        // Both the candidate endpoints and the interior are sorted.
        // A larger returned ID certifies a gap in the other stream.
        let mut at = 0usize;
        let mut calls = 0usize;
        while at < self.inner.len() {
            calls += 1;
            if calls.is_multiple_of(128) {
                check()
            }
            let from = self.inner[at];
            let Some(y) = links.seek(&mut **forward, &mut **backward, Some(x), from) else {
                break;
            };
            if y < from {
                storage_failure(StorageError::other("invalid forward path seek"))
            }
            at += self.inner[at..].partition_point(|v| *v < y);
            if self.inner.get(at) == Some(&y) {
                return true;
            }
        }
        false
    }
}
