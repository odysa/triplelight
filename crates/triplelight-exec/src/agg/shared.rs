//! Shared multi-counter execution with adaptive index transposition for compatible grouped-count joins
//! (e.g. BSBM BI Q3: two date-range `GROUP BY ?product` subqueries with `COUNT(?review)` joined on `?product`).
//!
//! Instead of evaluating each subquery independently (two full range scans, two hash aggregations, and a join),
//! both ranges are merged into one tagged work list (`side_mask: 1 | 2 | 3`) and executed in a single parallel
//! pass over `POS(p_val, val_id)` -> stateful `Probe` on `PSO`/`POS(p_key, entity)`.
//!
//! Adaptive index transposition chooses the accumulator layout from the key domain's ID span via two index seeks:
//! - **Dense direct-indexed tile** (`Vec<[u32; 2]>`): when all keys of `p_key` share one tag and fit within
//!   `MAX_TILE_SPAN` (and the tile size is cost-effective relative to the work and memory budget) — zero hashing.
//! - **Sparse hash map** (`IdMap<[u64; 2]>`): when key IDs are sparse, fragmented, or exceed the tile/u32 bounds.
use crate::id_hash::IdMap;
use crate::model::{id_tag, Perm, TermId};
use crate::pattern::{self, Slot};
use crate::sparql::{AggregateExpression, AggregateFunction, Expression, GraphPattern, TriplePattern};
use crate::storage::Snapshot;
use crate::{conjuncts, impure, phase, plan_trace, storage_failure, triple_term_free, Ctx, Row, UNBOUND};
use rayon::prelude::*;
use std::collections::HashSet;
use triplelight_rdf::vocab::xsd;
use triplelight_rdf::Literal;

/// Maximum key ID span (`max_key - min_key + 1`) eligible for a dense direct-indexed tile (`<= 8 MiB` per `[u32; 2]` tile).
const MAX_TILE_SPAN: u64 = 1_048_576;
/// Minimum estimated rows across both ranges to fan out across Rayon workers.
const PAR_MIN_ROWS: u64 = 4096;

/// Identifies `(p_key, key_is_object, p_val, entity_col, val_col)` from a 2-pattern BGP where one pattern connects
/// `entity` to `key_col` (in either orientation) and the other connects `entity` to `val_col` (as object).
fn match_two_pattern_bgp(
    pats: &[[Slot; 3]; 2],
    key_col: usize,
) -> Option<(Option<TermId>, bool, Option<TermId>, usize, usize)> {
    let try_pair = |key_pat: &[Slot; 3], val_pat: &[Slot; 3]| -> Option<(Option<TermId>, bool, Option<TermId>, usize, usize)> {
        let [Slot::Var(e_val), Slot::Const(p_val), Slot::Var(val_col)] = *val_pat else {
            return None;
        };
        if val_col == key_col || e_val == key_col || e_val == val_col {
            return None;
        }
        match *key_pat {
            [Slot::Var(e_key), Slot::Const(p_key), Slot::Var(k)] if e_key == e_val && k == key_col => {
                Some((p_key, true, p_val, e_val, val_col))
            }
            [Slot::Var(k), Slot::Const(p_key), Slot::Var(e_key)] if e_key == e_val && k == key_col => {
                Some((p_key, false, p_val, e_val, val_col))
            }
            _ => None,
        }
    };
    try_pair(&pats[0], &pats[1]).or_else(|| try_pair(&pats[1], &pats[0]))
}

#[derive(Clone, Copy)]
struct WorkVal {
    val: TermId,
    /// Bit 0 (1): left range; Bit 1 (2): right range; 3: both ranges (shared scan + probe).
    mask: u8,
}

fn merge_work_vals(left: &[TermId], right: &[TermId]) -> Vec<WorkVal> {
    let mut out = Vec::with_capacity(left.len() + right.len());
    let (mut i, mut j) = (0, 0);
    while i < left.len() && j < right.len() {
        match left[i].cmp(&right[j]) {
            std::cmp::Ordering::Less => {
                out.push(WorkVal { val: left[i], mask: 1 });
                i += 1;
            }
            std::cmp::Ordering::Greater => {
                out.push(WorkVal { val: right[j], mask: 2 });
                j += 1;
            }
            std::cmp::Ordering::Equal => {
                out.push(WorkVal { val: left[i], mask: 3 });
                i += 1;
                j += 1;
            }
        }
    }
    while i < left.len() {
        out.push(WorkVal { val: left[i], mask: 1 });
        i += 1;
    }
    while j < right.len() {
        out.push(WorkVal { val: right[j], mask: 2 });
        j += 1;
    }
    out
}

