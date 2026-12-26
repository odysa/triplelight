//! SUM and AVG can observe dictionary encounter order through rounding
//! and checked overflow. Request that order at materialized scans, before
//! any consumer duplicates, filters, projects or combines their rows.
//! Index iterators and intermediate joins retain their native ID order.
mod rectangle;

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
use rectangle::Subject;
use std::cell::Cell;
use triplelight_core::value_id;

/// Passed down the ordinary evaluator. A missing slot requires an
/// unambiguous object leaf (for example when two aliases are folded).
#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) struct FoldDemand {
    slot: Option<usize>,
    direct: bool,
    mandatory: bool,
}

pub(crate) struct FoldOrder {
    object: usize,
    direct: bool,
    repeated: bool,
    rectangle: Option<Subject>,
}

fn sole_input(expr: &Expression) -> Option<&Variable> {
    fn visit<'a>(e: &'a Expression, found: &mut Option<&'a Variable>) -> bool {
        match e {
            Expression::Variable(v) | Expression::Bound(v) => *found.get_or_insert(v) == v,
            _ => e.children().all(|child| visit(child, found)),
        }
    }
    let mut found = None;
    if visit(expr, &mut found) { found } else { None }
}

/// EXISTS is stable when its graph pattern can be memoized. A volatile
/// predicate must still observe the ordinary input sequence.
fn stable_filter(expr: &Expression) -> bool {
    match expr {
        Expression::Exists(pattern) => memo_safe(pattern),
        Expression::FunctionCall(..) => !impure(expr),
        _ => expr.children().all(stable_filter),
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn group_demand(
        &self,
        inner: &GraphPattern,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        input: &[Row],
    ) -> Option<FoldDemand> {
        if !self.snap.inline_values()
            || !matches!(input, [row] if row.iter().all(|&id| id == UNBOUND))
        {
            return None;
        }
        // An absolute sum bounds only this complete input, never a
        // partial sum before fanout or a group key's encounter order.
        let mut direct = matches!(inner, GraphPattern::Bgp { .. });
        let mut slot = None;
        let mut ambiguous = false;
        let mut needed = false;
        let mut only_counts = true;
        for (_, agg) in aggs {
            let AggregateExpression::FunctionCall { name, expr, .. } = agg else {
                direct = false;
                continue;
            };
            if impure(expr) || matches!(name, AggregateFunction::Custom(_)) {
                return None;
            }
            only_counts &= matches!(name, AggregateFunction::Count);
            if !matches!(name, AggregateFunction::Sum | AggregateFunction::Avg) {
                direct = false;
                continue;
            }
            needed = true;
            direct &= matches!(expr, Expression::Variable(_));
            if let Some(v) = sole_input(expr) {
                let col = *self.vars.get(v.as_str())?;
                ambiguous |= slot.replace(col).is_some_and(|prior| prior != col);
            }
        }
        if only_counts {
            // Like DISTINCT, grouping by the demanded key preserves first
            // encounters. Pure counts cannot depend on within-key order.
            return self.fold.get().filter(|d| {
                d.slot
                    .is_some_and(|slot| keys.iter().any(|v| self.var(v) == slot))
            });
        }
        if ambiguous {
            slot = None;
        }
        direct &= slot.is_some_and(|col| !keys.iter().any(|k| self.var(k) == col));
        needed.then_some(FoldDemand {
            slot,
            direct,
            mandatory: true,
        })
    }

    /// A nested scope must restore its parent on cancellation and on a
    /// budget unwind (a caller may retry a different physical plan).
    pub(crate) fn with_fold<T>(&self, next: Option<FoldDemand>, run: impl FnOnce() -> T) -> T {
        if self.fold.get() == next {
            return run();
        }
        struct Reset<'a>(&'a Cell<Option<FoldDemand>>, Option<FoldDemand>);
        impl Drop for Reset<'_> {
            fn drop(&mut self) {
                self.0.set(self.1);
            }
        }
        let _reset = Reset(&self.fold, self.fold.replace(next));
        run()
    }

    /// Only boundaries that change the meaning of an incoming demand
    /// need handling. The ordinary operator remains the sole evaluator.
    pub(crate) fn eval_fold_op(
        &self,
        p: &GraphPattern,
        input: Vec<Row>,
        mut demand: FoldDemand,
    ) -> Vec<Row> {
        let next = match p {
            GraphPattern::OrderBy { .. }
            | GraphPattern::Slice { .. }
            | GraphPattern::Service { .. } => None,
            GraphPattern::Extend {
                variable,
                expression,
                ..
            } => {
                if impure(expression) {
                    None
                } else {
                    if demand.slot == Some(self.var(variable)) {
                        demand.slot = sole_input(expression).map(|v| self.var(v));
                    }
                    Some(demand)
                }
            }
            GraphPattern::Filter { inner, expr } if !stable_filter(expr) => {
                // A plain filtered scan is still recoverable after its
                // predicate has run. Never replay a volatile expression.
                let order = match inner.as_ref() {
                    GraphPattern::Bgp { patterns } => self.scan_order(patterns, &input),
                    _ => None,
                };
                let rows = self.with_fold(None, || self.eval_op(p, input));
                return self.ordered_scan_rows(order, rows);
            }
            GraphPattern::LeftJoin {
                expression: Some(e),
                ..
            } if impure(e) => None,
            // The participating branches may have their own seed or
            // multiplicity boundaries. Keep only ordinary leaf runs.
            GraphPattern::Join { .. }
            | GraphPattern::LeftJoin { .. }
            | GraphPattern::Union { .. }
            | GraphPattern::Minus { .. } => {
                demand.mandatory = false;
                Some(demand)
            }
            GraphPattern::Project { variables, .. }
                if demand
                    .slot
                    .is_some_and(|col| !variables.iter().any(|v| self.var(v) == col)) =>
            {
                None
            }
            GraphPattern::Graph {
                name: NamedNodePattern::Variable(v),
                ..
            } if demand.slot == Some(self.var(v)) => None,
            _ => return self.eval_op(p, input),
        };
        self.with_fold(next, || self.eval_op(p, input))
    }

    /// A single unbound object, unused as subject or predicate, is a
    /// leaf. Batched probes need the additional guarantee that every
    /// seed emits a strictly increasing ID run for each fixed subject.
    pub(crate) fn scan_order(
        &self,
        patterns: &[TriplePattern],
        seeds: &[Row],
    ) -> Option<FoldOrder> {
        let demand = self.fold.get()?;
        if seeds.is_empty() || !triple_term_free(patterns) {
            return None;
        }
        let repeated = seeds.len() > 1;
        if repeated
            && !matches!(patterns, [t] if matches!(t.predicate, NamedNodePattern::NamedNode(_)))
        {
            return None;
        }
        let mut objects = patterns.iter().filter_map(|t| match &t.object {
            TermPattern::Variable(v) if demand.slot.is_none_or(|slot| self.var(v) == slot) => {
                Some((v, t))
            }
            _ => None,
        });
        let (leaf, pattern) = objects.next()?;
        if objects.next().is_some()
            || patterns.iter().any(|t| {
                matches!(&t.subject, TermPattern::Variable(v) if v == leaf)
                    || matches!(&t.predicate, NamedNodePattern::Variable(v) if v == leaf)
            })
        {
            return None;
        }
        let object = self.var(leaf);
        let mut scratch = false;
        for (n, row) in seeds.iter().enumerate() {
            if n.is_multiple_of(4096) {
                self.check();
            }
            if row[object] != UNBOUND {
                if !repeated || id_tag::of(row[object]) != id_tag::SCRATCH {
                    return None;
                }
                scratch = true;
            }
        }
        if scratch {
            // An absent VALUES term cannot contribute to a required
            // scan. Do not infer absence merely from the tag: a virtual
            // graph can contain scratch IDs, and masks may be unknown.
            let NamedNodePattern::NamedNode(p) = &pattern.predicate else {
                return None;
            };
            if self.data.get().is_some() {
                return None;
            }
            let mask = self.snap.object_tag_mask(self.lookup(&p.clone().into())?)?;
            if mask & (1_u16 << id_tag::SCRATCH) != 0 {
                return None;
            }
        }
        let rectangle = if demand.mandatory
            && demand.slot == Some(object)
            && patterns.len() > 1
            && !repeated
            && seeds[0].iter().all(|&id| id == UNBOUND)
            && matches!(pattern.predicate, NamedNodePattern::NamedNode(_))
        {
            match &pattern.subject {
                TermPattern::NamedNode(_) => Some(Subject::Fixed),
                TermPattern::Variable(v) => Some(Subject::Column(self.var(v))),
                _ => None,
            }
        } else {
            None
        };
        Some(FoldOrder {
            object,
            direct: demand.direct,
            repeated,
            rectangle,
        })
    }

    pub(crate) fn ordered_scan_rows(
        &self,
        plan: Option<FoldOrder>,
        mut rows: Vec<Row>,
    ) -> Vec<Row> {
        self.restore_fold_order(plan, &mut rows, 1, |chunk| chunk[0].as_mut_slice());
        rows
    }
}

