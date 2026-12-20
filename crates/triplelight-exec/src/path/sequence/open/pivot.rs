//! A reverse closure only continues at vertices with incoming edges.
//! Count the union of their full postings. Keep the largest posting
//! compressed, using its cardinality and successor queries for subtraction.
use super::transpose::{Mode, Projection, Table};
use super::{Diagnostics, Perm, Probe, Scope, Snapshot, TermId, UNBOUND, count, seek};
mod frontier;
use frontier::{Frontier, Postings};
use std::{cmp::Reverse, collections::BinaryHeap};

#[derive(Clone, Copy)]
struct Key {
    id: TermId,
    degree: u64,
}

type Entry = Reverse<(TermId, TermId)>;

struct Cover {
    keys: Vec<Key>,
    seen: Vec<bool>,
    queue: Vec<usize>,
}

struct Union {
    residual: BinaryHeap<Entry>,
    fuel: u64,
    active: u64,
    pivot_values: u64,
    residual_values: u64,
    membership: u64,
}

impl Cover {
    /// Breadth-first search in the induced graph on step targets. Seek
    /// past all other predecessors, including high-degree leaf ranges.
    fn collect(
        &mut self,
        root: usize,
        union: &mut Union,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<usize> {
        for &i in &self.queue {
            self.seen[i] = false;
        }
        self.queue.clear();
        self.queue.push(root);
        self.seen[root] = true;
        let mut pivot = root;
        let mut head = 0;
        while head < self.queue.len() {
            let current = self.queue[head];
            head += 1;
            let row = [p, self.keys[current].id];
            if self.keys[current].degree > self.keys[pivot].degree {
                pivot = current
            }
            let mut i = 0;
            while i < self.keys.len() {
                check();
                union.spend()?;
                let Some(v) = seek(index, &row, self.keys[i].id) else {
                    break;
                };
                if self.keys[i].id != v {
                    i += self.keys[i..].partition_point(|key| key.id < v);
                    if i == self.keys.len() || self.keys[i].id != v {
                        continue;
                    }
                }
                if !self.seen[i] {
                    self.seen[i] = true;
                    self.queue.push(i);
                }
                i += 1;
            }
        }
        Some(pivot)
    }
}

impl Union {
    fn new(capacity: usize, fuel: u64) -> Self {
        Self {
            residual: BinaryHeap::with_capacity(capacity),
            fuel,
            active: 0,
            pivot_values: 0,
            residual_values: 0,
            membership: 0,
        }
    }

    fn spend(&mut self) -> Option<()> {
        self.fuel = self.fuel.checked_sub(1)?;
        Some(())
    }

    fn report(&self, t: &mut Diagnostics) {
        t.note("active_rows", self.active);
        t.note("pivot_values", self.pivot_values);
        t.note("residual_values", self.residual_values);
        t.note("membership_seeks", self.membership);
    }

