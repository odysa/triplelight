//! Eager anti-join aggregation (Yan & Larson, VLDB '94) for BSBM BI Q4-style analytical queries on the default graph.
//!
//! Target shape:
//! ```sparql
//! SELECT ?g (AVG(xsd:float(xsd:string(?v))) AS ?avg) WHERE {
//!     { SELECT DISTINCT ?g WHERE { ... } }
//!     ... ?k ... ?v ...
//!     FILTER [NOT] EXISTS { ?k <p_e> ?g }   # or { ?g <p_e> ?k }
//! } GROUP BY ?g
//! ```
//! Instead of evaluating `right` once per group (`|G| × |R|`), we:
//! 1. Evaluate `left` once to collect distinct non-`UNBOUND` group keys `G`.
//! 2. Evaluate `right` once via `eval_bgp_filtered_flat` into a flat buffer.
//! 3. Pre-evaluate the aggregate argument expression at most once per unique `?v` `TermId`, and pre-aggregate partial
//!    states per hub key `?k` (`IdMap<u64>` for `COUNT`/`COUNT(*)`, `IdMap<KSum>` for `SUM`/`AVG`).
//! 4. For each `g_id` in `G` (in parallel via Rayon when `G.len() >= 4 && rayon::current_num_threads() >= 2`), scan
//!    `pat_e` on `(p_e, g_id)` (`Perm::Pos` or `Perm::Pso`) to find the matching hub keys and fold:
//!    - For `COUNT`/`COUNT(*)`, use `O(deg(g))` subtraction from the global total (`NOT EXISTS`) or direct sum
//!      (`EXISTS`).
//!    - For `SUM`/`AVG`, fold surviving hub keys in sorted `k_id` order (`K \ excluded` for `NOT EXISTS`,
//!      `K ∩ matched` for `EXISTS`) without subtraction so floating-point precision, `INF`, `NaN`, and errors stay exact.
//! 5. Materialize surviving non-empty groups (only groups with at least one surviving join row exist in SPARQL).
mod ordered;
use super::super::{expr, expr_vars, impure, storage_failure, triple_term_free, Ctx, Row, MEMO_CAP, UNBOUND};
use crate::id_hash::{FastMap, FastSet, IdMap};
use crate::model::{Perm, TermId};
use crate::sparql::{
    AggregateExpression, AggregateFunction, Expression, GraphPattern, NamedNodePattern, TermPattern, TriplePattern,
};
use crate::storage::{Probe, Snapshot};
use expr::Num;
use rayon::prelude::*;
use triplelight_rdf::{Literal, NamedNode, Variable};

/// Minimum number of groups to dispatch per-group index scans and folds across Rayon workers.
const PARALLEL_GROUP_THRESHOLD: usize = 4;

/// Approximate heap bytes per hub-key entry in `by_k`.
const KEY_ENTRY_BYTES: u64 = 48;

#[derive(Clone, Copy)]
enum AggKind {
    CountAll,
    Count,
    Sum,
    Avg,
}

#[derive(Clone, Copy)]
enum AggArg<'e> {
    None,
    Var(usize),
    Expr { col: usize, expr: &'e Expression },
}

struct AntiJoinPlan<'a> {
    left: &'a GraphPattern,
    right_pats: &'a [TriplePattern],
    key_col: usize,
    out_col: usize,
    k_col: usize,
    pred: &'a NamedNode,
    /// `Perm::Pos` when `pat_e` is `(?k, p_e, ?g)`; `Perm::Pso` when `pat_e` is `(?g, p_e, ?k)`.
    perm: Perm,
    /// `true` for `FILTER NOT EXISTS`, `false` for `FILTER EXISTS`.
    negated: bool,
    kind: AggKind,
    arg: AggArg<'a>,
}

/// Per-hub-key partial state for `SUM` / `AVG`.
#[derive(Clone, Copy)]
struct KSum {
    /// Total surviving rows from `right` for this hub key (always >= 1).
    rows: u64,
    /// Count of non-error numeric values (equals `rows` whenever `sum.is_some()`).
    valid: u64,
    /// Running partial sum; `None` once an error, non-numeric value, or integer overflow occurred for this key.
    sum: Option<Num>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    #[inline]
    fn ksum_default() -> KSum {
        KSum { rows: 0, valid: 0, sum: Some(Num::Int(0)) }
    }

    #[inline]
    fn ksum_push(ksum: &mut KSum, val: Option<Num>) {
        ksum.rows += 1;
        match val {
            Some(x) => {
                ksum.valid += 1;
                ksum.sum = ksum.sum.and_then(|acc| expr::num_add(acc, x));
            }
            None => ksum.sum = None,
        }
    }

    #[inline]
    fn ksum_merge(dst: &mut KSum, src: KSum) {
        dst.rows += src.rows;
        dst.valid += src.valid;
        dst.sum = match (dst.sum, src.sum) {
            (Some(a), Some(b)) => expr::num_add(a, b),
            _ => None,
        };
    }

    /// Variables exported by `p`, or `None` if `p` contains a construct we decline to analyze.
    fn visible_vars(p: &GraphPattern) -> Option<FastSet<String>> {
        let mut out = FastSet::default();
        Self::collect_visible_vars(p, &mut out).then_some(out)
    }

