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
    // Number of operators to descend before restoring the BGP's order.
    depth: usize,
}

enum Operand<'a> {
    Variable(&'a Variable),
    Expression,
}

fn operand(aggs: &[(Variable, AggregateExpression)]) -> Option<Operand<'_>> {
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
        } else {
            target.get_or_insert(Operand::Expression);
        }
    }
    target
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn fold_order(
        &self,
        inner: &GraphPattern,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<FoldOrder> {
        if !self.snap.inline_values()
            || !matches!(input, [row] if row.iter().all(|&id| id == UNBOUND))
        {
            return None;
        }
        let mut target = operand(aggs)?;
        let mut base = inner;
        let mut graph = None;
        let mut depth = 0;
        let mut restore_at = 0;
        let mut transparent = true;
        // Follow only a single input. An OPTIONAL can multiply its left
        // rows, and BIND can make every other column depend on the leaf.
        // Restore before either operation, leaving filters closest to the
        // BGP on the normal pushdown path. Stop at any subquery or slice.
        loop {
            depth += 1;
            match base {
                GraphPattern::Filter { inner, expr } => {
                    // Keep a filter over a conditional join together:
                    // the optional extrema plan consumes the pair.
                    transparent &= !impure(expr)
                        && !matches!(
                            inner.as_ref(),
                            GraphPattern::LeftJoin {
                                expression: Some(_),
                                ..
                            }
                        );
                    base = inner;
                }
                GraphPattern::Graph { name, inner } if graph.is_none() => {
                    graph = Some(name);
                    base = inner;
                }
                GraphPattern::LeftJoin {
                    left,
                    right,
                    expression,
                } if graph.is_none()
                    && transparent
                    && !expression.as_ref().is_some_and(impure)
                    && memo_safe(right) =>
                {
                    if expression.is_none() && self.probe_supplies_leaf(left, right, &target) {
                        // Restore each probe's output, not its input.
                        base = right;
                        break;
                    }
                    restore_at = depth;
                    base = left;
                }
                GraphPattern::Extend {
                    inner,
                    variable,
                    expression,
                } if graph.is_none() && transparent && !impure(expression) => {
                    if matches!(target, Operand::Variable(v) if v == variable) {
                        target = match expression {
                            Expression::Variable(v) => Operand::Variable(v),
                            _ => Operand::Expression,
                        };
                    }
                    restore_at = depth;
                    base = inner;
                }
                _ => break,
            }
        }
        let GraphPattern::Bgp { patterns } = base else {
            return None;
        };
        let mut order = self.leaf_order(patterns, graph, keys, aggs, target)?;
        order.depth = restore_at;
        // The pre-expansion absolute sum does not bound the final sum.
        order.direct &= restore_at == 0;
        Some(order)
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
            Operand::Variable(leaf),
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

    /// Evaluate exactly the operators above the chosen boundary. The
    /// ordinary operators still own all evaluation, filtering and expansion.
    pub(super) fn eval_fold_input(
        &self,
        inner: &GraphPattern,
        input: Vec<Row>,
        order: Option<FoldOrder>,
    ) -> Vec<Row> {
        let Some(mut order) = order else {
            return self.eval(inner, input);
        };
        if order.depth == 0 {
            let mut rows = self.eval(inner, input);
            self.restore_fold_order(Some(order), &mut rows, 1, |chunk| chunk[0].as_mut_slice());
            return rows;
        }
        order.depth -= 1;
        let operator = self.begin_op(inner, input.len());
        let child = |p| self.eval_fold_input(p, input, Some(order));
        let rows = match inner {
            GraphPattern::LeftJoin {
                left,
                right,
                expression,
            } => self.extend_optional(child(left), right, expression),
            GraphPattern::Extend {
                inner,
                variable,
                expression,
            } => self.extend_evaluated(child(inner), variable, expression),
            GraphPattern::Filter { inner, expr } => self.filter_solutions(expr, child(inner)),
            _ => unreachable!("fold order stops before this operator"),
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
        self.leaf_order(patterns, graph, keys, aggs, operand(aggs)?)
    }

    /// A variable used only once as an object is a leaf. Reordering it
    /// among solutions identical in every other column also works after
    /// joins. A variable used as a key, graph, predicate or subject is
    /// not such a leaf. Never reorder the outer input or another leaf.
    fn leaf_order(
        &self,
        patterns: &[TriplePattern],
        graph: Option<&NamedNodePattern>,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        target: Operand<'_>,
    ) -> Option<FoldOrder> {
        if !triple_term_free(patterns) {
            return None;
        }
        let leaf = match target {
            Operand::Variable(v) => v,
            Operand::Expression => {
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
        let object = self.var(leaf);
        // Grouping by the leaf exposes its encounter order to a surrounding
        // slice or aggregate, even when this SUM is exact in every order.
        let direct = !keys.iter().any(|v| self.var(v) == object)
            && aggs.iter().all(|(_, agg)| {
                matches!(agg,
                    AggregateExpression::FunctionCall {
                        name: AggregateFunction::Sum | AggregateFunction::Avg,
                        expr: Expression::Variable(v),
                        ..
                    } if self.var(v) == object
                )
            });
        Some(FoldOrder {
            object,
            direct,
            depth: 0,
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
