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
use crate::pattern::range::FIRST_UNORDERED;
use crate::pattern::{self, Slot};
use crate::sparql::{AggregateExpression, AggregateFunction, Expression, GraphPattern, OrderExpression, TriplePattern};
mod ranked;
use ranked::{Having, Ranking};
use crate::storage::{Probe, Snapshot};
use crate::{conjuncts, impure, phase, plan_trace, storage_failure, triple_term_free, Ctx, Row, UNBOUND};
use rayon::prelude::*;
use std::collections::HashSet;
use std::sync::Arc;
use triplelight_rdf::vocab::xsd;
use triplelight_rdf::{Literal, Term, TermRef};

/// Maximum key ID span (`max_key - min_key + 1`) eligible for a dense direct-indexed tile (`<= 8 MiB` per `[u32; 2]` tile).
const MAX_TILE_SPAN: u64 = 1_048_576;
/// Minimum estimated rows across both ranges to fan out across Rayon workers.
const PAR_MIN_ROWS: u64 = 4096;
/// First stored base-dictionary literal ID.
const FIRST_LITERAL: TermId = TermId(id_tag::LITERAL << 60);
/// One past the last stored base-dictionary literal ID.
const END_LITERAL: TermId = TermId((id_tag::LITERAL + 1) << 60);
/// Maximum distinct objects of `p_val` to enumerate without `literal_text_bound` (and max ID list retained in `object_memo`).
const SMALL_DOMAIN_LIMIT: usize = 1 << 16;
/// Maximum distinct stored-literal objects of `p_val` checked once for the canonical-form proof.
const CANONICAL_CHECK_LIMIT: usize = 1 << 20;

/// Fixed-width literal forms whose N-Triples text order matches lexical / value comparison order.
#[derive(Clone, Copy, PartialEq, Eq)]
enum OrderedKind {
    /// `^\d{4}-\d{2}-\d{2}$` (`xsd:date`)
    Date,
    /// `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$` (`xsd:dateTime`, no timezone)
    DateTimeNoTz,
    /// `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$` (`xsd:dateTime`, UTC `Z`)
    DateTimeUtc,
}

struct TextBound {
    is_lower: bool,
    strict_bound: bool,
    kind: OrderedKind,
    text: String,
}

#[derive(Clone, Copy)]
struct WorkVal {
    val: TermId,
    /// Bit 0 (1): left range; Bit 1 (2): right range; 3: both ranges (shared scan + probe).
    mask: u8,
}

#[derive(Clone, Copy)]
struct TileSpec {
    min_key: TermId,
    len: usize,
}