#[derive(Clone, Copy)]
struct TileSpec {
    min_key: TermId,
    len: usize,
}

#[allow(clippy::too_many_arguments)]
fn execute_dense<S: Snapshot + ?Sized>(
    snap: &S,
    interrupt: Option<&crate::Interrupt>,
    p_val: TermId,
    p_key: TermId,
    key_perm: Perm,
    work: &[WorkVal],
    tile: TileSpec,
    parallel: bool,
) -> Vec<[u32; 2]> {
    let base = tile.min_key.0;
    let len = tile.len;
    let check = || {
        if let Some(i) = interrupt {
            i.check();
        }
    };
    let scan_one = |acc: &mut Vec<[u32; 2]>, item: WorkVal| {
        check();
        let mut key_probe = snap.probe(key_perm);
        let add_l = u32::from(item.mask & 1);
        let add_r = u32::from((item.mask >> 1) & 1);
        for batch in snap.scan(Perm::Pos, &[p_val, item.val]) {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            for &entity in &batch.cols[2] {
                let mut next_key = TermId(1);
                while let Some(k) = key_probe
                    .seek(&[p_key, entity], next_key)
                    .unwrap_or_else(|e| storage_failure(e))
                {
                    let idx = (k.0 - base) as usize;
                    let slot = &mut acc[idx];
                    slot[0] += add_l;
                    slot[1] += add_r;
                    if k.0 == u64::MAX {
                        break;
                    }
                    next_key = TermId(k.0 + 1);
                }
            }
        }
    };

    if parallel {
        work.par_iter()
            .fold(
                || vec![[0u32; 2]; len],
                |mut acc, &item| {
                    scan_one(&mut acc, item);
                    acc
                },
            )
            .reduce(
                || vec![[0u32; 2]; len],
                |mut a, b| {
                    for (dst, src) in a.iter_mut().zip(b) {
                        dst[0] += src[0];
                        dst[1] += src[1];
                    }
                    a
                },
            )
    } else {
        let mut acc = vec![[0u32; 2]; len];
        for &item in work {
            scan_one(&mut acc, item);
        }
        acc
    }
}

fn execute_sparse<S: Snapshot + ?Sized>(
    snap: &S,
    interrupt: Option<&crate::Interrupt>,
    p_val: TermId,
    p_key: TermId,
    key_perm: Perm,
    work: &[WorkVal],
    parallel: bool,
) -> IdMap<[u64; 2]> {
    let check = || {
        if let Some(i) = interrupt {
            i.check();
        }
    };
    let scan_one = |acc: &mut IdMap<[u64; 2]>, item: WorkVal| {
        check();
        let mut key_probe = snap.probe(key_perm);
        let add_l = u64::from(item.mask & 1);
        let add_r = u64::from((item.mask >> 1) & 1);
        for batch in snap.scan(Perm::Pos, &[p_val, item.val]) {
            check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            for &entity in &batch.cols[2] {
                let mut next_key = TermId(1);
                while let Some(k) = key_probe
                    .seek(&[p_key, entity], next_key)
                    .unwrap_or_else(|e| storage_failure(e))
                {
                    let slot = acc.entry(k).or_insert([0, 0]);
                    slot[0] += add_l;
                    slot[1] += add_r;
                    if k.0 == u64::MAX {
                        break;
                    }
                    next_key = TermId(k.0 + 1);
                }
            }
        }
    };

    if parallel {
        work.par_iter()
            .fold(
                IdMap::<[u64; 2]>::default,
                |mut acc, &item| {
                    scan_one(&mut acc, item);
                    acc
                },
            )
            .reduce(IdMap::default, |mut a, mut b| {
                if a.len() < b.len() {
                    std::mem::swap(&mut a, &mut b);
                }
                for (k, [cl, cr]) in b {
                    let slot = a.entry(k).or_insert([0, 0]);
                    slot[0] += cl;
                    slot[1] += cr;
                }
                a
            })
    } else {
        let mut acc = IdMap::default();
        for &item in work {
            scan_one(&mut acc, item);
        }
        acc
    }
}

