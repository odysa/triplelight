//! A checked sum can overflow in one order and succeed in another. Likewise
//! rounding may change the result of a floating-point addition. Preserve the
//! underlying dictionary's traversal order for a scan feeding SUM or AVG.
use super::{
    AggregateExpression, AggregateFunction, Ctx, GraphPattern, Row, Snapshot, TermId, UNBOUND,
    Variable, storage_failure,
};
use crate::{
    impure, memo_safe,
    model::id_tag,
    sparql::{Expression, NamedNodePattern, TermPattern, TriplePattern},
    triple_term_free,
};
use triplelight_core::value_id;

pub(super) struct FoldOrder {
    object: usize,
    direct: bool,
}

#[derive(Clone, Copy)]
struct FoldInput<'a> {
    target: Operand<'a>,
    direct: bool,
}

#[derive(Clone, Copy)]
enum Operand<'a> {
    Variable(&'a Variable),
    Expression(Option<&'a Variable>),
}

/// A probe can supply an expression's input only when all its variable
/// reads refer to the same column. Do not descend into EXISTS or callbacks.
fn sole_input(expr: &Expression) -> Option<&Variable> {
    fn visit<'a>(e: &'a Expression, found: &mut Option<&'a Variable>) -> bool {
        match e {
            Expression::Variable(v) | Expression::Bound(v) => *found.get_or_insert(v) == v,
            _ => e.children().all(|child| visit(child, found)),
        }
    }
    let mut found = None;
    if impure(expr) || !visit(expr, &mut found) {
        return None;
    }
    found
}