struct SideSpec<'p> {
    key_col: usize,
    val_col: usize,
    p_key: Option<TermId>,
    key_is_object: bool,
    p_val: Option<TermId>,
    patterns: &'p [TriplePattern],
    early: Vec<(&'p Expression, Vec<usize>)>,
    agg_cols: Vec<usize>,
    out_cols: Vec<usize>,
    having: Option<&'p Expression>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn ordered_datatype(kind: OrderedKind) -> &'static str {
        match kind {
            OrderedKind::Date => xsd::DATE.as_str(),
            OrderedKind::DateTimeNoTz | OrderedKind::DateTimeUtc => xsd::DATE_TIME.as_str(),
        }
    }

    fn ordered_memo_key(kind: OrderedKind) -> &'static str {
        match kind {
            OrderedKind::Date => "shared-count:date",
            OrderedKind::DateTimeNoTz => "shared-count:dateTime-notz",
            OrderedKind::DateTimeUtc => "shared-count:dateTime-utc",
        }
    }

    fn ordered_is_date_prefix(b: &[u8]) -> bool {
        b.len() >= 10
            && b[..10]
                .iter()
                .enumerate()
                .all(|(i, c)| if i == 4 || i == 7 { *c == b'-' } else { c.is_ascii_digit() })
    }

    fn ordered_is_time_at_11(b: &[u8]) -> bool {
        b.len() >= 19
            && b[10] == b'T'
            // 24:00:00 denotes the next midnight, outside the text interval.
            && &b[11..13] != b"24"
            && b[11..19]
                .iter()
                .enumerate()
                .all(|(i, c)| if i == 2 || i == 5 { *c == b':' } else { c.is_ascii_digit() })
    }

    fn ordered_matches(kind: OrderedKind, value: &str) -> bool {
        let b = value.as_bytes();
        match kind {
            OrderedKind::Date => b.len() == 10 && Self::ordered_is_date_prefix(b),
            OrderedKind::DateTimeNoTz => {
                b.len() == 19 && Self::ordered_is_date_prefix(b) && Self::ordered_is_time_at_11(b)
            }
            OrderedKind::DateTimeUtc => {
                b.len() == 20
                    && b[19] == b'Z'
                    && Self::ordered_is_date_prefix(b)
                    && Self::ordered_is_time_at_11(b)
            }
        }
    }

    fn ordered_classify(l: &Literal) -> Option<OrderedKind> {
        let dt = l.datatype();
        if dt == xsd::DATE && Self::ordered_matches(OrderedKind::Date, l.value()) {
            return Some(OrderedKind::Date);
        }
        if dt == xsd::DATE_TIME {
            if Self::ordered_matches(OrderedKind::DateTimeNoTz, l.value()) {
                return Some(OrderedKind::DateTimeNoTz);
            }
            if Self::ordered_matches(OrderedKind::DateTimeUtc, l.value()) {
                return Some(OrderedKind::DateTimeUtc);
            }
        }
        None
    }

    /// Evaluates `GraphPattern::Join { left, right }` in a single shared pass when both sides are compatible
    /// single-key `COUNT` aggregations over the same 2-pattern BGP shape with pushed-down range filters.
    pub(crate) fn try_shared_count_join(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
        input: &[Row],
    ) -> Option<Vec<Row>> {
        self.shared_groups(left, right, input, None)
    }

    /// A fresh numeric alias and any HAVING tests must be decidable
    /// on the compact group state. The group key may itself be the order.
    pub(crate) fn try_ranked_groups(
        &self,
        inner: &GraphPattern,
        order: &[OrderExpression],
        bound: (&Expression, usize),
        top: usize,
        input: &[Row],
    ) -> Option<Vec<Row>> {
        let GraphPattern::Extend { inner, .. } = inner else { return None };
        let GraphPattern::Join { left, right } = inner.as_ref() else { return None };
        let rank = Ranking::new(&self.vars, order, bound, top)?;
        self.shared_groups(left, right, input, Some(&rank))
    }

    fn shared_groups(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
        input: &[Row],
        rank: Option<&Ranking<'_>>,
    ) -> Option<Vec<Row>> {
    if input.len() != 1
        || input[0].iter().any(|&id| id != UNBOUND)
        || self.data.get().is_some()
        || self.general_group
        || !self.ranges.enabled()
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

    if let Some(rank) = rank
        && (!rank.accepts(left_spec.key_col, &left_spec.out_cols, &right_spec.out_cols)
            || [&left_spec, &right_spec].iter().any(|side| {
                // Each side can consult only its own key and aggregates.
                // The decision may vary by group even when the score is shared.
                side.having.is_some_and(|e| crate::expr_vars(e).iter().any(|name| {
                    self.vars.get(name).is_none_or(|col| *col != side.key_col && !side.agg_cols.contains(col))
                }))
            }))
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

    let (left_vals, right_vals) = self.resolve_side_values(p_val, &left_spec, &right_spec)?;

    let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(left_spec.patterns, 1));
    if left_vals.is_empty() || right_vals.is_empty() {
        if let Some(tr) = tr {
            tr.finish("shared-count-join-empty", 0);
        }
        return Some(Vec::new());
    }

    let work = Self::merge_work_vals(&left_vals, &right_vals);
    let (total_rows, max_side_rows) = self.estimate_side_rows(p_val, &work, left_vals.len(), right_vals.len());
    let key_is_object = left_spec.key_is_object;
    let parallel = total_rows >= PAR_MIN_ROWS && work.len() > 1;

    if key_is_object && total_rows >= PAR_MIN_ROWS
        && let Some((keys, values)) = self.column_pair(p_key, p_val)
        // Each key occurs at most once per subject, so even overlapping
        // filters contribute at most one increment per value edge per half.
        && u32::try_from(values.edge_bound()).is_ok()
        && keys.aligned(&values).map_or_else(|| keys.edge_bound().saturating_add(values.edge_bound()), |(k, _)| k.len()) as u64 <= total_rows.saturating_mul(32)
    {
        let out = phase::group(|| {
            // Add the two counts in one word. The edge bound rules out
            // carry across the halves during both local folds and merges.
            let weights = values.translate(|id| {
                let mask = work.binary_search_by_key(&id, |w| w.val).map_or(0, |i| work[i].mask);
                Some(u64::from(mask & 1) | (u64::from(mask >> 1) << 32))
            }).unwrap();
            let counts = self.fold_aligned::<u64>(
                &keys, &values, |a, code| *a += weights[code], |a, b| *a += b,
            );
            self.finalize_pairs(
                keys.groups(counts).filter_map(|(key, packed)| {
                    let (l, r) = (packed & u64::from(u32::MAX), packed >> 32);
                    (l > 0 && r > 0).then_some((key, l, r))
                }),
                &left_spec, &right_spec, rank,
            )
        });
        if let Some(tr) = tr {
            tr.finish(if rank.is_some() { "shared-count-join-columns-ranked" } else { "shared-count-join-columns" }, out.len());
        }
        return Some(out);
    }

    let tile = self.detect_dense_tile(p_key, key_is_object, total_rows, max_side_rows, work.len(), parallel);
    let strategy = match (tile.is_some(), rank.is_some()) {
        (true, false) => "shared-count-join-dense",
        (true, true) => "shared-count-join-dense-ranked",
        (false, false) => "shared-count-join-sparse",
        (false, true) => "shared-count-join-sparse-ranked",
    };

    let out = phase::group(|| {
        let key_perm = if key_is_object { Perm::Pso } else { Perm::Pos };
        match tile {
            Some(tile) => {
                let counts = Self::execute_dense(self.snap, self.interrupt, p_val, p_key, key_perm, &work, tile, parallel);
                self.finalize_pairs(
                    counts.iter().enumerate().filter_map(|(i, &[l,r])| (l > 0 && r > 0).then_some(
                        (TermId(tile.min_key.0 + i as u64), u64::from(l), u64::from(r))
                    )), &left_spec, &right_spec, rank,
                )
            }
            None => {
                let counts = Self::execute_sparse(self.snap, self.interrupt, p_val, p_key, key_perm, &work, parallel);
                self.finalize_pairs(
                    counts.into_iter().filter_map(|(k, [l,r])| (l > 0 && r > 0).then_some((k,l,r))),
                    &left_spec, &right_spec, rank,
                )
            }
        }
    });

    if let Some(tr) = tr {
        tr.finish(strategy, out.len());
    }
    Some(out)
}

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

#[inline]
fn for_each_val_entity(
    snap: &S,
    interrupt: Option<&crate::Interrupt>,
    p_val: TermId,
    val: TermId,
    mut f: impl FnMut(TermId),
) {
    let prefix = [p_val, val];
    if let Some(tails) = snap.matching_tail(Perm::Pos, &prefix) {
        for (i, t) in tails.iter().enumerate() {
            if i & 4095 == 0
                && let Some(int) = interrupt
            {
                int.check();
            }
            f(t[1]);
        }
        return;
    }
    if let Some(rows) = snap.matching_rows(Perm::Pos, &prefix) {
        for (i, r) in rows.iter().enumerate() {
            if i & 4095 == 0
                && let Some(int) = interrupt
            {
                int.check();
            }
            f(r[2]);
        }
        return;
    }
    for batch in snap.scan(Perm::Pos, &prefix) {
        if let Some(int) = interrupt {
            int.check();
        }
        let batch = batch.unwrap_or_else(|e| storage_failure(e));
        for &entity in &batch.cols[2] {
            f(entity);
        }
    }
}