impl FoldOrder {
    /// An eager probe is part of a larger join, not the complete input.
    pub(super) fn probe(mut self) -> Self {
        self.rectangle = None;
        self
    }

    fn same_run(&self, a: &[TermId], b: &[TermId]) -> bool {
        // The graph is a set. Even identical consecutive seed bindings
        // start a fresh run when the object ID returns to its first hit.
        // OPTIONAL can retain a missing seed. It is its own result and
        // must never be included in either adjacent expansion.
        let (x, y) = (a[self.object], b[self.object]);
        (!self.repeated
            || (x != UNBOUND
                && y != UNBOUND
                && x < y
                && id_tag::of(x) != id_tag::SCRATCH
                && id_tag::of(y) != id_tag::SCRATCH))
            && rectangle::same_witness(a, b, self.object)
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
        let mut inspected = 0;
        while start < n {
            poll();
            let rectangle = if start >= inspected
                && let Some(subject) = order.rectangle
            {
                let (length, width) = subject.inspect(
                    &mut rows[start * stride..],
                    stride,
                    order.object,
                    &row,
                    &mut poll,
                );
                inspected = start + length;
                width
            } else {
                None
            };
            let (end, width) = if let Some(width) = rectangle {
                (inspected, width)
            } else {
                let mut end = start + 1;
                while end < n {
                    poll();
                    let (left, right) = rows.split_at_mut(end * stride);
                    if !order.same_run(row(&mut left[at(end - 1)]), row(&mut right[..stride])) {
                        break;
                    }
                    end += 1;
                }
                (end, 1)
            };
            let run = &mut rows[start * stride..end * stride];
            let count = (end - start) / width;
            let block = width * stride;
            start = end;
            if count == 1
                || !run.chunks_exact_mut(block).any(|r| {
                    poll();
                    value_id::valid(row(&mut r[..stride])[order.object])
                })
            {
                continue;
            }
            let mixed = run.chunks_exact_mut(block).any(|r| {
                poll();
                id_tag::of(row(&mut r[..stride])[order.object]) == id_tag::LITERAL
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
            for chunk in run.chunks_exact_mut(block) {
                poll();
                let id = row(&mut chunk[..stride])[order.object];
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
            for (witnesses, (_, _, _, id)) in run.chunks_exact_mut(block).zip(keys) {
                for chunk in witnesses.chunks_exact_mut(stride) {
                    poll();
                    row(chunk)[order.object] = id;
                }
            }
        }
    }
}
