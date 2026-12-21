//! Hash aggregation over term IDs (GROUP BY with COUNT / SUM / AVG / MIN / MAX / SAMPLE on variables and pure
//! single-variable expressions).
//!
//! The general evaluator groups by copying every member row and then evaluates each aggregate by resolving every
//! value to an owned `Term` and folding with term arithmetic. Here groups are keyed by ID slices, each aggregate keeps a
//! small running state, and each distinct ID is decoded or evaluated at most once per query (numbers, terms and
//! pure single-variable expression results are memoized).
//! Semantics are those of `Ctx::aggregate`, operation for operation: same numeric typing and overflow-as-error for
//! SUM/AVG, same tie rules for MIN (first) and MAX (last) under `order_cmp`, same UNBOUND/error propagation and
//! DISTINCT rules. Anything else (multi-variable or impure expressions, GROUP_CONCAT, custom aggregates) uses the
//! general path.
mod anti_join;
mod columns;
mod count;
mod factorized;
mod flat;
mod general;
mod shared;
mod spilled;
pub(crate) use count::WeightedFactor;
use super::{expr, phase, storage_failure, Ctx, Row, UNBOUND};
use crate::id_hash::{FastMap, FastSet, IdMap};
use crate::model::TermId;
use crate::sparql::{AggregateExpression, AggregateFunction, Expression, GraphPattern};
use crate::storage::Snapshot;
use expr::Num;
use rayon::prelude::*;
use std::borrow::Cow;
use std::cmp::Ordering;
use std::collections::hash_map::Entry;
use triplelight_rdf::{Literal, Term, Variable};

/// All grouped operators consume a prefix in index order, including nested
/// probes through a bridge. The backend chooses slice, cursor or seek.
fn visit(probe: &mut dyn crate::storage::Probe, prefix: &[TermId; 2], mut f: impl FnMut(TermId)) {
    probe.visit(prefix, &mut f).unwrap_or_else(|e| storage_failure(e))
}

/// Minimum input row count to switch single-key and multi-key `COUNT` aggregation to parallel morsels.
const PARALLEL_COUNT_THRESHOLD: usize = 32_768;
/// Number of rows per parallel aggregation morsel.
const COUNT_MORSEL_ROWS: usize = 8_192;
/// Estimated memory per group for single-key `COUNT` (matches one key + one aggregate state).
const COUNT_BYTES_PER_GROUP: u64 = 64 + 8 + 32;

#[derive(Clone, Copy)]
pub(super) enum Kind { CountAll { distinct: bool }, Count, Sum, Avg, Min, Max, Sample }

#[derive(Clone, Copy)]
pub(super) enum Arg<'e> {
    Var,
    Expr(&'e Expression),
}

pub(super) struct Spec<'e> { pub(super) kind: Kind, pub(super) col: usize, distinct: bool, out: usize, arg: Arg<'e> }

enum State<'r> {
    // Both flat and materialized input outlive the group fold. A visible
    // solution borrows that row directly, including on a duplicate hit.
    CountAll(SolutionCount<'r>),
    Count(u64),
    /// Running sum; `None` once a SPARQL error occurred (non-numeric value or integer overflow).
    Sum(Option<Num>, u64),
    Best(Option<TermId>),
    BestTerm(Option<Term>),
}