struct SideSpec<'p> {
    key_col: usize,
    val_col: usize,
    p_key: Option<TermId>,
    key_is_object: bool,
    p_val: Option<TermId>,
    patterns: &'p [TriplePattern],
    pats: [[Slot; 3]; 2],
    early: Vec<(&'p Expression, Vec<usize>)>,
    agg_cols: Vec<usize>,
    out_cols: Vec<usize>,
    having: Option<&'p Expression>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
/// Evaluates `GraphPattern::Join { left, right }` in a single shared pass when both sides are compatible
/// single-key `COUNT` aggregations over the same 2-pattern BGP shape with pushed-down range filters.
pub(crate) fn try_shared_count_join(
    &self,
    left: &GraphPattern,
    right: &GraphPattern,
    input: &[Row],
) -> Option<Vec<Row>> {
    if input.len() != 1
        || input[0].iter().any(|&id| id != UNBOUND)
        || self.data.get().is_some()
        || self.general_group
        || !self.range_pushdown
        || self.vars.is_empty()
    {
        return None;
    }

    let left_spec = self.parse_side(left)?;
    let right_spec = self.parse_side(right)?;

    if left_spec.key_col != right_spec.key_col {
        return None;
    }
    // Non-key output columns must be disjoint so the join is purely on `key_col`.
    if left_spec.out_cols.iter().any(|c| right_spec.out_cols.contains(c)) {
        return None;
    }
    // Same 2-pattern BGP structure (predicates and entity-to-key orientation).
    if left_spec.p_key != right_spec.p_key
        || left_spec.key_is_object != right_spec.key_is_object
        || left_spec.p_val != right_spec.p_val
    {
        return None;
    }

    // Absent constant on either side means that side has 0 solutions -> empty inner join.
    let (Some(p_key), Some(p_val)) = (left_spec.p_key, left_spec.p_val) else {
        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(left_spec.patterns, 1));
        if let Some(tr) = tr {
            tr.finish("shared-count-join-empty", 0);
        }
        return Some(Vec::new());
    };

    let left_ranges = self.object_ranges(left_spec.patterns, &left_spec.pats, &left_spec.early, &input[0]);
    let right_ranges = self.object_ranges(right_spec.patterns, &right_spec.pats, &right_spec.early, &input[0]);
    let left_range = left_ranges.get(&(p_val, left_spec.val_col))?;
    let right_range = right_ranges.get(&(p_val, right_spec.val_col))?;

    let left_vals = self.filter_exact_values(&left_range.objects, left_spec.val_col, &left_spec.early);
    let right_vals = self.filter_exact_values(&right_range.objects, right_spec.val_col, &right_spec.early);

    let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(left_spec.patterns, 1));
    if left_vals.is_empty() || right_vals.is_empty() {
        if let Some(tr) = tr {
            tr.finish("shared-count-join-empty", 0);
        }
        return Some(Vec::new());
    }

    let work = merge_work_vals(&left_vals, &right_vals);
    let total_rows = left_range.rows.saturating_add(right_range.rows);
    let key_is_object = left_spec.key_is_object;
    let max_side_rows = left_range.rows.max(right_range.rows);
    let parallel = total_rows >= PAR_MIN_ROWS && work.len() > 1;

    let tile = self.detect_dense_tile(p_key, key_is_object, total_rows, max_side_rows, work.len(), parallel);
    let strategy = if tile.is_some() {
        "shared-count-join-dense"
    } else {
        "shared-count-join-sparse"
    };

    let out = phase::group(|| {
        let key_perm = if key_is_object { Perm::Pso } else { Perm::Pos };
        match tile {
            Some(tile) => {
                let counts = execute_dense(self.snap, self.interrupt, p_val, p_key, key_perm, &work, tile, parallel);
                self.finalize_dense(tile.min_key, &counts, &left_spec, &right_spec)
            }
            None => {
                let counts = execute_sparse(self.snap, self.interrupt, p_val, p_key, key_perm, &work, parallel);
                self.finalize_sparse(&counts, &left_spec, &right_spec)
            }
        }
    });

    if let Some(tr) = tr {
        tr.finish(strategy, out.len());
    }
    Some(out)
}