#[inline]
fn for_each_entity_key<'s>(
    snap: &'s S,
    key_perm: Perm,
    key_probe: &mut Option<Box<dyn Probe + 's>>,
    p_key: TermId,
    entity: TermId,
    f: impl FnMut(TermId),
) {
    let probe = key_probe.get_or_insert_with(|| snap.probe(key_perm));
    super::visit(probe.as_mut(), &[p_key, entity], f);

}

#[allow(clippy::too_many_arguments)]
fn execute_dense(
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
    let run_worker = |next: &std::sync::atomic::AtomicUsize| -> Vec<[u32; 2]> {
        use std::sync::atomic::Ordering;
        let mut acc = vec![[0u32; 2]; len];
        let mut key_probe = None;
        loop {
            let i = next.fetch_add(1, Ordering::Relaxed);
            let Some(&item) = work.get(i) else { break };
            if let Some(int) = interrupt {
                int.check();
            }
            let add_l = u32::from(item.mask & 1);
            let add_r = u32::from((item.mask >> 1) & 1);
            Self::for_each_val_entity(snap, interrupt, p_val, item.val, |entity| {
                Self::for_each_entity_key(snap, key_perm, &mut key_probe, p_key, entity, |k| {
                    let idx = (k.0 - base) as usize;
                    let slot = &mut acc[idx];
                    slot[0] += add_l;
                    slot[1] += add_r;
                });
            });
        }
        acc
    };

    let next = std::sync::atomic::AtomicUsize::new(0);
    if parallel {
        let n_workers = rayon::current_num_threads().max(1).min(work.len());
        (0..n_workers)
            .into_par_iter()
            .map(|_| run_worker(&next))
            .reduce(Vec::new, |mut a, b| {
                if a.is_empty() {
                    return b;
                }
                if b.is_empty() {
                    return a;
                }
                for (dst, src) in a.iter_mut().zip(b) {
                    dst[0] += src[0];
                    dst[1] += src[1];
                }
                a
            })
    } else {
        run_worker(&next)
    }
}

fn execute_sparse(
    snap: &S,
    interrupt: Option<&crate::Interrupt>,
    p_val: TermId,
    p_key: TermId,
    key_perm: Perm,
    work: &[WorkVal],
    parallel: bool,
) -> IdMap<[u64; 2]> {
    let run_worker = |next: &std::sync::atomic::AtomicUsize| -> IdMap<[u64; 2]> {
        use std::sync::atomic::Ordering;
        let mut acc = IdMap::<[u64; 2]>::default();
        let mut key_probe = None;
        loop {
            let i = next.fetch_add(1, Ordering::Relaxed);
            let Some(&item) = work.get(i) else { break };
            if let Some(int) = interrupt {
                int.check();
            }
            let add_l = u64::from(item.mask & 1);
            let add_r = u64::from((item.mask >> 1) & 1);
            Self::for_each_val_entity(snap, interrupt, p_val, item.val, |entity| {
                Self::for_each_entity_key(snap, key_perm, &mut key_probe, p_key, entity, |k| {
                    let slot = acc.entry(k).or_insert([0, 0]);
                    slot[0] += add_l;
                    slot[1] += add_r;
                });
            });
        }
        acc
    };

    let next = std::sync::atomic::AtomicUsize::new(0);
    if parallel {
        let n_workers = rayon::current_num_threads().max(1).min(work.len());
        (0..n_workers)
            .into_par_iter()
            .map(|_| run_worker(&next))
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
        run_worker(&next)
    }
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

    let (p_key, key_is_object, p_val, entity_col, val_col) = Self::match_two_pattern_bgp(&pats, key_col)?;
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
        early,
        agg_cols,
        out_cols,
        having,
    })
}

/// Resolves the exact matching distinct object IDs of `p_val` for both sides.
///
/// 1. With an object tag mask, take the disjoint value spans and recheck only unproved bounds.
/// 2. Otherwise, when both sides constrain `val_col` with canonical `xsd:date` or `xsd:dateTime` bounds and the
///    store supports `literal_text_bound`, narrows directly to each side's ID interval (with no selectivity cap)
///    after verifying once (cached in `object_memo`) that stored literals of that datatype are canonical.
/// 3. General fallback: when `p_val` has at most `SMALL_DOMAIN_LIMIT` distinct objects, enumerates them once and
///    evaluates each side's `early` filter directly (works for any datatype, filter, or snapshot).
fn resolve_side_values(
    &self,
    p_val: TermId,
    left: &SideSpec<'_>,
    right: &SideSpec<'_>,
) -> Option<(Vec<TermId>, Vec<TermId>)> {
    if let (Some(lv), Some(rv)) = (
        self.try_bounded_values(p_val, left),
        self.try_bounded_values(p_val, right),
    ) {
        return Some((lv, rv));
    }

    let mut all_objects = Vec::new();
    if !self.collect_objects_in_range(p_val, TermId(1), None, SMALL_DOMAIN_LIMIT, &mut all_objects) {
        return None;
    }
    let left_vals = self.filter_exact_values(&all_objects, left.val_col, &left.early);
    let right_vals = self.filter_exact_values(&all_objects, right.val_col, &right.early);
    Some((left_vals, right_vals))
}

