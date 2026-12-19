//! Hash aggregation over term IDs (GROUP BY with COUNT / SUM / AVG / MIN / MAX / SAMPLE on variables).
//!
//! The general evaluator groups by copying every member row and then evaluates each aggregate by resolving every
//! value to an owned `Term` and folding with term arithmetic. Here groups are keyed by ID slices, each aggregate keeps a
//! small running state, and each distinct ID is decoded at most once per query (numbers and terms are memoized).
//! Semantics are those of `Ctx::aggregate`, operation for operation: same numeric typing and overflow-as-error for
//! SUM/AVG, same tie rules for MIN (first) and MAX (last) under `order_cmp`, same first-appearance group order.
//! Anything else (expressions other than a plain variable, GROUP_CONCAT, custom aggregates) uses the general path.
pub mod count_views;
mod count;
mod flat;
mod general;
mod spilled;
use super::{expr, Ctx, IdTable, UNBOUND};
use crate::model::TermId;
use crate::storage::Snapshot;
use expr::Num;
use rayon::prelude::*;
use triplelight_rdf::{Literal, Term, Variable};
use crate::sparql::{AggregateExpression, AggregateFunction, Expression};

/// #254 L2 state of one query: whether the dual fold is on (`Options::dual_fold`), and the Group tables the Join being
/// dual-folded computed for its two sides, by Group node address. `try_dual_fold_join` fills it right before it
/// evaluates the sides and empties it right after; empty everywhere else.
pub(crate) struct DualFold { on: bool, prepared: std::cell::RefCell<Vec<(usize, IdTable)>> }

impl DualFold {
    pub(crate) fn new(on: bool) -> Self { DualFold { on, prepared: Default::default() } }
    /// The table prepared for `group` (a Group node), handed over once.
    pub(crate) fn take(&self, group: &crate::sparql::GraphPattern) -> Option<IdTable> {
        let mut prepared = self.prepared.borrow_mut();
        let at = prepared.iter().position(|&(node, _)| node == group as *const _ as usize)?;
        Some(prepared.swap_remove(at).1)
    }
}
use std::cell::RefCell;
use std::cmp::Ordering;
use crate::id_hash::{FastMap, FastSet};

#[derive(Clone, Copy)]
enum Kind { CountAll { distinct: bool }, Count, Sum, Avg, Min, Max, Sample }

/// One aggregate of the ID hash aggregation: its kind, the column it reads, and for a folded SUM/AVG over a
/// one-variable expression (`fast_specs` with `expressions`), that expression of the column's variable.
struct Spec<'e> { kind: Kind, col: usize, distinct: bool, out: usize, expr: Option<&'e Expression> }

