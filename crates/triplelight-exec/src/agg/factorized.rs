//! Factorized tree aggregation (zero-materialization bottom-up Yannakakis / InsideOut cardinality propagation) for
//! acyclic `GROUP BY ?g` `COUNT(*)` / `COUNT(?v)` BGPs on the default graph.
//!
//! Instead of materializing the full join and then hashing rows into groups, we verify that the BGP's variable graph
//! is a single connected tree rooted at `?g`, orient every binary triple pattern from parent to child, and propagate
//! exact per-value multiplicities bottom-up in post-order. Every unary constraint filters its variable's active domain
//! in place, and every binary edge either counts unconstrained leaf degrees via index prefix counts or aggregates
//! child multiplicities into parent multiplicities (choosing the smaller side when both are bounded).
use super::super::{plan_trace, storage_failure, triple_term_free, Ctx, Row, UNBOUND};
use crate::id_hash::{FastMap, FastSet, IdMap};
use crate::model::{Perm, TermId};
use crate::pattern::Slot;
use crate::sparql::{NamedNodePattern, TriplePattern};
use crate::storage::Snapshot;
use rayon::prelude::*;
use std::collections::hash_map::Entry;
use std::collections::VecDeque;

/// Minimum bounded domain size to switch edge propagation to Rayon parallel chunks.
const PARALLEL_EDGE_THRESHOLD: usize = 16_384;
/// Entries per Rayon work chunk during parallel edge propagation.
const EDGE_MORSEL_SIZE: usize = 4_096;
/// Approximate heap bytes per `IdMap<u64>` entry (key + value + hash table overhead).
const MAP_ENTRY_BYTES: u64 = 32;

/// A unary triple pattern on a single variable `u` with constant predicate `p` and constant `c`.
///
/// - `(Var(u), p, c)` uses `Perm::Pos` with prefix `[p, c]` (`col 2` is `u`).
/// - `(c, p, Var(u))` uses `Perm::Pso` with prefix `[p, c]` (`col 2` is `u`).
#[derive(Copy, Clone)]
struct Unary {
    perm: Perm,
    prefix: [TermId; 2],
}

/// Orientation of a 2-variable triple pattern relative to `(parent, child)`.
#[derive(Copy, Clone)]
enum EdgeDir {
    /// `(parent, pred, child)` — `parent` is subject, `child` is object.
    Forward,
    /// `(child, pred, parent)` — `child` is subject, `parent` is object.
    Backward,
}

impl EdgeDir {
    /// Permutation keyed `(pred, parent, child)` (`col 1 = parent`, `col 2 = child`).
    fn parent_perm(self) -> Perm {
        match self {
            EdgeDir::Forward => Perm::Pso,
            EdgeDir::Backward => Perm::Pos,
        }
    }

    /// Permutation keyed `(pred, child, parent)` (`col 1 = child`, `col 2 = parent`).
    fn child_perm(self) -> Perm {
        match self {
            EdgeDir::Forward => Perm::Pos,
            EdgeDir::Backward => Perm::Pso,
        }
    }
}

#[derive(Copy, Clone)]
struct ParentEdge {
    parent: usize,
    pred: TermId,
    dir: EdgeDir,
}

struct TreePlan {
    root: usize,
    /// BFS order from `root`; iterating in reverse yields a post-order traversal.
    bfs_order: Vec<usize>,
    parent_edge: Vec<Option<ParentEdge>>,
    unaries: Vec<Vec<Unary>>,
    missing_const: bool,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
/// Evaluates an acyclic default-graph BGP grouped by `key_col` with identical non-DISTINCT `COUNT(*)` (`value_col`
/// `None`) or `COUNT(?v)` (`value_col` `Some(col)`) without materializing join rows. Returns `None` if the BGP is not
/// eligible (cyclic, disconnected, `< 3` variables, variable predicate, self-loop, duplicate pattern, non-empty input
/// bindings, or non-default graph).
pub(super) fn try_factorized_count_group(
    &self,
    patterns: &[TriplePattern],
    input: &[Row],
    key_col: usize,
    value_col: Option<usize>,
    out_cols: &[usize],
) -> Option<Vec<Row>> {
    if self.data.get().is_some()
        || input.len() != 1
        || input[0].iter().any(|&id| id != UNBOUND)
        || patterns.len() < 2
        || !triple_term_free(patterns)
    {
        return None;
    }

    let plan = self.build_tree_plan(patterns, key_col, value_col)?;
    let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, input.len()));

    if plan.missing_const {
        if let Some(tr) = tr {
            tr.finish("factorized-empty", 0);
        }
        return Some(Vec::new());
    }

    let Some(root_counts) = self.propagate_bottom_up(&plan) else {
        if let Some(tr) = tr {
            tr.finish("factorized-empty", 0);
        }
        return Some(Vec::new());
    };

    let rows = self.materialize_counts(
        root_counts.into_iter().filter(|&(_, c)| c > 0).map(|(k, c)| (k, c as i64)),
        key_col,
        out_cols,
    );
    if let Some(tr) = tr {
        tr.finish("factorized-tree", rows.len());
    }
    Some(rows)
}

