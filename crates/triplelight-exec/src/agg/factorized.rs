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
use crate::storage::{Probe, Snapshot};
use rayon::prelude::*;
use std::collections::hash_map::Entry;
use std::collections::VecDeque;

/// Minimum bounded domain size to switch edge propagation to Rayon parallel chunks.
const PARALLEL_EDGE_THRESHOLD: usize = 2_048;
/// Minimum domain size to parallelize fused pass-through chain propagation.
const PARALLEL_PASSTHROUGH_THRESHOLD: usize = 1_024;
/// Entries per Rayon work chunk during parallel edge propagation.
const EDGE_MORSEL_SIZE: usize = 1_024;
/// Approximate heap bytes per `IdMap<u64>` entry (key + value + hash table overhead).
const MAP_ENTRY_BYTES: u64 = 32;
/// Maximum ID span for a direct-indexed dense multiplicity lookup (`<= 8 MiB` of `u64`s).
const MAX_DENSE_SPAN: u64 = 1_048_576;

/// Read-only multiplicity lookup: direct-indexed `Vec<u64>` (`0` = absent) when keys are dense, else `IdMap`.
enum MultLookup<'a> {
    Dense { base: u64, vals: Vec<u64> },
    Sparse(&'a IdMap<u64>),
}

impl MultLookup<'_> {
    #[inline(always)]
    fn get(&self, id: TermId) -> Option<u64> {
        match self {
            Self::Dense { base, vals } => {
                let idx = usize::try_from(id.0.checked_sub(*base)?).ok()?;
                let &v = vals.get(idx)?;
                (v != 0).then_some(v)
            }
            Self::Sparse(m) => m.get(&id).copied(),
        }
    }
    #[inline(always)]
    fn contains(&self, id: TermId) -> bool { self.get(id).is_some() }
}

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

#[derive(Copy, Clone)]
struct ParentEdge {
    parent: usize,
    pred: TermId,
    dir: EdgeDir,
}

struct TreePlan {
    root: usize,
    /// Children of each node, sorted ascending by estimated subtree cardinality.
    children: Vec<Vec<usize>>,
    /// Post-order DFS traversal matching `children` order (every child completes before its parent).
    post_order: Vec<usize>,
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
            || self.forced_spill(usize::MAX)
            || input.len() != 1
            || input[0].iter().any(|&id| id != UNBOUND)
            || patterns.len() < 3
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

