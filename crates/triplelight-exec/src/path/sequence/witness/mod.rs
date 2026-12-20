//! Propagate matching middle terms through a nullable prefix. The proof
//! owns the graph state. Its consumers supply a source order and observe
//! each witness in that order without accessing the labels.
mod producer;

use super::super::{FastMap, FastSet, Perm, Snapshot, TermId, UNBOUND, Walk, over_budget, plan_trace, storage_failure};

/// Reverse propagation summarizes the set of matching middle terms of
/// ?s :p*/:q* :anchor. Keep a single witness ID until two distinct ones
/// meet. A vertex changes label at most twice, even in a cycle. A second
/// route to the *same* witness never creates another solution.
struct Mark {
    // Absent from the map means no witness. None here means several.
    witness: Option<TermId>,
    // A non-key with exactly one live successor can share all its
    // successor's results in order. Keys and forks represent themselves.
    successor: TermId,
}

pub(in crate::path) struct Witnesses {
    labels: FastMap<TermId, Mark>,
    keys: FastSet<TermId>,
    remaining: usize,
}

impl Walk {
    /// A traversal and its inverse must use exactly the same edges. Bound
    /// the work even for a dense prefix with very few distinct vertices.
    fn visit<S: Snapshot + ?Sized>(
        &self, graph: &S, x: TermId, backwards: bool, remaining: &mut usize, check: &impl Fn(),
        mut visit: impl FnMut(TermId) -> Option<()>,
    ) -> Option<()> {
        let Some(p) = self.predicate else { return Some(()) };
        let order = if self.reverse ^ backwards { Perm::Pos } else { Perm::Pso };
        for batch in graph.scan(order, &[p, x]) {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            *remaining = remaining.checked_sub(batch.len())?;
            for &y in &batch.cols[2] { visit(y)? }
        }
        Some(())
    }
}

impl Witnesses {
    fn workspace(&self) -> u64 { self.labels.len() as u64 * 256 }

    pub(in crate::path) fn propagate<S: Snapshot + ?Sized>(
        walk: &Walk, graph: &S, keys: FastSet<TermId>, cap: usize, check: impl Fn(),
    ) -> Option<Witnesses> {
        let mut labels: FastMap<_, _> = keys.iter()
            .map(|&x| (x, Mark { witness: Some(x), successor: UNBOUND })).collect();
        let mut queue: Vec<_> = keys.iter().map(|&x| (x, Some(x))).collect();
        let mut head = 0;
        let mut remaining = 16 * cap;
        while head < queue.len() {
            check();
            let (x, label) = queue[head];
            head += 1;
            walk.visit(graph, x, true, &mut remaining, &check, |y| {
                let next = if let Some(old) = labels.get_mut(&y) {
                    // A second edge can preserve the witness but change
                    // breadth-first order if this vertex later becomes
                    // ambiguous. Invalidate the shortcut even in that case.
                    if old.successor != x { old.successor = UNBOUND; }
                    if old.witness.is_none() || old.witness == label { return Some(()) }
                    old.witness = None;
                    None
                } else {
                    if labels.len() == cap { return None }
                    labels.insert(y, Mark { witness: label, successor: x });
                    label
                };
                if !walk.once { queue.push((y, next)); }
                Some(())
            })?;
        }
        Some(Witnesses { labels, keys, remaining })
    }
}

/// A repeated group references earlier emitted pairs in output order.
/// The traversal never owns evaluator rows or duplicates a list of keys.
pub(in crate::path) enum Witness {
    Key(TermId),
    Earlier(std::ops::Range<usize>),
}

impl Witnesses {
    /// Reserve the source list and replay workspace before ordering the
    /// sources. The caller discards the prefix if the edge allowance runs out.
    pub(in crate::path) fn pairs<S: Snapshot + ?Sized>(
        mut self, graph: &S, walk: &Walk, budget: Option<&crate::MemoryBudget>, check: impl Fn(),
        trace: Option<&mut plan_trace::Trace>, mut emit: impl FnMut(TermId, Witness),
    ) -> Option<()> {
        let bytes = self.workspace();
        let _work = budget.map(|b| b.try_charge(bytes).unwrap_or_else(|e| over_budget(e)));
        let mut spans: FastMap<TermId, std::ops::Range<usize>> = FastMap::default();
        let mut count = 0;
        for x in self.starts(graph, walk.reverse, &check, trace) {
            check();
            let root = self.representative(x, &check);
            if let Some(span) = spans.get(&root) {
                count += span.len();
                emit(x, Witness::Earlier(span.clone()));
            } else {
                let start = count;
                self.emit(graph, walk, root, &check, |key| {
                    count += 1;
                    emit(x, Witness::Key(key));
                })?;
                if count - start > 1 { spans.insert(root, start..count); }
            }
        }
        Some(())
    }

    /// Recover the original graph-domain order without building either
    /// global key list. Every propagated vertex already has a graph edge.
    fn starts<S: Snapshot + ?Sized>(
        &self, graph: &S, reverse: bool, check: impl Fn(), trace: Option<&mut plan_trace::Trace>,
    ) -> Vec<TermId> {
        if let Some(tr) = trace {
            tr.note("sources", self.labels.len());
            tr.note("ambiguous", self.labels.values().filter(|v| v.witness.is_none()).count());
        }
        let mut ids: Vec<_> = self.labels.keys().copied().collect();
        ids.sort_unstable();
        let mut probe = graph.probe(Perm::Spo);
        let mut objects = Vec::new();
        ids.retain(|x| {
            if !reverse && !self.keys.contains(x) { return true }
            check();
            if probe.count(&[*x]).unwrap_or_else(|e| storage_failure(e)) > 0 { return true }
            objects.push(*x);
            false
        });
        ids.extend(objects);
        ids
    }

    /// Every link skips a non-key with a single live successor. The
    /// first key or fork therefore has the identical ordered answer.
    /// Links point to earlier discoveries and cannot form a cycle.
    /// Path halving bounds work on long chains across many sources.
    fn representative(&mut self, mut x: TermId, check: impl Fn()) -> TermId {
        if self.labels[&x].witness.is_some() { return x }
        loop {
            let next = self.labels[&x].successor;
            if next == UNBOUND { return x }
            let skip = self.labels[&next].successor;
            if skip == UNBOUND { return next }
            check();
            self.labels.get_mut(&x).unwrap().successor = skip;
            x = skip;
        }
    }

    /// A source with one possible witness needs no forward search. For
    /// several witnesses, replay BFS only through vertices that can reach
    /// a key. Removing a dead branch cannot change the discovery order of
    /// any surviving vertex.
    fn emit<S: Snapshot + ?Sized>(
        &mut self, graph: &S, walk: &Walk, start: TermId, check: impl Fn(), mut emit: impl FnMut(TermId),
    ) -> Option<()> {
        if let Some(key) = self.labels[&start].witness {
            emit(key);
            return Some(());
        }
        let mut seen = FastSet::default();
        let mut queue = vec![start];
        seen.insert(start);
        if self.keys.contains(&start) { emit(start); }
        let mut head = 0;
        while head < queue.len() {
            check();
            let x = queue[head];
            head += 1;
            walk.visit(graph, x, false, &mut self.remaining, &check, |y| {
                if self.labels.contains_key(&y) && seen.insert(y) {
                    if self.keys.contains(&y) { emit(y); }
                    if !walk.once { queue.push(y); }
                }
                Some(())
            })?;
        }
        Some(())
    }
}