enum State {
    CountAll(u64, Option<FastSet<Vec<TermId>>>),
    Count(u64),
    /// Running sum; `None` once a SPARQL error occurred (non-numeric value or integer overflow).
    Sum(Option<Num>, u64),
    Best(Option<TermId>),
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Parallelize independent groups while retaining the serial numeric fold within each group.
    /// Evaluate single-variable expressions on the query thread, where the local term dictionary lives.
    pub(super) fn try_parallel_expression_group(
        &self,
        groups: &[(Vec<TermId>, Vec<&[TermId]>)],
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

    /// GROUP BY one key with one COUNT(*) (`value_col` `None`) or COUNT(?v), over rows given as ID slices.
    fn count_one_key<'r>(&self, rows: impl IntoIterator<Item = &'r [TermId]>, key_col: usize, value_col: Option<usize>, out_col: usize) -> IdTable {
        let mut positions = FastMap::default();
        let mut groups: Vec<(TermId, i64)> = Vec::new();
        let bytes_per_group = 64 + 8 + 32;
        let mut held = self.reserve(0);
        for (i, row) in rows.into_iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            let key = row[key_col];
            let index = *positions.entry(key).or_insert_with(|| {
                groups.push((key, 0));
                // Use the same per-group budget as one key and one generic aggregate.
                if groups.len().is_multiple_of(4096) {
                    Self::resize(&mut held, groups.len() as u64 * bytes_per_group);
                }
                groups.len() - 1
            });
            groups[index].1 += i64::from(value_col.is_none_or(|col| row[col] != UNBOUND));
        }
        Self::resize(&mut held, groups.len() as u64 * bytes_per_group);
        // Counts repeat across groups (most are small), so each distinct count becomes a term once.
        let mut terms: FastMap<i64, TermId> = FastMap::default();
        let mut grouped = IdTable::with_capacity(self.vars.len(), groups.len());
        for (key, count) in groups {
            let mut out = self.empty_row();
            out[key_col] = key;
            out[out_col] = *terms.entry(count).or_insert_with(|| self.intern(&Literal::from(count).into()));
            grouped.push(&out);
        }
        grouped
    }

    /// GROUP BY over a filter-free BGP, aggregated while the BGP is joined morsel by morsel (step 3a), so the join's
    /// rows are never held together. One key with one non-DISTINCT COUNT is counted here, and may let the join reorder;
    /// every other shape the ID hash aggregation covers goes to `fold_fast_group`. Same groups, values and group order
    /// as aggregating the evaluated rows. `None` when the shape or the BGP's plan isn't covered.
    pub(crate) fn try_fold_group(&self, inner: &crate::sparql::GraphPattern, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], input: &IdTable) -> Option<IdTable> {
        if self.general_group || !input.is_unbound_unit() { return None }
        use crate::sparql::GraphPattern;
        // A filter-free BGP, or `FILTER(BGP)` whose conjuncts all push into the BGP (BI q3's dated counts, step 3c).
        // Unifiable equalities and conjuncts left for after the BGP keep `eval_filter`'s general path.
        let (patterns, filters) = match inner {
            GraphPattern::Bgp { patterns } => (patterns, Vec::new()),
            GraphPattern::Filter { expr, inner: bgp } if matches!(&**bgp, GraphPattern::Bgp { .. }) => {
                let GraphPattern::Bgp { patterns } = &**bgp else { return None };
                if crate::conjuncts(expr).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) { return None }
                let (early, late) = self.pushed_filters(expr, bgp);
                if !late.is_empty() { return None }
                (patterns, early)
            }
            _ => return self.fold_join_group(inner, keys, aggs),
        };
        // Further aggregates equal to the first are aliases of its count, such as the COUNT that HAVING repeats
        // (BI q3's `HAVING (count(?review) > 0)`), as `try_fast_group` treats them.
        let Some((key, out_var, value_col, aliases)) = self.one_count(keys, aggs) else {
            let w = self.vars.len();
            return self.fold_fast_group(patterns, keys, aggs, |add| self.eval_bgp_fold_filtered(patterns, &filters, false, &mut |rows: &[TermId]| add(rows, rows.len() / w)));
        };
        let (w, key_col) = (self.vars.len(), self.var(key));
        // The join may reorder its rows only if that cannot change the answer: nothing above observes the group order,
        // or an ORDER BY above sorts on the group key. Groups have distinct keys, but distinct literals can compare
        // equal (`1` and `01`), so under ORDER BY that holds only for IRI and blank-node keys: a fold that meets any
        // other key is redone keeping the row order. (One key and COUNT only: order-dependent aggregates such as
        // SAMPLE or GROUP_CONCAT never take this path.)
        let (order_free, needs_total_keys) = match &*self.row_order.borrow() {
            crate::RowOrder::Free => (true, false),
            crate::RowOrder::Sliced => (false, false),
            crate::RowOrder::OrderedBy(keys) => (keys.contains(&key_col), true),
        };
        let run = |order_free: bool| -> Option<Vec<(TermId, i64)>> {
            let mut positions: FastMap<TermId, usize> = FastMap::default();
            let mut groups: Vec<(TermId, i64)> = Vec::new();
            let mut held = self.reserve(0);
            let mut seen = 0usize;
            let folded = self.eval_bgp_fold_filtered(patterns, &filters, order_free, &mut |rows: &[TermId]| {
                for row in rows.chunks_exact(w) {
                    if seen.is_multiple_of(4096) { self.check() }
                    seen += 1;
                    let k = row[key_col];
                    let index = *positions.entry(k).or_insert_with(|| {
                        groups.push((k, 0));
                        if groups.len().is_multiple_of(4096) { Self::resize(&mut held, groups.len() as u64 * (64 + 8 + 32)) }
                        groups.len() - 1
                    });
                    groups[index].1 += i64::from(value_col.is_none_or(|c| row[c] != UNBOUND));
                }
            });
            folded.then_some(groups)
        };
        let mut groups = run(order_free)?;
        let total_keys = |g: &[(TermId, i64)]| g.iter().all(|&(k, _)| k == UNBOUND
            || matches!(crate::model::id_tag::of(k), crate::model::id_tag::IRI | crate::model::id_tag::BLANK_NODE));
        let redone = order_free && needs_total_keys && !total_keys(&groups);
        if redone { groups = run(false)? }
        // `/explain` shows the fold and whether it ran order-free, kept order, or was redone keeping order (the cost of
        // a literal-key GROUP BY under ORDER BY: two joins instead of one).
        if crate::plan_trace::enabled() {
            let mut tr = crate::plan_trace::Trace::new(patterns, 1);
            tr.note("order", if redone { "redone-kept" } else if order_free { "free" } else { "kept" });
            tr.finish("fold-count", groups.len());
        }
        Some(self.count_table(key_col, out_var, aliases, groups))
    }

    /// One key and one non-DISTINCT COUNT, with further aggregates equal to it as aliases of its count (the COUNT
    /// that HAVING repeats): (key, output variable, counted column or `None` for `COUNT(*)`, aliases).
    #[allow(clippy::type_complexity)]
    fn one_count<'q>(&self, keys: &'q [Variable], aggs: &'q [(Variable, AggregateExpression)])
                     -> Option<(&'q Variable, &'q Variable, Option<usize>, &'q [(Variable, AggregateExpression)])> {
        match (keys, aggs) {
            ([key], [(out_var, first), aliases @ ..]) if aliases.iter().all(|(_, a)| a == first) => match first {
                AggregateExpression::CountSolutions { distinct: false } => Some((key, out_var, None, aliases)),
                AggregateExpression::FunctionCall { name: AggregateFunction::Count, expr: Expression::Variable(x), distinct: false } =>
                    Some((key, out_var, Some(*self.vars.get(x.as_str())?), aliases)),
                _ => None,
            },
            _ => None,
        }
    }

    /// The grouped rows of a one-key COUNT fold: key, count literal, and the count copied into each alias.
    fn count_table(&self, key_col: usize, out_var: &Variable, aliases: &[(Variable, AggregateExpression)], groups: Vec<(TermId, i64)>) -> IdTable {
        let out_col = self.var(out_var);
        let alias_cols: Vec<usize> = aliases.iter().map(|(v, _)| self.var(v)).collect();
        let mut terms: FastMap<i64, TermId> = FastMap::default();
        let mut grouped = IdTable::with_capacity(self.vars.len(), groups.len());
        for (k, count) in groups {
            let mut out = self.empty_row();
            out[key_col] = k;
            out[out_col] = *terms.entry(count).or_insert_with(|| self.intern(&Literal::from(count).into()));
            for &c in &alias_cols { out[c] = out[out_col] }
            grouped.push(&out);
        }
        grouped
    }

    /// #254 L2: an inner Join of two subqueries that each fold one COUNT per key over the same filtered BGP, differing
    /// only in their pushed ranges (BI q3's two adjacent date windows), with one fold over the union of both sides'
    /// objects (`eval_bgp_fold_dual`) instead of two. Each side's Group node gets the table its own `try_fold_group`
    /// would build (same groups and counts; group order is free here) through `DualFold::take`, and the Join is then
    /// evaluated exactly as `eval_op` does. `Err(input)`, having folded nothing, unless `Options::dual_fold`, no count
    /// view provider is configured (a view answers such a Group first), both sides are `Project` over
    /// (Filter|Extend)* over such a Group, the join may reorder groups (as `try_fold_group`'s order-free case), and
    /// every key is an IRI or blank node when an ORDER BY observes them.
    pub(crate) fn try_dual_fold_join(&self, left: &crate::sparql::GraphPattern, right: &crate::sparql::GraphPattern, input: IdTable) -> Result<IdTable, IdTable> {
        let Some(tables) = super::phase::group(|| self.dual_fold_tables(left, right)) else { return Err(input) };
        *self.dual.prepared.borrow_mut() = tables;
        let l = self.eval(left, input);
        let out = if super::scope_safe(right) { self.eval(right, l) } else {
            let r = self.eval(right, self.unit());
            super::phase::join(|| self.join_within_budget(l, r))
        };
        let unused = std::mem::take(&mut *self.dual.prepared.borrow_mut());
        debug_assert!(unused.is_empty(), "a dual-fold table was not consumed");
        Ok(out)
    }

    /// The two Group tables of `try_dual_fold_join`, by Group node address, or `None` when it does not apply.
    fn dual_fold_tables<'p>(&self, left: &'p crate::sparql::GraphPattern, right: &'p crate::sparql::GraphPattern) -> Option<Vec<(usize, IdTable)>> {
        use crate::sparql::GraphPattern;
        if !self.dual.on || self.general_group || self.range_count_provider.is_some() { return None }
        let group_of = |p: &'p GraphPattern| -> Option<&'p GraphPattern> {
            let GraphPattern::Project { inner, .. } = p else { return None };
            let mut q: &GraphPattern = inner;
            loop {
                match q {
                    GraphPattern::Filter { inner, .. } | GraphPattern::Extend { inner, .. } => q = &**inner,
                    GraphPattern::Group { .. } => return Some(q),
                    _ => return None,
                }
            }
        };
        let nodes = [group_of(left)?, group_of(right)?];
        let mut sides = Vec::with_capacity(2);
        for node in nodes {
            let GraphPattern::Group { inner, variables, aggregates } = node else { return None };
            let GraphPattern::Filter { expr, inner: bgp } = &**inner else { return None };
            let GraphPattern::Bgp { patterns } = &**bgp else { return None };
            if crate::conjuncts(expr).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) { return None }
            let (early, late) = self.pushed_filters(expr, bgp);
            if !late.is_empty() || early.is_empty() { return None }
            sides.push((patterns, variables, aggregates, early));
        }
        let (patterns, keys) = (sides[0].0, sides[0].1);
        if sides[1].0 != patterns || sides[1].1 != keys { return None }
        let specs = [self.one_count(keys, sides[0].2)?, self.one_count(keys, sides[1].2)?];
        let w = self.vars.len();
        let key_col = self.var(specs[0].0);
        let needs_total_keys = match &*self.row_order.borrow() {
            crate::RowOrder::Free => false,
            crate::RowOrder::Sliced => return None,
            crate::RowOrder::OrderedBy(order) if order.contains(&key_col) => true,
            crate::RowOrder::OrderedBy(_) => return None,
        };
        let mut positions: [FastMap<TermId, usize>; 2] = Default::default();
        let mut groups: [Vec<(TermId, i64)>; 2] = Default::default();
        let mut held = self.reserve(0);
        let mut seen = 0usize;
        let filters = [sides[0].3.as_slice(), sides[1].3.as_slice()];
        let folded = self.eval_bgp_fold_dual(patterns, filters, &mut |side: usize, rows: &[TermId]| {
            let value_col = specs[side].2;
            for row in rows.chunks_exact(w) {
                if seen.is_multiple_of(4096) { self.check() }
                seen += 1;
                let k = row[key_col];
                let g = &mut groups[side];
                let index = *positions[side].entry(k).or_insert_with(|| {
                    g.push((k, 0));
                    if g.len().is_multiple_of(4096) { Self::resize(&mut held, g.len() as u64 * 2 * (64 + 8 + 32)) }
                    g.len() - 1
                });
                g[index].1 += i64::from(value_col.is_none_or(|c| row[c] != UNBOUND));
            }
        });
        if !folded { return None }
        let total_keys = |g: &[(TermId, i64)]| g.iter().all(|&(k, _)| k == UNBOUND
            || matches!(crate::model::id_tag::of(k), crate::model::id_tag::IRI | crate::model::id_tag::BLANK_NODE));
        // Under an ORDER BY a literal key could tie with another (`1` and `01`): the single-side fold would redo in
        // kept order, so leave both sides to it.
        if needs_total_keys && !groups.iter().all(|g| total_keys(g)) { return None }
        if crate::plan_trace::enabled() {
            let mut tr = crate::plan_trace::Trace::new(patterns, 1);
            tr.note("order", "free");
            tr.finish("fold-count-dual", groups[0].len() + groups[1].len());
        }
        let [g0, g1] = groups;
        Some(vec![(nodes[0] as *const GraphPattern as usize, self.count_table(key_col, specs[0].1, specs[0].3, g0)),
                  (nodes[1] as *const GraphPattern as usize, self.count_table(key_col, specs[1].1, specs[1].3, g1))])
    }

    /// Any other GROUP BY that the ID hash aggregation covers (several keys or none; COUNT, SUM, AVG, MIN, MAX, SAMPLE,
    /// DISTINCT) over a filter-free BGP, aggregated while the BGP joins morsel by morsel (step 3a). The join keeps its
    /// row order: SUM and AVG over doubles, the MIN/MAX/SAMPLE tie rules and the groups' first-appearance order all
    /// depend on the order rows arrive in, so the answer is `try_fast_group`'s over the evaluated rows. Out of budget
    /// where `group_rows` could spill, it gives up (`None`) and the caller evaluates and spills as usual.
    fn fold_fast_group(&self, patterns: &[crate::sparql::TriplePattern], keys: &[Variable], aggs: &[(Variable, AggregateExpression)],
                       run: impl FnOnce(&mut dyn FnMut(&[TermId], usize)) -> bool) -> Option<IdTable> {
        let specs = self.fast_specs(aggs, true)?;
        let kidx: Vec<usize> = keys.iter().map(|v| self.var(v)).collect();
        let grouped = self.in_memory_or_spill(!kidx.is_empty(), || self.fast_group_rows(specs, &kidx, run))??;
        if crate::plan_trace::enabled() {
            let mut tr = crate::plan_trace::Trace::new(patterns, 1);
            tr.note("order", "kept");
            tr.finish("fold-group", grouped.len());
        }
        Some(grouped)
    }

    /// GROUP BY over `[FILTER](Join(left, BGP))`, such as BI q4's NOT EXISTS subquery. `left` is evaluated, then the
    /// BGP is joined sideways from its rows morsel by morsel in the order `eval_bgp_flat` would take for them
    /// (`eval_bgp_fold_rows`), as `eval_op`'s Join does. Each morsel is filtered as `eval_filter` filters a join's
    /// rows (`filter_evaluated`) and aggregated (`fold_fast_group`). Row order is kept, so the answer is the general
    /// path's. `None` (the caller evaluates as usual, `left` once more) when the shape or the BGP's path isn't covered.
    fn fold_join_group(&self, inner: &crate::sparql::GraphPattern, keys: &[Variable], aggs: &[(Variable, AggregateExpression)]) -> Option<IdTable> {
        use crate::sparql::GraphPattern;
        let (filter, join) = match inner { GraphPattern::Filter { expr, inner } => (Some(expr), &**inner), p => (None, p) };
        let GraphPattern::Join { left, right } = join else { return None };
        let GraphPattern::Bgp { patterns } = &**right else { return None };
        // The shape check first, so nothing is evaluated for a GROUP BY the fold can't take.
        self.fast_specs(aggs, true)?;
        let left_rows = self.eval(left, self.unit());
        let w = self.vars.len();
        self.fold_fast_group(patterns, keys, aggs, |add| self.eval_bgp_fold_rows(patterns, left_rows, &mut |rows: &[TermId]| match filter {
            None => add(rows, rows.len() / w),
            Some(e) => { let kept = self.filter_evaluated(e, IdTable::from_flat(w, rows.len() / w, rows.to_vec())); add(kept.flat(), kept.len()) }
        }))
    }

    /// The `Spec` of each aggregate for the ID hash aggregation (`try_fast_group`, `fold_fast_group`); `None` if some
    /// aggregate isn't supported there (an expression other than a plain variable, GROUP_CONCAT, a custom aggregate).
    fn fast_specs<'e>(&self, aggs: &'e [(Variable, AggregateExpression)], expressions: bool) -> Option<Vec<Spec<'e>>> {
        let mut specs = Vec::with_capacity(aggs.len());
        for (v, a) in aggs {
            let out = self.var(v);
            specs.push(match a {
                AggregateExpression::CountSolutions { distinct } => Spec { kind: Kind::CountAll { distinct: *distinct }, col: 0, distinct: *distinct, out, expr: None },
                AggregateExpression::FunctionCall { name, expr: Expression::Variable(x), distinct } => {
                    let col = *self.vars.get(x.as_str())?;
                    let kind = match name {
                        AggregateFunction::Count => Kind::Count,
                        AggregateFunction::Sum => Kind::Sum,
                        AggregateFunction::Avg => Kind::Avg,
                        AggregateFunction::Min => Kind::Min,
                        AggregateFunction::Max => Kind::Max,
                        AggregateFunction::Sample => Kind::Sample,
                        _ => return None,
                    };
                    Spec { kind, col, distinct: *distinct, out, expr: None }
                }
                // SUM/AVG of a pure expression of one variable, e.g. `AVG(xsd:float(xsd:string(?price)))`: its value is
                // a function of that variable's ID, evaluated once per distinct ID (as `try_parallel_expression_group`).
                AggregateExpression::FunctionCall { name: name @ (AggregateFunction::Sum | AggregateFunction::Avg), expr, distinct: false }
                    if expressions && !super::impure(expr) => {
                    let variables = super::expr_vars(expr);
                    let [var] = variables.as_slice() else { return None };
                    let kind = if matches!(name, AggregateFunction::Sum) { Kind::Sum } else { Kind::Avg };
                    Spec { kind, col: *self.vars.get(var)?, distinct: false, out, expr: Some(expr) }
                }
                _ => return None,
            });
        }
        Some(specs)
    }

    /// Fast GROUP BY over already evaluated rows; `None` if some aggregate isn't supported here.
    pub(super) fn try_fast_group(&self, rows: &IdTable, kidx: &[usize], aggs: &[(Variable, AggregateExpression)]) -> Option<IdTable> {
        let specs = self.fast_specs(aggs, false)?;
        if let ([key_col], [Spec { kind, col, distinct: false, out, expr: None }, aliases @ ..]) =
            (kidx, specs.as_slice())
            && aggs[1..].iter().all(|(_, aggregate)| aggregate == &aggs[0].1)
            && let Some(value_col) = match kind {
                Kind::CountAll { distinct: false } => Some(None),
                Kind::Count => Some(Some(*col)),
                _ => None,
            }
        {
            let mut grouped = self.count_one_key(rows.iter(), *key_col, value_col, *out);
            // The input rows and output slots stay intact when HAVING reuses the projected COUNT.
            if !aliases.is_empty() {
                for (i, row) in grouped.iter_mut().enumerate() {
                    if i.is_multiple_of(4096) { self.check() }
                    let count = row[*out];
                    for alias in aliases {
                        row[alias.out] = count;
                    }
                }
            }
            return Some(grouped);
        }
        self.fast_group_rows(specs, kidx, |add| { add(rows.flat(), rows.len()); true })
    }

    /// The ID hash aggregation of `try_fast_group` over the rows `feed` hands to its callback, in that order; `None`
    /// if `feed` returns `false` (it produced no complete input). A folded BGP feeds its rows as it joins them
    /// (`fold_fast_group`), so the same groups come out without the rows ever being held together.
    fn fast_group_rows(&self, specs: Vec<Spec<'_>>, kidx: &[usize], feed: impl FnOnce(&mut dyn FnMut(&[TermId], usize)) -> bool) -> Option<IdTable> {
        let nums: RefCell<FastMap<TermId, Option<Num>>> = RefCell::new(FastMap::default());
        let terms: RefCell<FastMap<TermId, Term>> = RefCell::new(FastMap::default());
        let num = |id: TermId| *nums.borrow_mut().entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
        // A one-variable expression's numeric value per (aggregate, variable ID); past `MEMO_CAP` IDs it is evaluated
        // without being remembered. An evaluation error is `None`, and poisons the SUM/AVG as in `aggregate`.
        let mut expr_nums: Vec<FastMap<TermId, Option<Num>>> = specs.iter().map(|_| FastMap::default()).collect();
        let cmp = |a: TermId, b: TermId| -> Ordering {
            let mut t = terms.borrow_mut();
            let ta = t.entry(a).or_insert_with(|| self.resolve(a)).clone();
            let tb = t.entry(b).or_insert_with(|| self.resolve(b));
            expr::order_cmp(Some(&ta), Some(tb))
        };
        let fresh = || -> Vec<State> {
            specs.iter().map(|s| match s.kind {
                Kind::CountAll { distinct } => State::CountAll(0, distinct.then(FastSet::default)),
                Kind::Count => State::Count(0),
                Kind::Sum | Kind::Avg => State::Sum(Some(Num::Int(0)), 0),
                Kind::Min | Kind::Max | Kind::Sample => State::Best(None),
            }).collect()
        };
        // Per group and aggregate: the distinct values already folded (only for DISTINCT aggregates over a variable).
        let mut groups: Vec<(Vec<TermId>, Vec<State>, Vec<Option<FastSet<TermId>>>)> = Vec::new();
        let mut pos: FastMap<Vec<TermId>, usize> = FastMap::default();
        // One group key (the common case): hash the `TermId` itself, with no per-row key vector.
        let mut pos_one: FastMap<TermId, usize> = FastMap::default();
        let one_key = (kidx.len() == 1).then(|| kidx[0]);
        let mut key: Vec<TermId> = Vec::with_capacity(kidx.len());
        // MIN/MAX per (group, aggregate) that met an error.
        let mut poisoned: Vec<bool> = Vec::new();
        let mut held = self.reserve(0);
        let mut n = 0usize;
        let mut add_row = |r: &[TermId]| {
            if n.is_multiple_of(4096) { self.check() }
            n += 1;
            let found = match one_key {
                Some(k) => pos_one.get(&r[k]).copied(),
                None => {
                    key.clear();
                    key.extend(kidx.iter().map(|&i| r[i]));
                    pos.get(key.as_slice()).copied()
                }
            };
            let g = match found {
                Some(g) => g,
                None => {
                    if let Some(k) = one_key {
                        key.clear();
                        key.push(r[k]);
                        pos_one.insert(r[k], groups.len());
                    } else {
                        pos.insert(key.clone(), groups.len());
                    }
                    let seen = specs.iter().map(|s| (s.distinct && !matches!(s.kind, Kind::CountAll { .. })).then(FastSet::default)).collect();
                    groups.push((key.clone(), fresh(), seen));
                    // A key, its aggregate states and a table entry per group, charged every 4096 groups.
                    if groups.len().is_multiple_of(4096) { Self::resize(&mut held, groups.len() as u64 * (64 + 8 * kidx.len() as u64 + 32 * specs.len() as u64)) }
                    poisoned.extend(std::iter::repeat_n(false, specs.len()));
                    groups.len() - 1
                }
            };
            let (_, states, seen) = &mut groups[g];
            for (i, s) in specs.iter().enumerate() {
                if let State::CountAll(n, set) = &mut states[i] {
                    // Look the row up by slice first: a repeated row costs a hash, not an allocation.
                    match set { Some(set) => if !set.contains(r) { set.insert(r.to_vec()); }, None => *n += 1 }
                    continue;
                }
                let id = r[s.col];
                if let (Some(e), State::Sum(acc, n)) = (s.expr, &mut states[i]) {
                    let memo = &mut expr_nums[i];
                    let x = match memo.get(&id) {
                        Some(&x) => x,
                        None => {
                            let x = self.value(e, r).as_ref().and_then(expr::term_num);
                            if memo.len() < super::MEMO_CAP { memo.insert(id, x); }
                            x
                        }
                    };
                    *n += 1;
                    *acc = match (*acc, x) { (Some(a), Some(x)) => expr::num_add(a, x), _ => None };
                    continue;
                }
                if id == UNBOUND {
                    // An unbound value is an evaluation error: it poisons SUM/AVG/MIN/MAX (COUNT and SAMPLE skip it).
                    match (&mut states[i], s.kind) {
                        (State::Sum(acc, _), _) => *acc = None,
                        (State::Best(_), Kind::Min | Kind::Max) => poisoned[g * specs.len() + i] = true,
                        _ => {}
                    }
                    continue;
                }
                if let Some(set) = &mut seen[i] && !set.insert(id) { continue }
                match (&mut states[i], s.kind) {
                    (State::Count(n), _) => *n += 1,
                    (State::Sum(acc, n), _) => {
                        *n += 1;
                        *acc = match (*acc, num(id)) { (Some(a), Some(x)) => expr::num_add(a, x), _ => None };
                    }
                    (State::Best(best), Kind::Min) => if best.is_none_or(|b| cmp(id, b) == Ordering::Less) { *best = Some(id) },
                    (State::Best(best), Kind::Max) => if best.is_none_or(|b| cmp(id, b) != Ordering::Less) { *best = Some(id) },
                    (State::Best(best), _) if best.is_none() => { *best = Some(id) },
                    _ => {}
                }
            }
        };
        // `feed` hands over whole batches (`n` rows, flat): one dynamic call per batch, the per-row loop inlined. The
        // row width comes from the batch, and width-0 rows (no stored columns) are counted.
        let mut add = |flat: &[TermId], n: usize| {
            let rw = flat.len().checked_div(n).unwrap_or(0);
            if rw == 0 { for _ in 0..n { add_row(&[]) } } else { for r in flat.chunks_exact(rw) { add_row(r) } }
        };
        if !feed(&mut add) { return None }
        if groups.is_empty() && kidx.is_empty() {
            groups.push((vec![], fresh(), specs.iter().map(|_| None).collect()));
            poisoned.extend(std::iter::repeat_n(false, specs.len()));
        }
        let nspec = specs.len();
        let mut grouped = IdTable::with_capacity(self.vars.len(), groups.len());
        for (gi, (k, states, _)) in groups.into_iter().enumerate() {
            let mut out = self.empty_row();
            for (i, &ki) in kidx.iter().enumerate() { out[ki] = k[i]; }
            for (si, (s, st)) in specs.iter().zip(states).enumerate() {
                let v: Option<TermId> = match (st, s.kind) {
                    (State::CountAll(n, set), _) => Some(self.intern(&Literal::from(set.map_or(n, |s| s.len() as u64) as i64).into())),
                    (State::Count(n), _) => Some(self.intern(&Literal::from(n as i64).into())),
                    (State::Sum(acc, _), Kind::Sum) => acc.map(|a| self.intern(&a.term())),
                    (State::Sum(acc, n), _) => {
                        // AVG: 0 for an empty group, else sum / n with `arith('/')` typing.
                        if acc.is_none() { None }
                        else if n == 0 { Some(self.intern(&Literal::from(0i64).into())) }
                        else { acc.and_then(|a| expr::num_div_count(a, n as i64)).map(|q| self.intern(&q.term())) }
                    }
                    (State::Best(_), Kind::Min | Kind::Max) if poisoned[gi * nspec + si] => None,
                    (State::Best(b), _) => b,
                };
                if let Some(v) = v { out[s.out] = v }
            }
            grouped.push(&out);
        }
        Some(grouped)
    }
}