fn extract_text_bounds(&self, val_col: usize, early: &[(&Expression, Vec<usize>)]) -> Option<Vec<TextBound>> {
    let mut bounds = Vec::new();
    for (expr, _) in early {
        let (is_lower, strict_bound, v, l) = match expr {
            Expression::Greater(a, b)
            | Expression::GreaterOrEqual(a, b)
            | Expression::Less(a, b)
            | Expression::LessOrEqual(a, b) => {
                let (var_left, v, l) = match (a.as_ref(), b.as_ref()) {
                    (Expression::Variable(v), Expression::Literal(l)) => (true, v, l),
                    (Expression::Literal(l), Expression::Variable(v)) => (false, v, l),
                    _ => continue,
                };
                let (greater, or_equal) = match expr {
                    Expression::Greater(..) => (true, false),
                    Expression::GreaterOrEqual(..) => (true, true),
                    Expression::Less(..) => (false, false),
                    _ => (false, true),
                };
                let is_lower = greater == var_left;
                let strict_bound = if is_lower { !or_equal } else { or_equal };
                (is_lower, strict_bound, v, l)
            }
            _ => continue,
        };
        if self.vars.get(v.as_str()).copied() != Some(val_col) {
            continue;
        }
        let kind = Self::ordered_classify(l)?;
        bounds.push(TextBound {
            is_lower,
            strict_bound,
            kind,
            text: Term::from(l.clone()).to_string(),
        });
    }
    if bounds.is_empty() {
        return None;
    }
    let kind = bounds[0].kind;
    if bounds.iter().any(|b| b.kind != kind) {
        return None;
    }
    Some(bounds)
}

fn try_bounded_values(&self, p_val: TermId, side: &SideSpec<'_>) -> Option<Vec<TermId>> {
    if let Some(values) = self.ranges.inline_filtered_values(
        &self.vars, p_val, side.val_col, &side.early, || self.check(), |expr, row| self.ebv(expr, row),
    ) {
        return Some(values);
    }
    let bounds = self.extract_text_bounds(side.val_col, &side.early)?;
    let kind = bounds[0].kind;
    let (mut lo, mut hi) = (FIRST_LITERAL, END_LITERAL);
    for b in &bounds {
        let id = self
            .snap
            .literal_text_bound(&b.text, b.strict_bound)
            .unwrap_or_else(|e| storage_failure(e))?;
        if b.is_lower {
            lo = lo.max(id);
        } else {
            hi = hi.min(id);
        }
    }
    let cached_ids = self.verify_canonical_literals(p_val, kind)?;
    let mut candidates = Vec::new();
    if lo < hi {
        if !cached_ids.is_empty() {
            let a = cached_ids.partition_point(|&x| x < lo);
            let b = cached_ids.partition_point(|&x| x < hi);
            candidates.extend_from_slice(&cached_ids[a..b]);
        } else {
            self.collect_objects_in_range(p_val, lo, Some(hi), usize::MAX, &mut candidates);
        }
    }
    self.collect_objects_in_range(p_val, FIRST_UNORDERED, None, usize::MAX, &mut candidates);
    Some(self.filter_exact_values(&candidates, side.val_col, &side.early))
}

/// Verifies once per `(p_val, kind)` (cached in `Snapshot::object_memo`) that every stored-literal object of
/// `p_val` with `kind.datatype()` matches `kind`'s fixed-width canonical form.
/// Returns `Some(ids)` when verified (`ids` holds all stored-literal objects when `<= SMALL_DOMAIN_LIMIT`, or is
/// empty as a compact marker when larger).
fn verify_canonical_literals(&self, p_val: TermId, kind: OrderedKind) -> Option<Arc<[TermId]>> {
    let key = (p_val, Self::ordered_memo_key(kind));
    let memo = self.snap.object_memo();
    if let Some(cached) = memo.and_then(|m| m.0.lock().ok()?.get(&key).cloned()) {
        return cached;
    }
    let mut ids = Vec::new();
    let mut ok = self.collect_objects_in_range(p_val, FIRST_LITERAL, Some(END_LITERAL), CANONICAL_CHECK_LIMIT, &mut ids);
    if ok {
        let dt = Self::ordered_datatype(kind);
        self.snap
            .with_terms(&ids, &mut |_, t| {
                if let TermRef::Literal(l) = t
                    && l.datatype().as_str() == dt
                    && !Self::ordered_matches(kind, l.value())
                {
                    ok = false;
                }
            })
            .unwrap_or_else(|e| storage_failure(e));
    }
    let result = ok.then(|| {
        if ids.len() <= SMALL_DOMAIN_LIMIT {
            Arc::<[TermId]>::from(ids)
        } else {
            Arc::<[TermId]>::from(Vec::new())
        }
    });
    if let Some(m) = memo
        && let Ok(mut guard) = m.0.lock()
    {
        guard.insert(key, result.clone());
    }
    result
}

/// Appends distinct objects of `p` in `[from, to)` (`to = None`: unbounded above), ascending.
/// Returns `false` if more than `limit` distinct objects exist in the range.
fn collect_objects_in_range(
    &self,
    p: TermId,
    from: TermId,
    to: Option<TermId>,
    limit: usize,
    out: &mut Vec<TermId>,
) -> bool {
    let start = out.len();
    let mut probe = self.snap.probe(Perm::Pos);
    let mut x = from;
    while let Some(o) = probe
        .seek(&[p], x)
        .unwrap_or_else(|e| storage_failure(e))
    {
        if to.is_some_and(|t| o >= t) {
            break;
        }
        if out.len() - start == limit {
            return false;
        }
        out.push(o);
        if o.0 == u64::MAX {
            break;
        }
        x = TermId(o.0 + 1);
    }
    true
}