        // All multiplicities are nonnegative. Saturation preserves zero and
        // every representable count. A large intermediate may still disappear
        // through a filter, so only reject overflow at a surviving root.
        let rows = self.materialize_counts(
            root_counts.into_iter().filter(|&(_, c)| c > 0).map(|(k, c)| {
                let n = i64::try_from(c).unwrap_or_else(|_| storage_failure(std::io::Error::other("aggregate count overflow")));
                (k, n)
            }),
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
        let mut children: Vec<Vec<usize>> = vec![Vec::new(); n_vars];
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
                    children[u].push(v);
                    queue.push_back(v);
                }
            }
        }

        if bfs_order.len() != n_vars {
            return None;
        }

        // Estimate each node's subtree cardinality bottom-up and order every parent's children smallest-first so
        // selective branches restrict shared ancestors before larger sibling subtrees execute.
        if !missing_const {
            let snap = self.snap;
            let mut subtree_est = vec![u64::MAX; n_vars];
            for &u in bfs_order.iter().rev() {
                let mut est = u64::MAX;
                for unary in &unaries[u] {
                    let c = snap.count(unary.perm, &unary.prefix).unwrap_or_else(|e| storage_failure(e));
                    if c == 0 {
                        missing_const = true;
                        break;
                    }
                    est = est.min(c);
                }
                if missing_const {
                    break;
                }
                if est == u64::MAX
                    && let Some(edge) = parent_edge[u]
                {
                    let c = snap
                        .count(Self::edge_parent_perm(edge.dir), &[edge.pred])
                        .unwrap_or_else(|e| storage_failure(e));
                    if c == 0 {
                        missing_const = true;
                        break;
                    }
                    est = c;
                }
                for &ch in &children[u] {
                    est = est.min(subtree_est[ch]);
                }
                subtree_est[u] = est;
            }
            if !missing_const {
                for ch in &mut children {
                    ch.sort_unstable_by_key(|&v| subtree_est[v]);
                }
            }
        }

        // Iterative post-order DFS matching the sorted `children` order.
        let mut post_order = Vec::with_capacity(n_vars);
        let mut stack: Vec<(usize, bool)> = Vec::with_capacity(n_vars);
        stack.push((root, false));
        while let Some((u, expanded)) = stack.pop() {
            if expanded {
                post_order.push(u);
            } else {
                stack.push((u, true));
                for &ch in children[u].iter().rev() {
                    stack.push((ch, false));
                }
            }
        }

        Some(TreePlan { root, children, post_order, parent_edge, unaries, missing_const })
    }

    /// Returns `true` when `node` is a pure bridge variable (non-root, no unaries, exactly one child) whose
    /// multiplicity map can be bypassed by fusing `parent <- node <- child`.
    fn is_passthrough_bridge(plan: &TreePlan, node: usize) -> bool {
        plan.parent_edge[node].is_some()
            && plan.unaries[node].is_empty()
            && plan.children[node].len() == 1
    }

    /// Runs bottom-up post-order cardinality propagation, returning the root's non-empty multiplicity map (or `None` if any
    /// branch yields zero matches).
    fn propagate_bottom_up(&self, plan: &TreePlan) -> Option<IdMap<u64>> {
        let n_vars = plan.post_order.len();
        let mut mult: Vec<Option<IdMap<u64>>> = vec![None; n_vars];
        let mut fused = vec![false; n_vars];

        for &u in &plan.post_order {
            if fused[u] {
                continue;
            }
            self.check();

            if !plan.unaries[u].is_empty() && !self.apply_unaries(&plan.unaries[u], &mut mult[u]) {
                return None;
            }

            if let Some(edge) = plan.parent_edge[u] {
                let parent = edge.parent;
                if Self::is_passthrough_bridge(plan, parent)
                    && mult[parent].is_none()
                    && let Some(gc_map) = mult[u].take()
                {
                    let pm_edge = plan.parent_edge[parent].unwrap();
                    fused[parent] = true;
                    if !self.propagate_passthrough_edge(
                        pm_edge,
                        edge,
                        gc_map,
                        &mut mult[pm_edge.parent],
                    ) {
                        return None;
                    }
                    continue;
                }
                let child_map = mult[u].take();
                if !self.propagate_edge(edge, child_map, &mut mult[parent]) {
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
                Self::for_each_col(snap, first.perm, &first.prefix, 2, |id| {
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
                    if cands.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
                        let interrupt = self.interrupt;
                        cands = cands
                            .par_chunks(EDGE_MORSEL_SIZE)
                            .map_init(
                                || snap.probe(u.perm),
                                |probe, chunk| {
                                    let mut kept = Vec::new();
                                    for (j, &id) in chunk.iter().enumerate() {
                                        if j.is_multiple_of(4096) && let Some(intr) = interrupt {
                                            intr.check();
                                        }
                                        if probe.count(&[u.prefix[0], u.prefix[1], id]).unwrap_or_else(|e| storage_failure(e)) > 0 {
                                            kept.push(id);
                                        }
                                    }
                                    kept
                                },
                            )
                            .flat_map_iter(|v| v)
                            .collect();
                    } else {
                        let mut probe = snap.probe(u.perm);
                        let mut checked = 0usize;
                        cands.retain(|&id| {
                            checked += 1;
                            if checked.is_multiple_of(4096) {
                                self.check();
                            }
                            probe.count(&[u.prefix[0], u.prefix[1], id]).unwrap_or_else(|e| storage_failure(e)) > 0
                        });
                    }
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
                    if keys.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
                        let interrupt = self.interrupt;
                        let results: Vec<(Vec<TermId>, Vec<TermId>)> = keys
                            .par_chunks(EDGE_MORSEL_SIZE)
                            .map_init(
                                || snap.probe(u.perm),
                                |probe, chunk| {
                                    let mut kept = Vec::new();
                                    let mut dropped = Vec::new();
                                    for (i, &id) in chunk.iter().enumerate() {
                                        if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                            intr.check();
                                        }
                                        if probe.count(&[u.prefix[0], u.prefix[1], id]).unwrap_or_else(|e| storage_failure(e)) == 0 {
                                            dropped.push(id);
                                        } else {
                                            kept.push(id);
                                        }
                                    }
                                    (kept, dropped)
                                },
                            )
                            .collect();
                        let mut next_keys = Vec::with_capacity(keys.len());
                        for (kept, dropped) in results {
                            for id in dropped {
                                map.remove(&id);
                            }
                            next_keys.extend(kept);
                        }
                        keys = next_keys;
                    } else {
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
                    }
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
        let parent_perm = Self::edge_parent_perm(edge.dir);
        let child_perm = Self::edge_child_perm(edge.dir);

        match child_map {
            None => {
                // Unconstrained leaf child: multiply parent multiplicities by child degree.
                match parent_map {
                    Some(p_map) => {
                        if p_map.is_empty() {
                            return false;
                        }
                        if p_map.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
                            let mut entries: Vec<(TermId, u64)> = p_map.drain().collect();
                            entries.sort_unstable_by_key(|&(id, _)| id);
                            let interrupt = self.interrupt;
                            let kept: Vec<(TermId, u64)> = entries
                                .par_chunks(EDGE_MORSEL_SIZE)
                                .map_init(
                                    || snap.probe(parent_perm),
                                    |probe, chunk| {
                                        let mut local = Vec::with_capacity(chunk.len());
                                        for (i, &(p_id, mult)) in chunk.iter().enumerate() {
                                            if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                                intr.check();
                                            }
                                            let deg = probe
                                                .count(&[edge.pred, p_id])
                                                .unwrap_or_else(|e| storage_failure(e));
                                            if deg > 0 {
                                                local.push((p_id, mult.saturating_mul(deg)));
                                            }
                                        }
                                        local
                                    },
                                )
                                .flat_map_iter(|v| v)
                                .collect();
                            for (p_id, mult) in kept {
                                p_map.insert(p_id, mult);
                            }
                            return !p_map.is_empty();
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
                                *m = m.saturating_mul(deg);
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

                        Self::for_each_col(snap, parent_perm, &[edge.pred], 1, |p_id| {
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
                        *contrib = contrib.saturating_mul(existing[p_id]);
                    }
                }
                *parent_map = Some(edge_contrib);
                true
            }
        }
    }

    /// Fused propagation across a pass-through bridge variable (`parent <- mid <- gc`) without materializing
    /// `mult[mid]`. Returns `false` if `parent_map` becomes empty.
    fn propagate_passthrough_edge(
        &self,
        pm_edge: ParentEdge,
        mg_edge: ParentEdge,
        gc_map: IdMap<u64>,
        parent_map: &mut Option<IdMap<u64>>,
    ) -> bool {
        if gc_map.is_empty() {
            return false;
        }
        if parent_map.as_ref().is_some_and(IdMap::is_empty) {
            return false;
        }
        if parent_map
            .as_ref()
            .is_some_and(|p| p.len() <= gc_map.len().saturating_mul(16))
        {
            let existing = parent_map.take().unwrap();
            let next = self.probe_passthrough_from_parent(pm_edge, mg_edge, existing, &gc_map);
            if next.is_empty() {
                return false;
            }
            *parent_map = Some(next);
            return true;
        }

        let mut edge_contrib = self.accumulate_passthrough_from_gc(
            pm_edge,
            mg_edge,
            gc_map,
            parent_map.as_ref(),
        );
        if edge_contrib.is_empty() {
            return false;
        }
        if let Some(existing) = parent_map.take() {
            for (p_id, contrib) in &mut edge_contrib {
                *contrib = contrib.saturating_mul(existing[p_id]);
            }
        }
        *parent_map = Some(edge_contrib);
        true
    }

    /// Wraps a multiplicity map in a direct-indexed `Vec<u64>` when its IDs share one tag and are dense enough.
    fn build_lookup<'m>(&self, map: &'m IdMap<u64>) -> MultLookup<'m> {
        if self.budget.is_some() || map.len() < 1024 {
            return MultLookup::Sparse(map);
        }
        let (mut min_id, mut max_id) = (u64::MAX, 0u64);
        let mut has_zero = false;
        for (&k, &v) in map {
            min_id = min_id.min(k.0);
            max_id = max_id.max(k.0);
            has_zero |= v == 0;
        }
        if has_zero || (min_id >> 60) != (max_id >> 60) {
            return MultLookup::Sparse(map);
        }
        let Some(span) = max_id.checked_sub(min_id).and_then(|d| d.checked_add(1)) else {
            return MultLookup::Sparse(map);
        };
        if span > MAX_DENSE_SPAN || map.len().saturating_mul(16) < span as usize {
            return MultLookup::Sparse(map);
        }
        let mut vals = vec![0u64; span as usize];
        for (&k, &v) in map {
            vals[(k.0 - min_id) as usize] = v;
        }
        MultLookup::Dense { base: min_id, vals }
    }

    /// Top-down fused probe: for each `(p_id, p_mult)` in `existing`, walks `mid_id` neighbors along `pm_edge` and
    /// probes `gc_id` neighbors along `mg_edge` with a per-worker stateful `Probe`, summing matching `gc_map` entries.
    fn probe_passthrough_from_parent(
        &self,
        pm_edge: ParentEdge,
        mg_edge: ParentEdge,
        existing: IdMap<u64>,
        gc_map: &IdMap<u64>,
    ) -> IdMap<u64> {
        let snap = self.snap;
        let gc_lookup = self.build_lookup(gc_map);
        let mid_perm = Self::edge_parent_perm(pm_edge.dir);
        let gc_perm = Self::edge_parent_perm(mg_edge.dir);
        let mut entries: Vec<(TermId, u64)> = existing.into_iter().collect();
        entries.sort_unstable_by_key(|&(id, _)| id);

        if entries.len() >= PARALLEL_PASSTHROUGH_THRESHOLD && rayon::current_num_threads() >= 2 {
            let interrupt = self.interrupt;
            let kept: Vec<(TermId, u64)> = entries
                .par_chunks(EDGE_MORSEL_SIZE)
                .map_init(
                    || (snap.probe(mid_perm), snap.probe(gc_perm)),
                    |(mid_probe, gc_probe), chunk| {
                        let mut local = Vec::new();
                        for (i, &(p_id, p_mult)) in chunk.iter().enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                intr.check();
                            }
                            let mut sum = 0u64;
                            Self::for_each_col_with_probe(snap, mid_perm, mid_probe.as_mut(), &[pm_edge.pred, p_id], |mid_id| {
                                Self::for_each_col_with_probe(
                                    snap,
                                    gc_perm,
                                    gc_probe.as_mut(),
                                    &[mg_edge.pred, mid_id],
                                    |gc_id| {
                                        if let Some(gc_mult) = gc_lookup.get(gc_id) {
                                            sum = sum.saturating_add(gc_mult);
                                        }
                                    },
                                );
                            });
                            if sum > 0 {
                                local.push((p_id, p_mult.saturating_mul(sum)));
                            }
                        }
                        local
                    },
                )
                .flat_map_iter(|v| v)
                .collect();
            let _held = self.reserve(kept.len() as u64 * MAP_ENTRY_BYTES);
            let mut out = IdMap::with_capacity_and_hasher(kept.len(), Default::default());
            for (p_id, m) in kept {
                out.insert(p_id, m);
            }
            return out;
        }

        let mut mid_probe = snap.probe(mid_perm);
        let mut gc_probe = snap.probe(gc_perm);
        let mut out: IdMap<u64> = IdMap::default();
        let mut held = self.reserve(0);
        for (i, (p_id, p_mult)) in entries.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let mut sum = 0u64;
            Self::for_each_col_with_probe(snap, mid_perm, mid_probe.as_mut(), &[pm_edge.pred, p_id], |mid_id| {
                Self::for_each_col_with_probe(
                    snap,
                    gc_perm,
                    gc_probe.as_mut(),
                    &[mg_edge.pred, mid_id],
                    |gc_id| {
                        if let Some(gc_mult) = gc_lookup.get(gc_id) {
                            sum = sum.saturating_add(gc_mult);
                        }
                    },
                );
            });
            if sum > 0 {
                out.insert(p_id, p_mult.saturating_mul(sum));
                if out.len().is_multiple_of(4096) {
                    Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
                }
            }
        }
        Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
        out
    }

    /// Bottom-up fused accumulation: walks `(gc_id, gc_mult)` through `mid_id` straight into `edge_contrib[p_id]`
    /// without materializing `mult[mid]`.
    fn accumulate_passthrough_from_gc(
        &self,
        pm_edge: ParentEdge,
        mg_edge: ParentEdge,
        gc_map: IdMap<u64>,
        parent_filter: Option<&IdMap<u64>>,
    ) -> IdMap<u64> {
        let snap = self.snap;
        let p_filter = parent_filter.map(|map| self.build_lookup(map));
        let mid_perm = Self::edge_child_perm(mg_edge.dir);
        let parent_perm = Self::edge_child_perm(pm_edge.dir);
        let mut entries: Vec<(TermId, u64)> = gc_map.into_iter().collect();
        entries.sort_unstable_by_key(|&(id, _)| id);

        if entries.len() >= PARALLEL_PASSTHROUGH_THRESHOLD && rayon::current_num_threads() >= 2 {
            use std::sync::atomic::{AtomicUsize, Ordering};
            let interrupt = self.interrupt;
            let budget = self.budget;
            let n_workers = rayon::current_num_threads().max(1).min(entries.len().div_ceil(EDGE_MORSEL_SIZE));
            let next = AtomicUsize::new(0);
            let partials: Vec<IdMap<u64>> = (0..n_workers)
                .into_par_iter()
                .map(|_| {
                    let mut local = IdMap::<u64>::default();
                    let mut held = budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)));
                    let mut mid_probe = snap.probe(mid_perm);
                    let mut parent_probe = snap.probe(parent_perm);
                    loop {
                        let start = next.fetch_add(EDGE_MORSEL_SIZE, Ordering::Relaxed);
                        if start >= entries.len() {
                            break;
                        }
                        let end = (start + EDGE_MORSEL_SIZE).min(entries.len());
                        for (i, &(gc_id, gc_mult)) in entries[start..end].iter().enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                intr.check();
                            }
                            Self::for_each_col_with_probe(snap, mid_perm, mid_probe.as_mut(), &[mg_edge.pred, gc_id], |mid_id| {
                                Self::for_each_col_with_probe(
                                    snap,
                                    parent_perm,
                                    parent_probe.as_mut(),
                                    &[pm_edge.pred, mid_id],
                                    |p_id| {
                                        if p_filter.as_ref().is_none_or(|pf| pf.contains(p_id)) {
                                            let entry = local.entry(p_id);
                                            let was_vacant = matches!(entry, Entry::Vacant(_));
                                            let slot = entry.or_insert(0u64);
                                            *slot = slot.saturating_add(gc_mult);
                                            if was_vacant && local.len().is_multiple_of(4096) {
                                                Self::resize(&mut held, local.len() as u64 * MAP_ENTRY_BYTES);
                                            }
                                        }
                                    },
                                );
                            });
                        }
                    }
                    local
                })
                .collect();
            return self.merge_id_maps(partials);
        }

        let mut mid_probe = snap.probe(mid_perm);
        let mut parent_probe = snap.probe(parent_perm);
        let mut out: IdMap<u64> = IdMap::default();
        let mut held = self.reserve(0);
        for (i, (gc_id, gc_mult)) in entries.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            Self::for_each_col_with_probe(snap, mid_perm, mid_probe.as_mut(), &[mg_edge.pred, gc_id], |mid_id| {
                Self::for_each_col_with_probe(
                    snap,
                    parent_perm,
                    parent_probe.as_mut(),
                    &[pm_edge.pred, mid_id],
                    |p_id| {
                        if p_filter.as_ref().is_none_or(|pf| pf.contains(p_id)) {
                            let entry = out.entry(p_id);
                            let was_vacant = matches!(entry, Entry::Vacant(_));
                            let slot = entry.or_insert(0u64);
                            *slot = slot.saturating_add(gc_mult);
                            if was_vacant && out.len().is_multiple_of(4096) {
                                Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
                            }
                        }
                    },
                );
            });
        }
        Self::resize(&mut held, out.len() as u64 * MAP_ENTRY_BYTES);
        out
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
        let child_lookup = self.build_lookup(child_map);
        let mut entries: Vec<(TermId, u64)> = existing.into_iter().collect();
        entries.sort_unstable_by_key(|&(id, _)| id);

        if entries.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
            let interrupt = self.interrupt;
            let kept: Vec<(TermId, u64)> = entries
                .par_chunks(EDGE_MORSEL_SIZE)
                .map_init(
                    || snap.probe(parent_perm),
                    |probe, chunk| {
                        let mut local = Vec::new();
                        for (i, &(p_id, p_mult)) in chunk.iter().enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                intr.check();
                            }
                            let mut sum = 0u64;
                            Self::for_each_col_with_probe(snap, parent_perm, probe.as_mut(), &[pred, p_id], |c_id| {
                                if let Some(c_mult) = child_lookup.get(c_id) {
                                    sum = sum.saturating_add(c_mult);
                                }
                            });
                            if sum > 0 {
                                local.push((p_id, p_mult.saturating_mul(sum)));
                            }
                        }
                        local
                    },
                )
                .flat_map_iter(|v| v)
                .collect();
            let _held = self.reserve(kept.len() as u64 * MAP_ENTRY_BYTES);
            let mut out = IdMap::with_capacity_and_hasher(kept.len(), Default::default());
            for (p_id, m) in kept {
                out.insert(p_id, m);
            }
            return out;
        }

        let mut probe = snap.probe(parent_perm);
        let mut out: IdMap<u64> = IdMap::default();
        let mut held = self.reserve(0);
        for (i, (p_id, p_mult)) in entries.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let mut sum = 0u64;
            Self::for_each_col_with_probe(snap, parent_perm, probe.as_mut(), &[pred, p_id], |c_id| {
                if let Some(c_mult) = child_lookup.get(c_id) {
                    sum = sum.saturating_add(c_mult);
                }
            });
            if sum > 0 {
                out.insert(p_id, p_mult.saturating_mul(sum));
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
        let p_filter = parent_filter.map(|map| self.build_lookup(map));
        let mut entries: Vec<(TermId, u64)> = child_map.into_iter().collect();
        entries.sort_unstable_by_key(|&(id, _)| id);

        if entries.len() >= PARALLEL_EDGE_THRESHOLD && rayon::current_num_threads() >= 2 {
            use std::sync::atomic::{AtomicUsize, Ordering};
            let interrupt = self.interrupt;
            let budget = self.budget;
            let n_workers = rayon::current_num_threads().max(1).min(entries.len().div_ceil(EDGE_MORSEL_SIZE));
            let next = AtomicUsize::new(0);
            let partials: Vec<IdMap<u64>> = (0..n_workers)
                .into_par_iter()
                .map(|_| {
                    let mut local = IdMap::<u64>::default();
                    let mut held = budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)));
                    let mut probe = snap.probe(child_perm);
                    loop {
                        let start = next.fetch_add(EDGE_MORSEL_SIZE, Ordering::Relaxed);
                        if start >= entries.len() {
                            break;
                        }
                        let end = (start + EDGE_MORSEL_SIZE).min(entries.len());
                        for (i, &(c_id, c_mult)) in entries[start..end].iter().enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt {
                                intr.check();
                            }
                            Self::for_each_col_with_probe(snap, child_perm, probe.as_mut(), &[pred, c_id], |p_id| {
                                if p_filter.as_ref().is_none_or(|pf| pf.contains(p_id)) {
                                    let entry = local.entry(p_id);
                                    let was_vacant = matches!(entry, Entry::Vacant(_));
                                    let slot = entry.or_insert(0u64);
                                    *slot = slot.saturating_add(c_mult);
                                    if was_vacant && local.len().is_multiple_of(4096) {
                                        Self::resize(&mut held, local.len() as u64 * MAP_ENTRY_BYTES);
                                    }
                                }
                            });
                        }
                    }
                    local
                })
                .collect();
            return self.merge_id_maps(partials);
        }

        let mut probe = snap.probe(child_perm);
        let mut out: IdMap<u64> = IdMap::default();
        let mut held = self.reserve(0);
        for (i, (c_id, c_mult)) in entries.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            Self::for_each_col_with_probe(snap, child_perm, probe.as_mut(), &[pred, c_id], |p_id| {
                if p_filter.as_ref().is_none_or(|pf| pf.contains(p_id)) {
                    let entry = out.entry(p_id);
                    let was_vacant = matches!(entry, Entry::Vacant(_));
                    let slot = entry.or_insert(0u64);
                    *slot = slot.saturating_add(c_mult);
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
                let slot = entry.or_insert(0u64);
                *slot = slot.saturating_add(count);
                if was_vacant && merged.len().is_multiple_of(4096) {
                    Self::resize(&mut held, merged.len() as u64 * MAP_ENTRY_BYTES);
                }
            }
        }
        Self::resize(&mut held, merged.len() as u64 * MAP_ENTRY_BYTES);
        merged
    }

    /// Calls `f` for every value in key position `2` of `perm` matching `prefix` using zero-copy slices when available
    /// or a stateful `Probe::seek` cursor otherwise (avoiding per-probe iterator/batch allocations on disk snapshots).
    #[inline]
    fn for_each_col_with_probe(
        snap: &S,
        perm: Perm,
        probe: &mut dyn Probe,
        prefix: &[TermId; 2],
        mut f: impl FnMut(TermId),
    ) {
        if let Some(tails) = snap.matching_tail(perm, prefix) {
            for t in tails {
                f(t[1]);
            }
            return;
        }
        if let Some(rows) = snap.matching_rows(perm, prefix) {
            for r in rows {
                f(r[2]);
            }
            return;
        }
        let mut target = TermId(0);
        while let Some(id) = probe.seek(prefix, target).unwrap_or_else(|e| storage_failure(e)) {
            f(id);
            let Some(next) = id.0.checked_add(1) else {
                break;
            };
            target = TermId(next);
        }
    }

    /// Calls `f` for every value in key position `col` (`1` or `2`) of `perm` matching `prefix` (`prefix.len() >= 1`).
    #[inline]
    fn for_each_col(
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

    /// Permutation keyed `(pred, parent, child)` (`col 1 = parent`, `col 2 = child`).
    fn edge_parent_perm(dir: EdgeDir) -> Perm {
        match dir {
            EdgeDir::Forward => Perm::Pso,
            EdgeDir::Backward => Perm::Pos,
        }
    }

    /// Permutation keyed `(pred, child, parent)` (`col 1 = child`, `col 2 = parent`).
    fn edge_child_perm(dir: EdgeDir) -> Perm {
        match dir {
            EdgeDir::Forward => Perm::Pos,
            EdgeDir::Backward => Perm::Pso,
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

    #[test]
    fn enormous_factorized_counts_fail_only_for_surviving_groups() {
        let mut triples = Vec::new();
        let mut patterns = String::new();
        // 128^9 = 2^63 is outside the signed result domain. One more
        // leaf also overflows u64, which used to silently erase the group.
        for i in 0..10 {
            for j in 0..128 {
                triples.push((iri("urn:root"), iri(&format!("urn:p{i}")), iri(&format!("urn:o{j}"))));
            }
            patterns.push_str(&format!("?g <urn:p{i}> ?x{i} . "));
            if i >= 8 {
                let snap = MemSnap::new(triples.clone());
                let q = format!("SELECT ?g (COUNT(*) AS ?n) WHERE {{ {patterns} }} GROUP BY ?g");
                let Err(e) = query_with(&snap, &q, &Options::default()) else { panic!("count must not wrap") };
                assert!(e.to_string().contains("aggregate count overflow"), "{e}");
            }
        }
        triples.push((iri("urn:other"), iri("urn:filter"), iri("urn:true")));
        let q = format!("SELECT ?g (COUNT(*) AS ?n) WHERE {{ {patterns} ?g <urn:filter> <urn:true> }} GROUP BY ?g");
        let res = query_with(&MemSnap::new(triples), &q, &Options::default()).unwrap();
        assert!(matches!(res, QueryResult::Solutions { rows, .. } if rows.is_empty()));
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
        let p_type = iri("http://ex.org/type");
        let ok = iri("http://ex.org/ok");
        let p1 = iri("http://ex.org/p1");
        let p2 = iri("http://ex.org/p2");
        let mut triples = Vec::new();
        for g in 0..5 {
            let gn = iri(&format!("http://ex.org/g{g}"));
            triples.push((gn.clone(), p_type.clone(), ok.clone()));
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
                ?g <http://ex.org/type> <http://ex.org/ok> .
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
                ?g <http://ex.org/type> <http://ex.org/ok> .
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

    struct SeekOnlySnap<'a>(&'a MemSnap);

    impl Dictionary for SeekOnlySnap<'_> {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            self.0.lookup(term)
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            self.0.resolve(id)
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            self.0.with_term(id, f)
        }
    }

    impl Snapshot for SeekOnlySnap<'_> {
        fn scan<'a>(
            &'a self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            self.0.scan(perm, prefix)
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            self.0.count(perm, prefix)
        }
        fn seek(
            &self,
            perm: Perm,
            prefix: &[TermId],
            target: TermId,
        ) -> Result<Option<TermId>, StorageError> {
            self.0.seek(perm, prefix, target)
        }
    }

    #[test]
    fn passthrough_top_down_and_seek_probe_match_general() {
        let p_type = iri("http://ex.org/type");
        let p_producer = iri("http://ex.org/producer");
        let p_country = iri("http://ex.org/country");
        let p_review_for = iri("http://ex.org/reviewFor");
        let p_reviewer = iri("http://ex.org/reviewer");
        let us = iri("http://ex.org/country/US");

        // 1,200 US products (>= PARALLEL_PASSTHROUGH_THRESHOLD = 1,024), 100 US reviewers
        // (1,200 <= 100 * 16 = 1,600 => top-down fused parallel probe!).
        // Each product gets multiple reviews, including two reviews from the SAME reviewer (instance-level diamond).
        let mut triples = Vec::new();
        for pr in 0..20usize {
            triples.push((iri(&format!("http://ex.org/prod/{pr}")), p_country.clone(), us.clone()));
        }
        for rv in 0..100usize {
            triples.push((iri(&format!("http://ex.org/revr/{rv}")), p_country.clone(), us.clone()));
        }
        for p in 0..1_200usize {
            let prod = iri(&format!("http://ex.org/product/{p}"));
            triples.push((prod.clone(), p_type.clone(), iri(&format!("http://ex.org/pt/{}", p % 5))));
            triples.push((prod.clone(), p_producer.clone(), iri(&format!("http://ex.org/prod/{}", p % 20))));
            let same_revr = iri(&format!("http://ex.org/revr/{}", p % 100));
            for r in 0..3usize {
                let rev = iri(&format!("http://ex.org/review/{p}_{r}"));
                triples.push((rev.clone(), p_review_for.clone(), prod.clone()));
                let revr = if r < 2 {
                    same_revr.clone()
                } else {
                    iri(&format!("http://ex.org/revr/{}", (p + 1) % 100))
                };
                triples.push((rev, p_reviewer.clone(), revr));
            }
        }
        let snap = MemSnap::new(triples);

        // Pattern order puts the large ?review branch before ?producer to verify min-cardinality ordering.
        let q = r#"
            SELECT ?pt (COUNT(?review) AS ?cnt)
            WHERE {
                ?review <http://ex.org/reviewFor> ?product .
                ?review <http://ex.org/reviewer> ?reviewer .
                ?reviewer <http://ex.org/country> <http://ex.org/country/US> .
                ?product <http://ex.org/type> ?pt .
                ?product <http://ex.org/producer> ?producer .
                ?producer <http://ex.org/country> <http://ex.org/country/US> .
            }
            GROUP BY ?pt
        "#;
        let expected = assert_factorized_matches_general(&snap, q, Some("factorized-tree"));
        assert_eq!(expected.len(), 5);

        // Also exercise the stateful Probe::seek path when matching_rows / matching_tail return None.
        let seek_snap = SeekOnlySnap(&snap);
        let (seek_res, lines) = plan_trace::capture(|| {
            query_with(&seek_snap, q, &Options { count_pushdown: false, ..Options::default() }).unwrap()
        });
        assert_eq!(sorted_rows(seek_res), expected);
        assert!(lines.iter().any(|l| l.contains("strategy=factorized-tree")));
    }

    #[test]
    fn passthrough_bottom_up_and_cascading_chain_match_general() {
        let p_a = iri("http://ex.org/a");
        let p_b = iri("http://ex.org/b");
        let p_c = iri("http://ex.org/c");
        let p_d = iri("http://ex.org/d");
        let p_tag = iri("http://ex.org/tag");
        let ok = iri("http://ex.org/ok");

        // Trigger bottom-up fused pass-through: parent has 200 entries (> 10 * 16 = 160).
        let mut triples = Vec::new();
        for g in 0..5usize {
            let gn = iri(&format!("http://ex.org/g{g}"));
            for p in 0..40usize {
                let pn = iri(&format!("http://ex.org/p{g}_{p}"));
                triples.push((pn.clone(), p_a.clone(), gn.clone()));
                triples.push((pn.clone(), p_tag.clone(), ok.clone()));
                let mn = iri(&format!("http://ex.org/m{g}_{p}"));
                triples.push((mn.clone(), p_b.clone(), pn));
                let gc = iri(&format!("http://ex.org/gc{}", (g * 40 + p) % 10));
                triples.push((mn, p_c.clone(), gc));
            }
        }
        for k in 0..10usize {
            triples.push((iri(&format!("http://ex.org/gc{k}")), p_tag.clone(), ok.clone()));
        }
        let snap = MemSnap::new(triples);

        let q_bu = r#"
            SELECT ?g (COUNT(?m) AS ?cnt)
            WHERE {
                ?p <http://ex.org/a> ?g .
                ?p <http://ex.org/tag> <http://ex.org/ok> .
                ?m <http://ex.org/b> ?p .
                ?m <http://ex.org/c> ?gc .
                ?gc <http://ex.org/tag> <http://ex.org/ok> .
            }
            GROUP BY ?g
        "#;
        let rows_bu = assert_factorized_matches_general(&snap, q_bu, Some("factorized-tree"));
        assert_eq!(rows_bu.len(), 5);

        // 5-node chain (root <- a <- b <- c <- d) exercises cascading bridge fusion.
        let mut chain_triples = Vec::new();
        for i in 0..12usize {
            let r = iri(&format!("http://ex.org/r{}", i % 3));
            let a = iri(&format!("http://ex.org/a{i}"));
            let b = iri(&format!("http://ex.org/b{i}"));
            let c = iri(&format!("http://ex.org/c{i}"));
            let d = iri(&format!("http://ex.org/d{}", i % 4));
            chain_triples.push((r, p_a.clone(), a.clone()));
            chain_triples.push((a, p_b.clone(), b.clone()));
            chain_triples.push((b, p_c.clone(), c.clone()));
            chain_triples.push((c, p_d.clone(), d));
        }
        for k in 0..4usize {
            chain_triples.push((iri(&format!("http://ex.org/d{k}")), p_tag.clone(), ok.clone()));
        }
        let chain_snap = MemSnap::new(chain_triples);
        let q_chain = r#"
            SELECT ?r (COUNT(?d) AS ?cnt)
            WHERE {
                ?r <http://ex.org/a> ?a .
                ?a <http://ex.org/b> ?b .
                ?b <http://ex.org/c> ?c .
                ?c <http://ex.org/d> ?d .
                ?d <http://ex.org/tag> <http://ex.org/ok> .
            }
            GROUP BY ?r
        "#;
        let rows_chain = assert_factorized_matches_general(&chain_snap, q_chain, Some("factorized-tree"));
        assert_eq!(rows_chain.len(), 3);
    }
}