/// Compiles `patterns`, validates tree structure rooted at `key_col`, and returns the oriented `TreePlan`.
fn build_tree_plan(
    &self,
    patterns: &[TriplePattern],
    key_col: usize,
    value_col: Option<usize>,
) -> Option<TreePlan> {
    let mut compiled: Vec<[Slot; 3]> = Vec::with_capacity(patterns.len());
    let mut var_to_node: FastMap<usize, usize> = FastMap::default();
    let mut missing_const = false;

    for p in patterns {
        let pred = match &p.predicate {
            NamedNodePattern::NamedNode(n) => Slot::Const(self.lookup(&n.clone().into())),
            NamedNodePattern::Variable(_) => return None,
        };
        let s = self.slot_of(&p.subject);
        let o = self.slot_of(&p.object);

        // Reject 0-variable (ground) patterns and self-loops (`s == o`).
        match (s, o) {
            (Slot::Const(_), Slot::Const(_)) => return None,
            (Slot::Var(u), Slot::Var(v)) if u == v => return None,
            _ => {}
        }

        let pat = [s, pred, o];
        if compiled.contains(&pat) {
            return None;
        }
        if pat.iter().any(|slot| matches!(slot, Slot::Const(None))) {
            missing_const = true;
        }
        for slot in [s, o] {
            if let Slot::Var(col) = slot {
                let next_id = var_to_node.len();
                var_to_node.entry(col).or_insert(next_id);
            }
        }
        compiled.push(pat);
    }

    let n_vars = var_to_node.len();
    if n_vars < 3 {
        return None;
    }
    let root = *var_to_node.get(&key_col)?;
    if let Some(vcol) = value_col
        && !var_to_node.contains_key(&vcol)
    {
        return None;
    }

    let mut unaries: Vec<Vec<Unary>> = vec![Vec::new(); n_vars];
    let mut adj: Vec<Vec<(usize, TermId, EdgeDir)>> = vec![Vec::new(); n_vars];
    let mut edge_pairs: FastSet<(usize, usize)> = FastSet::default();
    let mut n_edges = 0usize;

    for pat in &compiled {
        let pred_id = match pat[1] {
            Slot::Const(Some(id)) => id,
            Slot::Const(None) => UNBOUND, // Only used when `missing_const` is true.
            Slot::Var(_) => unreachable!(),
        };
        match (pat[0], pat[2]) {
            (Slot::Var(s_col), Slot::Const(o_opt)) => {
                let u = var_to_node[&s_col];
                unaries[u].push(Unary { perm: Perm::Pos, prefix: [pred_id, o_opt.unwrap_or(UNBOUND)] });
            }
            (Slot::Const(s_opt), Slot::Var(o_col)) => {
                let u = var_to_node[&o_col];
                unaries[u].push(Unary { perm: Perm::Pso, prefix: [pred_id, s_opt.unwrap_or(UNBOUND)] });
            }
            (Slot::Var(s_col), Slot::Var(o_col)) => {
                let u = var_to_node[&s_col];
                let v = var_to_node[&o_col];
                let pair = if u < v { (u, v) } else { (v, u) };
                if !edge_pairs.insert(pair) {
                    return None; // Parallel edge (2-cycle).
                }
                adj[u].push((v, pred_id, EdgeDir::Forward));
                adj[v].push((u, pred_id, EdgeDir::Backward));
                n_edges += 1;
            }
            _ => unreachable!(),
        }
    }

    if n_edges != n_vars - 1 {
        return None;
    }

    // BFS from `root` to verify connectivity and orient every edge `parent -> child`.
    let mut visited = vec![false; n_vars];
    let mut parent_edge: Vec<Option<ParentEdge>> = vec![None; n_vars];
    let mut bfs_order = Vec::with_capacity(n_vars);
    let mut queue = VecDeque::with_capacity(n_vars);

    visited[root] = true;
    queue.push_back(root);
    while let Some(u) = queue.pop_front() {
        bfs_order.push(u);
        for &(v, pred, dir) in &adj[u] {
            if !visited[v] {
                visited[v] = true;
                parent_edge[v] = Some(ParentEdge { parent: u, pred, dir });
                queue.push_back(v);
            }
        }
    }

    if bfs_order.len() != n_vars {
        return None;
    }

    Some(TreePlan { root, bfs_order, parent_edge, unaries, missing_const })
}

/// Runs bottom-up post-order cardinality propagation, returning the root's non-empty multiplicity map (or `None` if any
/// branch yields zero matches).
fn propagate_bottom_up(&self, plan: &TreePlan) -> Option<IdMap<u64>> {
    let n_vars = plan.bfs_order.len();
    let mut mult: Vec<Option<IdMap<u64>>> = vec![None; n_vars];

    for &u in plan.bfs_order.iter().rev() {
        self.check();

        if !plan.unaries[u].is_empty() && !self.apply_unaries(&plan.unaries[u], &mut mult[u]) {
            return None;
        }

        if let Some(edge) = plan.parent_edge[u] {
            let child_map = mult[u].take();
            if !self.propagate_edge(edge, child_map, &mut mult[edge.parent]) {
                return None;
            }
        }
    }

    let root_map = mult[plan.root].take()?;
    (!root_map.is_empty()).then_some(root_map)
}