/// One state owns the cardinality of a bag or its distinct solution
/// mappings. A repeated single solution never needs a hash table.
enum SolutionCount<'r> {
    Rows(u64),
    Empty,
    One(Cow<'r, [TermId]>),
    Many(FastSet<Cow<'r, [TermId]>>),
}

impl<'r> SolutionCount<'r> {
    fn new(distinct: bool) -> Self {
        if distinct { Self::Empty } else { Self::Rows(0) }
    }

    fn observe(&mut self, row: &'r [TermId], hidden: &[usize]) {
        // SPARQL 1.1 §§18.3.1, 18.5.1.2. Blank-node witnesses add
        // multiplicity but never distinguish two solution mappings.
        // Borrow full rows unless we actually need to mask a binding.
        let key = || {
            let mut result = Cow::Borrowed(row);
            for &i in hidden {
                if row[i] != UNBOUND { result.to_mut()[i] = UNBOUND }
            }
            result
        };
        match self {
            Self::Rows(n) => *n += 1,
            Self::Empty => *self = Self::One(key()),
            Self::One(first) => {
                // Compare in place before allocating a second masked key.
                let same = if hidden.is_empty() {
                    first.as_ref() == row
                } else {
                    let mut from = 0;
                    hidden.iter().all(|&i| {
                        let equal = first[from..i] == row[from..i];
                        from = i + 1;
                        equal
                    }) && first[from..] == row[from..]
                };
                if !same {
                    let mut set = FastSet::default();
                    set.insert(std::mem::take(first));
                    set.insert(key());
                    *self = Self::Many(set);
                }
            }
            Self::Many(set) => { set.insert(key()); }
        }
    }

    fn count(&self) -> u64 {
        match self {
            Self::Rows(n) => *n,
            Self::Empty => 0,
            Self::One(_) => 1,
            Self::Many(set) => set.len() as u64,
        }
    }
}

/// Map grouping keys to encounter-order positions. The input outlives
/// this index, so any contiguous set of slots can borrow an exact key
/// directly from its first row, even if GROUP BY lists them out of order.
enum GroupIndex<'r> {
    Empty,
    Single(usize, IdMap<usize>, Option<(TermId, usize)>),
    Run(std::ops::Range<usize>, FastMap<&'r [TermId], usize>),
    Pair([usize; 2], FastMap<[TermId; 2], usize>),
    Sparse(Vec<usize>, FastMap<Vec<TermId>, usize>, Vec<TermId>),
}

impl<'r> GroupIndex<'r> {
    fn new(columns: &[usize]) -> Self {
        let mut slots = columns.to_vec();
        slots.sort_unstable();
        slots.dedup();
        match slots.as_slice() {
            [] => Self::Empty,
            [col] => Self::Single(*col, IdMap::default(), None),
            [a, .., b] if b - a + 1 == slots.len() => Self::Run(*a..b + 1, FastMap::default()),
            // A sparse pair fits inline without allocating a key vector.
            [a, b] => Self::Pair([*a, *b], FastMap::default()),
            _ => Self::Sparse(slots, FastMap::default(), Vec::with_capacity(columns.len())),
        }
    }

    /// Return the existing group position, or assign the next one.
    fn position(&mut self, row: &'r [TermId], next: usize) -> usize {
        match self {
            Self::Empty => 0,
            Self::Single(col, map, last) => {
                let key = row[*col];
                if let Some((prev, group)) = *last && prev == key { return group }
                let group = *map.entry(key).or_insert(next);
                *last = Some((key, group));
                group
            }
            Self::Run(range, map) => *map.entry(&row[range.clone()]).or_insert(next),
            Self::Pair([a, b], map) => *map.entry([row[*a], row[*b]]).or_insert(next),
            Self::Sparse(columns, map, key) => {
                key.clear();
                key.extend(columns.iter().map(|&i| row[i]));
                if let Some(&group) = map.get(key.as_slice()) { return group }
                map.insert(key.clone(), next);
                next
            }
        }
    }
}

enum Seen {
    None,
    Ids(FastSet<TermId>),
    Terms(FastSet<Term>),
}

enum ExprMemo {
    None,
    /// Non-DISTINCT COUNT(expr): whether `expr` evaluated without error.
    Defined(IdMap<bool>),
    /// Non-DISTINCT SUM(expr) / AVG(expr): evaluated numeric value (`None` on error or non-numeric).
    Nums(IdMap<Option<Num>>),
    /// MIN/MAX/SAMPLE(expr) or DISTINCT agg(expr): evaluated RDF term (`None` on error).
    Terms(IdMap<Option<Term>>),
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn hidden_solution_slots(&self) -> Vec<usize> {
        // Compare contiguous visible ranges between successive hidden slots.
        let mut slots: Vec<_> = self.vars.iter()
            .filter_map(|(name, &i)| crate::sparql::is_internal_variable(name).then_some(i)).collect();
        slots.sort_unstable();
        slots.dedup();
        slots
    }

    pub(crate) fn eval_group(&self, inner: &GraphPattern, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], input: Vec<Row>) -> Vec<Row> {
        if self.count_pushdown && let Some(rows) = phase::count(|| self.try_count_group(inner, keys, aggs, &input)) { return rows; }
        let input = match self.try_flat_count_group(inner, keys, aggs, input) { Ok(rows) => return rows, Err(input) => input };
        if let Some(rows) = phase::group(|| self.try_anti_join_group(inner, keys, aggs, &input)) { return rows; }
        let rows = self.eval(inner, input);
        phase::group(|| self.group_rows(keys, aggs, rows))
    }

    fn group_rows(&self, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], rows: Vec<Row>) -> Vec<Row> {
        let kidx: Vec<usize> = keys.iter().map(|v| self.var(v)).collect();
        // Over the budget, GROUP BY works one key partition at a time from disk (#111; `agg/spilled.rs`). The fast
        // paths borrow their input, so they try memory first; the general path decides up front.
        let forced = self.forced_spill(rows.len());
        if !self.general_group && !forced {
            match self.in_memory_or_spill(!kidx.is_empty(), || self.try_fast_group(&rows, &kidx, aggs)) {
                Some(Some(out)) => return out,
                Some(None) => {}
                None => return self.group_spilled(keys, aggs, &kidx, rows),
            }
        }
        if !kidx.is_empty() && self.should_spill_general(rows.len()) { return self.group_spilled(keys, aggs, &kidx, rows) }
        self.group_general(keys, aggs, &kidx, rows)
    }

    fn group_spilled(&self, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], kidx: &[usize], rows: Vec<Row>) -> Vec<Row> {
        let spilled = self.spill_for_group(kidx, rows.len(), rows.iter().map(Vec::as_slice));
        drop(rows);
        self.group_partitions(&spilled, kidx, |part| {
            if !self.general_group && let Some(out) = self.try_fast_group(&part, kidx, aggs) { return out }
            self.group_general(keys, aggs, kidx, part)
        })
    }

    fn group_general(&self, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], kidx: &[usize], rows: Vec<Row>) -> Vec<Row> {
        let mut groups: Vec<(Vec<TermId>, Vec<Row>)> = Vec::new();
        let mut pos: FastMap<Vec<TermId>, usize> = FastMap::default();
        // The groups hold every row again, plus a key and a table entry per group.
        let mut held = self.reserve(rows.len() as u64 * self.row_bytes());
        for (n, r) in rows.into_iter().enumerate() {
            if n.is_multiple_of(4096) { Self::resize(&mut held, (n as u64 + groups.len() as u64) * self.row_bytes() + groups.len() as u64 * 64) }
            if n.is_multiple_of(4096) { self.check() }
            let k: Vec<TermId> = kidx.iter().map(|&i| r[i]).collect();
            let g = *pos.entry(k.clone()).or_insert_with(|| { groups.push((k, Vec::new())); groups.len() - 1 });
            groups[g].1.push(r);
        }
        if groups.is_empty() && keys.is_empty() { groups.push((vec![], vec![])); }
        let parallel = self.try_parallel_expression_group(&groups, aggs);
        groups.into_iter().enumerate().map(|(group_index, (k, members))| {
            let mut out = self.empty_row();
            for (i, &ki) in kidx.iter().enumerate() { out[ki] = k[i]; }
            if let Some((col, values)) = &parallel {
                if let Some(value) = values[group_index] { out[*col] = self.intern(&value.term()); }
            } else {
                for (v, agg) in aggs {
                    if let Some(t) = self.aggregate(agg, &members) { out[self.var(v)] = self.intern(&t); }
                }
            }
            out
        }).collect()
    }

    /// Parallelize independent groups while retaining the serial numeric fold within each group.
    /// Evaluate single-variable expressions on the query thread, where the local term dictionary lives.
    fn try_parallel_expression_group(
        &self,
        groups: &[(Vec<TermId>, Vec<Row>)],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Option<(usize, Vec<Option<Num>>)> {
        let [(out, AggregateExpression::FunctionCall { name, expr, distinct: false })] = aggs else {
            return None;
        };
        if self.general_group || groups.len() < 2
            || !matches!(name, AggregateFunction::Sum | AggregateFunction::Avg)
            || super::impure(expr)
        {
            return None;
        }
        let variables = super::expr_vars(expr);
        let [var] = variables.as_slice() else { return None };
        let &col = self.vars.get(var)?;
        // Only large inputs amortize preparing a shared cache and dispatching workers.
        if groups.iter().map(|(_, members)| members.len()).sum::<usize>() < 16_384
            || rayon::current_num_threads() < 2
        {
            return None;
        }

        let mut values = FastMap::default();
        for row in groups.iter().flat_map(|(_, members)| members) {
            let id = row[col];
            if values.len() == super::MEMO_CAP && !values.contains_key(&id) {
                return None;
            }
            values.entry(id).or_insert_with(|| {
                self.value(expr, row).as_ref().and_then(expr::term_num)
            });
        }

        let avg = matches!(name, AggregateFunction::Avg);
        let results = groups.par_iter().map(|(_, members)| {
            let sum = members.iter().try_fold(Num::Int(0), |acc, row| {
                expr::num_add(acc, values[&row[col]]?)
            })?;
            if avg && !members.is_empty() {
                expr::num_div_count(sum, members.len() as i64)
            } else {
                Some(sum)
            }
        }).collect();
        Some((self.var(out), results))
    }

    /// GROUP BY one key with one or more identical COUNT(*) (`value_col` `None`) or COUNT(?v), over a flat buffer.
    /// Uses two-phase morsel-driven parallel aggregation when the input has at least `PARALLEL_COUNT_THRESHOLD` rows.
    fn count_one_key_flat(&self, flat: &[TermId], w: usize, key_col: usize, value_col: Option<usize>, out_cols: &[usize]) -> Vec<Row> {
        let row_count = flat.len() / w;
        if row_count >= PARALLEL_COUNT_THRESHOLD && rayon::current_num_threads() >= 2 {
            let interrupt = self.interrupt;
            let budget = self.budget;
            let partials: Vec<IdMap<u64>> = flat
                .par_chunks(w * COUNT_MORSEL_ROWS)
                .fold(
                    || (IdMap::<u64>::default(), budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)))),
                    |(mut local, mut held), morsel| {
                        for (i, row) in morsel.chunks_exact(w).enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt { intr.check(); }
                            let delta = u64::from(value_col.is_none_or(|col| row[col] != UNBOUND));
                            let entry = local.entry(row[key_col]);
                            let was_vacant = matches!(entry, Entry::Vacant(_));
                            *entry.or_insert(0) += delta;
                            if was_vacant && local.len().is_multiple_of(4096) {
                                Self::resize(&mut held, local.len() as u64 * COUNT_BYTES_PER_GROUP);
                            }
                        }
                        (local, held)
                    },
                )
                .map(|(local, _)| local)
                .collect();
            return self.merge_and_materialize_counts(partials, key_col, out_cols);
        }
        self.count_one_key(flat.chunks_exact(w), key_col, value_col, out_cols)
    }

    /// GROUP BY one key with one or more identical COUNT(*) or COUNT(?v), over materialized rows.
    /// Uses two-phase morsel-driven parallel aggregation when `rows.len() >= PARALLEL_COUNT_THRESHOLD`.
    fn count_one_key_rows(&self, rows: &[Row], key_col: usize, value_col: Option<usize>, out_cols: &[usize]) -> Vec<Row> {
        if rows.len() >= PARALLEL_COUNT_THRESHOLD && rayon::current_num_threads() >= 2 {
            let interrupt = self.interrupt;
            let budget = self.budget;
            let partials: Vec<IdMap<u64>> = rows
                .par_chunks(COUNT_MORSEL_ROWS)
                .fold(
                    || (IdMap::<u64>::default(), budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)))),
                    |(mut local, mut held), morsel| {
                        for (i, row) in morsel.iter().enumerate() {
                            if i.is_multiple_of(4096) && let Some(intr) = interrupt { intr.check(); }
                            let delta = u64::from(value_col.is_none_or(|col| row[col] != UNBOUND));
                            let entry = local.entry(row[key_col]);
                            let was_vacant = matches!(entry, Entry::Vacant(_));
                            *entry.or_insert(0) += delta;
                            if was_vacant && local.len().is_multiple_of(4096) {
                                Self::resize(&mut held, local.len() as u64 * COUNT_BYTES_PER_GROUP);
                            }
                        }
                        (local, held)
                    },
                )
                .map(|(local, _)| local)
                .collect();
            return self.merge_and_materialize_counts(partials, key_col, out_cols);
        }
        self.count_one_key(rows.iter().map(Vec::as_slice), key_col, value_col, out_cols)
    }

    /// Merge thread-local single-key count maps and materialize grouped rows.
    fn merge_and_materialize_counts(&self, partials: Vec<IdMap<u64>>, key_col: usize, out_cols: &[usize]) -> Vec<Row> {
        let mut partials: Vec<IdMap<u64>> = partials.into_iter().filter(|m| !m.is_empty()).collect();
        if let Some(max_idx) = partials.iter().enumerate().max_by_key(|(_, m)| m.len()).map(|(i, _)| i) {
            partials.swap(0, max_idx);
        }
        let mut partials = partials.into_iter();
        let mut merged = partials.next().unwrap_or_default();
        let mut held = self.reserve(merged.len() as u64 * COUNT_BYTES_PER_GROUP);
        for partial in partials {
            for (i, (key, count)) in partial.into_iter().enumerate() {
                if i.is_multiple_of(4096) { self.check(); }
                let entry = merged.entry(key);
                let was_vacant = matches!(entry, Entry::Vacant(_));
                *entry.or_insert(0) += count;
                if was_vacant && merged.len().is_multiple_of(4096) {
                    Self::resize(&mut held, merged.len() as u64 * COUNT_BYTES_PER_GROUP);
                }
            }
        }
        Self::resize(&mut held, merged.len() as u64 * COUNT_BYTES_PER_GROUP);
        self.materialize_counts(merged.into_iter().map(|(k, c)| (k, c as i64)), key_col, out_cols)
    }

    /// GROUP BY one key with one or more identical COUNT(*) (`value_col` `None`) or COUNT(?v), serial path.
    fn count_one_key<'r>(&self, rows: impl IntoIterator<Item = &'r [TermId]>, key_col: usize, value_col: Option<usize>, out_cols: &[usize]) -> Vec<Row> {
        let mut positions = FastMap::default();
        let mut groups: Vec<(TermId, i64)> = Vec::new();
        let mut held = self.reserve(0);
        for (i, row) in rows.into_iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            let key = row[key_col];
            let index = *positions.entry(key).or_insert_with(|| {
                groups.push((key, 0));
                // Use the same per-group budget as one key and one generic aggregate.
                if groups.len().is_multiple_of(4096) {
                    Self::resize(&mut held, groups.len() as u64 * COUNT_BYTES_PER_GROUP);
                }
                groups.len() - 1
            });
            groups[index].1 += i64::from(value_col.is_none_or(|col| row[col] != UNBOUND));
        }
        Self::resize(&mut held, groups.len() as u64 * COUNT_BYTES_PER_GROUP);
        self.materialize_counts(groups, key_col, out_cols)
    }

    /// Intern distinct counts once and fill `key_col` and every slot in `out_cols`.
    fn materialize_counts(&self, groups: impl IntoIterator<Item = (TermId, i64)>, key_col: usize, out_cols: &[usize]) -> Vec<Row> {
        // Counts repeat across groups (most are small), so each distinct count becomes a term once.
        let mut terms: FastMap<i64, TermId> = FastMap::default();
        groups.into_iter().map(|(key, count)| {
            let mut out = self.empty_row();
            out[key_col] = key;
            let term = *terms.entry(count).or_insert_with(|| self.intern(&Literal::from(count).into()));
            for &col in out_cols {
                out[col] = term;
            }
            out
        }).collect()
    }

    /// Two-phase morsel-driven parallel COUNT for multi-key or multi-COUNT queries over large row batches.
    fn count_multi_parallel(&self, rows: &[Row], kidx: &[usize], specs: &[Spec<'_>]) -> Vec<Row> {
        let value_cols: Vec<Option<usize>> = specs.iter().map(|s| match s.kind {
            Kind::CountAll { .. } => None,
            Kind::Count => Some(s.col),
            _ => unreachable!("count_multi_parallel only handles non-DISTINCT COUNT"),
        }).collect();
        let nspec = value_cols.len();
        let bytes_per_group = 64 + 8 * kidx.len() as u64 + 32 * nspec as u64;
        let interrupt = self.interrupt;
        let budget = self.budget;
        let partials: Vec<FastMap<Vec<TermId>, Vec<u64>>> = rows
            .par_chunks(COUNT_MORSEL_ROWS)
            .fold(
                || (FastMap::<Vec<TermId>, Vec<u64>>::default(), budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)))),
                |(mut local, mut held), morsel| {
                    let mut key = Vec::with_capacity(kidx.len());
                    for (i, row) in morsel.iter().enumerate() {
                        if i.is_multiple_of(4096) && let Some(intr) = interrupt { intr.check(); }
                        key.clear();
                        key.extend(kidx.iter().map(|&ki| row[ki]));
                        let counts = match local.get_mut(key.as_slice()) {
                            Some(c) => c,
                            None => {
                                local.insert(key.clone(), vec![0u64; nspec]);
                                if local.len().is_multiple_of(4096) {
                                    Self::resize(&mut held, local.len() as u64 * bytes_per_group);
                                }
                                local.get_mut(key.as_slice()).unwrap()
                            }
                        };
                        for (c, &vc) in counts.iter_mut().zip(&value_cols) {
                            *c += u64::from(vc.is_none_or(|col| row[col] != UNBOUND));
                        }
                    }
                    (local, held)
                },
            )
            .map(|(local, _)| local)
            .collect();
        self.merge_and_materialize_multi_counts(partials, kidx, specs, bytes_per_group)
    }

    /// Two-phase morsel-driven parallel COUNT for multi-key or multi-COUNT queries over a flat row buffer.
    fn count_multi_parallel_flat(&self, flat: &[TermId], w: usize, kidx: &[usize], specs: &[Spec<'_>]) -> Vec<Row> {
        let value_cols: Vec<Option<usize>> = specs.iter().map(|s| match s.kind {
            Kind::CountAll { .. } => None,
            Kind::Count => Some(s.col),
            _ => unreachable!("count_multi_parallel_flat only handles non-DISTINCT COUNT"),
        }).collect();
        let nspec = value_cols.len();
        let bytes_per_group = 64 + 8 * kidx.len() as u64 + 32 * nspec as u64;
        let interrupt = self.interrupt;
        let budget = self.budget;
        let partials: Vec<FastMap<Vec<TermId>, Vec<u64>>> = flat
            .par_chunks(w * COUNT_MORSEL_ROWS)
            .fold(
                || (FastMap::<Vec<TermId>, Vec<u64>>::default(), budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)))),
                |(mut local, mut held), morsel| {
                    let mut key = Vec::with_capacity(kidx.len());
                    for (i, row) in morsel.chunks_exact(w).enumerate() {
                        if i.is_multiple_of(4096) && let Some(intr) = interrupt { intr.check(); }
                        key.clear();
                        key.extend(kidx.iter().map(|&ki| row[ki]));
                        let counts = match local.get_mut(key.as_slice()) {
                            Some(c) => c,
                            None => {
                                local.insert(key.clone(), vec![0u64; nspec]);
                                if local.len().is_multiple_of(4096) {
                                    Self::resize(&mut held, local.len() as u64 * bytes_per_group);
                                }
                                local.get_mut(key.as_slice()).unwrap()
                            }
                        };
                        for (c, &vc) in counts.iter_mut().zip(&value_cols) {
                            *c += u64::from(vc.is_none_or(|col| row[col] != UNBOUND));
                        }
                    }
                    (local, held)
                },
            )
            .map(|(local, _)| local)
            .collect();
        self.merge_and_materialize_multi_counts(partials, kidx, specs, bytes_per_group)
    }

    /// Merge thread-local multi-key/multi-COUNT maps and materialize grouped rows.
    fn merge_and_materialize_multi_counts(
        &self,
        partials: Vec<FastMap<Vec<TermId>, Vec<u64>>>,
        kidx: &[usize],
        specs: &[Spec<'_>],
        bytes_per_group: u64,
    ) -> Vec<Row> {
        let mut partials: Vec<FastMap<Vec<TermId>, Vec<u64>>> = partials.into_iter().filter(|m| !m.is_empty()).collect();
        if let Some(max_idx) = partials.iter().enumerate().max_by_key(|(_, m)| m.len()).map(|(i, _)| i) {
            partials.swap(0, max_idx);
        }
        let mut partials = partials.into_iter();
        let mut merged = partials.next().unwrap_or_default();
        let mut held = self.reserve(merged.len() as u64 * bytes_per_group);
        for partial in partials {
            for (i, (key, counts)) in partial.into_iter().enumerate() {
                if i.is_multiple_of(4096) { self.check(); }
                match merged.entry(key) {
                    Entry::Occupied(mut e) => {
                        for (dst, src) in e.get_mut().iter_mut().zip(counts) { *dst += src; }
                    }
                    Entry::Vacant(e) => {
                        e.insert(counts);
                        if merged.len().is_multiple_of(4096) {
                            Self::resize(&mut held, merged.len() as u64 * bytes_per_group);
                        }
                    }
                }
            }
        }
        Self::resize(&mut held, merged.len() as u64 * bytes_per_group);
        let mut terms: FastMap<i64, TermId> = FastMap::default();
        merged.into_iter().map(|(k, counts)| {
            let mut out = self.empty_row();
            for (i, &ki) in kidx.iter().enumerate() { out[ki] = k[i]; }
            for (s, count) in specs.iter().zip(counts) {
                let c = count as i64;
                out[s.out] = *terms.entry(c).or_insert_with(|| self.intern(&Literal::from(c).into()));
            }
            out
        }).collect()
    }

    /// Parse `aggs` into fast-group [`Spec`]s, or `None` if any aggregate requires the general path.
    fn parse_fast_specs<'e>(&self, aggs: &'e [(Variable, AggregateExpression)]) -> Option<Vec<Spec<'e>>> {
        let mut specs = Vec::with_capacity(aggs.len());
        for (v, a) in aggs {
            let out = self.var(v);
            specs.push(match a {
                AggregateExpression::CountSolutions { distinct } => Spec {
                    kind: Kind::CountAll { distinct: *distinct },
                    col: 0,
                    distinct: *distinct,
                    out,
                    arg: Arg::Var,
                },
                AggregateExpression::FunctionCall { name, expr, distinct } => {
                    let kind = match name {
                        AggregateFunction::Count => Kind::Count,
                        AggregateFunction::Sum => Kind::Sum,
                        AggregateFunction::Avg => Kind::Avg,
                        AggregateFunction::Min => Kind::Min,
                        AggregateFunction::Max => Kind::Max,
                        AggregateFunction::Sample => Kind::Sample,
                        _ => return None,
                    };
                    let (col, arg) = match expr {
                        Expression::Variable(x) => (*self.vars.get(x.as_str())?, Arg::Var),
                        e if !super::impure(e) => {
                            let vars = super::expr_vars(e);
                            let [var] = vars.as_slice() else { return None };
                            (*self.vars.get(var.as_str())?, Arg::Expr(e))
                        }
                        _ => return None,
                    };
                    Spec { kind, col, distinct: *distinct, out, arg }
                }
            });
        }
        Some(specs)
    }

    /// Recognise one-key GROUP BY with one or more identical non-DISTINCT `COUNT(*)` or `COUNT(?v)` specs.
    fn single_key_count_spec(
        kidx: &[usize],
        specs: &[Spec<'_>],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Option<(usize, Option<usize>, Vec<usize>)> {
        let ([key_col], [Spec { kind, col, distinct: false, out, arg: Arg::Var }, aliases @ ..]) =
            (kidx, specs)
        else {
            return None;
        };
        if !aggs[1..].iter().all(|(_, aggregate)| aggregate == &aggs[0].1) {
            return None;
        }
        let value_col = match kind {
            Kind::CountAll { distinct: false } => None,
            Kind::Count => Some(*col),
            _ => return None,
        };
        let mut out_cols = Vec::with_capacity(1 + aliases.len());
        out_cols.push(*out);
        out_cols.extend(aliases.iter().map(|alias| alias.out));
        Some((*key_col, value_col, out_cols))
    }

    /// Whether every aggregate is a non-DISTINCT bare-variable `COUNT(*)` or `COUNT(?v)`.
    fn all_non_distinct_var_count(specs: &[Spec<'_>]) -> bool {
        !specs.is_empty()
            && specs.iter().all(|s| {
                !s.distinct
                    && matches!(s.arg, Arg::Var)
                    && matches!(s.kind, Kind::CountAll { distinct: false } | Kind::Count)
            })
    }

    /// Fast GROUP BY over already evaluated rows; `None` if some aggregate isn't supported here.
    fn try_fast_group(&self, rows: &[Row], kidx: &[usize], aggs: &[(Variable, AggregateExpression)]) -> Option<Vec<Row>> {
        let specs = self.parse_fast_specs(aggs)?;
        if let Some((key_col, value_col, out_cols)) = Self::single_key_count_spec(kidx, &specs, aggs) {
            return Some(self.count_one_key_rows(rows, key_col, value_col, &out_cols));
        }
        if rows.len() >= PARALLEL_COUNT_THRESHOLD
            && rayon::current_num_threads() >= 2
            && Self::all_non_distinct_var_count(&specs)
        {
            return Some(self.count_multi_parallel(rows, kidx, &specs));
        }
        Some(self.fast_group_iter(rows.iter().map(Vec::as_slice), kidx, &specs))
    }

    /// Fast GROUP BY directly over a flat row buffer (`flat.chunks_exact(w)`) without materializing `Vec<Row>`.
    fn fast_group_flat(
        &self,
        flat: &[TermId],
        w: usize,
        kidx: &[usize],
        specs: &[Spec<'_>],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Vec<Row> {
        if kidx.is_empty() && !specs.is_empty()
            && specs.iter().all(|s| matches!(s.kind, Kind::CountAll { distinct: false }))
        {
            let mut row = self.empty_row();
            let n = self.intern(&Literal::from((flat.len() / w) as i64).into());
            for s in specs { row[s.out] = n }
            return vec![row];
        }
        if let Some((key_col, value_col, out_cols)) = Self::single_key_count_spec(kidx, specs, aggs) {
            return self.count_one_key_flat(flat, w, key_col, value_col, &out_cols);
        }
        if flat.len() / w >= PARALLEL_COUNT_THRESHOLD && rayon::current_num_threads() >= 2 {
            if Self::all_non_distinct_var_count(specs) {
                return self.count_multi_parallel_flat(flat, w, kidx, specs);
            }
            if let [key_col] = kidx
                && Self::all_non_distinct_var_count_sum_avg(specs)
                && let Some(out) = self.try_parallel_exact_sum_avg_flat(flat, w, *key_col, specs)
            {
                return out;
            }
        }
        self.fast_group_iter(flat.chunks_exact(w), kidx, specs)
    }

    /// Whether every aggregate is a non-DISTINCT bare-variable `COUNT(*)` / `COUNT(?v)` / `SUM(?v)` / `AVG(?v)`.
    pub(super) fn all_non_distinct_var_count_sum_avg(specs: &[Spec<'_>]) -> bool {
        !specs.is_empty()
            && specs.iter().all(|s| {
                !s.distinct
                    && matches!(s.arg, Arg::Var)
                    && matches!(s.kind, Kind::CountAll { distinct: false } | Kind::Count | Kind::Sum | Kind::Avg)
            })
    }

    /// Zero-alloc lookup of a numeric term ID (handles scratch tag `0xe` directly without cloning a `Term`).
    pub(super) fn decode_num_id(&self, id: TermId) -> Option<Num> {
        let mut v = None;
        if id.0 >> 60 == 0xe {
            let borrow = self.scratch.borrow();
            v = expr::term_num(&borrow.1[(id.0 & !(0xf << 60)) as usize]);
        } else {
            on_data!(self, |g| g.with_term(id, &mut |t| { v = expr::term_ref_num(t); }))
                .unwrap_or_else(|e| storage_failure(e));
        }
        v
    }

    /// Merge thread-local `(count, sum)` state vectors and materialize exact single-key `COUNT`/`SUM`/`AVG` rows.
    /// Callers prove that no intermediate sum can overflow in any order.
    pub(super) fn merge_and_materialize_exact_num_groups(
        &self,
        partials: Vec<IdMap<Vec<(u64, Option<Num>)>>>,
        key_col: usize,
        specs: &[Spec<'_>],
    ) -> Vec<Row> {
        let mut partials: Vec<_> = partials.into_iter().filter(|m| !m.is_empty()).collect();
        if let Some(max_idx) = partials.iter().enumerate().max_by_key(|(_, m)| m.len()).map(|(i, _)| i) {
            partials.swap(0, max_idx);
        }
        let mut partials = partials.into_iter();
        let mut merged = partials.next().unwrap_or_default();
        let group_bytes = 64 + 24 * specs.len() as u64;
        let mut held = self.reserve(merged.len() as u64 * group_bytes);
        for partial in partials {
            for (i, (key, p_states)) in partial.into_iter().enumerate() {
                if i.is_multiple_of(4096) { self.check(); }
                match merged.entry(key) {
                    Entry::Vacant(v) => {
                        v.insert(p_states);
                        if merged.len().is_multiple_of(4096) {
                            Self::resize(&mut held, merged.len() as u64 * group_bytes);
                        }
                    }
                    Entry::Occupied(mut o) => {
                        for (dst, (sn, sacc)) in o.get_mut().iter_mut().zip(p_states) {
                            dst.0 += sn;
                            dst.1 = match (dst.1, sacc) {
                                (Some(a), Some(b)) => expr::num_add(a, b),
                                _ => None,
                            };
                        }
                    }
                }
            }
        }
        Self::resize(&mut held, merged.len() as u64 * group_bytes);
        merged.into_iter().map(|(k, states)| {
            let mut out = self.empty_row();
            out[key_col] = k;
            for (s, (n, acc)) in specs.iter().zip(states) {
                let v: Option<TermId> = match s.kind {
                    Kind::CountAll { .. } | Kind::Count => Some(self.intern(&Literal::from(n as i64).into())),
                    Kind::Sum => acc.map(|a| self.intern(&a.term())),
                    Kind::Avg => {
                        if acc.is_none() { None }
                        else if n == 0 { Some(self.intern(&Literal::from(0i64).into())) }
                        else { acc.and_then(|a| expr::num_div_count(a, n as i64)).map(|q| self.intern(&q.term())) }
                    }
                    _ => unreachable!("exact num groups only accept COUNT/SUM/AVG"),
                };
                if let Some(v) = v { out[s.out] = v; }
            }
            out
        }).collect()
    }

    /// An arithmetic error is order dependent even for checked integers.
    /// Require an absolute bound on every possible partial sum. Decimals and
    /// floating point retain the serial evaluator's order and rounding.
    fn safe_partial(value: Option<Num>, rows: u64) -> bool {
        match value {
            None => true,
            Some(Num::Int(x)) => x.unsigned_abs().saturating_mul(rows) <= i64::MAX as u64,
            _ => false,
        }
    }

    /// Parallel single-key COUNT/SUM/AVG over a flat row buffer.
    fn try_parallel_exact_sum_avg_flat(
        &self,
        flat: &[TermId],
        w: usize,
        key_col: usize,
        specs: &[Spec<'_>],
    ) -> Option<Vec<Row>> {
        use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
        // Reject non-default graphs up front so parallel workers only read the `Sync` snapshot dictionary.
        if self.data.get().is_some() {
            return None;
        }
        let n_rows = flat.len() / w;
        let morsel_rows = COUNT_MORSEL_ROWS;
        let n_workers = rayon::current_num_threads().max(1).min(n_rows.div_ceil(morsel_rows));
        let next = AtomicUsize::new(0);
        let bail = AtomicBool::new(false);
        let snap = self.snap;
        let interrupt = self.interrupt;
        let budget = self.budget;
        let nspec = specs.len();
        let group_bytes = 64 + 24 * nspec as u64;

        let partials: Vec<Option<IdMap<Vec<(u64, Option<Num>)>>>> = (0..n_workers)
            .into_par_iter()
            .map(|_| {
                let mut local: IdMap<Vec<(u64, Option<Num>)>> = IdMap::default();
                let mut nums: IdMap<Option<Num>> = IdMap::default();
                let mut held = budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)));
                loop {
                    if bail.load(Ordering::Relaxed) {
                        return None;
                    }
                    let start_row = next.fetch_add(morsel_rows, Ordering::Relaxed);
                    if start_row >= n_rows {
                        break;
                    }
                    let end_row = (start_row + morsel_rows).min(n_rows);
                    for (ri, r) in flat[start_row * w..end_row * w].chunks_exact(w).enumerate() {
                        if ri.is_multiple_of(4096) {
                            if let Some(intr) = interrupt { intr.check(); }
                            if bail.load(Ordering::Relaxed) { return None; }
                        }
                        let k = r[key_col];
                        let mut added = false;
                        let states = local.entry(k).or_insert_with(|| {
                            added = true;
                            specs.iter().map(|s| match s.kind {
                                Kind::Sum | Kind::Avg => (0, Some(Num::Int(0))),
                                _ => (0, None),
                            }).collect()
                        });
                        for (st, s) in states.iter_mut().zip(specs) {
                            match s.kind {
                                Kind::CountAll { .. } => st.0 += 1,
                                Kind::Count => {
                                    if r[s.col] != UNBOUND { st.0 += 1; }
                                }
                                Kind::Sum | Kind::Avg => {
                                    let id = r[s.col];
                                    if id == UNBOUND {
                                        st.1 = None;
                                        continue;
                                    }
                                    st.0 += 1;
                                    if let Some(a) = st.1 {
                                        let x = if let Some(&v) = nums.get(&id) {
                                            v
                                        } else {
                                            if id.0 >> 60 == 0xe {
                                                bail.store(true, Ordering::Relaxed);
                                                return None;
                                            }
                                            let mut v = None;
                                            snap.with_term(id, &mut |t| { v = expr::term_ref_num(t); })
                                                .unwrap_or_else(|e| storage_failure(e));
                                            if !Self::safe_partial(v, n_rows as u64) {
                                                bail.store(true, Ordering::Relaxed);
                                                return None;
                                            }
                                            if nums.len() < super::MEMO_CAP {
                                                nums.insert(id, v);
                                            }
                                            v
                                        };
                                        st.1 = x.and_then(|x| expr::num_add(a, x));
                                    }
                                }
                                _ => unreachable!(),
                            }
                        }
                        if added && local.len().is_multiple_of(4096) {
                            Self::resize(&mut held, local.len() as u64 * group_bytes);
                        }
                    }
                }
                Some(local)
            })
            .collect();

        if bail.load(Ordering::Relaxed) || partials.iter().any(Option::is_none) {
            return None;
        }
        Some(self.merge_and_materialize_exact_num_groups(
            partials.into_iter().flatten().collect(),
            key_col,
            specs,
        ))
    }

    /// Core ID-based hash aggregation shared by materialized-row and flat-buffer fast paths.
    fn fast_group_iter<'r>(
        &self,
        rows: impl IntoIterator<Item = &'r [TermId]>,
        kidx: &[usize],
        specs: &[Spec<'_>],
    ) -> Vec<Row> {
        let hidden = if specs.iter().any(|s| matches!(s.kind, Kind::CountAll { distinct: true })) {
            self.hidden_solution_slots()
        } else { Vec::new() };
        let mut nums: IdMap<Option<Num>> = IdMap::default();
        let mut terms: IdMap<Term> = IdMap::default();
        let mut expr_row: Row = Vec::new();
        let mut expr_memos: Vec<ExprMemo> = specs.iter().map(|s| match s.arg {
            Arg::Var => ExprMemo::None,
            Arg::Expr(_) => match (s.kind, s.distinct) {
                (Kind::Count, false) => ExprMemo::Defined(IdMap::default()),
                (Kind::Sum | Kind::Avg, false) => ExprMemo::Nums(IdMap::default()),
                _ => ExprMemo::Terms(IdMap::default()),
            },
        }).collect();
        let fresh = || -> Vec<State<'r>> {
            specs.iter().map(|s| match (s.kind, s.arg) {
                (Kind::CountAll { distinct }, _) => State::CountAll(SolutionCount::new(distinct)),
                (Kind::Count, _) => State::Count(0),
                (Kind::Sum | Kind::Avg, _) => State::Sum(Some(Num::Int(0)), 0),
                (Kind::Min | Kind::Max | Kind::Sample, Arg::Var) => State::Best(None),
                (Kind::Min | Kind::Max | Kind::Sample, Arg::Expr(_)) => State::BestTerm(None),
            }).collect()
        };
        // COUNT(DISTINCT *) tracks whole solutions in State. Only a
        // distinct value aggregate needs an additional per-group vector.
        let distinct_values = specs.iter().any(|s| s.distinct && !matches!(s.kind, Kind::CountAll { .. }));
        let fresh_seen = || -> Vec<Seen> {
            if !distinct_values { return Vec::new() }
            specs.iter().map(|s| {
                if !s.distinct || matches!(s.kind, Kind::CountAll { .. }) {
                    Seen::None
                } else if matches!(s.arg, Arg::Var) {
                    Seen::Ids(FastSet::default())
                } else {
                    Seen::Terms(FastSet::default())
                }
            }).collect()
        };
        // The first input row supplies each group's output bindings.
        let mut groups: Vec<(&'r [TermId], Vec<State<'r>>, Vec<Seen>)> = Vec::new();
        let mut index = GroupIndex::new(kidx);
        // MIN/MAX per (group, aggregate) that met an error.
        let mut poisoned: Vec<bool> = Vec::new();
        let mut held = self.reserve(0);
        let group_bytes = 64 + 8 * kidx.len() as u64 + 32 * specs.len() as u64;
        for (n, r) in rows.into_iter().enumerate() {
            if n.is_multiple_of(4096) { self.check() }
            let g = index.position(r, groups.len());
            if g == groups.len() {
                groups.push((r, fresh(), fresh_seen()));
                // Keep the existing conservative charge even for a borrowed key.
                if groups.len().is_multiple_of(4096) {
                    Self::resize(&mut held, groups.len() as u64 * group_bytes);
                }
                poisoned.extend(std::iter::repeat_n(false, specs.len()));
            }
            let (_, states, seen) = &mut groups[g];
            for (i, s) in specs.iter().enumerate() {
                if let State::CountAll(count) = &mut states[i] {
                    count.observe(r, &hidden);
                    continue;
                }
                let id = r[s.col];
                match s.arg {
                    Arg::Var => {
                        if id == UNBOUND {
                            // An unbound value is an evaluation error: it poisons SUM/AVG/MIN/MAX (COUNT and SAMPLE skip it).
                            match (&mut states[i], s.kind) {
                                (State::Sum(acc, _), _) => *acc = None,
                                (State::Best(_), Kind::Min | Kind::Max) => poisoned[g * specs.len() + i] = true,
                                _ => {}
                            }
                            continue;
                        }
                        if let Some(Seen::Ids(set)) = seen.get_mut(i) && !set.insert(id) { continue }
                        match (&mut states[i], s.kind) {
                            (State::Count(n), _) => *n += 1,
                            (State::Sum(acc, n), _) => {
                                *n += 1;
                                if let Some(a) = *acc {
                                    let x = if let Some(&v) = nums.get(&id) {
                                        v
                                    } else {
                                        let v = self.decode_num_id(id);
                                        nums.insert(id, v);
                                        v
                                    };
                                    *acc = x.and_then(|x| expr::num_add(a, x));
                                }
                            }
                            (State::Best(best), Kind::Min) => {
                                if let Some(b) = *best {
                                    if id != b {
                                        let ta = terms.entry(id).or_insert_with(|| self.resolve(id)).clone();
                                        let tb = terms.entry(b).or_insert_with(|| self.resolve(b));
                                        if expr::order_cmp(Some(&ta), Some(tb)) == Ordering::Less {
                                            *best = Some(id);
                                        }
                                    }
                                } else {
                                    *best = Some(id);
                                }
                            }
                            (State::Best(best), Kind::Max) => {
                                if let Some(b) = *best {
                                    if id != b {
                                        let ta = terms.entry(id).or_insert_with(|| self.resolve(id)).clone();
                                        let tb = terms.entry(b).or_insert_with(|| self.resolve(b));
                                        if expr::order_cmp(Some(&ta), Some(tb)) != Ordering::Less {
                                            *best = Some(id);
                                        }
                                    }
                                } else {
                                    *best = Some(id);
                                }
                            }
                            (State::Best(best), _) if best.is_none() => { *best = Some(id) },
                            _ => {}
                        }
                    }
                    Arg::Expr(expr) => match &mut expr_memos[i] {
                        ExprMemo::Defined(memo) => {
                            let defined = if let Some(&v) = memo.get(&id) {
                                v
                            } else {
                                expr_row.clear();
                                expr_row.extend_from_slice(r);
                                let v = self.value(expr, &expr_row).is_some();
                                if memo.len() < super::MEMO_CAP { memo.insert(id, v); }
                                v
                            };
                            if defined && let State::Count(n) = &mut states[i] { *n += 1; }
                        }
                        ExprMemo::Nums(memo) => {
                            let val = if let Some(&v) = memo.get(&id) {
                                v
                            } else {
                                expr_row.clear();
                                expr_row.extend_from_slice(r);
                                let v = self.value(expr, &expr_row).as_ref().and_then(expr::term_num);
                                if memo.len() < super::MEMO_CAP { memo.insert(id, v); }
                                v
                            };
                            if let State::Sum(acc, n) = &mut states[i] {
                                match val {
                                    Some(x) => {
                                        *n += 1;
                                        *acc = acc.and_then(|a| expr::num_add(a, x));
                                    }
                                    None => *acc = None,
                                }
                            }
                        }
                        ExprMemo::Terms(memo) => {
                            let overflow_val;
                            let evaluated: Option<&Term> = if memo.contains_key(&id) {
                                memo[&id].as_ref()
                            } else {
                                expr_row.clear();
                                expr_row.extend_from_slice(r);
                                let v = self.value(expr, &expr_row);
                                if memo.len() < super::MEMO_CAP {
                                    memo.entry(id).or_insert(v).as_ref()
                                } else {
                                    overflow_val = v;
                                    overflow_val.as_ref()
                                }
                            };
                            let Some(term) = evaluated else {
                                match (&mut states[i], s.kind) {
                                    (State::Sum(acc, _), _) => *acc = None,
                                    (State::BestTerm(_), Kind::Min | Kind::Max) => poisoned[g * specs.len() + i] = true,
                                    _ => {}
                                }
                                continue;
                            };
                            if let Some(Seen::Terms(set)) = seen.get_mut(i) {
                                if set.contains(term) { continue }
                                set.insert(term.clone());
                            }
                            match (&mut states[i], s.kind) {
                                (State::Count(n), _) => *n += 1,
                                (State::Sum(acc, n), _) => {
                                    *n += 1;
                                    *acc = match (*acc, expr::term_num(term)) { (Some(a), Some(x)) => expr::num_add(a, x), _ => None };
                                }
                                (State::BestTerm(best), Kind::Min) => {
                                    if best.as_ref().is_none_or(|b| expr::order_cmp(Some(term), Some(b)) == Ordering::Less) {
                                        *best = Some(term.clone());
                                    }
                                }
                                (State::BestTerm(best), Kind::Max) => {
                                    if best.as_ref().is_none_or(|b| expr::order_cmp(Some(term), Some(b)) != Ordering::Less) {
                                        *best = Some(term.clone());
                                    }
                                }
                                (State::BestTerm(best), _) if best.is_none() => { *best = Some(term.clone()); }
                                _ => {}
                            }
                        }
                        ExprMemo::None => unreachable!("expression spec always has an ExprMemo"),
                    },
                }
            }
        }
        if groups.is_empty() && kidx.is_empty() {
            groups.push((&[], fresh(), fresh_seen()));
            poisoned.extend(std::iter::repeat_n(false, specs.len()));
        }
        // The first rows and states are sufficient to materialize the
        // results. Release the index and argument caches before allocating output.
        drop((index, nums, terms, expr_memos));
        let nspec = specs.len();
        // Consecutive groups often have the same count. Reuse the previous
        // ID per aggregate instead of allocating and hashing its lexical form.
        let mut previous = vec![None; nspec];
        let mut count_id = |i: usize, n: u64| {
            if let Some((last, id)) = previous[i] && last == n { return id }
            let id = self.intern(&Literal::from(n as i64).into());
            previous[i] = Some((n, id));
            id
        };
        groups.into_iter().enumerate().map(|(gi, (first, states, _))| {
            if gi.is_multiple_of(4096) { self.check() }
            let mut out = self.empty_row();
            for &ki in kidx { out[ki] = first[ki]; }
            for (si, (s, st)) in specs.iter().zip(states).enumerate() {
                let v: Option<TermId> = match (st, s.kind) {
                    (State::CountAll(count), _) => Some(count_id(si, count.count())),
                    (State::Count(n), _) => Some(count_id(si, n)),
                    (State::Sum(acc, _), Kind::Sum) => acc.map(|a| self.intern(&a.term())),
                    (State::Sum(acc, n), _) => {
                        // AVG: 0 for an empty group, else sum / n with `arith('/')` typing.
                        if acc.is_none() { None }
                        else if n == 0 { Some(self.intern(&Literal::from(0i64).into())) }
                        else { acc.and_then(|a| expr::num_div_count(a, n as i64)).map(|q| self.intern(&q.term())) }
                    }
                    (State::Best(_) | State::BestTerm(_), Kind::Min | Kind::Max) if poisoned[gi * nspec + si] => None,
                    (State::Best(b), _) => b,
                    (State::BestTerm(b), _) => b.map(|t| self.intern(&t)),
                };
                if let Some(v) = v { out[s.out] = v }
            }
            out
        }).collect()
    }
}

#[cfg(test)]
mod tests {
    mod ordered_optional;
    mod product_count;
    mod reader;
    mod weighted_contract;
    use super::*;
    use crate::model::{Perm, TripleBatch};
    use crate::storage::{Dictionary, StorageError};
    use crate::{Options, QueryResult, query_with};
    use std::collections::HashMap;
    use triplelight_rdf::{NamedNode, TermRef};

    #[test]
    fn solution_counts_match_visible_projection_at_every_prefix() {
        let rows: Vec<_> = (0..81u64).map(|mut n| {
            [(); 4].map(|_| { let id = TermId(n % 3); n /= 3; id })
        }).collect();
        for mask in 0..16 {
            let hidden: Vec<usize> = (0..4).filter(|&i| mask & (1 << i) != 0).collect();
            let mut all = SolutionCount::new(false);
            let mut distinct = SolutionCount::new(true);
            let mut visible = FastSet::default();
            assert_eq!((all.count(), distinct.count()), (0, 0));
            for (i, row) in rows.iter().chain(rows.iter().rev()).enumerate() {
                all.observe(row, &hidden);
                distinct.observe(row, &hidden);
                let key: Vec<_> = row.iter().enumerate().filter_map(|(i, &id)| {
                    (!hidden.contains(&i)).then_some(id)
                }).collect();
                visible.insert(key);
                assert_eq!(all.count(), (i + 1) as u64);
                assert_eq!(distinct.count(), visible.len() as u64, "mask={mask} row={i}");
            }
        }
    }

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
                if let Some(&id) = ids.get(&t) { return id; }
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
        fn scan<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            let mut batch = TripleBatch::default();
            for r in self.range(perm, prefix) {
                for (i, &id) in r.iter().enumerate() { batch.cols[i].push(id); }
            }
            Box::new(std::iter::once(Ok(batch)))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            Ok(self.range(perm, prefix).len() as u64)
        }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            let rows = self.range(perm, prefix);
            let k = prefix.len();
            let idx = rows.partition_point(|r| r[k] < target);
            Ok(rows.get(idx).map(|r| r[k]))
        }
    }

    fn iri(s: &str) -> Term { Term::NamedNode(NamedNode::new_unchecked(s)) }

    fn sorted_rows(res: QueryResult) -> Vec<Vec<Option<Term>>> {
        let QueryResult::Solutions { rows, .. } = res else { panic!("expected solutions") };
        let mut out: Vec<Vec<Option<Term>>> = rows;
        out.sort_by(|a, b| {
            let sa: Vec<String> = a.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            let sb: Vec<String> = b.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            sa.cmp(&sb)
        });
        out
    }

    fn assert_fast_matches_general(snap: &MemSnap, query: &str) -> Vec<Vec<Option<Term>>> {
        let fast = sorted_rows(query_with(snap, query, &Options { count_pushdown: false, ..Options::default() }).unwrap());
        let general = sorted_rows(query_with(snap, query, &Options { general_group: true, count_pushdown: false, ..Options::default() }).unwrap());
        assert_eq!(fast, general, "fast path diverged from general path for query:\n{query}");
        fast
    }

    #[test]
    fn having_duplicate_count_hits_flat_count_path_and_matches_general() {
        let mut triples = Vec::new();
        for p in 0..10 {
            let prod = iri(&format!("http://ex.org/p{p}"));
            for r in 0..=p {
                let rev = iri(&format!("http://ex.org/r{p}_{r}"));
                triples.push((rev.clone(), iri("http://ex.org/reviewFor"), prod.clone()));
                triples.push((rev, iri("http://ex.org/date"), Literal::from(r as i64).into()));
            }
        }
        let snap = MemSnap::new(triples);

        // BSBM BI Q3 Subquery 2 shape: BGP + FILTER + GROUP BY ?product + HAVING (COUNT(?review) > 2)
        // produces duplicate COUNT(?review) aliases in `aggs`.
        let q = r#"
            SELECT ?product (COUNT(?review) AS ?cnt)
            WHERE {
                ?review <http://ex.org/reviewFor> ?product .
                ?review <http://ex.org/date> ?date .
                FILTER(?date >= 2)
            }
            GROUP BY ?product
            HAVING (COUNT(?review) > 2)
        "#;
        let rows = assert_fast_matches_general(&snap, q);
        // Products 4..=9 have dates 2..=p -> counts 3..=8 (> 2).
        assert_eq!(rows.len(), 6);

        // Also test COUNT(*) with HAVING (COUNT(*) > 2)
        let q_star = r#"
            SELECT ?product (COUNT(*) AS ?cnt)
            WHERE {
                ?review <http://ex.org/reviewFor> ?product .
                ?review <http://ex.org/date> ?date .
                FILTER(?date >= 2)
            }
            GROUP BY ?product
            HAVING (COUNT(*) > 2)
        "#;
        let rows_star = assert_fast_matches_general(&snap, q_star);
        assert_eq!(rows_star, rows);
    }

    #[test]
    fn parallel_count_one_key_matches_serial_and_handles_unbound() {
        // 36,000 rows (> PARALLEL_COUNT_THRESHOLD = 32,768) across 64 keys.
        let mut triples = Vec::with_capacity(36_064);
        let p_key = iri("http://ex.org/k");
        let p_opt = iri("http://ex.org/opt");
        for i in 0..36_000usize {
            let item = iri(&format!("http://ex.org/i{i}"));
            let group = iri(&format!("http://ex.org/g{}", i % 64));
            triples.push((item.clone(), p_key.clone(), group));
            if i % 3 != 0 {
                triples.push((item, p_opt.clone(), Literal::from(i as i64).into()));
            }
        }
        let snap = MemSnap::new(triples);

        // Flat parallel COUNT(?item) with HAVING duplicate alias
        let q_flat = r#"
            SELECT ?g (COUNT(?i) AS ?c)
            WHERE { ?i <http://ex.org/k> ?g }
            GROUP BY ?g
            HAVING (COUNT(?i) > 0)
        "#;
        let rows_flat = assert_fast_matches_general(&snap, q_flat);
        assert_eq!(rows_flat.len(), 64);

        // Materialized rows parallel COUNT(?v) with OPTIONAL producing UNBOUND values
        let q_opt = r#"
            SELECT ?g (COUNT(?v) AS ?cv) (COUNT(*) AS ?ca)
            WHERE {
                ?i <http://ex.org/k> ?g .
                OPTIONAL { ?i <http://ex.org/opt> ?v }
            }
            GROUP BY ?g
        "#;
        let rows_opt = assert_fast_matches_general(&snap, q_opt);
        assert_eq!(rows_opt.len(), 64);

        // Materialized rows single-key parallel COUNT(?v) with OPTIONAL producing UNBOUND values
        let q_opt_single = r#"
            SELECT ?g (COUNT(?v) AS ?cv)
            WHERE {
                ?i <http://ex.org/k> ?g .
                OPTIONAL { ?i <http://ex.org/opt> ?v }
            }
            GROUP BY ?g
        "#;
        let rows_opt_single = assert_fast_matches_general(&snap, q_opt_single);
        assert_eq!(rows_opt_single.len(), 64);
    }

    #[test]
    fn single_var_expr_aggregates_match_general_including_errors_unbound_and_distinct() {
        let p_group = iri("http://ex.org/group");
        let p_price = iri("http://ex.org/price");
        let mut triples = Vec::new();
        let mut add = |id: &str, grp: &str, price: Option<Term>| {
            let s = iri(&format!("http://ex.org/{id}"));
            triples.push((s.clone(), p_group.clone(), iri(&format!("http://ex.org/{grp}"))));
            if let Some(val) = price {
                triples.push((s, p_price.clone(), val));
            }
        };
        // g1: valid numeric values (including duplicates under FLOOR)
        add("a1", "g1", Some(Literal::from(10.2f64).into()));
        add("a2", "g1", Some(Literal::from(10.8f64).into()));
        add("a3", "g1", Some(Literal::from(20.0f64).into()));
        // g2: contains a non-numeric string -> xsd:float(xsd:string(?price)) errors
        add("b1", "g2", Some(Literal::from(5i64).into()));
        add("b2", "g2", Some(Literal::new_simple_literal("not-a-number").into()));
        // g3: contains an UNBOUND price (via OPTIONAL)
        add("c1", "g3", Some(Literal::from(4i64).into()));
        add("c2", "g3", None);
        // g4: all valid integers
        add("d1", "g4", Some(Literal::from(3i64).into()));
        add("d2", "g4", Some(Literal::from(7i64).into()));

        let snap = MemSnap::new(triples);

        // BSBM BI Q4 shape: AVG(xsd:float(xsd:string(?price)))
        let q_avg_cast = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g (AVG(xsd:float(xsd:string(?price))) AS ?avgPrice)
            WHERE {
                ?s <http://ex.org/group> ?g .
                OPTIONAL { ?s <http://ex.org/price> ?price }
            }
            GROUP BY ?g
        "#;
        let rows = assert_fast_matches_general(&snap, q_avg_cast);
        assert_eq!(rows.len(), 4);

        // SUM, AVG, MIN, MAX, COUNT, SAMPLE over expressions including UNBOUND-safe COALESCE
        let q_mixed = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g
                (SUM(xsd:float(xsd:string(?price))) AS ?s1)
                (COUNT(xsd:float(xsd:string(?price))) AS ?c1)
                (MIN(xsd:float(xsd:string(?price))) AS ?mn)
                (MAX(xsd:float(xsd:string(?price))) AS ?mx)
                (SUM(COALESCE(xsd:integer(?price), 0)) AS ?s_coalesce)
                (COUNT(COALESCE(?price, "missing")) AS ?c_coalesce)
            WHERE {
                ?s <http://ex.org/group> ?g .
                OPTIONAL { ?s <http://ex.org/price> ?price }
            }
            GROUP BY ?g
        "#;
        assert_fast_matches_general(&snap, q_mixed);

        // DISTINCT over an expression that collapses distinct input TermIds (10.2 and 10.8 -> FLOOR 10.0)
        let q_distinct = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g
                (SUM(DISTINCT FLOOR(?price)) AS ?sd)
                (AVG(DISTINCT FLOOR(?price)) AS ?ad)
                (COUNT(DISTINCT FLOOR(?price)) AS ?cd)
                (MIN(DISTINCT FLOOR(?price)) AS ?mnd)
                (MAX(DISTINCT FLOOR(?price)) AS ?mxd)
            WHERE {
                ?s <http://ex.org/group> ?g .
                ?s <http://ex.org/price> ?price .
            }
            GROUP BY ?g
        "#;
        assert_fast_matches_general(&snap, q_distinct);

        // Empty input with no GROUP BY -> AVG = 0, SUM = 0, COUNT = 0
        let q_empty = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT
                (AVG(xsd:float(xsd:string(?price))) AS ?a)
                (SUM(xsd:float(xsd:string(?price))) AS ?s)
                (COUNT(xsd:float(xsd:string(?price))) AS ?c)
            WHERE {
                ?s <http://ex.org/noSuchPredicate> ?price
            }
        "#;
        let empty_rows = assert_fast_matches_general(&snap, q_empty);
        assert_eq!(empty_rows.len(), 1);
    }

    #[test]
    fn flat_fast_group_dept_count_avg_hits_flat_path_and_matches_general() {
        let p_dept = iri("http://ex.org/dept");
        let p_score = iri("http://ex.org/score");
        let p_tier = iri("http://ex.org/tier");
        let mut triples = Vec::new();
        for d in 0..10usize {
            let dept = iri(&format!("http://ex.org/dept{d}"));
            for i in 0..20usize {
                let s = iri(&format!("http://ex.org/s{d}_{i}"));
                triples.push((s.clone(), p_dept.clone(), dept.clone()));
                triples.push((s.clone(), p_score.clone(), Literal::from((d * 10 + i) as i64).into()));
                triples.push((s, p_tier.clone(), iri(&format!("http://ex.org/t{}", i % 3))));
            }
        }
        let snap = MemSnap::new(triples);

        // LUBM agg_dept_score shape: GROUP BY ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)
        let q = r#"
            SELECT ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)
            WHERE {
                ?s <http://ex.org/dept> ?dept .
                ?s <http://ex.org/score> ?score .
            }
            GROUP BY ?dept
        "#;
        // Verify directly that `try_flat_count_group` accepts this BGP + GROUP BY without falling back.
        let parsed = crate::sparql::parse_query_with_aggregates(q, None, None).unwrap();
        let crate::sparql::Query::Select { ref pattern, .. } = parsed else { panic!("expected select") };
        let views = crate::Views::new(None, &snap, None, None, &[]).unwrap();
        let opts = Options { count_pushdown: false, ..Options::default() };
        let mut ctx = Ctx::for_query(&snap, None, &views, Vec::new(), &parsed, &opts, Default::default(), Default::default());
        ctx.register_all(pattern);
        let mut node = pattern;
        let (inner, keys, aggs) = loop {
            match node {
                crate::sparql::GraphPattern::Project { inner, .. }
                | crate::sparql::GraphPattern::Extend { inner, .. } => node = inner,
                crate::sparql::GraphPattern::Group { inner, variables, aggregates } => {
                    break (inner.as_ref(), variables.as_slice(), aggregates.as_slice());
                }
                other => panic!("unexpected pattern node: {other:?}"),
            }
        };
        let flat_out = ctx.try_flat_count_group(inner, keys, aggs, vec![ctx.empty_row()]);
        assert_eq!(flat_out.expect("expected flat fast-group path to handle COUNT+AVG over BGP").len(), 10);

        // Differential check against general_group = true
        let rows = assert_fast_matches_general(&snap, q);
        assert_eq!(rows.len(), 10);

        // Same query with a pushed numeric FILTER
        let q_filtered = r#"
            SELECT ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)
            WHERE {
                ?s <http://ex.org/dept> ?dept .
                ?s <http://ex.org/score> ?score .
                FILTER(?score >= 25)
            }
            GROUP BY ?dept
        "#;
        assert_fast_matches_general(&snap, q_filtered);

        // Multi-key GROUP BY with COUNT + SUM + MIN + MAX over BGP
        let q_multi = r#"
            SELECT ?dept ?tier (COUNT(?s) AS ?n) (SUM(?score) AS ?sum) (MIN(?score) AS ?mn) (MAX(?score) AS ?mx)
            WHERE {
                ?s <http://ex.org/dept> ?dept .
                ?s <http://ex.org/score> ?score .
                ?s <http://ex.org/tier> ?tier .
            }
            GROUP BY ?dept ?tier
        "#;
        let multi_rows = assert_fast_matches_general(&snap, q_multi);
        assert_eq!(multi_rows.len(), 30);

        // Global aggregate (empty GROUP BY) over BGP (non-empty and empty)
        let q_global = r#"
            SELECT (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)
            WHERE {
                ?s <http://ex.org/dept> ?dept .
                ?s <http://ex.org/score> ?score .
            }
        "#;
        let global_rows = assert_fast_matches_general(&snap, q_global);
        assert_eq!(global_rows.len(), 1);

        let q_global_empty = r#"
            SELECT (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)
            WHERE {
                ?s <http://ex.org/dept> <http://ex.org/no_such_dept> .
                ?s <http://ex.org/score> ?score .
            }
        "#;
        let global_empty_rows = assert_fast_matches_general(&snap, q_global_empty);
        assert_eq!(global_empty_rows.len(), 1);
    }
}
