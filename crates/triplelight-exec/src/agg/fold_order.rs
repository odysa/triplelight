//! SUM and AVG can observe dictionary encounter order through rounding
//! and checked overflow. Request that order at materialized scans, before
//! any consumer duplicates, filters, projects or combines their rows.
//! Index iterators and intermediate joins retain their native ID order.
mod mixed;
mod overlap;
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
    mixing: Mixing,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mixing {
    Disabled,
    Disjoint,
    Plain,
    Filtered,
}

struct FoldOrder {
    object: usize,
    direct: bool,
    seeds: Seeds,
    rectangle: Option<Subject>,
    overlap: Option<overlap::Pattern>,
    single_center: bool,
}

#[derive(Clone, Copy)]
enum Seeds {
    Single,
    ProbeBatch,
    Identical(usize),
    Mixed(mixed::Plan),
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
    /// Two aggregate operands can be aliases of the same physical
    /// object. Follow only direct variable copies in a contiguous BIND
    /// chain. Never infer identity from equal values or expressions.
    fn shared_alias(
        &self,
        inner: &GraphPattern,
        aggs: &[(Variable, AggregateExpression)],
    ) -> Option<usize> {
        let mut source = None;
        for (_, agg) in aggs {
            let AggregateExpression::FunctionCall {
                name: AggregateFunction::Sum | AggregateFunction::Avg,
                expr: Expression::Variable(var),
                ..
            } = agg
            else {
                if matches!(
                    agg,
                    AggregateExpression::FunctionCall {
                        name: AggregateFunction::Sum | AggregateFunction::Avg,
                        ..
                    }
                ) {
                    return None;
                }
                continue;
            };
            let mut id = self.var(var);
            let mut pattern = inner;
            while let GraphPattern::Extend {
                inner,
                expression,
                variable,
            } = pattern
            {
                self.check();
                if self.var(variable) == id {
                    let Expression::Variable(original) = expression else {
                        return None;
                    };
                    id = self.var(original);
                }
                pattern = inner;
            }
            if *source.get_or_insert(id) != id {
                return None;
            }
        }
        source
    }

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
        let mut single_operand = true;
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
                // MIN and MAX can tie on their sort key while returning
                // distinct language tags. Do not change just one argument
                // of an expression that can observe both leaf orders.
                single_operand &= match name {
                    AggregateFunction::Count => true,
                    AggregateFunction::Min | AggregateFunction::Max => mixed::unary(expr),
                    _ => false,
                };
                direct = false;
                continue;
            }
            needed = true;
            single_operand &= mixed::unary(expr);
            direct &= matches!(expr, Expression::Variable(_));
            if let Some(v) = sole_input(expr) {
                let col = *self.vars.get(v.as_str())?;
                ambiguous |= slot.replace(col).is_some_and(|prior| prior != col);
            } else {
                single_operand = false;
            }
        }
        if only_counts {
            // A lone fixed predicate can stream counts by its object key.
            // Factorized joins and multi-key hash groups have no such
            // guarantee and keep their ordinary physical order.
            let inherited = self.fold.get()?;
            let ([key], GraphPattern::Bgp { patterns }) = (keys, inner) else {
                return None;
            };
            let [triple] = patterns.as_slice() else {
                return None;
            };
            let subject_ok = matches!(triple.subject, TermPattern::NamedNode(_))
                || matches!(&triple.subject, TermPattern::Variable(v) if v != key);
            if !subject_ok
                || !matches!(&triple.object, TermPattern::Variable(v) if v == key)
                || !matches!(triple.predicate, NamedNodePattern::NamedNode(_))
            {
                return None;
            }
            let slot = *self.vars.get(key.as_str())?;
            return (inherited.slot == Some(slot)).then_some(inherited);
        }
        if ambiguous {
            slot = if single_operand && self.mixed_source(inner) {
                self.shared_alias(inner, aggs)
            } else {
                None
            };
        }
        direct &= slot.is_some_and(|col| !keys.iter().any(|k| self.var(k) == col));
        let mixing = if !needed || !single_operand || slot.is_none() {
            Mixing::Disabled
        } else if self.mixed_source(inner) {
            if matches!(inner, GraphPattern::Join { left, right }
                if matches!(left.as_ref(), GraphPattern::Values { .. })
                && matches!(right.as_ref(), GraphPattern::Bgp { .. }))
            {
                Mixing::Plain
            } else {
                Mixing::Disjoint
            }
        } else if slot.is_some_and(|leaf| self.post_join_filter(inner, leaf)) {
            Mixing::Filtered
        } else {
            Mixing::Disabled
        };
        needed.then_some(FoldDemand {
            slot,
            direct,
            mixing,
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
                let evaluate = |input| self.with_fold(None, || self.eval_op(p, input));
                return match inner.as_ref() {
                    GraphPattern::Bgp { patterns } => {
                        self.ordered_scan_rows(patterns, input, evaluate)
                    }
                    _ => evaluate(input),
                };
            }
            GraphPattern::LeftJoin {
                expression: Some(e),
                ..
            } if impure(e) => None,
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
    /// A repeated join needs proof of identical copies or of complete
    /// free-object expansions in the active graph.
    fn scan_order(&self, patterns: &[TriplePattern], seeds: &[Row]) -> Option<FoldOrder> {
        let demand = self.fold.get()?;
        if seeds.is_empty() || !triple_term_free(patterns) {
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
        // Each complete BGP is restored before its caller combines
        // branches. Only the object can vary across witness blocks.
        // Mixed seeds additionally require a complete graph prefix.
        let rectangle = if demand.slot == Some(object)
            && patterns.len() > 1
            && matches!(pattern.predicate, NamedNodePattern::NamedNode(_))
        {
            match &pattern.subject {
                TermPattern::NamedNode(_) => Some(Subject::Fixed),
                TermPattern::Variable(v) => Some(Subject::Column(self.var(v))),
                TermPattern::BlankNode(_)
                    if demand.mixing != Mixing::Disabled && seeds.len() > 1 =>
                {
                    let crate::Slot::Var(slot) = self.slot_of(&pattern.subject) else {
                        return None;
                    };
                    Some(Subject::Column(slot))
                }
                _ => None,
            }
        } else {
            None
        };
        let inputs = if seeds.len() == 1 {
            (seeds[0][object] == UNBOUND).then_some(Seeds::Single)?
        } else if patterns.len() == 1 {
            self.probe_seeds(seeds, object, &pattern.predicate)?
        } else {
            self.join_seeds(
                seeds,
                object,
                rectangle?,
                pattern,
                demand.mixing != Mixing::Disabled,
            )?
        };
        Some(FoldOrder {
            object,
            direct: demand.direct,
            seeds: inputs,
            rectangle,
            single_center: demand.mixing == Mixing::Filtered,
            overlap: if demand.mixing == Mixing::Plain
                && matches!(inputs, Seeds::Mixed(plan) if plan.has_bound())
            {
                overlap::Pattern::recognize(seeds, object)
            } else {
                None
            },
        })
    }

    fn probe_seeds(
        &self,
        seeds: &[Row],
        object: usize,
        predicate: &NamedNodePattern,
    ) -> Option<Seeds> {
        let NamedNodePattern::NamedNode(p) = predicate else {
            return None;
        };
        let mut scratch = false;
        let mut poll = self.fold_poll();
        for seed in seeds {
            poll();
            if seed[object] != UNBOUND {
                if id_tag::of(seed[object]) != id_tag::SCRATCH {
                    return None;
                }
                scratch = true;
            }
        }
        // Virtual graphs can contain scratch IDs, and masks may be unknown.
        if scratch
            && (self.data.get().is_some()
                || self.snap.object_tag_mask(self.lookup(&p.clone().into())?)?
                    & (1_u16 << id_tag::SCRATCH)
                    != 0)
        {
            return None;
        }
        Some(Seeds::ProbeBatch)
    }

    /// The proof belongs to this scan's seeds. Consume them exactly once
    /// and restore only the completed output, before the next operator.
    pub(crate) fn ordered_scan_rows(
        &self,
        patterns: &[TriplePattern],
        seeds: Vec<Row>,
        scan: impl FnOnce(Vec<Row>) -> Vec<Row>,
    ) -> Vec<Row> {
        let order = self.scan_order(patterns, &seeds);
        let mut rows = scan(seeds);
        if let Some(order) = order {
            self.restore_scan(order, &mut rows, 1, |chunk| chunk[0].as_mut_slice());
        }
        rows
    }

    pub(super) fn ordered_group_scan(
        &self,
        patterns: &[TriplePattern],
        seeds: Vec<Row>,
        filters: &[(&Expression, Vec<usize>)],
    ) -> Vec<TermId> {
        let order = self.scan_order(patterns, &seeds);
        let mut flat = self.eval_bgp_filtered_flat(patterns, seeds, filters);
        if let Some(order) = order {
            self.restore_scan(order, &mut flat, self.vars.len(), |chunk| chunk);
        }
        flat
    }

    /// This eager right relation is only part of a larger join. Its
    /// witness blocks cannot establish the complete group input.
    pub(super) fn restore_eager_probe(
        &self,
        patterns: &[TriplePattern],
        seeds: &[Row],
        flat: &mut [TermId],
    ) {
        if let Some(mut order) = self.scan_order(patterns, seeds) {
            order.rectangle = None;
            self.restore_scan(order, flat, self.vars.len(), |chunk| chunk);
        }
    }
}

impl FoldOrder {
    fn same_run(&self, a: &[TermId], b: &[TermId]) -> bool {
        // The graph is a set. Even identical consecutive seed bindings
        // start a fresh run when the object ID returns to its first hit.
        // OPTIONAL can retain a missing seed. It is its own result and
        // must never be included in either adjacent expansion.
        let (x, y) = (a[self.object], b[self.object]);
        (!matches!(self.seeds, Seeds::ProbeBatch)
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

type Rank<T> = (TermId, usize, String, T);

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    fn fold_poll(&self) -> impl FnMut() + '_ {
        let mut ticks = 0usize;
        move || {
            if ticks.is_multiple_of(4096) {
                self.check();
            }
            ticks = ticks.wrapping_add(1);
        }
    }

    /// Rank inline literals at their dictionary insertion points. Carry
    /// either the leaf ID or its original row index through the sort.
    /// The charge covers the entire live input and the rendered keys.
    fn sorted_fold_keys<T: Ord>(
        &self,
        rows: usize,
        ids: impl ExactSizeIterator<Item = (TermId, T)>,
        mixed: bool,
        first_literal: &mut Option<TermId>,
        poll: &mut impl FnMut(),
    ) -> Option<(Vec<Rank<T>>, Option<crate::Reservation<'a>>)> {
        let bound = |text: &str| {
            self.snap
                .literal_text_bound(text, false)
                .unwrap_or_else(|e| storage_failure(e))
        };
        let mut bytes = (rows as u64)
            .saturating_mul(self.row_bytes())
            .saturating_add((ids.len() as u64).saturating_mul(size_of::<Rank<T>>() as u64));
        let mut held = self.reserve(bytes);
        let mut keys = Vec::with_capacity(ids.len());
        for (id, payload) in ids {
            poll();
            if let Some((position, order)) = self.snap.literal_fold_position(id) {
                keys.push((position, order, String::new(), payload));
            } else if let Some(term) = value_id::decode_inline(id) {
                let text = term.to_string();
                let rank = if mixed {
                    bound(&text)?
                } else if let Some(rank) = *first_literal {
                    rank
                } else {
                    // Without exceptions a single probe covers all runs.
                    let rank = bound("")?;
                    *first_literal = Some(rank);
                    rank
                };
                bytes = bytes.saturating_add(text.capacity() as u64);
                Ctx::<S>::resize(&mut held, bytes);
                keys.push((rank, 0, text, payload));
            } else {
                keys.push((id, usize::MAX, String::new(), payload));
            }
        }
        keys.sort_unstable_by(|a, b| {
            poll();
            a.cmp(b)
        });
        Some((keys, held))
    }

    /// A pushed single-key COUNT walks one ordered index prefix. Each
    /// object owns a complete group row, including its own counts. Follow
    /// the permutation cycles in place so those counts stay attached.
    pub(super) fn restore_count_keys(&self, group_vars: &[usize], rows: &mut [Row]) {
        let (Some(demand), [key]) = (self.fold.get(), group_vars) else {
            return;
        };
        if demand.slot != Some(*key) || rows.len() < 2 {
            return;
        }
        let mut poll = self.fold_poll();
        let mut inline = false;
        let mut mixed = false;
        for (i, r) in rows.iter().enumerate() {
            poll();
            let id = r[*key];
            if i > 0 && rows[i - 1][*key] >= id {
                return;
            }
            inline |= value_id::valid(id);
            mixed |= id_tag::of(id) == id_tag::LITERAL;
        }
        if !inline {
            return;
        }
        let ids = rows.iter().enumerate().map(|(i, r)| (r[*key], i));
        let Some((mut ranks, _held)) =
            self.sorted_fold_keys(rows.len(), ids, mixed, &mut None, &mut poll)
        else {
            return;
        };
        for start in 0..rows.len() {
            let mut next = start;
            loop {
                poll();
                let from = std::mem::replace(&mut ranks[next].3, next);
                if from == start {
                    break;
                }
                rows.swap(next, from);
                next = from;
            }
        }
    }

    /// Only the leaf object may differ between equal-width blocks of
    /// witnesses. Updating its slot then permutes complete blocks.
    fn restore_leaf_blocks<T>(
        &self,
        run: &mut [T],
        stride: usize,
        width: usize,
        live_rows: usize,
        slot: impl Fn(&mut [T]) -> &mut TermId,
        first_literal: &mut Option<TermId>,
        poll: &mut impl FnMut(),
    ) -> Option<()> {
        let block = width * stride;
        if run.len() <= block
            || !run.chunks_exact_mut(block).any(|r| {
                poll();
                value_id::valid(*slot(&mut r[..stride]))
            })
        {
            return Some(());
        }
        let mixed = run.chunks_exact_mut(block).any(|r| {
            poll();
            id_tag::of(*slot(&mut r[..stride])) == id_tag::LITERAL
        });
        let ids = run.chunks_exact_mut(block).map(|chunk| {
            let id = *slot(&mut chunk[..stride]);
            (id, id)
        });
        let (keys, _held) = self.sorted_fold_keys(live_rows, ids, mixed, first_literal, poll)?;
        for (witnesses, (_, _, _, id)) in run.chunks_exact_mut(block).zip(keys) {
            for chunk in witnesses.chunks_exact_mut(stride) {
                poll();
                *slot(chunk) = id;
            }
        }
        Some(())
    }

    /// A two-arm OPTIONAL constructs the witness blocks itself. The
    /// expansion budget already holds every live row, so charge keys
    /// only. Cache the literal boundary across centers in this operator.
    pub(crate) fn optional_arm_order(&self) -> impl FnMut(usize, &mut [Row], usize) + '_ {
        let target = self.fold.get().and_then(|d| d.slot);
        let mut first_literal = None;
        let mut poll = self.fold_poll();
        move |object, rows, width| {
            if target == Some(object) && width != 0 && rows.len().is_multiple_of(width) {
                let _ = self.restore_leaf_blocks(
                    rows,
                    1,
                    width,
                    0,
                    |r| &mut r[0][object],
                    &mut first_literal,
                    &mut poll,
                );
            }
        }
    }

    /// The context owns the active graph, budget and lexical key cache.
    /// The plan supplies only blocks whose witnesses permit a permutation.
    fn restore_scan<T>(
        &self,
        order: FoldOrder,
        rows: &mut [T],
        stride: usize,
        row: impl Fn(&mut [T]) -> &mut [TermId],
    ) {
        let live_rows = rows.len() / stride;
        let mut first_literal = None;
        order.restore(
            rows,
            stride,
            &row,
            self.fold_poll(),
            |p, s| {
                on_data!(self, |g| g.indexed_object_count(p, s))
                    .unwrap_or_else(|e| storage_failure(e))
            },
            |run, width, poll| {
                self.restore_leaf_blocks(
                    run,
                    stride,
                    width,
                    live_rows,
                    |chunk| &mut row(chunk)[order.object],
                    &mut first_literal,
                    poll,
                )
            },
        );
    }
}

impl FoldOrder {
    fn restore<T, P: FnMut()>(
        &self,
        rows: &mut [T],
        stride: usize,
        row: &impl Fn(&mut [T]) -> &mut [TermId],
        mut poll: P,
        mut degree: impl FnMut(TermId, TermId) -> Option<u64>,
        mut restore_block: impl FnMut(&mut [T], usize, &mut P) -> Option<()>,
    ) {
        if self.order_independent(rows.chunks_exact_mut(stride).map(|chunk| {
            poll();
            row(chunk)[self.object]
        })) {
            return;
        }
        // Verify every copy before mutating any row. Keep all copies
        // charged while ranking the first, including its rendered keys.
        if matches!(self.seeds, Seeds::Identical(_)) && self.rectangle.is_none() {
            return;
        }
        if self.single_center {
            let Some(subject) = self.rectangle else {
                return;
            };
            let mut first = None;
            for chunk in rows.chunks_exact_mut(stride) {
                poll();
                let center = subject.id(row(chunk));
                if *first.get_or_insert(center) != center {
                    return;
                }
            }
        }
        if let Seeds::Mixed(plan) = self.seeds {
            let Some(subject) = self.rectangle else {
                return;
            };
            if let Some(pattern) = self.overlap
                && let Some(layout) =
                    pattern.resolve(rows, stride, self.object, subject, row, &mut poll, |id| {
                        plan.degree(id, &mut degree)
                    })
            {
                layout.restore(rows, stride, self.object, row, &mut poll, restore_block);
                return;
            }
            if !plan.verify(rows, stride, self.object, subject, row, &mut poll, degree) {
                return;
            }
        }
        let (rows, copies) = match self.seeds {
            Seeds::Identical(count) => {
                let Some(parts) = rectangle::verified_copies(rows, stride, count, row, &mut poll)
                else {
                    return;
                };
                parts
            }
            _ => rows.split_at_mut(rows.len()),
        };
        let n = rows.len() / stride;
        let at = |i: usize| i * stride..(i + 1) * stride;
        let mut start = 0;
        let mut inspected = 0;
        let mixed = matches!(self.seeds, Seeds::Mixed(_));
        while start < n {
            poll();
            let rectangle = if start >= inspected
                && let Some(subject) = self.rectangle
            {
                let (length, width) = subject.inspect(
                    &mut rows[start * stride..],
                    stride,
                    self.object,
                    mixed,
                    row,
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
                    if !self.same_run(row(&mut left[at(end - 1)]), row(&mut right[..stride])) {
                        break;
                    }
                    end += 1;
                }
                (end, 1)
            };
            let run = &mut rows[start * stride..end * stride];
            start = end;
            if restore_block(run, width, &mut poll).is_none() {
                break;
            }
        }
        if !copies.is_empty() {
            for copy in copies.chunks_exact_mut(rows.len()) {
                for (original, target) in rows
                    .chunks_exact_mut(stride)
                    .zip(copy.chunks_exact_mut(stride))
                {
                    poll();
                    row(target)[self.object] = row(original)[self.object];
                }
            }
        }
    }
}