/// Applies all unary constraints on one node. Returns `false` if the surviving domain is empty.
fn apply_unaries(
    &self,
    unaries: &[Unary],
    domain: &mut Option<IdMap<u64>>,
) -> bool {
    let snap = self.snap;
    match domain {
        None => {
            // Leaf node: pick the smallest unary constraint to scan, then filter by the rest in ascending ID order.
            let mut best_idx = 0;
            let mut best_count = u64::MAX;
            for (i, u) in unaries.iter().enumerate() {
                let c = snap.count(u.perm, &u.prefix).unwrap_or_else(|e| storage_failure(e));
                if c == 0 {
                    return false;
                }
                if c < best_count {
                    best_count = c;
                    best_idx = i;
                }
            }

            let first = unaries[best_idx];
            let mut held = self.reserve(best_count.saturating_mul(std::mem::size_of::<TermId>() as u64));
            let mut cands = Vec::with_capacity(best_count as usize);
            let mut seen = 0usize;
            for_each_col(snap, first.perm, &first.prefix, 2, |id| {
                seen += 1;
                if seen.is_multiple_of(4096) {
                    self.check();
                }
                cands.push(id);
            });

            // `cands` is already sorted ascending from the index scan, so stateful probes advance sequentially.
            for (i, u) in unaries.iter().enumerate() {
                if i == best_idx {
                    continue;
                }
                let mut probe = snap.probe(u.perm);
                let mut checked = 0usize;
                cands.retain(|&id| {
                    checked += 1;
                    if checked.is_multiple_of(4096) {
                        self.check();
                    }
                    probe.count(&[u.prefix[0], u.prefix[1], id]).unwrap_or_else(|e| storage_failure(e)) > 0
                });
                if cands.is_empty() {
                    return false;
                }
            }

            Self::resize(&mut held, cands.len() as u64 * MAP_ENTRY_BYTES);
            let mut map = IdMap::with_capacity_and_hasher(cands.len(), Default::default());
            for id in cands {
                map.insert(id, 1);
            }
            *domain = Some(map);
            true
        }
        Some(map) => {
            if map.is_empty() {
                return false;
            }
            let mut keys: Vec<TermId> = map.keys().copied().collect();
            keys.sort_unstable();
            for u in unaries {
                let mut probe = snap.probe(u.perm);
                let mut kept = Vec::with_capacity(keys.len());
                for (i, &id) in keys.iter().enumerate() {
                    if i.is_multiple_of(4096) {
                        self.check();
                    }
                    let c = probe
                        .count(&[u.prefix[0], u.prefix[1], id])
                        .unwrap_or_else(|e| storage_failure(e));
                    if c == 0 {
                        map.remove(&id);
                    } else {
                        kept.push(id);
                    }
                }
                keys = kept;
                if map.is_empty() {
                    return false;
                }
            }
            true
        }
    }
}

/// Propagates `child_map` up to `parent_map` along `edge`. Returns `false` if `parent_map` becomes empty.
fn propagate_edge(
    &self,
    edge: ParentEdge,
    child_map: Option<IdMap<u64>>,
    parent_map: &mut Option<IdMap<u64>>,
) -> bool {
    let snap = self.snap;
    let parent_perm = edge.dir.parent_perm();
    let child_perm = edge.dir.child_perm();

    match child_map {
        None => {
            // Unconstrained leaf child: multiply parent multiplicities by child degree.
            match parent_map {
                Some(p_map) => {
                    if p_map.is_empty() {
                        return false;
                    }
                    let mut p_ids: Vec<TermId> = p_map.keys().copied().collect();
                    p_ids.sort_unstable();
                    let mut probe = snap.probe(parent_perm);
                    for (i, p_id) in p_ids.into_iter().enumerate() {
                        if i.is_multiple_of(4096) {
                            self.check();
                        }
                        let deg = probe
                            .count(&[edge.pred, p_id])
                            .unwrap_or_else(|e| storage_failure(e));
                        if deg == 0 {
                            p_map.remove(&p_id);
                        } else if let Some(m) = p_map.get_mut(&p_id) {
                            *m *= deg;
                        }
                    }
                    !p_map.is_empty()
                }
                None => {
                    // Single linear pass over `(pred, parent, child)` — `parent` is sorted, so run-length count.
                    let mut p_map: IdMap<u64> = IdMap::default();
                    let mut held = self.reserve(0);
                    let mut prev: Option<TermId> = None;
                    let mut run = 0u64;
                    let mut scanned = 0usize;

                    for_each_col(snap, parent_perm, &[edge.pred], 1, |p_id| {
                        scanned += 1;
                        if scanned.is_multiple_of(4096) {
                            self.check();
                        }
                        match prev {
                            Some(cur) if cur == p_id => run += 1,
                            Some(cur) => {
                                p_map.insert(cur, run);
                                if p_map.len().is_multiple_of(4096) {
                                    Self::resize(&mut held, p_map.len() as u64 * MAP_ENTRY_BYTES);
                                }
                                prev = Some(p_id);
                                run = 1;
                            }
                            None => {
                                prev = Some(p_id);
                                run = 1;
                            }
                        }
                    });
                    if let Some(cur) = prev {
                        p_map.insert(cur, run);
                    }
                    if p_map.is_empty() {
                        return false;
                    }
                    Self::resize(&mut held, p_map.len() as u64 * MAP_ENTRY_BYTES);
                    *parent_map = Some(p_map);
                    true
                }
            }
        }
        Some(child_map) => {
            if child_map.is_empty() {
                return false;
            }
            // Adaptive direction: if `parent_map` is already bounded and strictly smaller, probe from `parent_map`.
            if parent_map.as_ref().is_some_and(|p| p.len() < child_map.len()) {
                let existing = parent_map.take().unwrap();
                let next = self.probe_from_parent(parent_perm, edge.pred, existing, &child_map);
                if next.is_empty() {
                    return false;
                }
                *parent_map = Some(next);
                return true;
            }

            // Otherwise iterate `child_map` and accumulate into `edge_contrib` (filtering by `parent_map` if present).
            let mut edge_contrib = self.accumulate_from_child(
                child_perm,
                edge.pred,
                child_map,
                parent_map.as_ref(),
            );
            if edge_contrib.is_empty() {
                return false;
            }
            if let Some(existing) = parent_map.take() {
                for (p_id, contrib) in &mut edge_contrib {
                    *contrib *= existing[p_id];
                }
            }
            *parent_map = Some(edge_contrib);
            true
        }
    }
}