/// Returns `(estimated_total_rows, max_side_rows_upper_bound)` for parallelization and dense-tile overflow safety.
fn estimate_side_rows(&self, p_val: TermId, work: &[WorkVal], left_len: usize, right_len: usize) -> (u64, u64) {
    let mut probe = self.snap.probe(Perm::Pos);
    if left_len + right_len <= 4096 {
        let (mut l, mut r) = (0u64, 0u64);
        for &item in work {
            let c = probe
                .count(&[p_val, item.val])
                .unwrap_or_else(|e| storage_failure(e));
            if item.mask & 1 != 0 {
                l += c;
            }
            if item.mask & 2 != 0 {
                r += c;
            }
        }
        return (l.saturating_add(r), l.max(r));
    }
    let p_val_total = probe
        .count(&[p_val])
        .unwrap_or_else(|e| storage_failure(e));
    const SAMPLES: usize = 64;
    let step = (work.len() / SAMPLES).max(1);
    let (mut l_sum, mut l_n, mut r_sum, mut r_n) = (0u64, 0u64, 0u64, 0u64);
    for &item in work.iter().step_by(step).take(SAMPLES) {
        let c = probe
            .count(&[p_val, item.val])
            .unwrap_or_else(|e| storage_failure(e));
        if item.mask & 1 != 0 {
            l_sum += c;
            l_n += 1;
        }
        if item.mask & 2 != 0 {
            r_sum += c;
            r_n += 1;
        }
    }
    let scale = |sum: u64, sampled: u64, len: usize| -> u64 {
        sum.saturating_mul(len as u64)
            .checked_div(sampled)
            .unwrap_or(0)
            .max(len as u64)
            .min(p_val_total)
    };
    let l = scale(l_sum, l_n, left_len);
    let r = scale(r_sum, r_n, right_len);
    (l.saturating_add(r), p_val_total)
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

/// Checks via O(1) slice bounds (when `matching_tail` / `matching_rows` is available) or O(log MAX_TILE_SPAN) seeks
/// whether all keys of `p_key` share one tag and fit in a cache-friendly direct-indexed `[u32; 2]` tile within the
/// working-memory budget.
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
    let (min_key, len) = if let Some(tails) = self.snap.matching_tail(domain_perm, &[p_key]) {
        let min_key = tails.first()?[0];
        let max_key = tails.last()?[0];
        if id_tag::of(max_key) != id_tag::of(min_key) {
            return None;
        }
        let span = max_key.0.checked_sub(min_key.0)?.checked_add(1)?;
        if span > MAX_TILE_SPAN {
            return None;
        }
        (min_key, span as usize)
    } else if let Some(rows) = self.snap.matching_rows(domain_perm, &[p_key]) {
        let min_key = rows.first()?[1];
        let max_key = rows.last()?[1];
        if id_tag::of(max_key) != id_tag::of(min_key) {
            return None;
        }
        let span = max_key.0.checked_sub(min_key.0)?.checked_add(1)?;
        if span > MAX_TILE_SPAN {
            return None;
        }
        (min_key, span as usize)
    } else {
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
        (min_key, lo)
    };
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

fn finalize_pairs(
    &self,
    pairs: impl Iterator<Item = (TermId, u64, u64)>,
    left: &SideSpec<'_>,
    right: &SideSpec<'_>,
    rank: Option<&Ranking<'_>>,
) -> Vec<Row> {
    let left_having = left.having.filter(|e| !self.is_positive_count_check(e, &left.agg_cols));
    let right_having = right.having.filter(|e| !self.is_positive_count_check(e, &right.agg_cols));
    let mut int_cache: std::collections::HashMap<u64, TermId> = std::collections::HashMap::new();
    let mut intern_count = |n: u64| -> TermId {
        *int_cache.entry(n).or_insert_with(|| {
            self.intern(&Literal::new_typed_literal(n.to_string(), xsd::INTEGER).into())
        })
    };

    if let Some(rank) = rank {
        let mut row = self.empty_row();
        let left_test = self.residual_test(left_having, left);
        let mut right_test = self.residual_test(right_having, right);
        // Both sides see the same bound key. Pure tests reading only that
        // key need one EBV decision even if they occur on both sides.
        if let Some(test) = left_test
            && right_test == Some(test)
            && crate::expr_vars(test).iter().all(|v| self.vars.get(v) == Some(&left.key_col))
        {
            right_test = None;
        }
        let (key_left, mut keep_left) = self.group_test(left_test, left);
        let (key_right, mut keep_right) = self.group_test(right_test, right);
        let keep = |key, l, r| keep_left(key, l) && keep_right(key, r);
        let having = if key_left || key_right { Having::PerGroup(keep) } else { Having::PerPair(keep) };
        let winners = phase::sort(|| rank.select(
            self.snap, pairs,
            |expr, l, r| {
                let (l, r) = (intern_count(l), intern_count(r));
                for &i in &left.out_cols { row[i] = l; }
                for &i in &right.out_cols { row[i] = r; }
                self.value(expr, &row).map_or(UNBOUND, |v| self.intern(&v))
            },
            |id| self.resolve(id),
            || self.check(),
            having,
        ));
        return winners.into_iter().map(|(key, l, r, col, value)| {
            let mut out = self.empty_row();
            out[left.key_col] = key;
            out[col] = value;
            for &i in &left.out_cols { out[i] = intern_count(l); }
            for &i in &right.out_cols { out[i] = intern_count(r); }
            out
        }).collect();
    }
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

/// Both counts are positive on the intersection. Remove a proven true
/// conjunct without touching the other expression, including its errors.
fn residual_test<'b>(&self, expr: Option<&'b Expression>, side: &SideSpec<'_>) -> Option<&'b Expression> {
    let mut test = expr?;
    let positive = |e| self.is_positive_count_check(e, &side.agg_cols);
    while let Expression::And(a, b) = test {
        if positive(a) { test = b; }
        else if positive(b) { test = a; }
        else { break }
    }
    (!positive(test)).then_some(test)
}

/// Every key here came from a matching edge. BOUND(key) is constant,
/// but reading its value requires a separate decision for each group.
/// The two sides use separate rows, as in independent subqueries.
fn group_test<'b>(
    &'b self,
    expr: Option<&'b Expression>,
    side: &'b SideSpec<'_>,
) -> (bool, impl FnMut(TermId, u64) -> bool + 'b) {
    fn reads_value(e: &Expression, key: usize, vars: &std::collections::HashMap<String, usize>) -> bool {
        match e {
            Expression::Variable(v) => vars.get(v.as_str()) == Some(&key),
            Expression::Bound(_) => false,
            _ => e.children().any(|c| reads_value(c, key, vars)),
        }
    }
    let keyed = expr.is_some_and(|e| reads_value(e, side.key_col, &self.vars));
    let lexical = expr.and_then(|e| self.lexical_test(e));
    let counted = expr.is_some_and(|e| crate::expr_vars(e).iter()
        .any(|v| self.vars.get(v).is_some_and(|col| side.agg_cols.contains(col))));
    let mut memo = crate::id_hash::FastMap::default();
    let mut row = expr.map(|_| self.empty_row());
    (keyed, move |key, n| {
        let (Some(expr), Some(row)) = (expr, row.as_mut()) else { return true };
        row[side.key_col] = key;
        if !counted { return lexical.as_ref().map_or_else(|| self.ebv(expr, row), |accepts| accepts(row)) }
        // A key-dependent EBV cannot be cached by count. Its literal ID can.
        let cached = memo.get(&n).copied();
        let id = match cached {
            Some((_, result)) if !keyed => return result,
            Some((id, _)) => id,
            None => self.intern(&Literal::new_typed_literal(n.to_string(), xsd::INTEGER).into()),
        };
        for &i in &side.agg_cols { row[i] = id; }
        let result = self.ebv(expr, row);
        if cached.is_none() && memo.len() < 4096 { memo.insert(n, (id, result)); }
        result
    })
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

    #[test]
    fn range_proof_rejects_midnight_aliases_on_either_side() {
        for (suffix, kind) in [("", OrderedKind::DateTimeNoTz), ("Z", OrderedKind::DateTimeUtc)] {
            let next = format!("2026-05-01T00:00:00{suffix}");
            let end = format!("2026-04-30T24:00:00{suffix}");
            assert!(Ctx::<OrderedSnap>::ordered_matches(kind, &next));
            assert!(!Ctx::<OrderedSnap>::ordered_matches(kind, &end));
            let bound = Literal::new_typed_literal(end, xsd::DATE_TIME);
            assert!(Ctx::<OrderedSnap>::ordered_classify(&bound).is_none());
        }
    }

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

    fn datetime(s: &str) -> Term {
        Term::Literal(Literal::new_typed_literal(s, xsd::DATE_TIME))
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

    #[test]
    fn bsbm_bi_q3_datetime_shared_count_join_dense_and_sparse_match_general() {
        let p_review_for = iri("http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/reviewFor");
        let p_date = iri("http://purl.org/dc/elements/1.1/date");
        let mut triples = Vec::new();
        let mut rid = 0usize;

        // 6 months (Jan..Jun 2026) so each 2-month slice is ~33% (> 15% range_pushdown MAX_FRACTION!).
        for month in 1..=6u32 {
            for day in 1..=10u32 {
                let d = datetime(&format!("2026-{month:02}-{day:02}T00:00:00"));
                for p in 0..30usize {
                    let include = match p {
                        0..=14 => true,
                        15..=19 => month == 4 || month == 5,
                        20..=24 => month == 2 || month == 3,
                        _ => month == 1 || month == 6,
                    };
                    if !include {
                        continue;
                    }
                    // Include repeated small pairs and counts right at
                    // the boundary (15 and 16) of the direct lookup.
                    let reps = match p {
                        0 | 1 => usize::from(day == 1),
                        2 => usize::from(day <= 7 + month % 2),
                        3 => usize::from(day <= 8),
                        _ => 1 + ((p + month as usize) % 3),
                    };
                    for _ in 0..reps {
                        let rev = iri(&format!(
                            "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/instances/dataFromRatingSite1/Review{rid}"
                        ));
                        rid += 1;
                        let prod = iri(&format!(
                            "http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/instances/dataFromProducer1/Product{p:03}"
                        ));
                        triples.push((rev.clone(), p_review_for.clone(), prod));
                        triples.push((rev, p_date.clone(), d.clone()));
                    }
                }
            }
        }

        let snap_dense = OrderedSnap::build(&triples, 1);
        let snap_sparse = OrderedSnap::build(&triples, 100_000);

        let query = r#"
            PREFIX bsbm: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/>
            PREFIX dc: <http://purl.org/dc/elements/1.1/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?product (xsd:float(?monthCount)/?monthBeforeCount AS ?ratio) WHERE {
                { SELECT ?product (COUNT(?review) AS ?monthCount) WHERE {
                    ?review bsbm:reviewFor ?product .
                    ?review dc:date ?date .
                    FILTER(?date >= "2026-04-01T00:00:00"^^xsd:dateTime && ?date < "2026-06-01T00:00:00"^^xsd:dateTime)
                } GROUP BY ?product }
                { SELECT ?product (COUNT(?review) AS ?monthBeforeCount) WHERE {
                    ?review bsbm:reviewFor ?product .
                    ?review dc:date ?date .
                    FILTER(?date >= "2026-02-01T00:00:00"^^xsd:dateTime && ?date < "2026-04-01T00:00:00"^^xsd:dateTime)
                } GROUP BY ?product HAVING (COUNT(?review) > 0) }
            } ORDER BY DESC(xsd:float(?monthCount)/?monthBeforeCount) ?product LIMIT 10
        "#;

        let general = Options { general_group: true, ..Options::default() };
        let fast = Options::default();

        let ordered = |out| match out {
            QueryResult::Solutions { vars, rows } => (vars, rows),
            _ => panic!("expected solutions"),
        };
        let ratio = "xsd:float(?monthCount)/?monthBeforeCount";
        let both = query.replace("GROUP BY ?product }", "GROUP BY ?product HAVING (COUNT(?review) > 0) }");
        for (q, ranked) in [
            (query.to_owned(), true),
            (query.replace("DESC(", "ASC(").replace("LIMIT 10", "OFFSET 3 LIMIT 7"), true),
            (query.replace(ratio, "(?monthCount * ?monthBeforeCount)"), true),
            (query.replace(ratio, "(?monthCount / (?monthCount - ?monthCount))"), true),
            (query.replace(ratio, "(1.75 - ?monthBeforeCount)"), true),
            (query.replace(" ?product LIMIT 10", " DESC(?product) LIMIT 10"), true),
            (query.replace(" > 0)", " > 2)"), true),
            (query.replace(" > 0)", " > 999999)"), true),
            (query.replace(" > 0)", " > 1 && COUNT(?review) < 5)"), true),
            (query.replace(" > 0)", " / 0 > 1)"), true),
            (query.replace(" > 0)", " > 1 && BOUND(?product))"), true),
            (query.replace(" > 0)", " > 1 && !BOUND(?product))"), true),
            // Neighboring products share counts. A rejected key must never
            // poison the next group's score, in either subquery or order.
            (both.replace(" > 0)", r#" > 0 && STRENDS(STR(?product), "1"))"#), true),
            (both.replace(" > 0)", r#" > 0 && IF(STRENDS(STR(?product), "1"), 1/0, true))"#), true),
            (both.replacen(" > 0)", r#" > 0 && STRENDS(STR(?product), "1"))"#, 1)
                .replace(" > 0)", r#" > 0 && !STRENDS(STR(?product), "1"))"#), true),
            (both.replace(" > 0)", r#" > 2 && STRENDS(STR(?product), "1"))"#), true),
            (query.replace(" > 0)", r#" > 2 && STRENDS(STR(?product), "1"))"#), true),
            (query.replace(" > 0)", r#" > 0 && STRENDS(STR(?product), "1") && COUNT(?review) > 2)"#), true),
            (query.replace("COUNT(?review) > 0)", r#"STRENDS(STR(?product), "1") && COUNT(?review) > 0)"#), true),
            (query.replace(" > 0)", r#" > 0 && STRENDS(STR(?product), "1"))"#), true),
            (query.replacen(" > 0)", r#" > 0 && !STRENDS(STR(?product), "1"))"#, 1), true),
            (query.replace(" > 0)", r#" > 0 && IF(STRENDS(STR(?product), "1"), 1/0, true))"#), true),
            (format!("{}ORDER BY ?product LIMIT 7", query.split_once("ORDER BY").unwrap().0
                .replace(" > 0)", r#" > 0 && STRENDS(STR(?product), "1"))"#)), true),
            (query.replace(&format!("DESC({ratio})"), "DESC(?ratio)"), true),
            (format!("{}ORDER BY ?product OFFSET 3 LIMIT 7", query.split_once("ORDER BY").unwrap().0), true),
            (format!("{}ORDER BY DESC(?product) LIMIT 10", query.split_once("ORDER BY").unwrap().0), true),
            (format!("{}ORDER BY ?monthCount ?product LIMIT 10", query.split_once("ORDER BY").unwrap().0), false),
            (query.replace(" ?product LIMIT 10", " ?monthBeforeCount ?product LIMIT 10"), false),
            (query.replace("LIMIT 10", "LIMIT 513"), false),
        ] {
            for snap in [&snap_sparse, &snap_dense] {
                let expected = ordered(query_with(snap, &q, &general).unwrap());
                let (result, trace) = plan_trace::capture(|| query_with(snap, &q, &fast).unwrap());
                assert_eq!(trace.iter().any(|l| l.contains("-ranked ")), ranked, "{trace:?} for {q}");
                assert_eq!(ordered(result), expected, "ORDER BY mismatch for {q}");
            }
        }

        let expected = sorted_solutions(query_with(&snap_dense, query, &general).unwrap());
        assert_eq!(expected.len(), 10, "expected LIMIT 10 results");

        let (dense_res, dense_trace) = plan_trace::capture(|| query_with(&snap_dense, query, &fast).unwrap());
        assert!(
            dense_trace.iter().any(|l| l.contains("strategy=shared-count-join-dense")),
            "expected dense shared-count-join strategy, got {dense_trace:?}"
        );
        assert_eq!(sorted_solutions(dense_res), expected, "dense mismatch");

        let (sparse_res, sparse_trace) = plan_trace::capture(|| query_with(&snap_sparse, query, &fast).unwrap());
        assert!(
            sparse_trace.iter().any(|l| l.contains("strategy=shared-count-join-sparse")),
            "expected sparse shared-count-join strategy, got {sparse_trace:?}"
        );
        assert_eq!(sorted_solutions(sparse_res), expected, "sparse mismatch");
    }

    /// Wrapper over `OrderedSnap` that exposes `matching_rows` (testing the zero-copy slice fast paths in
    /// `execute_dense`, `execute_sparse`, and `detect_dense_tile`).
    struct RowsSnap(OrderedSnap);

    impl Dictionary for RowsSnap {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> { self.0.lookup(term) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.0.resolve(id) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            self.0.with_term(id, f)
        }
        fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> {
            self.0.literal_text_bound(text, strict)
        }
    }

    impl Snapshot for RowsSnap {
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
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            self.0.seek(perm, prefix, target)
        }
        fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> {
            let rows = self.0.rows(perm);
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            Some(&rows[lo..hi])
        }
    }

    #[test]
    fn bsbm_bi_q3_rows_fast_path_and_80k_product_dense_tile() {
        // 1. Verify zero-copy `matching_rows` fast path matches general execution on BSBM BI Q3.
        let p_review_for = iri("http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/reviewFor");
        let p_date = iri("http://purl.org/dc/elements/1.1/date");
        let mut triples = Vec::new();
        for m in [2u32, 3, 4, 5] {
            let d = datetime(&format!("2026-{m:02}-15T12:30:00"));
            for p in 0..20usize {
                let rev = iri(&format!("http://ex.org/rev/{m}/{p}"));
                let prod = iri(&format!("http://ex.org/prod/{p:03}"));
                triples.push((rev.clone(), p_review_for.clone(), prod));
                triples.push((rev, p_date.clone(), d.clone()));
            }
        }
        let snap = RowsSnap(OrderedSnap::build(&triples, 1));
        let query = r#"
            PREFIX bsbm: <http://www4.wiwiss.fu-berlin.de/bizer/bsbm/v01/vocabulary/>
            PREFIX dc: <http://purl.org/dc/elements/1.1/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?product (xsd:float(?monthCount)/?monthBeforeCount AS ?ratio) WHERE {
                { SELECT ?product (COUNT(?review) AS ?monthCount) WHERE {
                    ?review bsbm:reviewFor ?product .
                    ?review dc:date ?date .
                    FILTER(?date >= "2026-04-01T00:00:00"^^xsd:dateTime && ?date < "2026-06-01T00:00:00"^^xsd:dateTime)
                } GROUP BY ?product }
                { SELECT ?product (COUNT(?review) AS ?monthBeforeCount) WHERE {
                    ?review bsbm:reviewFor ?product .
                    ?review dc:date ?date .
                    FILTER(?date >= "2026-02-01T00:00:00"^^xsd:dateTime && ?date < "2026-04-01T00:00:00"^^xsd:dateTime)
                } GROUP BY ?product HAVING (COUNT(?review) > 0) }
            } ORDER BY DESC(xsd:float(?monthCount)/?monthBeforeCount) ?product LIMIT 10
        "#;
        let expected = sorted_solutions(
            query_with(&snap, query, &Options { general_group: true, ..Options::default() }).unwrap(),
        );
        let (res, trace) = plan_trace::capture(|| query_with(&snap, query, &Options::default()).unwrap());
        assert!(
            trace.iter().any(|l| l.contains("strategy=shared-count-join-dense")),
            "expected dense strategy on matching_rows snap, got {trace:?}"
        );
        assert_eq!(sorted_solutions(res), expected);

        // 2. Verify `detect_dense_tile` selects a 640 KB `[u32; 2]` tile for an 80,000-ID product span
        //    end-to-end through `query_with` (on both `scan`+`probe` and `matching_rows` paths).
        let mut wide_triples = Vec::new();
        let d_left = datetime("2026-04-15T00:00:00");
        let d_right = datetime("2026-02-15T00:00:00");
        // 20,000 total review triples (10,000 per side) across 20 products whose IDs span 80,000 ->
        // `len = 80_000 <= total_rows * 4 (80_000)` -> 640 KB `[u32; 2]` dense tile.
        for side in 0..2usize {
            let d = if side == 0 { &d_left } else { &d_right };
            for i in 0..10_000usize {
                let p = i % 20;
                let rev = iri(&format!("http://ex.org/rev/{side}/{i:05}"));
                let prod = iri(&format!("http://ex.org/prod/{p:02}"));
                wide_triples.push((rev.clone(), p_review_for.clone(), prod));
                wide_triples.push((rev, p_date.clone(), d.clone()));
            }
        }
        // Build an OrderedSnap where `prod/00..prod/19` span exactly 80,000 IDs while reviews stay compact.
        let mut base_snap = OrderedSnap::build(&wide_triples, 1);
        let prod_last = iri("http://ex.org/prod/19");
        let prod_first = iri("http://ex.org/prod/00");
        let min_prod_id = base_snap.by_term[&prod_first];
        let old_last_id = base_snap.by_term[&prod_last];
        let new_last_id = TermId(min_prod_id.0 + 79_999);
        base_snap.by_term.insert(prod_last.clone(), new_last_id);
        base_snap.by_id.remove(&old_last_id);
        base_snap.by_id.insert(new_last_id, prod_last);
        for (_, rows) in &mut base_snap.by_perm {
            for r in rows.iter_mut() {
                for c in r.iter_mut() {
                    if *c == old_last_id {
                        *c = new_last_id;
                    }
                }
            }
            rows.sort_unstable();
        }
        let expected_wide = sorted_solutions(
            query_with(&base_snap, query, &Options { general_group: true, ..Options::default() }).unwrap(),
        );
        let (wide_seek_res, wide_seek_trace) =
            plan_trace::capture(|| query_with(&base_snap, query, &Options::default()).unwrap());
        assert!(
            wide_seek_trace.iter().any(|l| l.contains("strategy=shared-count-join-dense")),
            "80k product span (seek path) should use dense 640 KB tile, got {wide_seek_trace:?}"
        );
        assert_eq!(sorted_solutions(wide_seek_res), expected_wide);

        let wide_rows_snap = RowsSnap(base_snap);
        let (wide_rows_res, wide_rows_trace) =
            plan_trace::capture(|| query_with(&wide_rows_snap, query, &Options::default()).unwrap());
        assert!(
            wide_rows_trace.iter().any(|l| l.contains("strategy=shared-count-join-dense")),
            "80k product span (matching_rows path) should use dense 640 KB tile, got {wide_rows_trace:?}"
        );
        assert_eq!(sorted_solutions(wide_rows_res), expected_wide);
    }
}