    fn collect_visible_vars(p: &GraphPattern, out: &mut FastSet<String>) -> bool {
        match p {
            GraphPattern::Bgp { patterns } => {
                for t in patterns {
                    if !Self::collect_term_pattern_var(&t.subject, out)
                        || !Self::collect_term_pattern_var(&t.object, out)
                    {
                        return false;
                    }
                    if let NamedNodePattern::Variable(v) = &t.predicate {
                        out.insert(v.as_str().to_string());
                    }
                }
                true
            }
            GraphPattern::Project { variables, .. } | GraphPattern::Values { variables, .. } => {
                for v in variables {
                    out.insert(v.as_str().to_string());
                }
                true
            }
            GraphPattern::Group { variables, aggregates, .. } => {
                for v in variables {
                    out.insert(v.as_str().to_string());
                }
                for (v, _) in aggregates {
                    out.insert(v.as_str().to_string());
                }
                true
            }
            GraphPattern::Extend { inner, variable, .. } => {
                out.insert(variable.as_str().to_string());
                Self::collect_visible_vars(inner, out)
            }
            GraphPattern::Distinct { inner }
            | GraphPattern::Reduced { inner }
            | GraphPattern::OrderBy { inner, .. }
            | GraphPattern::Slice { inner, .. }
            | GraphPattern::Filter { inner, .. } => Self::collect_visible_vars(inner, out),
            GraphPattern::Join { left, right }
            | GraphPattern::Union { left, right }
            | GraphPattern::LeftJoin { left, right, .. } => {
                Self::collect_visible_vars(left, out) && Self::collect_visible_vars(right, out)
            }
            GraphPattern::Minus { left, .. } => Self::collect_visible_vars(left, out),
            GraphPattern::Graph { name, inner } => {
                if let NamedNodePattern::Variable(v) = name {
                    out.insert(v.as_str().to_string());
                }
                Self::collect_visible_vars(inner, out)
            }
            GraphPattern::Path { subject, object, .. } => {
                Self::collect_term_pattern_var(subject, out) && Self::collect_term_pattern_var(object, out)
            }
            GraphPattern::Service { .. } => false,
        }
    }

    fn collect_term_pattern_var(tp: &TermPattern, out: &mut FastSet<String>) -> bool {
        match tp {
            TermPattern::Variable(v) => {
                out.insert(v.as_str().to_string());
                true
            }
            TermPattern::BlankNode(b) => {
                out.insert(format!("_:b{}", b.as_str()));
                true
            }
            #[cfg(feature = "rdf-12")]
            TermPattern::Triple(_) => false,
            _ => true,
        }
    }

    /// Eagerly evaluates `GROUP BY ?g` over `Join(left, right)` filtered by `[NOT] EXISTS { ?k <p_e> ?g }` (or the
    /// reversed orientation), eliminating the `|G| × |R|` blowup. Returns `None` when the pattern is ineligible or
    /// falls back to the general evaluator (e.g. `UNBOUND` or duplicate group keys in `left`, or `UNBOUND` hub keys
    /// in `right`).
    pub(super) fn try_anti_join_group(
        &self,
        inner: &GraphPattern,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<Vec<Row>> {
        if self.general_group || self.forced_spill(usize::MAX) {
            return None;
        }
        let plan = self.match_anti_join_plan(inner, keys, aggs, input)?;
        self.check();

        // Short-circuit if the EXISTS predicate does not occur in the dictionary at all.
        let pred_id = self.lookup(&plan.pred.clone().into());
        if pred_id.is_none() && !plan.negated {
            return Some(Vec::new());
        }

        // Step 1: evaluate `left` once to collect distinct non-UNBOUND group keys `G`.
        let left_rows = self.eval(plan.left, vec![self.empty_row()]);
        if left_rows.is_empty() {
            return Some(Vec::new());
        }
        let mut seen_g: FastSet<TermId> = FastSet::with_capacity_and_hasher(left_rows.len(), Default::default());
        let mut group_ids: Vec<TermId> = Vec::with_capacity(left_rows.len());
        for (i, row) in left_rows.iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let g_id = row[plan.key_col];
            if g_id == UNBOUND || !seen_g.insert(g_id) {
                return None;
            }
            group_ids.push(g_id);
        }
        drop(seen_g);
        drop(left_rows);

        // Step 2: evaluate `right` ONCE with an all-unbound input row.
        let w = self.vars.len();
        let mut right_flat = self.eval_bgp_filtered_flat(plan.right_pats, vec![self.empty_row()], &[]);
        let row_count = right_flat.len() / w;
        if row_count == 0 {
            return Some(Vec::new());
        }
        self.fits(row_count as u64 * self.row_bytes());

        // Steps 3–5: dispatch by aggregate kind.
        match plan.kind {
            AggKind::CountAll | AggKind::Count => {
                self.eval_anti_join_count(&plan, pred_id, &group_ids, &right_flat, w)
            }
            AggKind::Sum | AggKind::Avg => {
                // This eager fold consumes the right relation before the
                // general grouping operator has a chance to restore its order.
                let order = self.scan_order(plan.right_pats, input).map(|order| order.probe());
                self.restore_fold_order(order, &mut right_flat, w, |chunk| chunk);
                self.eval_anti_join_sum_avg(&plan, pred_id, &group_ids, &right_flat, w)
            }
        }
    }