/// Probes each `(p_id, p_mult)` in `existing` against `parent_perm(pred, p_id)` and multiplies by the sum of
/// matching `child_map` multiplicities.
fn probe_from_parent(
    &self,
    parent_perm: Perm,
    pred: TermId,
    existing: IdMap<u64>,
    child_map: &IdMap<u64>,
) -> IdMap<u64> {
    let snap = self.snap;
    if existing.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
        let interrupt = self.interrupt;
        let entries: Vec<(TermId, u64)> = existing.into_iter().collect();
        let kept: Vec<(TermId, u64)> = entries
            .par_chunks(EDGE_MORSEL_SIZE)
            .flat_map_iter(|chunk| {
                let mut local = Vec::new();
                for (i, &(p_id, p_mult)) in chunk.iter().enumerate() {
                    if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                        intr.check();
                    }
                    let mut sum = 0u64;
                    for_each_col(snap, parent_perm, &[pred, p_id], 2, |c_id| {
                        if let Some(&c_mult) = child_map.get(&c_id) {
                            sum += c_mult;
                        }
                    });
                    if sum > 0 {
                        local.push((p_id, p_mult * sum));
                    }
                }
                local
            })
            .collect();
        let _held = self.reserve(kept.len() as u64 * MAP_ENTRY_BYTES);
        let mut out = IdMap::with_capacity_and_hasher(kept.len(), Default::default());
        for (p_id, m) in kept {
            out.insert(p_id, m);
        }
        return out;
    }

    let mut out: IdMap<u64> = IdMap::default();
    let mut held = self.reserve(0);
    for (i, (p_id, p_mult)) in existing.into_iter().enumerate() {
        if i.is_multiple_of(4096) {
            self.check();
        }
        let mut sum = 0u64;
        for_each_col(snap, parent_perm, &[pred, p_id], 2, |c_id| {
            if let Some(&c_mult) = child_map.get(&c_id) {
                sum += c_mult;
            }
        });
        if sum > 0 {
            out.insert(p_id, p_mult * sum);
            if out.len().is_multiple_of(4096) {
                Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
            }
        }
    }
    Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
    out
}

/// Iterates `(c_id, c_mult)` in `child_map`, scans `child_perm(pred, c_id)` for parent neighbors `p_id`, and
/// accumulates `c_mult` into `edge_contrib[p_id]` (skipping `p_id`s absent from `parent_filter` when provided).
fn accumulate_from_child(
    &self,
    child_perm: Perm,
    pred: TermId,
    child_map: IdMap<u64>,
    parent_filter: Option<&IdMap<u64>>,
) -> IdMap<u64> {
    let snap = self.snap;
    if child_map.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
        let interrupt = self.interrupt;
        let budget = self.budget;
        let entries: Vec<(TermId, u64)> = child_map.into_iter().collect();
        let partials: Vec<IdMap<u64>> = entries
            .par_chunks(EDGE_MORSEL_SIZE)
            .fold(
                || {
                    (
                        IdMap::<u64>::default(),
                        budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e))),
                    )
                },
                |(mut local, mut held), chunk| {
                    for (i, &(c_id, c_mult)) in chunk.iter().enumerate() {
                        if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                            intr.check();
                        }
                        for_each_col(snap, child_perm, &[pred, c_id], 2, |p_id| {
                            if parent_filter.is_none_or(|pf| pf.contains_key(&p_id)) {
                                let entry = local.entry(p_id);
                                let was_vacant = matches!(entry, Entry::Vacant(_));
                                *entry.or_insert(0) += c_mult;
                                if was_vacant && local.len().is_multiple_of(4096) {
                                    Self::resize(&mut held, local.len() as u64 * MAP_ENTRY_BYTES);
                                }
                            }
                        });
                    }
                    (local, held)
                },
            )
            .map(|(local, _)| local)
            .collect();
        return self.merge_id_maps(partials);
    }

    let mut out: IdMap<u64> = IdMap::default();
    let mut held = self.reserve(0);
    for (i, (c_id, c_mult)) in child_map.into_iter().enumerate() {
        if i.is_multiple_of(4096) {
            self.check();
        }
        for_each_col(snap, child_perm, &[pred, c_id], 2, |p_id| {
            if parent_filter.is_none_or(|pf| pf.contains_key(&p_id)) {
                let entry = out.entry(p_id);
                let was_vacant = matches!(entry, Entry::Vacant(_));
                *entry.or_insert(0) += c_mult;
                if was_vacant && out.len().is_multiple_of(4096) {
                    Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
                }
            }
        });
    }
    Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
    out
}