fn parse_side<'p>(&self, mut cur: &'p GraphPattern) -> Option<SideSpec<'p>> {
    let projected: Option<HashSet<usize>> = match cur {
        GraphPattern::Project { inner, variables } => {
            cur = inner;
            Some(variables.iter().map(|v| self.var(v)).collect())
        }
        _ => None,
    };

    let mut extends: Vec<(usize, usize)> = Vec::new();
    while let GraphPattern::Extend { inner, variable, expression } = cur {
        let Expression::Variable(src) = expression else { return None };
        extends.push((self.var(variable), self.var(src)));
        cur = inner;
    }

    let having: Option<&'p Expression> = match cur {
        GraphPattern::Filter { expr, inner } => {
            if impure(expr) {
                return None;
            }
            cur = inner;
            Some(expr)
        }
        _ => None,
    };

    let GraphPattern::Group { inner, variables, aggregates } = cur else {
        return None;
    };
    let [key_var] = variables.as_slice() else { return None };
    let key_col = self.var(key_var);
    let [(first_out, first_agg), aliases @ ..] = aggregates.as_slice() else {
        return None;
    };
    if !aliases.iter().all(|(_, other)| other == first_agg) {
        return None;
    }
    let counted_col = match first_agg {
        AggregateExpression::CountSolutions { distinct: false } => None,
        AggregateExpression::FunctionCall {
            name: AggregateFunction::Count,
            expr: Expression::Variable(v),
            distinct: false,
        } => Some(*self.vars.get(v.as_str())?),
        _ => return None,
    };

    let mut agg_cols = Vec::with_capacity(1 + aliases.len());
    agg_cols.push(self.var(first_out));
    agg_cols.extend(aliases.iter().map(|(v, _)| self.var(v)));
    if agg_cols.contains(&key_col) {
        return None;
    }

    let mut count_cols: HashSet<usize> = agg_cols.iter().copied().collect();
    for (dst, src) in extends.into_iter().rev() {
        if dst == key_col || !count_cols.contains(&src) {
            return None;
        }
        count_cols.insert(dst);
    }

    let out_cols: Vec<usize> = match projected {
        Some(keep) => {
            if !keep.contains(&key_col) {
                return None;
            }
            let mut cols = Vec::with_capacity(keep.len().saturating_sub(1));
            for c in keep {
                if c == key_col {
                    continue;
                }
                if !count_cols.contains(&c) {
                    return None;
                }
                cols.push(c);
            }
            cols
        }
        None => count_cols.into_iter().collect(),
    };

    let GraphPattern::Filter { expr: bgp_filter, inner: bgp_node } = inner.as_ref() else {
        return None;
    };
    let GraphPattern::Bgp { patterns } = bgp_node.as_ref() else {
        return None;
    };
    if patterns.len() != 2 || !triple_term_free(patterns) {
        return None;
    }
    if conjuncts(bgp_filter).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) {
        return None;
    }
    let (early, late) = self.pushed_filters(bgp_filter, bgp_node);
    if early.is_empty() || !late.is_empty() {
        return None;
    }

    let pats = [self.slots(&patterns[0]), self.slots(&patterns[1])];
    if !pats.iter().all(pattern::no_repeated_var) {
        return None;
    }

    let (p_key, key_is_object, p_val, entity_col, val_col) = match_two_pattern_bgp(&pats, key_col)?;
    if let Some(c) = counted_col
        && c != entity_col
        && c != key_col
        && c != val_col
    {
        return None;
    }
    // Every pushed filter conjunct must depend solely on `val_col` so we can evaluate it once per distinct value ID.
    if !early.iter().all(|(_, vars)| vars.len() == 1 && vars[0] == val_col) {
        return None;
    }

    Some(SideSpec {
        key_col,
        val_col,
        p_key,
        key_is_object,
        p_val,
        patterns,
        pats,
        early,
        agg_cols,
        out_cols,
        having,
    })
}

/// Evaluates `early` once per distinct candidate object ID so the range scan needs no per-triple filter evaluation.
fn filter_exact_values(
    &self,
    candidates: &[TermId],
    val_col: usize,
    early: &[(&Expression, Vec<usize>)],
) -> Vec<TermId> {
    let mut row = self.empty_row();
    let mut out = Vec::with_capacity(candidates.len());
    for &id in candidates {
        row[val_col] = id;
        if early.iter().all(|(expr, _)| self.ebv(expr, &row)) {
            out.push(id);
        }
    }
    out
}