    fn match_anti_join_plan<'p>(
        &self,
        inner: &'p GraphPattern,
        keys: &[Variable],
        aggs: &'p [(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<AntiJoinPlan<'p>> {
        if self.general_group
            || self.data.get().is_some()
            || input.len() != 1
            || input[0].iter().any(|&id| id != UNBOUND)
        {
            return None;
        }
        let [key_var] = keys else { return None };
        let [(out_var, agg)] = aggs else { return None };
        let key_col = *self.vars.get(key_var.as_str())?;
        let out_col = *self.vars.get(out_var.as_str())?;

        // Match `Filter { expr: [Not(]Exists(Bgp([pat_e]))[)], inner: Join { left, right: Bgp(right_pats) } }`.
        let GraphPattern::Filter { expr: filter_expr, inner: filter_inner } = inner else {
            return None;
        };
        let (negated, exists_pat) = match filter_expr {
            Expression::Not(e) => match e.as_ref() {
                Expression::Exists(p) => (true, p.as_ref()),
                _ => return None,
            },
            Expression::Exists(p) => (false, p.as_ref()),
            _ => return None,
        };
        let GraphPattern::Bgp { patterns: exists_pats } = exists_pat else {
            return None;
        };
        let [pat_e] = exists_pats.as_slice() else {
            return None;
        };
        if !triple_term_free(exists_pats) {
            return None;
        }
        let NamedNodePattern::NamedNode(pred) = &pat_e.predicate else {
            return None;
        };
        let (TermPattern::Variable(s_var), TermPattern::Variable(o_var)) = (&pat_e.subject, &pat_e.object) else {
            return None;
        };
        if s_var == o_var {
            return None;
        }
        let (k_var, perm) = if s_var == key_var {
            (o_var, Perm::Pso)
        } else if o_var == key_var {
            (s_var, Perm::Pos)
        } else {
            return None;
        };
        let k_col = *self.vars.get(k_var.as_str())?;

        let GraphPattern::Join { left, right } = filter_inner.as_ref() else {
            return None;
        };
        let GraphPattern::Bgp { patterns: right_pats } = right.as_ref() else {
            return None;
        };
        if right_pats.is_empty() || !triple_term_free(right_pats) {
            return None;
        }

        // Match aggregate kind and argument (non-DISTINCT COUNT(*)/COUNT/SUM/AVG over bare var or pure 1-var expr).
        let (kind, arg, agg_var_name) = match agg {
            AggregateExpression::CountSolutions { distinct: false } => (AggKind::CountAll, AggArg::None, None),
            AggregateExpression::FunctionCall { name, expr, distinct: false } => {
                let kind = match name {
                    AggregateFunction::Count => AggKind::Count,
                    AggregateFunction::Sum => AggKind::Sum,
                    AggregateFunction::Avg => AggKind::Avg,
                    _ => return None,
                };
                match expr {
                    Expression::Variable(v) => {
                        let col = *self.vars.get(v.as_str())?;
                        (kind, AggArg::Var(col), Some(v.as_str().to_string()))
                    }
                    e if !impure(e) => {
                        let vars = expr_vars(e);
                        let [v] = vars.as_slice() else { return None };
                        let col = *self.vars.get(v.as_str())?;
                        (kind, AggArg::Expr { col, expr: e }, Some(v.clone()))
                    }
                    _ => return None,
                }
            }
            _ => return None,
        };

        // Check variable disjointness and membership.
        let right_vars = Self::visible_vars(right)?;
        if right_vars.contains(key_var.as_str()) || !right_vars.contains(k_var.as_str()) {
            return None;
        }
        if let Some(ref v) = agg_var_name && !right_vars.contains(v.as_str()) {
            return None;
        }
        let left_vars = Self::visible_vars(left)?;
        if !left_vars.contains(key_var.as_str()) || left_vars.iter().any(|v| right_vars.contains(v.as_str())) {
            return None;
        }

        Some(AntiJoinPlan {
            left,
            right_pats,
            key_col,
            out_col,
            k_col,
            pred,
            perm,
            negated,
            kind,
            arg,
        })
    }

    fn eval_anti_join_count(
        &self,
        plan: &AntiJoinPlan<'_>,
        pred_id: Option<TermId>,
        group_ids: &[TermId],
        right_flat: &[TermId],
        w: usize,
    ) -> Option<Vec<Row>> {
        let row_est = if self.budget.is_some() { 0 } else { (right_flat.len() / w).min(1 << 16) };
        let mut by_k: IdMap<u64> = IdMap::with_capacity_and_hasher(row_est, Default::default());
        let mut expr_memo: IdMap<bool> = IdMap::default();
        let mut last_expr: (TermId, bool) = (UNBOUND, false);
        let mut expr_row = match plan.arg {
            AggArg::Expr { .. } => self.empty_row(),
            _ => Vec::new(),
        };
        let mut held = self.reserve(0);
        let mut total_count: u64 = 0;

        for (i, row) in right_flat.chunks_exact(w).enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let k_id = row[plan.k_col];
            if k_id == UNBOUND {
                return None;
            }
            let defined = match plan.arg {
                AggArg::None => true,
                AggArg::Var(col) => row[col] != UNBOUND,
                AggArg::Expr { col, expr } => {
                    let v_id = row[col];
                    if last_expr.0 == v_id {
                        last_expr.1
                    } else {
                        let v = if let Some(&v) = expr_memo.get(&v_id) {
                            v
                        } else {
                            expr_row[col] = v_id;
                            let v = self.value(expr, &expr_row).is_some();
                            if expr_memo.len() < MEMO_CAP {
                                expr_memo.insert(v_id, v);
                            }
                            v
                        };
                        last_expr = (v_id, v);
                        v
                    }
                }
            };
            total_count += u64::from(defined);
            let entry = by_k.entry(k_id);
            let vacant = matches!(entry, std::collections::hash_map::Entry::Vacant(_));
            *entry.or_insert(0) += u64::from(defined);
            if vacant && by_k.len().is_multiple_of(4096) {
                Self::resize(&mut held, by_k.len() as u64 * KEY_ENTRY_BYTES);
            }
        }
        Self::resize(&mut held, by_k.len() as u64 * KEY_ENTRY_BYTES);

        let total_keys = by_k.len() as u64;
        if total_keys == 0 {
            return Some(Vec::new());
        }

        let results: Vec<Option<(TermId, u64)>> = match pred_id {
            None => {
                // Only reached when `plan.negated` (`EXISTS` already returned empty earlier).
                group_ids.iter().map(|&g_id| Some((g_id, total_count))).collect()
            }
            Some(p_e_id) => {
                let snap = self.snap;
                let perm = plan.perm;
                let negated = plan.negated;
                let interrupt = self.interrupt;
                let eval_one = |probe: &mut dyn Probe, seen: &mut FastSet<TermId>, g_id: TermId| {
                    if let Some(intr) = interrupt {
                        intr.check();
                    }
                    seen.clear();
                    let mut matched_keys = 0u64;
                    let mut matched_count = 0u64;
                    super::visit(probe, &[p_e_id, g_id], |k_id| {
                        if let Some(&c) = by_k.get(&k_id) && seen.insert(k_id) {
                            matched_keys += 1;
                            matched_count += c;
                        }
                    });
                    if negated {
                        let surv_keys = total_keys - matched_keys;
                        (surv_keys > 0).then_some((g_id, total_count - matched_count))
                    } else {
                        (matched_keys > 0).then_some((g_id, matched_count))
                    }
                };
                if group_ids.len() >= PARALLEL_GROUP_THRESHOLD && rayon::current_num_threads() >= 2 {
                    group_ids
                        .par_iter()
                        .map_init(
                            || (snap.probe(perm), FastSet::default()),
                            |(probe, seen), &g_id| eval_one(probe.as_mut(), seen, g_id),
                        )
                        .collect()
                } else {
                    let mut probe = snap.probe(perm);
                    let mut seen = FastSet::default();
                    group_ids.iter().map(|&g_id| eval_one(probe.as_mut(), &mut seen, g_id)).collect()
                }
            }
        };