    /// All distinct nonroot predecessors in the pivot contribute once.
    /// Merge the remaining postings, ignoring the root, duplicates and
    /// members of the pivot. Reuse the pivot successor across gaps.
    fn extra(
        &mut self,
        target: TermId,
        pivot: Key,
        postings: impl Iterator<Item = TermId>,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<u64> {
        self.seed(pivot, postings, index, p, check)?;
        self.merge(target, pivot, index, p, check)
    }

    fn seed(
        &mut self,
        pivot: Key,
        postings: impl Iterator<Item = TermId>,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<()> {
        for key in postings {
            self.active += 1;
            if key != pivot.id {
                check();
                let first = seek(index, &[p, key], UNBOUND)?;
                self.residual.push(Reverse((first, key)));
            }
        }
        Some(())
    }

    /// The previous merge must have drained before a new search can
    /// reclaim its allocation. A refused merge discards the whole plan.
    fn begin_root(&mut self, frontier: &mut Frontier<'_>, root: TermId) -> Option<()> {
        debug_assert!(self.residual.is_empty());
        frontier.reset(root, || std::mem::take(&mut self.residual).into_vec())
    }

    fn seed_reusing(
        &mut self,
        mut entries: Vec<Entry>,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<()> {
        self.active += entries.len() as u64 + 1;
        // Overwrite each former stack link with the first predecessor,
        // then heapify in the same allocation for the residual merge.
        for entry in &mut entries {
            check();
            let Reverse((id, _)) = *entry;
            let x = seek(index, &[p, id], UNBOUND)?;
            *entry = Reverse((x, id));
        }
        self.residual = BinaryHeap::from(entries);
        Some(())
    }

    fn merge(
        &mut self,
        target: TermId,
        pivot: Key,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<u64> {
        let row = [p, pivot.id];
        self.pivot_values = self.pivot_values.saturating_add(pivot.degree);
        let cycle = seek(index, &row, target) == Some(target);
        let mut n = pivot.degree.checked_sub(u64::from(cycle))?;
        let mut previous = None;
        let mut next = Some(UNBOUND);
        while let Some(Reverse((x, key))) = self.residual.pop() {
            check();
            self.spend()?;
            self.residual_values += 1;
            if let Some(after) = x.0.checked_add(1)
                && let Some(y) = seek(index, &[p, key], TermId(after))
            {
                self.residual.push(Reverse((y, key)));
            }
            if x == target || previous == Some(x) {
                continue;
            }
            previous = Some(x);
            if next.is_some_and(|y| y < x) {
                self.membership += 1;
                next = seek(index, &row, x);
            }
            if next != Some(x) {
                n = n.checked_add(1)?;
            }
        }
        Some(n)
    }
}

pub(super) fn count_union<S: Snapshot + ?Sized>(
    ctx: &Scope<'_, S>,
    incoming: Perm,
    p: TermId,
    q: TermId,
    base: u64,
    trace: Option<&mut Diagnostics>,
) -> Option<u64> {
    // At most one heap entry per active posting. Cap dense-key discovery
    // in favor of root-local search when the suffix is much smaller.
    let unit =
        (size_of::<Key>() + size_of::<bool>() + size_of::<usize>() + size_of::<Entry>()) as u64;
    let max = base.clamp(64, 1 << 16);
    let cap = ctx.budget.map_or(max, |b| max.min(b.available() / unit));
    let _work = ctx
        .budget
        .map(|b| b.try_charge(cap * unit))
        .transpose()
        .ok()?;
    let cap = cap as usize;
    let mut keys = Vec::with_capacity(cap);
    let mut index = ctx.graph.probe(incoming);
    let mut target = UNBOUND;
    while let Some(id) = seek(&mut *index, &[p], target) {
        ctx.check();
        if keys.len() == cap {
            return None;
        }
        let degree = count(&mut *index, &[p, id]);
        keys.push(Key { id, degree });
        let Some(after) = id.0.checked_add(1) else {
            break;
        };
        target = TermId(after);
    }
    let n = keys.len();
    let fuel = count(&mut *index, &[p]).saturating_mul(16);
    let mut cover = Cover {
        keys,
        seen: vec![false; n],
        queue: Vec::with_capacity(n),
    };
    let mut union = Union::new(n, fuel);
    let mut suffix = ctx.graph.probe(Perm::Pso);
    let mut total = base;
    let mut hits = 0;
    for i in 0..n {
        ctx.check();
        let degree = count(&mut *suffix, &[q, cover.keys[i].id]);
        if degree == 0 {
            continue;
        }
        hits += 1;
        let pivot = cover.collect(i, &mut union, &mut *index, p, &|| ctx.check())?;
        let extra = union.extra(
            cover.keys[i].id,
            cover.keys[pivot],
            cover.queue.iter().map(|&rank| cover.keys[rank].id),
            &mut *index,
            p,
            &|| ctx.check(),
        )?;
        total = total.checked_add(degree.checked_mul(extra)?)?;
    }
    if let Some(t) = trace {
        t.note("step_keys", n);
        t.note("overlap_keys", hits);
        union.report(t);
        t.note("pivot_bytes", unit * cap as u64);
    }
    Some(total)
}

enum Discovery<'a> {
    Targets(Box<dyn Probe + 'a>),
    Projection(Table<'a>),
}

/// Stream the same induced search by co-seeking the next predecessor
/// directly against the index of step targets. Retain no global key array.
/// The queue contains only active postings for the current suffix key.
pub(super) struct Lazy<'a> {
    frontier: Frontier<'a>,
    index: Box<dyn Probe + 'a>,
    discovery: Discovery<'a>,
    projected: u64,
    predicate: TermId,
    union: Union,
    seeks: u64,
}

impl<'a> Lazy<'a> {
    pub(super) fn new<S: Snapshot + ?Sized>(
        ctx: &Scope<'a, S>,
        incoming: Perm,
        predicate: TermId,
        compact: bool,
    ) -> Option<Self> {
        Self::create(
            ctx,
            incoming,
            predicate,
            compact,
            Discovery::Targets(ctx.graph.probe(incoming)),
        )
    }

    pub(super) fn project<S: Snapshot + ?Sized>(
        ctx: &Scope<'a, S>,
        incoming: Perm,
        predicate: TermId,
        suffix: u64,
        mode: Mode,
        projection: &mut Projection,
    ) -> Option<Self> {
        let table = projection.build(ctx, incoming, predicate, suffix, mode)?;
        Self::create(ctx, incoming, predicate, true, Discovery::Projection(table))
    }

    fn create<S: Snapshot + ?Sized>(
        ctx: &Scope<'a, S>,
        incoming: Perm,
        predicate: TermId,
        compact: bool,
        discovery: Discovery<'a>,
    ) -> Option<Self> {
        let mut index = ctx.graph.probe(incoming);
        let edges = count(&mut *index, &[predicate]);
        let (frontier, heap) = Frontier::new(ctx.budget, edges, compact)?;
        let union = Union::new(heap, edges.saturating_mul(16));
        Some(Self {
            frontier,
            index,
            discovery,
            projected: 0,
            predicate,
            union,
            seeks: 0,
        })
    }

    pub(super) fn report(&self, t: &mut Diagnostics) {
        self.union.report(t);
        self.frontier.report(t);
        t.note("induced_seeks", self.seeks);
    }

    pub(super) fn report_projection(&self, t: &mut Diagnostics) {
        if matches!(self.discovery, Discovery::Projection(_)) {
            t.note("transpose_visits", self.projected);
            self.frontier.report_projection(t);
        }
    }

    fn discover(&mut self, key: TermId, check: &impl Fn()) -> Option<()> {
        let domain = match &mut self.discovery {
            Discovery::Targets(index) => index,
            Discovery::Projection(table) => {
                self.union.spend()?;
                for x in table.predecessors(key) {
                    check();
                    self.union.spend()?;
                    self.projected += 1;
                    self.frontier.admit(x)?;
                }
                return Some(());
            }
        };
        let row = [self.predicate, key];
        let mut from = UNBOUND;
        loop {
            check();
            self.union.spend()?;
            self.seeks += 1;
            let Some(x) = seek(&mut *self.index, &row, from) else {
                break;
            };
            self.seeks += 1;
            let Some(next) = seek(&mut **domain, &[self.predicate], x) else {
                break;
            };
            if next != x {
                from = next;
                continue;
            }
            self.frontier.admit(x)?;
            let Some(after) = x.0.checked_add(1) else {
                break;
            };
            from = TermId(after);
        }
        Some(())
    }

    pub(super) fn extra(&mut self, root: TermId, check: impl Fn()) -> Option<u64> {
        self.union.begin_root(&mut self.frontier, root)?;
        let mut pivot = Key {
            id: root,
            degree: 0,
        };
        while let Some(id) = self.frontier.next() {
            let degree = count(&mut *self.index, &[self.predicate, id]);
            // Deterministic tie breaking across queue and stack orders.
            if degree > pivot.degree || degree == pivot.degree && id < pivot.id {
                pivot = Key { id, degree }
            }
            self.discover(id, &check)?;
        }
        match self.frontier.finish(pivot.id)? {
            Postings::All(keys) => self.union.seed(
                pivot,
                keys.iter().copied(),
                &mut *self.index,
                self.predicate,
                &check,
            )?,
            Postings::Residual(entries) => {
                self.union
                    .seed_reusing(entries, &mut *self.index, self.predicate, &check)?
            }
        }
        self.union
            .merge(root, pivot, &mut *self.index, self.predicate, &check)
    }
}

/// Work that a full independent posting search would have observed for
/// these roots. Keep these exact sizes separate from physical probes.
#[derive(Clone, Copy, Default)]
pub(super) struct Volume {
    active: u64,
    pivot: u64,
    residual: u64,
    max_active: u64,
}

impl Volume {
    /// Each active predecessor posting contains exactly one element.
    pub(super) fn functional(active: u64, roots: u64) -> Option<Self> {
        Some(Self {
            active: active.checked_mul(roots)?,
            pivot: roots,
            residual: active.checked_sub(1)?.checked_mul(roots)?,
            max_active: active,
        })
    }

    pub(super) fn add(&mut self, part: Self) -> Option<()> {
        self.active = self.active.checked_add(part.active)?;
        self.pivot = self.pivot.checked_add(part.pivot)?;
        self.residual = self.residual.checked_add(part.residual)?;
        self.max_active = self.max_active.max(part.max_active);
        Some(())
    }

    pub(super) fn report(&self, trace: &mut Diagnostics) {
        trace.note("logical_active_rows", self.active);
        trace.note("logical_max_active", self.max_active);
        trace.note("logical_pivot_values", self.pivot);
        trace.note("logical_residual_values", self.residual);
    }
}

impl Lazy<'_> {
    /// Return a root's exact posting volume alongside its cardinality so a
    /// certified equivalent root can account for the work it avoided.
    pub(super) fn measured(&mut self, root: TermId, check: impl Fn()) -> Option<(u64, Volume)> {
        let active = self.union.active;
        let pivot = self.union.pivot_values;
        let residual = self.union.residual_values;
        let n = self.extra(root, check)?;
        let active = self.union.active.checked_sub(active)?;
        Some((
            n,
            Volume {
                active,
                pivot: self.union.pivot_values.checked_sub(pivot)?,
                residual: self.union.residual_values.checked_sub(residual)?,
                max_active: active,
            },
        ))
    }
}