/// Merges thread-local multiplicity maps by summing counts into the largest partial map.
fn merge_id_maps(&self, partials: Vec<IdMap<u64>>) -> IdMap<u64> {
    let mut partials: Vec<IdMap<u64>> = partials.into_iter().filter(|m| !m.is_empty()).collect();
    if let Some(max_idx) = partials.iter().enumerate().max_by_key(|(_, m)| m.len()).map(|(i, _)| i) {
        partials.swap(0, max_idx);
    }
    let mut partials = partials.into_iter();
    let mut merged = partials.next().unwrap_or_default();
    let mut held = self.reserve(merged.len() as u64 * MAP_ENTRY_BYTES);
    for partial in partials {
        for (i, (key, count)) in partial.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let entry = merged.entry(key);
            let was_vacant = matches!(entry, Entry::Vacant(_));
            *entry.or_insert(0) += count;
            if was_vacant && merged.len().is_multiple_of(4096) {
                Self::resize(&mut held, merged.len() as u64 * MAP_ENTRY_BYTES);
            }
        }
    }
    Self::resize(&mut held, merged.len() as u64 * MAP_ENTRY_BYTES);
    merged
}
}

/// Calls `f` for every value in key position `col` (`1` or `2`) of `perm` matching `prefix` (`prefix.len() >= 1`).
#[inline]
fn for_each_col<S: Snapshot + ?Sized>(
    snap: &S,
    perm: Perm,
    prefix: &[TermId],
    col: usize,
    mut f: impl FnMut(TermId),
) {
    debug_assert!(!prefix.is_empty() && (col == 1 || col == 2));
    if let Some(tails) = snap.matching_tail(perm, prefix) {
        let idx = col - 1;
        for t in tails {
            f(t[idx]);
        }
        return;
    }
    if let Some(rows) = snap.matching_rows(perm, prefix) {
        for r in rows {
            f(r[col]);
        }
        return;
    }
    for batch in snap.scan(perm, prefix) {
        let batch = batch.unwrap_or_else(|e| storage_failure(e));
        for &id in &batch.cols[col] {
            f(id);
        }
    }
}

#[cfg(test)]
mod tests {
    use crate::model::{Perm, TermId, TripleBatch};
    use crate::plan_trace;
    use crate::storage::{Dictionary, Snapshot, StorageError};
    use crate::{query_with, Options, QueryResult};
    use std::collections::HashMap;
    use triplelight_rdf::{NamedNode, Term, TermRef};

    struct MemSnap {
        terms: Vec<Term>,
        ids: HashMap<Term, TermId>,
        by_perm: Vec<(Perm, Vec<[TermId; 3]>)>,
    }

    impl MemSnap {
        fn new(triples: Vec<(Term, Term, Term)>) -> Self {
            let mut terms = Vec::new();
            let mut ids = HashMap::new();
            let mut intern = |t: Term| -> TermId {
                if let Some(&id) = ids.get(&t) {
                    return id;
                }
                let id = TermId((terms.len() + 1) as u64);
                ids.insert(t.clone(), id);
                terms.push(t);
                id
            };
            let raw: Vec<[TermId; 3]> = triples
                .into_iter()
                .map(|(s, p, o)| [intern(s), intern(p), intern(o)])
                .collect();
            let by_perm = Perm::ALL
                .into_iter()
                .map(|perm| {
                    let o = perm.order();
                    let mut rows: Vec<[TermId; 3]> = raw.iter().map(|r| o.map(|i| r[i])).collect();
                    rows.sort();
                    rows.dedup();
                    (perm, rows)
                })
                .collect();
            Self { terms, ids, by_perm }
        }

        fn range(&self, perm: Perm, prefix: &[TermId]) -> &[[TermId; 3]] {
            let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            &rows[lo..hi]
        }
    }