fn fold_input<'a>(
    keys: &[Variable],
    aggs: &'a [(Variable, AggregateExpression)],
) -> Option<FoldInput<'a>> {
    let mut target = None;
    for (_, agg) in aggs {
        let AggregateExpression::FunctionCall {
            name: AggregateFunction::Sum | AggregateFunction::Avg,
            expr,
            ..
        } = agg
        else {
            continue;
        };
        if let Expression::Variable(v) = expr {
            if matches!(target, Some(Operand::Variable(prior)) if prior != v) {
                return None;
            }
            target = Some(Operand::Variable(v));
        } else if target.is_none() {
            let leaf = if aggs.len() == 1 {
                sole_input(expr)
            } else {
                None
            };
            target = Some(Operand::Expression(leaf));
        }
    }
    let target = target?;
    // A grouping key or companion aggregate can expose the encounter
    // order even if the sum itself would be exact in every order.
    let direct = matches!(target, Operand::Variable(v) if !keys.contains(v))
        && aggs.iter().all(|(_, agg)| {
            matches!(
                agg,
                AggregateExpression::FunctionCall {
                    name: AggregateFunction::Sum | AggregateFunction::Avg,
                    expr: Expression::Variable(_),
                    ..
                }
            )
        });
    Some(FoldInput { target, direct })
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn root_fold<'a>(
        &self,
        keys: &[Variable],
        aggs: &'a [(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<FoldInput<'a>> {
        if !self.snap.inline_values()
            || !matches!(input, [row] if row.iter().all(|&id| id == UNBOUND))
        {
            return None;
        }
        fold_input(keys, aggs)
    }

    pub(super) fn fold_order(
        &self,
        inner: &GraphPattern,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<FoldOrder> {
        self.scan_order(inner, self.root_fold(keys, aggs, input)?)
    }

    /// Preserve the normal BGP evaluation boundary, including its pushed
    /// filters and any graph binding. No index stream is ever reordered.
    fn scan_order(&self, mut p: &GraphPattern, fold: FoldInput<'_>) -> Option<FoldOrder> {
        let mut graph = None;
        loop {
            match p {
                GraphPattern::Filter { inner, .. } => p = inner,
                GraphPattern::Graph { name, inner } if graph.is_none() => {
                    graph = Some(name);
                    p = inner;
                }
                GraphPattern::Bgp { patterns } => return self.leaf_order(patterns, graph, fold),
                GraphPattern::LeftJoin {
                    left,
                    right,
                    expression: None,
                } if graph.is_none() && self.probe_supplies_leaf(left, right, &fold.target) => {
                    p = right;
                }
                _ => return None,
            }
        }
    }

    /// A bound subject and fixed predicate make each right expansion a
    /// single object run. Every left column survives, so unique left rows
    /// ensure two expansions can never be sorted as one.
    fn probe_supplies_leaf(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
        target: &Operand<'_>,
    ) -> bool {
        let (
            GraphPattern::Bgp { patterns: lhs },
            GraphPattern::Bgp { patterns: rhs },
            Operand::Variable(leaf) | Operand::Expression(Some(leaf)),
        ) = (left, right, target)
        else {
            return false;
        };
        let [probe] = rhs.as_slice() else {
            return false;
        };
        if !matches!(&probe.object, TermPattern::Variable(v) if v == *leaf)
            || !matches!(probe.predicate, NamedNodePattern::NamedNode(_))
        {
            return false;
        }
        let bound = |var: &Variable| {
            lhs.iter().any(|t| {
                matches!(&t.subject, TermPattern::Variable(v) if v == var)
                    || matches!(&t.predicate, NamedNodePattern::Variable(v) if v == var)
                    || matches!(&t.object, TermPattern::Variable(v) if v == var)
            })
        };
        let fixed = matches!(probe.subject, TermPattern::NamedNode(_))
            || matches!(&probe.subject, TermPattern::Variable(v) if bound(v));
        fixed && !bound(leaf) && self.unique_bgp_rows(lhs, None)
    }

    pub(super) fn eval_fold_input(
        &self,
        inner: &GraphPattern,
        input: Vec<Row>,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Vec<Row> {
        match self.root_fold(keys, aggs, &input) {
            None => self.eval(inner, input),
            Some(fold) => self.eval_fold(inner, input, fold),
        }
    }

    /// Propagate the operand only along edges that preserve encounter
    /// order. Restore before extending or duplicating a row, before a
    /// projection hides its other bindings, and separately in each arm
    /// of a union. ORDER BY, slices and nested groups own their order.
    fn eval_fold(&self, p: &GraphPattern, input: Vec<Row>, fold: FoldInput<'_>) -> Vec<Row> {
        if let Some(order) = self.scan_order(p, fold) {
            let mut rows = self.eval(p, input);
            self.restore_fold_order(Some(order), &mut rows, 1, |chunk| chunk[0].as_mut_slice());
            return rows;
        }
        // A partial sum bound cannot account for later rows or fanout.
        let next = FoldInput {
            direct: false,
            ..fold
        };
        let child = |p, rows| self.eval_fold(p, rows, next);
        let operator = self.begin_op(p, input.len());
        let rows = match p {
            GraphPattern::LeftJoin {
                left,
                right,
                expression,
            } if !expression.as_ref().is_some_and(impure) && memo_safe(right) => {
                self.extend_optional(child(left, input), right, expression)
            }
            GraphPattern::Extend {
                inner,
                variable,
                expression,
            } if !impure(expression) => {
                let target = match fold.target {
                    Operand::Variable(v) if v == variable => match expression {
                        Expression::Variable(v) => Operand::Variable(v),
                        _ => Operand::Expression(sole_input(expression)),
                    },
                    other => other,
                };
                let rows = self.eval_fold(inner, input, FoldInput { target, ..next });
                self.extend_evaluated(rows, variable, expression)
            }
            // Let ordinary filters keep BGP pushdown and the optional
            // extrema optimization for conditional joins.
            GraphPattern::Filter { inner, expr }
                if !impure(expr)
                    && !matches!(
                        inner.as_ref(),
                        GraphPattern::Bgp { .. }
                            | GraphPattern::LeftJoin {
                                expression: Some(_),
                                ..
                            }
                    ) =>
            {
                self.filter_solutions(expr, child(inner, input))
            }
            GraphPattern::Minus { left, right } if memo_safe(right) => {
                self.eval_minus(child(left, input), right)
            }
            GraphPattern::Join { left, right }
                if matches!(right.as_ref(), GraphPattern::Values { .. }) =>
            {
                self.eval(right, child(left, input))
            }
            GraphPattern::Union { left, right } => {
                let mut rows = child(left, input.clone());
                let rhs = {
                    // The left bag is live while the right arm may be
                    // holding rendered sort keys. Release its separate
                    // charge before accounting for the combined output.
                    let _held = self.reserve((rows.len() as u64).saturating_mul(self.row_bytes()));
                    child(right, input)
                };
                rows.extend(rhs);
                rows
            }
            GraphPattern::Project { inner, variables } if !matches!(fold.target, Operand::Variable(v) if !variables.contains(v)) => {
                self.project_rows(child(inner, vec![self.empty_row()]), variables, input)
            }
            _ => self.eval_op(p, input),
        };
        self.finish_op(operator, rows)
    }

    pub(super) fn bgp_fold_order(
        &self,
        patterns: &[TriplePattern],
        graph: Option<&NamedNodePattern>,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Option<FoldOrder> {
        if !self.snap.inline_values() {
            return None;
        }
        self.leaf_order(patterns, graph, fold_input(keys, aggs)?)
    }

    /// A variable used only once as an object is a leaf. Reordering it
    /// among solutions identical in every other column also works after
    /// joins. A variable used as a key, graph, predicate or subject is
    /// not such a leaf. Never reorder the outer input or another leaf.
    fn leaf_order(
        &self,
        patterns: &[TriplePattern],
        graph: Option<&NamedNodePattern>,
        fold: FoldInput<'_>,
    ) -> Option<FoldOrder> {
        if !triple_term_free(patterns) {
            return None;
        }
        let leaf = match fold.target {
            Operand::Variable(v) => v,
            Operand::Expression(_) => {
                let mut objects = patterns.iter().filter_map(|t| match &t.object {
                    TermPattern::Variable(v) => Some(v),
                    _ => None,
                });
                let v = objects.next()?;
                if objects.next().is_some() {
                    return None;
                }
                v
            }
        };
        if matches!(graph, Some(NamedNodePattern::Variable(v)) if v == leaf) {
            return None;
        }
        let mut found = false;
        for t in patterns {
            if matches!(&t.subject, TermPattern::Variable(v) if v == leaf)
                || matches!(&t.predicate, NamedNodePattern::Variable(v) if v == leaf)
            {
                return None;
            }
            if matches!(&t.object, TermPattern::Variable(v) if v == leaf) {
                if found {
                    return None;
                }
                found = true;
            }
        }
        if !found {
            return None;
        }
        Some(FoldOrder {
            object: self.var(leaf),
            direct: fold.direct,
        })
    }
}

impl FoldOrder {
    fn same_bindings(&self, a: &[TermId], b: &[TermId]) -> bool {
        a[..self.object] == b[..self.object] && a[self.object + 1..] == b[self.object + 1..]
    }

    /// If every prefix of the absolute sum fits, changing the encounter
    /// order cannot trigger a checked overflow, even with DISTINCT.
    fn order_independent(&self, ids: impl Iterator<Item = TermId>) -> bool {
        if !self.direct {
            return false;
        }
        let mut ids = ids;
        ids.try_fold(i64::MAX as u64, |left, id| {
            let value_id::InlineNum::Integer(i) = value_id::inline_num(id)? else {
                return None;
            };
            left.checked_sub(i.unsigned_abs())
        })
        .is_some()
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Only the leaf object may differ within the run, so updating
    /// its slot permutes whole rows and preserves every witness.
    pub(super) fn restore_fold_order<T>(
        &self,
        plan: Option<FoldOrder>,
        rows: &mut [T],
        stride: usize,
        row: impl Fn(&mut [T]) -> &mut [TermId],
    ) {
        let Some(order) = plan else { return };
        let mut ticks = 0usize;
        let mut poll = || {
            if ticks.is_multiple_of(4096) {
                self.check();
            }
            ticks = ticks.wrapping_add(1);
        };
        if order.order_independent(rows.chunks_exact_mut(stride).map(|chunk| {
            poll();
            row(chunk)[order.object]
        })) {
            return;
        }
        let n = rows.len() / stride;
        let at = |i: usize| i * stride..(i + 1) * stride;
        let bound = |text: &str| {
            self.snap
                .literal_text_bound(text, false)
                .unwrap_or_else(|e| storage_failure(e))
        };
        let mut first_literal = None;
        let mut start = 0;
        while start < n {
            poll();
            let mut end = start + 1;
            while end < n {
                poll();
                let (left, right) = rows.split_at_mut(end * stride);
                if !order.same_bindings(row(&mut left[at(start)]), row(&mut right[..stride])) {
                    break;
                }
                end += 1;
            }
            let run = &mut rows[start * stride..end * stride];
            let count = end - start;
            start = end;
            if count == 1
                || !run.chunks_exact_mut(stride).any(|r| {
                    poll();
                    value_id::valid(row(r)[order.object])
                })
            {
                continue;
            }
            let mixed = run.chunks_exact_mut(stride).any(|r| {
                poll();
                id_tag::of(row(r)[order.object]) == id_tag::LITERAL
            });
            // Rank inline literals at their insertion points among the remaining
            // dictionary entries. Their spellings break ties ahead of the entry
            // at that position. Other tags retain their relative ID order.
            type Key = (TermId, usize, String, TermId);
            let mut bytes = (n as u64)
                .saturating_mul(self.row_bytes())
                .saturating_add((count as u64).saturating_mul(size_of::<Key>() as u64));
            let mut held = self.reserve(bytes);
            let mut keys = Vec::with_capacity(count);
            for chunk in run.chunks_exact_mut(stride) {
                poll();
                let id = row(chunk)[order.object];
                if let Some((position, order)) = self.snap.literal_fold_position(id) {
                    keys.push((position, order, String::new(), id));
                } else if let Some(term) = value_id::decode_inline(id) {
                    let text = term.to_string();
                    let rank = if mixed {
                        let Some(rank) = bound(&text) else { return };
                        rank
                    } else {
                        // Only disk values need text bounds. With no
                        // exceptions a single probe covers all runs.
                        let Some(first) = *first_literal.get_or_insert_with(|| bound("")) else {
                            return;
                        };
                        first
                    };
                    bytes = bytes.saturating_add(text.capacity() as u64);
                    Ctx::<S>::resize(&mut held, bytes);
                    keys.push((rank, 0, text, id));
                } else {
                    keys.push((id, usize::MAX, String::new(), id));
                }
            }
            keys.sort_unstable_by(|a, b| {
                poll();
                a.cmp(b)
            });
            for (chunk, (_, _, _, id)) in run.chunks_exact_mut(stride).zip(keys) {
                poll();
                row(chunk)[order.object] = id;
            }
        }
    }
}
