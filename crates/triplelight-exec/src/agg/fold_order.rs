//! A checked sum can overflow in one order and succeed in another. Likewise
//! rounding may change the result of a floating-point addition. Preserve the
//! unified dictionary's traversal order for a scan feeding SUM or AVG.
use super::{
    AggregateExpression, AggregateFunction, Ctx, GraphPattern, Row, Snapshot, TermId, UNBOUND,
    Variable, storage_failure,
};
use crate::{
    model::id_tag,
    pattern::Slot,
    sparql::{Expression, NamedNodePattern, TermPattern, TriplePattern},
    triple_term_free,
};
use triplelight_core::value_id;

pub(super) struct FoldOrder {
    prefix: [Slot; 3],
    object: usize,
    direct: bool,
}

/// A ground predicate/object pair on the same subject is a membership
/// test in an RDF graph. It adds neither bindings nor multiplicity. A
/// second object variable, blank-node pattern or join key would defeat
/// that proof, so only one leaf may supply the varying column.
fn value_leaf(patterns: &[TriplePattern]) -> Option<&TriplePattern> {
    if let [only] = patterns {
        return Some(only);
    }
    let subject = &patterns.first()?.subject;
    if !matches!(subject, TermPattern::Variable(_)) {
        return None;
    }
    let mut leaf = None;
    for pattern in patterns {
        if &pattern.subject != subject
            || !matches!(pattern.predicate, NamedNodePattern::NamedNode(_))
        {
            return None;
        }
        match &pattern.object {
            TermPattern::Variable(_) if leaf.is_none() => leaf = Some(pattern),
            TermPattern::NamedNode(_) | TermPattern::Literal(_) => {}
            _ => return None,
        }
    }
    leaf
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
        // Stop at subqueries, arbitrary joins and explicit ordering.
        let mut base = inner;
        let mut graph = None;
        loop {
            match base {
                GraphPattern::Filter { inner, .. } => base = inner,
                GraphPattern::Graph { name, inner } if graph.is_none() => {
                    graph = Some(match name {
                        NamedNodePattern::Variable(v) => Slot::Var(self.var(v)),
                        NamedNodePattern::NamedNode(_) => Slot::Const(None),
                    });
                    base = inner;
                }
                _ => break,
            }
        }
        let GraphPattern::Bgp { patterns } = base else {
            return None;
        };
        let pattern = value_leaf(patterns)?;
        if !triple_term_free(patterns) {
            return None;
        }
        let [s, p, Slot::Var(object)] = self.slots(pattern) else {
            return None;
        };
        let prefix = [graph.unwrap_or(Slot::Const(None)), s, p];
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
        (!prefix.contains(&Slot::Var(object))).then_some(FoldOrder {
            prefix,
            object,
            direct,
        })
    }
}

impl FoldOrder {
    fn prefix(&self, row: &[TermId]) -> [TermId; 3] {
        self.prefix.map(|slot| match slot {
            Slot::Const(_) => UNBOUND,
            Slot::Var(col) => row[col],
        })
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
    /// Within a graph/subject/predicate run only the leaf object may
    /// differ. The fresh input binds no other variables and any marker
    /// contributes no columns, so updating that slot permutes whole rows.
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
            let prefix = order.prefix(row(&mut rows[at(start)]));
            let mut end = start + 1;
            while end < n && order.prefix(row(&mut rows[at(end)])) == prefix {
                poll();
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
            // Probe the dictionary's order guarantee once. Without dictionary
            // literals in this run there is no need for per-value disk lookups.
            let Some(first) = *first_literal.get_or_insert_with(|| bound("")) else {
                return;
            };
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
                if let Some((position, order)) = self.snap.inline_delta_position(id) {
                    keys.push((position, order, String::new(), id));
                } else if let Some(term) = value_id::decode_inline(id) {
                    let text = term.to_string();
                    let rank = if mixed {
                        let Some(rank) = bound(&text) else { return };
                        rank
                    } else {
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
