//! A checked sum can overflow in one order and succeed in another. Likewise
//! rounding may change the result of a floating-point addition. Preserve the
//! underlying dictionary's traversal order for a scan feeding SUM or AVG.
use super::{
    AggregateExpression, AggregateFunction, Ctx, GraphPattern, Row, Snapshot, TermId, UNBOUND,
    Variable, storage_failure,
};
use crate::{
    model::id_tag,
    sparql::{Expression, NamedNodePattern, TermPattern, TriplePattern},
    triple_term_free,
};
use triplelight_core::value_id;

pub(super) struct FoldOrder {
    object: usize,
    direct: bool,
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
            || !aggs.iter().any(|(_, agg)| {
                matches!(
                    agg,
                    AggregateExpression::FunctionCall {
                        name: AggregateFunction::Sum | AggregateFunction::Avg,
                        ..
                    }
                )
            })
        {
            return None;
        }
        // Stop at subqueries, explicit ordering and arbitrary algebra.
        let mut base = inner;
        let mut graph = None;
        loop {
            match base {
                GraphPattern::Filter { inner, .. } => base = inner,
                GraphPattern::Graph { name, inner } if graph.is_none() => {
                    graph = Some(name);
                    base = inner;
                }
                _ => break,
            }
        }
        let GraphPattern::Bgp { patterns } = base else {
            return None;
        };
        self.bgp_fold_order(patterns, graph, keys, aggs)
    }

    /// A variable used only once as an object is a leaf. Reordering it
    /// among solutions identical in every other column also works after
    /// joins. A variable used as a key, graph, predicate or subject is
    /// not such a leaf. Never reorder the outer input or another leaf.
    pub(super) fn bgp_fold_order(
        &self,
        patterns: &[TriplePattern],
        graph: Option<&NamedNodePattern>,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
    ) -> Option<FoldOrder> {
        if !self.snap.inline_values() || !triple_term_free(patterns) {
            return None;
        }
        let mut target = None;
        for (_, agg) in aggs {
            if let AggregateExpression::FunctionCall {
                name: AggregateFunction::Sum | AggregateFunction::Avg,
                expr: Expression::Variable(v),
                ..
            } = agg
            {
                if target.replace(v).is_some_and(|prior| prior != v) {
                    return None;
                }
            }
        }
        let leaf = match target {
            Some(v) => v,
            None => {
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
        Some(FoldOrder { object, direct })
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
