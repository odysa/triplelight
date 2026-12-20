//! A reverse closure only continues at vertices with incoming edges.
//! Count the union of their full postings. Keep the largest posting
//! compressed, using its cardinality and successor queries for subtraction.
use super::{Diagnostics, Perm, Probe, Scope, Snapshot, TermId, UNBOUND, count, seek};
use std::{cmp::Reverse, collections::BinaryHeap};

struct Key {
    id: TermId,
    degree: u64,
}

type Entry = Reverse<(TermId, TermId)>;

struct Cover {
    keys: Vec<Key>,
    seen: Vec<bool>,
    queue: Vec<usize>,
    residual: BinaryHeap<Entry>,
    fuel: u64,
    active: u64,
    pivot_values: u64,
    residual_values: u64,
    membership: u64,
}

impl Cover {
    fn spend(&mut self) -> Option<()> {
        self.fuel = self.fuel.checked_sub(1)?;
        Some(())
    }

    /// Breadth-first search in the induced graph on step targets. Seek
    /// past all other predecessors, including high-degree leaf ranges.
    fn collect(
        &mut self,
        root: usize,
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
            self.active += 1;
            let row = [p, self.keys[current].id];
            if self.keys[current].degree > self.keys[pivot].degree {
                pivot = current
            }
            let mut i = 0;
            while i < self.keys.len() {
                check();
                self.spend()?;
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

    /// All distinct nonroot predecessors in the pivot contribute once.
    /// Merge the remaining postings, ignoring the root, duplicates and
    /// members of the pivot. Reuse the pivot successor across gaps.
    fn extra(
        &mut self,
        root: usize,
        index: &mut dyn Probe,
        p: TermId,
        check: &impl Fn(),
    ) -> Option<u64> {
        let pivot = self.collect(root, index, p, check)?;
        let target = self.keys[root].id;
        let row = [p, self.keys[pivot].id];
        self.pivot_values = self.pivot_values.saturating_add(self.keys[pivot].degree);
        let cycle = seek(index, &row, target) == Some(target);
        let mut n = self.keys[pivot].degree.checked_sub(u64::from(cycle))?;
        for &i in &self.queue {
            if i != pivot {
                check();
                let key = self.keys[i].id;
                let first = seek(index, &[p, key], UNBOUND)?;
                self.residual.push(Reverse((first, key)));
            }
        }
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
        residual: BinaryHeap::with_capacity(n),
        fuel,
        active: 0,
        pivot_values: 0,
        residual_values: 0,
        membership: 0,
    };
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
        let extra = cover.extra(i, &mut *index, p, &|| ctx.check())?;
        total = total.checked_add(degree.checked_mul(extra)?)?;
    }
    if let Some(t) = trace {
        t.note("step_keys", n);
        t.note("overlap_keys", hits);
        t.note("active_rows", cover.active);
        t.note("pivot_values", cover.pivot_values);
        t.note("residual_values", cover.residual_values);
        t.note("membership_seeks", cover.membership);
        t.note("pivot_bytes", unit * cap as u64);
    }
    Some(total)
}