/// Checks via O(log MAX_TILE_SPAN) seeks whether all keys of `p_key` share one tag and fit in a cache-friendly
/// direct-indexed `[u32; 2]` tile within the working-memory budget.
fn detect_dense_tile(
    &self,
    p_key: TermId,
    key_is_object: bool,
    total_rows: u64,
    max_side_rows: u64,
    work_len: usize,
    parallel: bool,
) -> Option<TileSpec> {
    if max_side_rows > u32::MAX as u64 {
        return None;
    }
    let domain_perm = if key_is_object { Perm::Pos } else { Perm::Pso };
    let min_key = self
        .snap
        .seek(domain_perm, &[p_key], TermId(1))
        .unwrap_or_else(|e| storage_failure(e))?;
    let limit_id = min_key.0.checked_add(MAX_TILE_SPAN)?;
    if id_tag::of(TermId(limit_id - 1)) != id_tag::of(min_key) {
        return None;
    }
    if self
        .snap
        .seek(domain_perm, &[p_key], TermId(limit_id))
        .unwrap_or_else(|e| storage_failure(e))
        .is_some()
    {
        return None;
    }
    // Binary-search the exact tight span `max_key - min_key + 1` in <= 20 index seeks.
    let mut lo = 1usize;
    let mut hi = MAX_TILE_SPAN as usize;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if self
            .snap
            .seek(domain_perm, &[p_key], TermId(min_key.0 + mid as u64))
            .unwrap_or_else(|e| storage_failure(e))
            .is_some()
        {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    let len = lo;
    // Avoid zero-filling a huge tile for a tiny query.
    if len > 4096 && (len as u64) > total_rows.saturating_mul(4) {
        return None;
    }
    let workers = if parallel {
        rayon::current_num_threads().min(work_len).max(1) as u64
    } else {
        1
    };
    let est_bytes = (len as u64).saturating_mul(8).saturating_mul(workers);
    if let Some(budget) = self.budget
        && est_bytes > budget.available()
    {
        return None;
    }
    Some(TileSpec { min_key, len })
}

fn finalize_dense(
    &self,
    min_key: TermId,
    counts: &[[u32; 2]],
    left: &SideSpec<'_>,
    right: &SideSpec<'_>,
) -> Vec<Row> {
    let base = min_key.0;
    self.finalize_pairs(
        counts
            .iter()
            .enumerate()
            .filter_map(|(i, &[cl, cr])| (cl > 0 && cr > 0).then_some((TermId(base + i as u64), u64::from(cl), u64::from(cr)))),
        left,
        right,
    )
}

fn finalize_sparse(
    &self,
    counts: &IdMap<[u64; 2]>,
    left: &SideSpec<'_>,
    right: &SideSpec<'_>,
) -> Vec<Row> {
    self.finalize_pairs(
        counts
            .iter()
            .filter_map(|(&k, &[cl, cr])| (cl > 0 && cr > 0).then_some((k, cl, cr))),
        left,
        right,
    )
}

fn finalize_pairs(
    &self,
    pairs: impl Iterator<Item = (TermId, u64, u64)>,
    left: &SideSpec<'_>,
    right: &SideSpec<'_>,
) -> Vec<Row> {
    let left_having = left.having.filter(|e| !self.is_positive_count_check(e, &left.agg_cols));
    let right_having = right.having.filter(|e| !self.is_positive_count_check(e, &right.agg_cols));
    let mut int_cache: std::collections::HashMap<u64, TermId> = std::collections::HashMap::new();
    let mut intern_count = |n: u64| -> TermId {
        *int_cache.entry(n).or_insert_with(|| {
            self.intern(&Literal::new_typed_literal(n.to_string(), xsd::INTEGER).into())
        })
    };

    let mut eval_row = (left_having.is_some() || right_having.is_some()).then(|| self.empty_row());
    let mut out = Vec::new();
    let key_col = left.key_col;

    for (n, (key_id, cl, cr)) in pairs.enumerate() {
        if n & 4095 == 0 {
            self.check();
        }
        let lid = intern_count(cl);
        let rid = intern_count(cr);

        if let Some(expr) = left_having {
            let r = eval_row.as_mut().unwrap();
            r[key_col] = key_id;
            for &c in &left.agg_cols {
                r[c] = lid;
            }
            if !self.ebv(expr, r) {
                continue;
            }
        }
        if let Some(expr) = right_having {
            let r = eval_row.as_mut().unwrap();
            r[key_col] = key_id;
            for &c in &right.agg_cols {
                r[c] = rid;
            }
            if !self.ebv(expr, r) {
                continue;
            }
        }

        let mut row = self.empty_row();
        row[key_col] = key_id;
        for &c in &left.out_cols {
            row[c] = lid;
        }
        for &c in &right.out_cols {
            row[c] = rid;
        }
        out.push(row);
    }
    out
}

/// True when `expr` is `COUNT > 0`, `0 < COUNT`, `COUNT >= 1`, or `1 <= COUNT` over one of `agg_cols`,
/// which is already guaranteed for every surviving key (`c > 0`).
fn is_positive_count_check(
    &self,
    expr: &Expression,
    agg_cols: &[usize],
) -> bool {
    let is_agg = |e: &Expression| {
        matches!(e, Expression::Variable(v) if self.vars.get(v.as_str()).is_some_and(|c| agg_cols.contains(c)))
    };
    let int_lit = |e: &Expression| match e {
        Expression::Literal(l) if l.datatype() == xsd::INTEGER => l.value().parse::<i64>().ok(),
        _ => None,
    };
    match expr {
        Expression::Greater(a, b) if is_agg(a) => int_lit(b).is_some_and(|v| v <= 0),
        Expression::Less(a, b) if is_agg(b) => int_lit(a).is_some_and(|v| v <= 0),
        Expression::GreaterOrEqual(a, b) if is_agg(a) => int_lit(b).is_some_and(|v| v <= 1),
        Expression::LessOrEqual(a, b) if is_agg(b) => int_lit(a).is_some_and(|v| v <= 1),
        _ => false,
    }
}
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::TripleBatch;
    use crate::storage::{Dictionary, Snapshot, StorageError};
    use crate::{query_with, Options, QueryResult};
    use std::collections::HashMap;
    use triplelight_rdf::{NamedNode, Term, TermRef};

    /// Text-ordered in-memory snapshot supporting `literal_text_bound` and `Probe`, with configurable IRI ID spacing
    /// so tests can exercise both the dense direct-indexed tile path and the sparse hash-map fallback.
    struct OrderedSnap {
        by_term: HashMap<Term, TermId>,
        by_id: HashMap<TermId, Term>,
        /// Stored literals sorted by N-Triples text (matching their ascending IDs).
        literals: Vec<(String, TermId)>,
        by_perm: [(Perm, Vec<[TermId; 3]>); 6],
    }

    impl OrderedSnap {
        fn build(triples: &[(Term, Term, Term)], iri_stride: u64) -> Self {
            let mut iris: Vec<Term> = Vec::new();
            let mut lits: Vec<Term> = Vec::new();
            for (s, p, o) in triples {
                for t in [s, p, o] {
                    match t {
                        Term::NamedNode(_) => iris.push(t.clone()),
                        Term::Literal(_) => lits.push(t.clone()),
                        _ => {}
                    }
                }
            }
            iris.sort_by_key(ToString::to_string);
            iris.dedup();
            lits.sort_by_key(ToString::to_string);
            lits.dedup();

            let mut by_term = HashMap::new();
            let mut by_id = HashMap::new();
            for (i, t) in iris.into_iter().enumerate() {
                let id = TermId((id_tag::IRI << 60) | (1 + (i as u64) * iri_stride));
                by_term.insert(t.clone(), id);
                by_id.insert(id, t);
            }
            let mut literals = Vec::with_capacity(lits.len());
            for (i, t) in lits.into_iter().enumerate() {
                let id = TermId((id_tag::LITERAL << 60) | (1 + i as u64));
                literals.push((t.to_string(), id));
                by_term.insert(t.clone(), id);
                by_id.insert(id, t);
            }

            let raw: Vec<[TermId; 3]> = triples
                .iter()
                .map(|(s, p, o)| [by_term[s], by_term[p], by_term[o]])
                .collect();
            let by_perm = Perm::ALL.map(|perm| {
                let ord = perm.order();
                let mut rows: Vec<[TermId; 3]> = raw.iter().map(|t| [t[ord[0]], t[ord[1]], t[ord[2]]]).collect();
                rows.sort_unstable();
                rows.dedup();
                (perm, rows)
            });

            Self { by_term, by_id, literals, by_perm }
        }

        fn rows(&self, perm: Perm) -> &[[TermId; 3]] {
            &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1
        }
    }

    impl Dictionary for OrderedSnap {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            Ok(self.by_term.get(term).copied())
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            Ok(self.by_id[&id].clone())
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            f(self.by_id[&id].as_ref());
            Ok(())
        }
        fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> {
            let idx = if strict {
                self.literals.partition_point(|(s, _)| s.as_str() <= text)
            } else {
                self.literals.partition_point(|(s, _)| s.as_str() < text)
            };
            Ok(Some(
                self.literals
                    .get(idx)
                    .map_or(TermId((id_tag::LITERAL + 1) << 60), |(_, id)| *id),
            ))
        }
    }

    impl Snapshot for OrderedSnap {
        fn scan<'a>(
            &'a self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            let rows = self.rows(perm);
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            let mut batch = TripleBatch::default();
            for r in &rows[lo..hi] {
                batch.cols[0].push(r[0]);
                batch.cols[1].push(r[1]);
                batch.cols[2].push(r[2]);
            }
            let items = if batch.is_empty() { Vec::new() } else { vec![Ok(batch)] };
            Box::new(items.into_iter())
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            let rows = self.rows(perm);
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            Ok((hi - lo) as u64)
        }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            let rows = self.rows(perm);
            let k = prefix.len();
            let mut key = [TermId(0); 3];
            key[..k].copy_from_slice(prefix);
            key[k] = target;
            let idx = rows.partition_point(|r| r[..=k] < key[..=k]);
            Ok(rows.get(idx).filter(|r| &r[..k] == prefix).map(|r| r[k]))
        }
    }

    fn iri(s: &str) -> Term {
        Term::NamedNode(NamedNode::new_unchecked(s))
    }

    fn date(s: &str) -> Term {
        Term::Literal(Literal::new_typed_literal(s, xsd::DATE))
    }

    fn sorted_solutions(res: QueryResult) -> Vec<Vec<Option<String>>> {
        let QueryResult::Solutions { rows, .. } = res else {
            panic!("expected Solutions");
        };
        let mut out: Vec<Vec<Option<String>>> = rows
            .into_iter()
            .map(|r| r.into_iter().map(|c| c.map(|t| t.to_string())).collect())
            .collect();
        out.sort();
        out
    }

    fn build_bsbm_q3_triples() -> Vec<(Term, Term, Term)> {
        let p_review_for = iri("http://bsbm.example/reviewFor");
        let p_date = iri("http://purl.org/dc/elements/1.1/date");
        let mut triples = Vec::new();
        let mut rid = 0usize;

        // 12 months so each 1-month slice is ~8.3% (< 15% range_pushdown selectivity gate).
        for month in 1..=12u32 {
            for day in 1..=10u32 {
                let d = date(&format!("2008-{month:02}-{day:02}"));
                // 30 products:
                // - p0..p14: reviews in all months (survive both April and May)
                // - p15..p19: reviews ONLY in May (month == 5), excluded from join
                // - p20..p24: reviews ONLY in April (month == 4), excluded from join
                // - p25..p29: reviews in all months except April & May
                for p in 0..30usize {
                    let include = match p {
                        0..=14 => true,
                        15..=19 => month == 5,
                        20..=24 => month == 4,
                        _ => month != 4 && month != 5,
                    };
                    if !include {
                        continue;
                    }
                    // Varying review counts per product & month so ratios differ.
                    let reps = 1 + ((p + month as usize) % 3);
                    for _ in 0..reps {
                        let rev = iri(&format!("http://bsbm.example/review/{rid}"));
                        rid += 1;
                        let prod = iri(&format!("http://bsbm.example/product/{p:03}"));
                        triples.push((rev.clone(), p_review_for.clone(), prod));
                        triples.push((rev, p_date.clone(), d.clone()));
                    }
                }
            }
        }
        triples
    }

    #[test]
    fn bsbm_q3_shared_count_join_dense_and_sparse_match_general() {
        let triples = build_bsbm_q3_triples();
        // Dense: stride 1 (30 products fit in a tiny direct-indexed tile).
        let snap_dense = OrderedSnap::build(&triples, 1);
        // Sparse: stride 100_000 (30 products span 3_000_000 > MAX_TILE_SPAN -> IdMap fallback).
        let snap_sparse = OrderedSnap::build(&triples, 100_000);

        let q_disjoint = r#"
            PREFIX bsbm: <http://bsbm.example/>
            PREFIX dc: <http://purl.org/dc/elements/1.1/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?product (xsd:float(?monthCount) / ?monthBeforeCount AS ?ratio)
            WHERE {
              {
                SELECT ?product (COUNT(?review) AS ?monthCount)
                WHERE {
                  ?review bsbm:reviewFor ?product .
                  ?review dc:date ?date .
                  FILTER(?date >= "2008-05-01"^^xsd:date && ?date < "2008-06-01"^^xsd:date)
                }
                GROUP BY ?product
              }
              {
                SELECT ?product (COUNT(?review) AS ?monthBeforeCount)
                WHERE {
                  ?review bsbm:reviewFor ?product .
                  ?review dc:date ?date .
                  FILTER(?date >= "2008-04-01"^^xsd:date && ?date < "2008-05-01"^^xsd:date)
                }
                GROUP BY ?product
                HAVING (COUNT(?review) > 0)
              }
            }
            ORDER BY DESC(?ratio) ?product
            LIMIT 10
        "#;

        let q_overlap_and_having = r#"
            PREFIX bsbm: <http://bsbm.example/>
            PREFIX dc: <http://purl.org/dc/elements/1.1/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?product ?c1 ?c2
            WHERE {
              {
                SELECT ?product (COUNT(?review) AS ?c1)
                WHERE {
                  ?review bsbm:reviewFor ?product .
                  ?review dc:date ?date .
                  FILTER(?date >= "2008-04-05"^^xsd:date && ?date <= "2008-05-05"^^xsd:date)
                }
                GROUP BY ?product
                HAVING (COUNT(?review) > 15)
              }
              {
                SELECT ?product (COUNT(?review) AS ?c2)
                WHERE {
                  ?review bsbm:reviewFor ?product .
                  ?review dc:date ?date .
                  FILTER(?date >= "2008-04-01"^^xsd:date && ?date <= "2008-04-10"^^xsd:date)
                }
                GROUP BY ?product
                HAVING (COUNT(?review) > 0)
              }
            }
        "#;

        let general = Options { general_group: true, ..Options::default() };
        let fast = Options::default();

        for (name, query) in [("disjoint", q_disjoint), ("overlap+having", q_overlap_and_having)] {
            let expected = sorted_solutions(query_with(&snap_dense, query, &general).unwrap());
            assert!(!expected.is_empty(), "{name}: expected non-empty results");

            let (dense_res, dense_trace) = plan_trace::capture(|| query_with(&snap_dense, query, &fast).unwrap());
            assert!(
                dense_trace.iter().any(|l| l.contains("strategy=shared-count-join-dense")),
                "{name}: expected dense shared-count-join strategy, got {dense_trace:?}"
            );
            assert_eq!(sorted_solutions(dense_res), expected, "{name}: dense mismatch");

            let (sparse_res, sparse_trace) = plan_trace::capture(|| query_with(&snap_sparse, query, &fast).unwrap());
            assert!(
                sparse_trace.iter().any(|l| l.contains("strategy=shared-count-join-sparse")),
                "{name}: expected sparse shared-count-join strategy, got {sparse_trace:?}"
            );
            assert_eq!(sorted_solutions(sparse_res), expected, "{name}: sparse mismatch");
        }
    }

    #[test]
    fn watdiv_c3_six_way_star_uses_project_star_center_and_matches_general() {
        let mut triples = Vec::new();
        let rdf_type = iri("http://www.w3.org/1999/02/22-rdf-syntax-ns#type");
        let user_cls = iri("http://db.uwaterloo.ca/~galuc/wsdbm/User");
        let preds: Vec<Term> = (1..=5).map(|i| iri(&format!("http://db.uwaterloo.ca/~galuc/wsdbm/p{i}"))).collect();

        for u in 1..=80usize {
            let user = iri(&format!("http://db.uwaterloo.ca/~galuc/wsdbm/User{u}"));
            if u % 7 != 0 {
                triples.push((user.clone(), rdf_type.clone(), user_cls.clone()));
            }
            for (pi, pred) in preds.iter().enumerate() {
                // Varying fanouts (0..3) so bag multiplicity is non-trivial and some centers drop out.
                let fanout = if pi == 0 { u % 4 } else { 1 + ((u + pi) % 3) };
                for k in 0..fanout {
                    triples.push((user.clone(), pred.clone(), iri(&format!("http://ex.org/v/{u}/{pi}/{k}"))));
                }
            }
        }
        let snap = OrderedSnap::build(&triples, 1);

        let q_bag = r#"
            SELECT ?v0 WHERE {
              ?v0 <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://db.uwaterloo.ca/~galuc/wsdbm/User> .
              ?v0 <http://db.uwaterloo.ca/~galuc/wsdbm/p1> ?v1 .
              ?v0 <http://db.uwaterloo.ca/~galuc/wsdbm/p2> ?v2 .
              ?v0 <http://db.uwaterloo.ca/~galuc/wsdbm/p3> ?v3 .
              ?v0 <http://db.uwaterloo.ca/~galuc/wsdbm/p4> ?v4 .
              ?v0 <http://db.uwaterloo.ca/~galuc/wsdbm/p5> ?v5 .
            }
        "#;
        let q_distinct = q_bag.replace("SELECT ?v0", "SELECT DISTINCT ?v0");

        // Compare against a query with a trivial always-true filter that bypasses `project_star_center`.
        let q_bag_ref = q_bag.replace("?v5 .", "?v5 . FILTER(BOUND(?v0))");
        let q_distinct_ref = q_distinct.replace("?v5 .", "?v5 . FILTER(BOUND(?v0))");

        let (bag_res, bag_trace) = plan_trace::capture(|| query_with(&snap, q_bag, &Options::default()).unwrap());
        assert!(
            bag_trace.iter().any(|l| l.contains("strategy=project-star-center")),
            "expected project-star-center trace, got {bag_trace:?}"
        );
        let expected_bag = sorted_solutions(query_with(&snap, &q_bag_ref, &Options::default()).unwrap());
        assert!(!expected_bag.is_empty());
        assert_eq!(sorted_solutions(bag_res), expected_bag, "bag multiplicities must match");

        let (dist_res, dist_trace) = plan_trace::capture(|| query_with(&snap, &q_distinct, &Options::default()).unwrap());
        assert!(
            dist_trace.iter().any(|l| l.contains("strategy=project-star-center")),
            "expected project-star-center trace for DISTINCT, got {dist_trace:?}"
        );
        let expected_dist = sorted_solutions(query_with(&snap, &q_distinct_ref, &Options::default()).unwrap());
        assert_eq!(sorted_solutions(dist_res), expected_dist, "DISTINCT results must match");
    }
}