    impl Dictionary for MemSnap {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            Ok(self.ids.get(term).copied())
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            Ok(self.terms[(id.0 - 1) as usize].clone())
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            f(self.terms[(id.0 - 1) as usize].as_ref());
            Ok(())
        }
    }

    impl Snapshot for MemSnap {
        fn scan<'a>(
            &'a self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            let mut batch = TripleBatch::default();
            for r in self.range(perm, prefix) {
                for (i, &id) in r.iter().enumerate() {
                    batch.cols[i].push(id);
                }
            }
            Box::new(std::iter::once(Ok(batch)))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            Ok(self.range(perm, prefix).len() as u64)
        }
        fn seek(
            &self,
            perm: Perm,
            prefix: &[TermId],
            target: TermId,
        ) -> Result<Option<TermId>, StorageError> {
            let rows = self.range(perm, prefix);
            let k = prefix.len();
            let idx = rows.partition_point(|r| r[k] < target);
            Ok(rows.get(idx).map(|r| r[k]))
        }
        fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> {
            Some(self.range(perm, prefix))
        }
    }

    fn iri(s: &str) -> Term {
        Term::NamedNode(NamedNode::new_unchecked(s))
    }

    fn sorted_rows(res: QueryResult) -> Vec<Vec<Option<Term>>> {
        let QueryResult::Solutions { mut rows, .. } = res else {
            panic!("expected solutions");
        };
        rows.sort_by(|a, b| {
            let sa: Vec<String> = a.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            let sb: Vec<String> = b.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            sa.cmp(&sb)
        });
        rows
    }

    fn assert_factorized_matches_general(
        snap: &MemSnap,
        query: &str,
        expect_strategy: Option<&str>,
    ) -> Vec<Vec<Option<Term>>> {
        let (fast_res, lines) = plan_trace::capture(|| {
            query_with(snap, query, &Options { count_pushdown: false, ..Options::default() }).unwrap()
        });
        let fast = sorted_rows(fast_res);
        let general = sorted_rows(
            query_with(
                snap,
                query,
                &Options { general_group: true, count_pushdown: false, ..Options::default() },
            )
            .unwrap(),
        );
        assert_eq!(fast, general, "factorized path diverged from general path for query:\n{query}");
        if let Some(expected) = expect_strategy {
            assert!(
                lines.iter().any(|l| l.contains(&format!("strategy={expected}"))),
                "expected strategy={expected} in trace lines: {lines:?}"
            );
        } else {
            assert!(
                lines.iter().all(|l| !l.contains("strategy=factorized-")),
                "expected fallback (no factorized strategy), got trace lines: {lines:?}"
            );
        }
        fast
    }

    #[test]
    fn bsbm_bi_q1_seven_pattern_tree_matches_general() {
        let p_type = iri("http://www.w3.org/1999/02/22-rdf-syntax-ns#type");
        let p_feature = iri("http://bsbm.org/productFeature");
        let p_producer = iri("http://bsbm.org/producer");
        let p_country = iri("http://bsbm.org/country");
        let p_review_for = iri("http://bsbm.org/reviewFor");
        let p_reviewer = iri("http://bsbm.org/reviewer");
        let us = iri("http://bsbm.org/country/US");
        let de = iri("http://bsbm.org/country/DE");
        let feat_a = iri("http://bsbm.org/feature/A");
        let feat_b = iri("http://bsbm.org/feature/B");

        let mut triples = Vec::new();
        // Producers: 0..4 in US, 4..6 in DE
        for pr in 0..6 {
            let prod_node = iri(&format!("http://bsbm.org/producer/{pr}"));
            triples.push((prod_node, p_country.clone(), if pr < 4 { us.clone() } else { de.clone() }));
        }
        // Reviewers: even in US, odd in DE
        for rv in 0..10 {
            let rev_node = iri(&format!("http://bsbm.org/reviewer/{rv}"));
            triples.push((rev_node, p_country.clone(), if rv % 2 == 0 { us.clone() } else { de.clone() }));
        }
        // Products across 3 product types, some with multiple types, multiple producers, multiple reviews.
        for p in 0..15 {
            let prod = iri(&format!("http://bsbm.org/product/{p}"));
            let pt = iri(&format!("http://bsbm.org/productType/{}", p % 3));
            triples.push((prod.clone(), p_type.clone(), pt));
            if p % 5 == 0 {
                triples.push((prod.clone(), p_type.clone(), iri("http://bsbm.org/productType/shared")));
            }
            if p % 2 == 0 {
                triples.push((prod.clone(), p_feature.clone(), feat_a.clone()));
            } else {
                triples.push((prod.clone(), p_feature.clone(), feat_b.clone()));
            }
            // Attach 1 or 2 producers to exercise multi-producer fanout
            triples.push((prod.clone(), p_producer.clone(), iri(&format!("http://bsbm.org/producer/{}", p % 6))));
            if p % 4 == 0 {
                triples.push((prod.clone(), p_producer.clone(), iri(&format!("http://bsbm.org/producer/{}", (p + 1) % 6))));
            }
            // Attach (p % 4 + 1) reviews
            for r in 0..(p % 4 + 1) {
                let rev = iri(&format!("http://bsbm.org/review/{p}_{r}"));
                triples.push((rev.clone(), p_review_for.clone(), prod.clone()));
                triples.push((rev, p_reviewer.clone(), iri(&format!("http://bsbm.org/reviewer/{}", (p + r) % 10))));
            }
        }
        let snap = MemSnap::new(triples);

        // Exact 7-pattern BSBM BI Q1 tree shape
        let q = r#"
            SELECT ?productType (COUNT(?product) AS ?reviewCount)
            WHERE {
                ?product <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> ?productType .
                ?product <http://bsbm.org/productFeature> <http://bsbm.org/feature/A> .
                ?product <http://bsbm.org/producer> ?producer .
                ?producer <http://bsbm.org/country> <http://bsbm.org/country/US> .
                ?review <http://bsbm.org/reviewFor> ?product .
                ?review <http://bsbm.org/reviewer> ?reviewer .
                ?reviewer <http://bsbm.org/country> <http://bsbm.org/country/US> .
            }
            GROUP BY ?productType
        "#;
        let rows = assert_factorized_matches_general(&snap, q, Some("factorized-tree"));
        assert!(!rows.is_empty());

        // Same query with COUNT(*)
        let q_star = q.replace("COUNT(?product)", "COUNT(*)");
        let rows_star = assert_factorized_matches_general(&snap, &q_star, Some("factorized-tree"));
        assert_eq!(rows_star, rows);
    }

    #[test]
    fn multi_branch_star_of_stars_multiplies_branch_multiplicities() {
        let p_in = iri("http://ex.org/inGroup");
        let p_a = iri("http://ex.org/branchA");
        let p_b = iri("http://ex.org/branchB");
        let p_c = iri("http://ex.org/branchC");
        let p_tag = iri("http://ex.org/tag");
        let ok = iri("http://ex.org/ok");

        let mut triples = Vec::new();
        // g1 has hub h1 (mA=2, mB=3, mC=4 => 24) and hub h2 (mA=1, mB=2, mC=0 => dropped)
        // g2 has hub h3 (mA=3, mB=2, mC=2 => 12) and hub h4 (mA=2, mB=1, mC=5 => 10) => total 22
        let hubs = [
            ("g1", "h1", 2, 3, 4),
            ("g1", "h2", 1, 2, 0),
            ("g2", "h3", 3, 2, 2),
            ("g2", "h4", 2, 1, 5),
        ];
        for (g, h, na, nb, nc) in hubs {
            let gn = iri(&format!("http://ex.org/{g}"));
            let hn = iri(&format!("http://ex.org/{h}"));
            triples.push((hn.clone(), p_in.clone(), gn));
            for i in 0..na {
                let a = iri(&format!("http://ex.org/{h}_a{i}"));
                triples.push((hn.clone(), p_a.clone(), a));
            }
            for i in 0..nb {
                // Backward edge into hub + unary filter on leaf
                let b = iri(&format!("http://ex.org/{h}_b{i}"));
                triples.push((b.clone(), p_b.clone(), hn.clone()));
                triples.push((b, p_tag.clone(), ok.clone()));
            }
            for i in 0..nc {
                let c = iri(&format!("http://ex.org/{h}_c{i}"));
                triples.push((hn.clone(), p_c.clone(), c));
            }
        }
        let snap = MemSnap::new(triples);

        let q = r#"
            SELECT ?g (COUNT(*) AS ?cnt)
            WHERE {
                ?h <http://ex.org/inGroup> ?g .
                ?h <http://ex.org/branchA> ?a .
                ?b <http://ex.org/branchB> ?h .
                ?b <http://ex.org/tag> <http://ex.org/ok> .
                ?h <http://ex.org/branchC> ?c .
            }
            GROUP BY ?g
        "#;
        let rows = assert_factorized_matches_general(&snap, q, Some("factorized-tree"));
        assert_eq!(rows.len(), 2);
    }

    #[test]
    fn empty_branch_returns_zero_rows() {
        let p1 = iri("http://ex.org/p1");
        let p2 = iri("http://ex.org/p2");
        let p3 = iri("http://ex.org/p3");
        let tag = iri("http://ex.org/tag");
        let snap = MemSnap::new(vec![
            (iri("http://ex.org/g1"), p1, iri("http://ex.org/m1")),
            (iri("http://ex.org/m1"), p2, iri("http://ex.org/l1")),
            (iri("http://ex.org/l1"), p3, iri("http://ex.org/other")),
            (iri("http://ex.org/unrelated"), tag, iri("http://ex.org/wanted")),
        ]);

        // Case 1: constant exists in dictionary, but intersection with tree branch is empty
        let q_empty_join = r#"
            SELECT ?g (COUNT(*) AS ?c)
            WHERE {
                ?g <http://ex.org/p1> ?m .
                ?m <http://ex.org/p2> ?l .
                ?l <http://ex.org/tag> <http://ex.org/wanted> .
            }
            GROUP BY ?g
        "#;
        let rows = assert_factorized_matches_general(&snap, q_empty_join, Some("factorized-empty"));
        assert!(rows.is_empty());

        // Case 2: constant absent from dictionary
        let q_missing = r#"
            SELECT ?g (COUNT(*) AS ?c)
            WHERE {
                ?g <http://ex.org/p1> ?m .
                ?m <http://ex.org/p2> ?l .
                ?l <http://ex.org/tag> <http://ex.org/does_not_exist> .
            }
            GROUP BY ?g
        "#;
        let rows_missing = assert_factorized_matches_general(&snap, q_missing, Some("factorized-empty"));
        assert!(rows_missing.is_empty());
    }

    #[test]
    fn cyclic_bgp_falls_back_cleanly() {
        let p1 = iri("http://ex.org/p1");
        let p2 = iri("http://ex.org/p2");
        let p3 = iri("http://ex.org/p3");
        let a = iri("http://ex.org/a");
        let b = iri("http://ex.org/b");
        let c = iri("http://ex.org/c");
        let snap = MemSnap::new(vec![
            (a.clone(), p1.clone(), b.clone()),
            (b.clone(), p2.clone(), c.clone()),
            (c.clone(), p3.clone(), a.clone()),
            (a.clone(), p2, b),
        ]);

        // 3-cycle (triangle)
        let q_triangle = r#"
            SELECT ?x (COUNT(*) AS ?cnt)
            WHERE {
                ?x <http://ex.org/p1> ?y .
                ?y <http://ex.org/p2> ?z .
                ?z <http://ex.org/p3> ?x .
            }
            GROUP BY ?x
        "#;
        let rows = assert_factorized_matches_general(&snap, q_triangle, None);
        assert_eq!(rows.len(), 1);

        // 2-cycle (parallel edges between ?x and ?y) plus a third variable ?z
        let q_parallel = r#"
            SELECT ?x (COUNT(*) AS ?cnt)
            WHERE {
                ?x <http://ex.org/p1> ?y .
                ?x <http://ex.org/p2> ?y .
                ?y <http://ex.org/p2> ?z .
            }
            GROUP BY ?x
        "#;
        let rows_p = assert_factorized_matches_general(&snap, q_parallel, None);
        assert_eq!(rows_p.len(), 1);
    }

    #[test]
    fn having_duplicate_count_aliases_uses_factorized_path() {
        let p1 = iri("http://ex.org/p1");
        let p2 = iri("http://ex.org/p2");
        let mut triples = Vec::new();
        for g in 0..5 {
            let gn = iri(&format!("http://ex.org/g{g}"));
            for m in 0..=g {
                let mn = iri(&format!("http://ex.org/m{g}_{m}"));
                triples.push((gn.clone(), p1.clone(), mn.clone()));
                for l in 0..2 {
                    triples.push((mn.clone(), p2.clone(), iri(&format!("http://ex.org/l{g}_{m}_{l}"))));
                }
            }
        }
        let snap = MemSnap::new(triples);

        // HAVING duplicates COUNT(?l) in `aggs`
        let q = r#"
            SELECT ?g (COUNT(?l) AS ?cnt)
            WHERE {
                ?g <http://ex.org/p1> ?m .
                ?m <http://ex.org/p2> ?l .
            }
            GROUP BY ?g
            HAVING (COUNT(?l) > 4)
        "#;
        let rows = assert_factorized_matches_general(&snap, q, Some("factorized-tree"));
        // g=0 -> 2, g=1 -> 4, g=2 -> 6, g=3 -> 8, g=4 -> 10 => 3 groups > 4
        assert_eq!(rows.len(), 3);

        let q_star = r#"
            SELECT ?g (COUNT(*) AS ?cnt)
            WHERE {
                ?g <http://ex.org/p1> ?m .
                ?m <http://ex.org/p2> ?l .
            }
            GROUP BY ?g
            HAVING (COUNT(*) > 4)
        "#;
        let rows_star = assert_factorized_matches_general(&snap, q_star, Some("factorized-tree"));
        assert_eq!(rows_star, rows);
    }

    #[test]
    fn parallel_edge_propagation_and_root_unaries_match_general() {
        let p_type = iri("http://ex.org/type");
        let p_in = iri("http://ex.org/in");
        let p_tag = iri("http://ex.org/tag");
        let ok = iri("http://ex.org/ok");
        let root_ok = iri("http://ex.org/rootOk");

        // 17,000 leaves (> PARALLEL_EDGE_THRESHOLD = 16_384) -> 200 hubs -> 10 groups (half with root_ok)
        let mut triples = Vec::with_capacity(35_000);
        for g in 0..10usize {
            let gn = iri(&format!("http://ex.org/g{g}"));
            if g % 2 == 0 {
                triples.push((gn, p_tag.clone(), root_ok.clone()));
            }
        }
        for h in 0..200usize {
            let hn = iri(&format!("http://ex.org/h{h}"));
            let gn = iri(&format!("http://ex.org/g{}", h % 10));
            triples.push((hn, p_type.clone(), gn));
        }
        for l in 0..17_000usize {
            let ln = iri(&format!("http://ex.org/l{l}"));
            let hn = iri(&format!("http://ex.org/h{}", l % 200));
            triples.push((ln.clone(), p_in.clone(), hn));
            triples.push((ln, p_tag.clone(), ok.clone()));
        }
        let snap = MemSnap::new(triples);

        let q = r#"
            SELECT ?g (COUNT(?l) AS ?cnt)
            WHERE {
                ?g <http://ex.org/tag> <http://ex.org/rootOk> .
                ?h <http://ex.org/type> ?g .
                ?l <http://ex.org/in> ?h .
                ?l <http://ex.org/tag> <http://ex.org/ok> .
            }
            GROUP BY ?g
        "#;
        let rows = assert_factorized_matches_general(&snap, q, Some("factorized-tree"));
        assert_eq!(rows.len(), 5);
    }
}