        let mut count_terms: FastMap<i64, TermId> = FastMap::default();
        let mut out = Vec::with_capacity(results.len());
        for item in results.into_iter().flatten() {
            let (g_id, count) = item;
            let mut row = self.empty_row();
            row[plan.key_col] = g_id;
            let c = count as i64;
            row[plan.out_col] = *count_terms.entry(c).or_insert_with(|| self.intern(&Literal::from(c).into()));
            out.push(row);
        }
        Some(out)
    }

    /// When only a small fraction of hubs survive, transpose the membership
    /// test. One word per hub encodes all groups. Exact prefix counts bound
    /// both directions, so a high-degree hub cannot force a full expansion.
    fn hub_masks(
        &self,
        pred: TermId,
        perm: Perm,
        groups: &[TermId],
        hubs: &[(TermId, KSum)],
    ) -> Option<Vec<u64>> {
        if self.budget.is_some() || !(4..=64).contains(&groups.len()) || hubs.len() > 8192 {
            return None;
        }
        let reverse = match perm {
            Perm::Pos => Perm::Pso,
            Perm::Pso => Perm::Pos,
            _ => unreachable!(),
        };
        let mut forward = self.snap.probe(perm);
        let edges: u64 = groups.iter().map(|&g| {
            forward.count(&[pred, g]).unwrap_or_else(|e| storage_failure(e))
        }).sum();
        let mut remaining = (edges / 4).checked_sub(8 * hubs.len() as u64)?;
        let bits: IdMap<u64> = groups.iter().enumerate().map(|(i, &g)| (g, 1u64 << i)).collect();
        let mut probe = self.snap.probe(reverse);
        let mut masks = Vec::with_capacity(hubs.len());
        for &(id, _) in hubs {
            if masks.len().is_multiple_of(256) { self.check(); }
            let prefix = [pred, id];
            remaining = remaining.checked_sub(probe.count(&prefix).unwrap_or_else(|e| storage_failure(e)))?;
            let mut mask = 0;
            super::visit(probe.as_mut(), &prefix, |g| mask |= bits.get(&g).copied().unwrap_or(0));
            masks.push(mask);
        }
        Some(masks)
    }

    /// Resolve the algebra and the variable layout here. Ordered replay
    /// only consumes typed events and returns numeric groups.
    fn ordered_fold(&self, plan: &AntiJoinPlan<'_>, groups: usize, rows: usize) -> Option<ordered::Ordered<'_>> {
        if groups == 0 || rows == 0 { return None; }
        self.snap.iri_source_order(&mut []).unwrap_or_else(|e| storage_failure(e))?;
        let mut witness = None;
        for pattern in plan.right_pats {
            if let TermPattern::Variable(v) = &pattern.subject {
                let col = self.var(v);
                if col != plan.k_col && witness.replace(col).is_some_and(|prior| prior != col) { return None; }
            }
        }
        ordered::Ordered::new(witness?, rows, groups, self.budget)
    }

    fn charge_hubs(held: &mut Option<crate::Reservation<'_>>, ordered: &mut Option<ordered::Ordered<'_>>, hubs: usize) {
        let bytes = hubs as u64 * KEY_ENTRY_BYTES;
        if let Some(charge) = held && charge.try_resize(bytes).is_err() {
            // Ordered replay is opportunistic. Keep the original aggregate's
            // memory envelope available even as the hub table grows.
            *ordered = None;
            Self::resize(held, bytes);
        }
    }

    fn eval_anti_join_sum_avg(
        &self,
        plan: &AntiJoinPlan<'_>,
        pred_id: Option<TermId>,
        group_ids: &[TermId],
        right_flat: &[TermId],
        w: usize,
    ) -> Option<Vec<Row>> {
        let row_est = if self.budget.is_some() { 0 } else { (right_flat.len() / w).min(1 << 16) };
        let mut ordered = None;
        let mut by_k: IdMap<KSum> = IdMap::with_capacity_and_hasher(row_est, Default::default());
        let mut num_memo: IdMap<Option<Num>> = IdMap::default();
        let mut last_num: (TermId, Option<Num>) = (UNBOUND, None);
        let mut expr_row = match plan.arg {
            AggArg::Expr { .. } => self.empty_row(),
            _ => Vec::new(),
        };
        let mut held = self.reserve(0);

        for (i, row) in right_flat.chunks_exact(w).enumerate() {
            if i.is_multiple_of(4096) {
                self.check();
            }
            let k_id = row[plan.k_col];
            if k_id == UNBOUND {
                return None;
            }
            let val: Option<Num> = match plan.arg {
                AggArg::None => unreachable!("SUM/AVG always have an argument"),
                AggArg::Var(col) => {
                    let v_id = row[col];
                    if v_id == UNBOUND {
                        None
                    } else if last_num.0 == v_id {
                        last_num.1
                    } else {
                        let v = if let Some(&v) = num_memo.get(&v_id) {
                            v
                        } else {
                            let v = self.decode_num_id(v_id);
                            if num_memo.len() < MEMO_CAP {
                                num_memo.insert(v_id, v);
                            }
                            v
                        };
                        last_num = (v_id, v);
                        v
                    }
                }
                AggArg::Expr { col, expr } => {
                    let v_id = row[col];
                    if last_num.0 == v_id {
                        last_num.1
                    } else {
                        let v = if let Some(&v) = num_memo.get(&v_id) {
                            v
                        } else {
                            expr_row[col] = v_id;
                            let v = self.value(expr, &expr_row).as_ref().and_then(expr::term_num);
                            if num_memo.len() < MEMO_CAP {
                                num_memo.insert(v_id, v);
                            }
                            v
                        };
                        last_num = (v_id, v);
                        v
                    }
                }
            };
            let entry = by_k.entry(k_id);
            let vacant = matches!(entry, std::collections::hash_map::Entry::Vacant(_));
            if i == 0 && matches!(val, Some(Num::Flt(_))) {
                ordered = self.ordered_fold(plan, group_ids.len(), right_flat.len() / w);
            }
            if ordered.as_mut().is_some_and(|o| !o.push(k_id, row, val)) { ordered = None; }
            Self::ksum_push(entry.or_insert_with(Self::ksum_default), val);
            if vacant && by_k.len().is_multiple_of(4096) {
                Self::charge_hubs(&mut held, &mut ordered, by_k.len());
            }
        }
        Self::charge_hubs(&mut held, &mut ordered, by_k.len());

        if by_k.is_empty() {
            return Some(Vec::new());
        }

        if let Some(mut events) = ordered
            && let Some(values) = events.finish(self.snap, || self.check(), plan, pred_id, group_ids) {
            return Some(self.anti_rows(plan, values.into_iter().map(|(g, v)| (g, Some(v)))));
        }

        // Deterministic hub-key order ensures reproducible floating-point folds and contiguous scans for NOT EXISTS.
        let mut k_entries: Vec<(TermId, KSum)> = by_k.iter().map(|(&k, &ks)| (k, ks)).collect();
        k_entries.sort_unstable_by_key(|&(k, _)| k);

        let mut global = Self::ksum_default();
        for &(_, ks) in &k_entries {
            Self::ksum_merge(&mut global, ks);
        }

        let finalize = |ks: KSum| -> Option<Num> {
            match plan.kind {
                AggKind::Sum => ks.sum,
                AggKind::Avg => {
                    if ks.sum.is_none() {
                        None
                    } else if ks.valid == 0 {
                        Some(Num::Int(0))
                    } else {
                        ks.sum.and_then(|s| expr::num_div_count(s, ks.valid as i64))
                    }
                }
                _ => unreachable!(),
            }
        };

        let results: Vec<Option<(TermId, Option<Num>)>> = match pred_id {
            None => {
                // Only reached when `plan.negated` (`EXISTS` already returned empty earlier).
                let val = finalize(global);
                group_ids.iter().map(|&g_id| Some((g_id, val))).collect()
            }
            Some(p_e_id) => {
                let snap = self.snap;
                let perm = plan.perm;
                let negated = plan.negated;
                let interrupt = self.interrupt;
                let masks = self.hub_masks(p_e_id, perm, group_ids, &k_entries);
                let eval_one = |probe: &mut dyn Probe, seen: &mut FastSet<TermId>, matched: &mut Vec<TermId>, (i, &g_id): (usize, &TermId)| {
                    if let Some(intr) = interrupt {
                        intr.check();
                    }
                    if let Some(masks) = &masks {
                        let mut acc = Self::ksum_default();
                        for (&mask, &(_, ks)) in masks.iter().zip(&k_entries) {
                            if (mask & (1 << i) != 0) != negated {
                                Self::ksum_merge(&mut acc, ks);
                            }
                        }
                        return (acc.rows > 0).then(|| (g_id, finalize(acc)));
                    }
                    matched.clear();
                    if negated {
                        // Collect excluded hub keys, sort/dedup once, and merge-walk `k_entries` with zero hashing.
                        super::visit(probe, &[p_e_id, g_id], |k_id| {
                            if by_k.contains_key(&k_id) {
                                matched.push(k_id);
                            }
                        });
                        if matched.is_empty() {
                            return Some((g_id, finalize(global)));
                        }
                        if matched.windows(2).any(|p| p[0] >= p[1]) {
                            matched.sort_unstable();
                            matched.dedup();
                        }
                        if matched.len() == k_entries.len() {
                            return None;
                        }
                        let mut acc = Self::ksum_default();
                        let mut mi = 0usize;
                        for &(k_id, ks) in &k_entries {
                            if let Some(&excl) = matched.get(mi) && excl == k_id {
                                mi += 1;
                                continue;
                            }
                            Self::ksum_merge(&mut acc, ks);
                        }
                        (acc.rows > 0).then(|| (g_id, finalize(acc)))
                    } else {
                        seen.clear();
                        super::visit(probe, &[p_e_id, g_id], |k_id| {
                            if by_k.contains_key(&k_id) && seen.insert(k_id) {
                                matched.push(k_id);
                            }
                        });
                        if matched.is_empty() {
                            return None;
                        }
                        if matched.windows(2).any(|p| p[0] > p[1]) {
                            matched.sort_unstable();
                        }
                        let mut acc = Self::ksum_default();
                        for &k_id in matched.iter() {
                            Self::ksum_merge(&mut acc, by_k[&k_id]);
                        }
                        Some((g_id, finalize(acc)))
                    }
                };
                if group_ids.len() >= PARALLEL_GROUP_THRESHOLD && rayon::current_num_threads() >= 2 {
                    group_ids
                        .par_iter().enumerate()
                        .map_init(
                            || (snap.probe(perm), FastSet::default(), Vec::new()),
                            |(probe, seen, matched), group| eval_one(probe.as_mut(), seen, matched, group),
                        )
                        .collect()
                } else {
                    let mut probe = snap.probe(perm);
                    let mut seen = FastSet::default();
                    let mut matched = Vec::new();
                    group_ids
                        .iter().enumerate()
                        .map(|group| eval_one(probe.as_mut(), &mut seen, &mut matched, group))
                        .collect()
                }
            }
        };

        Some(self.anti_rows(plan, results.into_iter().flatten()))
    }

    fn anti_rows(&self, plan: &AntiJoinPlan<'_>, groups: impl Iterator<Item = (TermId, Option<Num>)>) -> Vec<Row> {
        let mut out = Vec::with_capacity(groups.size_hint().0);
        for (g_id, val) in groups {
            let mut row = self.empty_row();
            row[plan.key_col] = g_id;
            if let Some(n) = val {
                row[plan.out_col] = self.intern(&n.term());
            }
            out.push(row);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use crate::model::{Perm, TermId, TripleBatch};
    use crate::plan_trace;
    use crate::storage::{Dictionary, Snapshot, StorageError};
    use crate::{query_with, Options, QueryResult};
    use std::collections::HashMap;
    use triplelight_rdf::{Literal, NamedNode, Term, TermRef};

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
                    let mut rows: Vec<[TermId; 3]> = raw.iter().map(|r| [r[o[0]], r[o[1]], r[o[2]]]).collect();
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
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            let rows = self.range(perm, prefix);
            let k = prefix.len();
            let idx = rows.partition_point(|r| r[k] < target);
            Ok(rows.get(idx).map(|r| r[k]))
        }
    }

    fn iri(s: &str) -> Term {
        Term::NamedNode(NamedNode::new_unchecked(s))
    }

    fn str_lit(s: &str) -> Term {
        Term::Literal(Literal::new_simple_literal(s))
    }

    fn int_lit(n: i64) -> Term {
        Term::Literal(Literal::from(n))
    }

    fn sorted_rows(res: QueryResult) -> Vec<Vec<Option<Term>>> {
        let QueryResult::Solutions { rows, .. } = res else {
            panic!("expected solutions")
        };
        let mut out = rows;
        out.sort_by(|a, b| {
            let sa: Vec<String> = a.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            let sb: Vec<String> = b.iter().map(|t| t.as_ref().map_or_else(String::new, ToString::to_string)).collect();
            sa.cmp(&sb)
        });
        out
    }

    fn assert_matches_general(snap: &MemSnap, query: &str) -> Vec<Vec<Option<Term>>> {
        assert_anti_join_path(snap, query, true)
    }

    fn assert_anti_join_path(snap: &MemSnap, query: &str, expect_fast: bool) -> Vec<Vec<Option<Term>>> {
        let (fast_res, fast_lines) = plan_trace::capture(|| query_with(snap, query, &Options::default()).unwrap());
        let (general_res, general_lines) = plan_trace::capture(|| {
            query_with(snap, query, &Options { general_group: true, ..Options::default() }).unwrap()
        });
        let fast = sorted_rows(fast_res);
        let general = sorted_rows(general_res);
        assert_eq!(fast, general, "anti-join fast path diverged from general_group for:\n{query}");
        let has_exists_bgp = |lines: &[String]| lines.len() >= 3 || lines.iter().any(|l| l.contains("patterns=1 in=1 out=0"));
        assert!(
            general_lines.len() >= 2,
            "expected general trace lines, got: {general_lines:?}"
        );
        if expect_fast {
            // Fast path evaluates `left` once and `right` once (with `in=1`), never running the EXISTS BGP trace.
            // (If the EXISTS predicate is missing under positive EXISTS, it short-circuits with 0 trace lines.)
            assert!(
                fast_lines.is_empty()
                    || (fast_lines.len() == 2 && fast_lines[1].contains(" in=1 ")),
                "expected anti-join fast path trace (`in=1` on right, no EXISTS BGP), got: {fast_lines:?}"
            );
        } else {
            assert!(
                has_exists_bgp(&fast_lines) || fast_lines.len() >= 2,
                "expected fallback trace, got: {fast_lines:?}"
            );
            assert_eq!(
                fast_lines.len(),
                general_lines.len(),
                "expected fallback to produce same trace shape as general_group:\nfast={fast_lines:?}\ngeneral={general_lines:?}"
            );
        }
        fast
    }

    fn bsbm_snap() -> MemSnap {
        let rdf_type = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type";
        let pt0 = "http://bsbm.org/ProductType0";
        let feat = "http://bsbm.org/productFeature";
        let offer_prod = "http://bsbm.org/product";
        let price = "http://bsbm.org/price";
        let mut t = Vec::new();
        // 6 features so parallel path (`G.len() >= 4`) is exercised.
        // f_all is attached to ALL products -> empty surviving group under NOT EXISTS.
        // f_none is attached to NO products via ProductType0? We add a separate seed product so f_none is in G.
        let p_seed = "http://bsbm.org/p_seed";
        t.push((iri(p_seed), iri(rdf_type), iri(pt0)));
        // Products 0..6 with offers and prices.
        for i in 0..6 {
            let p = format!("http://bsbm.org/p{i}");
            t.push((iri(&p), iri(rdf_type), iri(pt0)));
            t.push((iri(&p), iri(feat), iri("http://bsbm.org/f_all")));
            if i % 2 == 0 {
                t.push((iri(&p), iri(feat), iri("http://bsbm.org/f_even")));
            }
            if i % 2 == 1 {
                t.push((iri(&p), iri(feat), iri("http://bsbm.org/f_odd")));
            }
            if i < 2 {
                t.push((iri(&p), iri(feat), iri("http://bsbm.org/f_low")));
            }
            if i == 5 {
                t.push((iri(&p), iri(feat), iri("http://bsbm.org/f_only5")));
            }
            for j in 0..2 {
                let o = format!("http://bsbm.org/o{i}_{j}");
                t.push((iri(&o), iri(offer_prod), iri(&p)));
                t.push((iri(&o), iri(price), str_lit(&format!("{:.2}", (i * 10 + j * 5 + 1) as f32))));
            }
        }
        // p_seed also has f_all (so f_all still excludes all products with offers) and f_unused_offer.
        t.push((iri(p_seed), iri(feat), iri("http://bsbm.org/f_all")));
        t.push((iri(p_seed), iri(feat), iri("http://bsbm.org/f_seed_only")));
        MemSnap::new(t)
    }

    #[test]
    fn bsbm_bi_q4_avg_float_cast_not_exists() {
        let snap = bsbm_snap();
        let q = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            PREFIX bsbm: <http://bsbm.org/>
            SELECT ?feature (AVG(xsd:float(xsd:string(?price))) AS ?avgPrice) WHERE {
                { SELECT DISTINCT ?feature WHERE {
                    ?p a <http://bsbm.org/ProductType0> .
                    ?p bsbm:productFeature ?feature .
                } }
                ?product a <http://bsbm.org/ProductType0> .
                ?offer bsbm:product ?product .
                ?offer bsbm:price ?price .
                FILTER NOT EXISTS { ?product bsbm:productFeature ?feature }
            } GROUP BY ?feature ORDER BY DESC(?avgPrice) ?feature LIMIT 10
        "#;
        let rows = assert_matches_general(&snap, q);
        // f_all has NO surviving product with an offer, so it must be excluded (5 remain).
        assert_eq!(rows.len(), 5, "expected 5 surviving features: {rows:?}");
        assert!(!rows.iter().any(|r| r[0].as_ref() == Some(&iri("http://bsbm.org/f_all"))));
    }

    #[test]
    fn exists_positive_and_reversed_orientation() {
        let snap = bsbm_snap();
        let q_exists = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            PREFIX bsbm: <http://bsbm.org/>
            SELECT ?feature (AVG(xsd:float(xsd:string(?price))) AS ?avgPrice) WHERE {
                { SELECT DISTINCT ?feature WHERE {
                    ?p a <http://bsbm.org/ProductType0> .
                    ?p bsbm:productFeature ?feature .
                } }
                ?product a <http://bsbm.org/ProductType0> .
                ?offer bsbm:product ?product .
                ?offer bsbm:price ?price .
                FILTER EXISTS { ?product bsbm:productFeature ?feature }
            } GROUP BY ?feature
        "#;
        let rows = assert_matches_general(&snap, q_exists);
        // f_seed_only has no product with offers -> excluded under EXISTS (5 remain).
        assert_eq!(rows.len(), 5, "expected 5 features with offers: {rows:?}");
        assert!(!rows.iter().any(|r| r[0].as_ref() == Some(&iri("http://bsbm.org/f_seed_only"))));

        // Reversed orientation: `(?g, p_e, ?k)` using a custom snapshot.
        let mut t = Vec::new();
        for g in 0..5 {
            let g_iri = format!("http://ex/g{g}");
            t.push((iri(&g_iri), iri("http://ex/isGroup"), int_lit(1)));
            for k in 0..5 {
                let k_iri = format!("http://ex/k{k}");
                if k == g {
                    t.push((iri(&g_iri), iri("http://ex/hasItem"), iri(&k_iri)));
                }
            }
        }
        for k in 0..5 {
            t.push((iri(&format!("http://ex/k{k}")), iri("http://ex/val"), int_lit((k + 1) * 10)));
        }
        let rev_snap = MemSnap::new(t);
        let q_rev_not = r#"
            SELECT ?g (SUM(?v) AS ?s) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/isGroup> 1 } }
                ?k <http://ex/val> ?v .
                FILTER NOT EXISTS { ?g <http://ex/hasItem> ?k }
            } GROUP BY ?g
        "#;
        let q_rev_pos = r#"
            SELECT ?g (SUM(?v) AS ?s) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/isGroup> 1 } }
                ?k <http://ex/val> ?v .
                FILTER EXISTS { ?g <http://ex/hasItem> ?k }
            } GROUP BY ?g
        "#;
        assert_eq!(assert_matches_general(&rev_snap, q_rev_not).len(), 5);
        assert_eq!(assert_matches_general(&rev_snap, q_rev_pos).len(), 5);
    }

    #[test]
    fn hub_masks_cover_high_bit_and_fall_back_at_65_groups() {
        let group = |i| iri(&format!("urn:g{i}"));
        let good = iri("urn:good");
        let bad = iri("urn:bad");
        for n in [64, 65] {
            let mut triples = vec![
                (good.clone(), iri("urn:value"), int_lit(1)),
                (good.clone(), iri("urn:value"), int_lit(3)),
                (bad.clone(), iri("urn:value"), str_lit("not numeric")),
            ];
            let mut links = vec![
                (good.clone(), 0), (good.clone(), 62), (good.clone(), 64),
                (bad.clone(), 62), (bad.clone(), 63),
            ];
            for i in 0..n {
                triples.push((group(i), iri("urn:group"), int_lit(1)));
                // Forward scans visit many hubs outside the aggregate's domain.
                for j in 0..3 {
                    links.push((iri(&format!("urn:inactive{j}")), i));
                }
            }
            for (hub, i) in links {
                triples.push((hub.clone(), iri("urn:tag"), group(i)));
                triples.push((group(i), iri("urn:item"), hub));
            }
            let snap = MemSnap::new(triples);
            let groups: Vec<_> = (0..n).map(|i| snap.ids[&group(i)]).collect();
            let hubs = [&good, &bad].map(|k| (snap.ids[k], super::Ctx::<MemSnap>::ksum_default()));
            let views = crate::views::Views::new(None, &snap, None, None, &[]).unwrap();
            let ask = crate::sparql::Query::Ask {
                dataset: None,
                pattern: crate::sparql::GraphPattern::Bgp { patterns: Vec::new() },
                base_iri: None,
            };
            let ctx = super::Ctx::for_query(
                &snap, None, &views, Vec::new(), &ask, &Options::default(), Default::default(), Default::default(),
            );
            for (perm, pred, edge) in [
                (Perm::Pos, "urn:tag", "?k <urn:tag> ?g"),
                (Perm::Pso, "urn:item", "?g <urn:item> ?k"),
            ] {
                // A differential test alone could silently pass via the forward scan.
                let masks = ctx.hub_masks(snap.ids[&iri(pred)], perm, &groups, &hubs);
                let expected = (n == 64).then_some(vec![1 | (1u64 << 62), (1u64 << 62) | (1u64 << 63)]);
                assert_eq!(masks, expected, "{edge}, {n} groups");
                for negation in ["", "NOT"] {
                    for aggregate in ["SUM", "AVG"] {
                        let query = format!(r#"
                            SELECT ?g ({aggregate}(?v) AS ?result) WHERE {{
                                {{ SELECT DISTINCT ?g WHERE {{ ?g <urn:group> 1 }} }}
                                ?k <urn:value> ?v .
                                FILTER {negation} EXISTS {{ {edge} }}
                            }} GROUP BY ?g
                        "#);
                        let rows = assert_matches_general(&snap, &query);
                        // g62 matches both hubs. g0 and g63 match opposite hubs,
                        // so negation switches which aggregate is an error.
                        let positive = negation.is_empty();
                        let matched = 3 + usize::from(n == 65);
                        assert_eq!(rows.len(), if positive { matched } else { n - 1 });
                        let defined = |i| {
                            let g = Some(group(i));
                            rows.iter().find(|r| r[0] == g).unwrap()[1].is_some()
                        };
                        assert_eq!(defined(0), positive);
                        assert_eq!(defined(63), !positive);
                    }
                }
            }
        }
    }

    #[test]
    fn sum_count_and_count_star_with_errors() {
        let mut t = Vec::new();
        for g in ["g0", "g1", "g2", "g3", "g_all"] {
            t.push((iri(&format!("http://ex/{g}")), iri("http://ex/kind"), str_lit("group")));
        }
        // k_bad has a non-numeric value; only g0 excludes k_bad!
        t.push((iri("http://ex/k_bad"), iri("http://ex/v"), str_lit("not-a-number")));
        t.push((iri("http://ex/k_bad"), iri("http://ex/tag"), iri("http://ex/g0")));
        t.push((iri("http://ex/k_bad"), iri("http://ex/tag"), iri("http://ex/g_all")));

        for i in 1..=3 {
            let k = format!("http://ex/k{i}");
            t.push((iri(&k), iri("http://ex/v"), int_lit(i * 10)));
            t.push((iri(&k), iri("http://ex/tag"), iri("http://ex/g_all")));
            if i == 1 {
                t.push((iri(&k), iri("http://ex/tag"), iri("http://ex/g1")));
            }
        }
        let snap = MemSnap::new(t);

        let q_sum = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g (SUM(xsd:integer(?v)) AS ?s) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let q_avg = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g (AVG(xsd:integer(?v)) AS ?a) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let q_count_expr = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g (COUNT(xsd:integer(?v)) AS ?c) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let q_count_var = r#"
            SELECT ?g (COUNT(?v) AS ?c) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let q_count_star = r#"
            SELECT ?g (COUNT(*) AS ?c) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let q_count_expr_exists = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            SELECT ?g (COUNT(xsd:integer(?v)) AS ?c) WHERE {
                { SELECT DISTINCT ?g WHERE { ?g <http://ex/kind> "group" } }
                ?k <http://ex/v> ?v .
                FILTER EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;

        let sum_rows = assert_matches_general(&snap, q_sum);
        // g0 excludes k_bad -> SUM = 60; g1, g2, g3 keep k_bad -> UNBOUND; g_all excluded completely.
        assert_eq!(sum_rows.len(), 4);
        assert_matches_general(&snap, q_avg);
        assert_matches_general(&snap, q_count_expr);
        assert_matches_general(&snap, q_count_var);
        assert_matches_general(&snap, q_count_star);
        // Under EXISTS, g0 matches ONLY k_bad -> COUNT(xsd:integer(?v)) = 0 (group still present!).
        let exists_rows = assert_matches_general(&snap, q_count_expr_exists);
        let g0_row = exists_rows.iter().find(|r| r[0].as_ref() == Some(&iri("http://ex/g0"))).unwrap();
        assert_eq!(g0_row[1].as_ref(), Some(&int_lit(0)));
    }

    #[test]
    fn missing_exists_predicate_matches_general() {
        let snap = bsbm_snap();
        let q_not = r#"
            SELECT ?feature (COUNT(?price) AS ?c) WHERE {
                { SELECT DISTINCT ?feature WHERE {
                    ?p a <http://bsbm.org/ProductType0> .
                    ?p bsbm:productFeature ?feature .
                } }
                ?product a <http://bsbm.org/ProductType0> .
                ?offer bsbm:product ?product .
                ?offer bsbm:price ?price .
                FILTER NOT EXISTS { ?product <http://bsbm.org/nonExistent> ?feature }
            } GROUP BY ?feature
        "#;
        let q_not_with_prefix = format!("PREFIX bsbm: <http://bsbm.org/>\n{q_not}");
        assert_matches_general(&snap, &q_not_with_prefix);

        let q_pos = q_not_with_prefix.replace("FILTER NOT EXISTS", "FILTER EXISTS");
        assert!(assert_matches_general(&snap, &q_pos).is_empty());

        let q_sum_missing = r#"
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
            PREFIX bsbm: <http://bsbm.org/>
            SELECT ?feature (AVG(xsd:float(xsd:string(?price))) AS ?a) WHERE {
                { SELECT DISTINCT ?feature WHERE {
                    ?p a <http://bsbm.org/ProductType0> .
                    ?p bsbm:productFeature ?feature .
                } }
                ?product a <http://bsbm.org/ProductType0> .
                ?offer bsbm:product ?product .
                ?offer bsbm:price ?price .
                FILTER NOT EXISTS { ?product <http://bsbm.org/nonExistent> ?feature }
            } GROUP BY ?feature
        "#;
        assert_matches_general(&snap, q_sum_missing);
    }

    #[test]
    fn duplicate_left_keys_fall_back_safely() {
        // g0 appears twice because it has two witness ?w values without DISTINCT.
        let t = vec![
            (iri("http://ex/w1"), iri("http://ex/g"), iri("http://ex/g0")),
            (iri("http://ex/w2"), iri("http://ex/g"), iri("http://ex/g0")),
            (iri("http://ex/k1"), iri("http://ex/v"), int_lit(5)),
        ];
        let snap = MemSnap::new(t);
        let q = r#"
            SELECT ?g (COUNT(?v) AS ?c) WHERE {
                ?w <http://ex/g> ?g .
                ?k <http://ex/v> ?v .
                FILTER NOT EXISTS { ?k <http://ex/tag> ?g }
            } GROUP BY ?g
        "#;
        let rows = assert_anti_join_path(&snap, q, false);
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0][1].as_ref(), Some(&int_lit(2)));
    }
}
