//! SPARQL solution modifiers. A slice may bound an index scan, a grouped
//! ranking or an ordinary sort. Keep that decision above expression ordering
//! and aggregation so neither operator needs to call the other.
use crate::sparql::{Expression, GraphPattern, OrderExpression};
use crate::storage::Snapshot;
use crate::{Ctx, Row, Slot, UNBOUND, bgp, impure, phase, plan_trace, storage_failure, walk_expr, walk_vars};
#[cfg(feature = "rdf-12")]
use crate::triple_term;
use std::collections::HashSet;

mod ordered;

/// A slice can count input rows directly, or different projected bindings.
#[derive(Clone, Copy)]
pub(super) enum Limit {
    Rows(usize),
    Distinct(usize, [usize; 2]),
}

impl Limit {
    /// When sort keys are projected columns, every occurrence of a projected
    /// binding has the same sort keys. Its first occurrence wins every stable
    /// tie, so deduplicating before sorting gives the same distinct prefix.
    fn projected(
        pattern: &GraphPattern, top: usize, slot: impl Fn(&triplelight_rdf::Variable) -> usize,
    ) -> Option<Self> {
        let GraphPattern::Distinct { inner } = pattern else { return None };
        let GraphPattern::Project { inner, variables } = inner.as_ref() else { return None };
        let GraphPattern::OrderBy { expression, .. } = inner.as_ref() else { return None };
        if !(1..=512).contains(&top) || !(1..=2).contains(&variables.len()) { return None }
        for key in expression {
            let (OrderExpression::Asc(Expression::Variable(v)) | OrderExpression::Desc(Expression::Variable(v))) = key else { return None };
            if !variables.contains(v) { return None }
        }
        Some(Self::Distinct(top, [slot(variables.first()?), slot(variables.last()?)]))
    }

    fn apply(self, rows: &mut Vec<Row>, mut check: impl FnMut()) -> Option<usize> {
        let (top, slots) = match self {
            Self::Rows(top) => return Some(top),
            Self::Distinct(top, slots) => (top, slots),
        };
        // The ordinary DISTINCT remains in place. Cap the temporary ID set and
        // avoid building it when the requested prefix is already a large share.
        if rows.len() > 1 << 18 || top > rows.len() / 8 { return None }
        let mut seen = crate::id_hash::fast_set(rows.len());
        let mut n = 0usize;
        rows.retain(|row| {
            if n.is_multiple_of(4096) { check() }
            n += 1;
            seen.insert(slots.map(|slot| row[slot]))
        });
        Some(top)
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Resolve all ORDER BY decisions here so only one operator can consume
    /// an enclosing slice. Group ranking requires a plain row limit.
    pub(super) fn eval_order_by(&self, inner: &GraphPattern, expression: &[OrderExpression], input: Vec<Row>) -> Vec<Row> {
        let limit = self.order_limit.take();
        let direct = match limit {
            Some(Limit::Rows(top)) => Some(top),
            _ => None,
        };
        let alias = self.order_alias(inner, expression, &input, direct);
        if let (Some(top), Some(bound)) = (direct, alias)
            && self.budget.is_none()
            && let Some(result) = self.try_ranked_groups(inner, expression, bound, top, &input)
        {
            return result;
        }
        let mut rows = self.eval(inner, input);
        phase::sort(|| {
            let limit = limit.and_then(|goal| goal.apply(&mut rows, || self.check()));
            self.sort_rows(expression, limit, rows, alias)
        })
    }

    /// A fresh alias computed immediately below ORDER BY can supply the same pure expression.
    fn order_alias<'p>(
        &self,
        inner: &'p GraphPattern,
        keys: &[OrderExpression],
        input: &[Row],
        limit: Option<usize>,
    ) -> Option<(&'p Expression, usize)> {
        let GraphPattern::Extend { inner, variable, expression } = inner else { return None };
        let uses_expression = keys.iter().any(|key| match key {
            OrderExpression::Asc(e) | OrderExpression::Desc(e) => e == expression,
        });
        // A grouped join can also rank by the alias name, or rank by
        // the group key alone and compute the alias only for winners.
        let grouped = matches!(limit, Some(1..=512)) && self.budget.is_none()
            && matches!(inner.as_ref(), GraphPattern::Join { .. })
            && matches!(keys.first(), Some(OrderExpression::Asc(Expression::Variable(_))
                | OrderExpression::Desc(Expression::Variable(_))));
        if (!uses_expression && !grouped) || impure(expression) {
            return None;
        }
        let col = self.var(variable);
        if input.iter().any(|row| row[col] != UNBOUND) {
            return None;
        }
        let mut names = Vec::new();
        walk_vars(inner, &mut names);
        walk_expr(expression, &mut names);
        // If the expression errors, Extend leaves this fresh column unbound. The operand columns
        // are unchanged, so ordering by the alias reproduces both values and expression errors.
        (!names.iter().any(|name| name == variable.as_str())).then_some((expression, col))
    }

    /// First solutions of an unordered BGP scan or property path, optionally projected.
    /// A more general shape or nonempty incoming binding needs full evaluation.
    fn first_matches(&self, p: &GraphPattern, input: &[Row], need: usize) -> Option<Vec<Row>> {
        if input.len() != 1 || input[0].iter().any(|&x| x != UNBOUND) { return None }
        let (inner, keep) = match p {
            GraphPattern::Project { inner, variables } => (inner.as_ref(), Some(variables)),
            _ => (p, None),
        };
        let GraphPattern::Bgp { patterns } = inner else {
            let mut rows = match inner {
                GraphPattern::Path { subject, path, object } => self.first_path(subject, path, object, need)?,
                GraphPattern::Join { left, right } => self.first_path_join(left, right, input, need)?,
                _ => return None,
            };
            if let Some(vars) = keep {
                let cols: HashSet<_> = vars.iter().map(|v| self.var(v)).collect();
                for row in &mut rows {
                    for (i, id) in row.iter_mut().enumerate() { if !cols.contains(&i) { *id = UNBOUND } }
                }
            }
            return Some(rows);
        };
        let keep = keep.map(|vars| vars.iter().map(|v| self.var(v)).collect::<HashSet<_>>());
        let [t] = patterns.as_slice() else { return None };
        #[cfg(feature = "rdf-12")]
        if triple_term::has_triple_term(t) { return None }
        let slots = self.slots(t);
        let mut out = Vec::new();
        // EXPLAIN names this path: one pattern scanned in index order until `need` solutions.
        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        if need == 0 || slots.iter().any(|s| matches!(s, Slot::Const(None))) {
            if let Some(tr) = tr { tr.finish("empty", 0) }
            return Some(out);
        }
        let fixed = slots.map(|s| if let Slot::Const(c) = s { c } else { None });
        let (perm, prefix, n) = bgp::choose_perm(&fixed);
        let order = perm.order();
        on_data!(self, |g| for batch in g.scan(perm, &prefix[..n]) {
            self.check();
            let b = batch.unwrap_or_else(|e| storage_failure(e));
            for ((&c0, &c1), &c2) in b.cols[0].iter().zip(&b.cols[1]).zip(&b.cols[2]) {
                let key = [c0, c1, c2];
                let mut row = self.empty_row();
                // A repeated variable (`?x :p ?x`) must take the same value in every position it occupies.
                let consistent = (0..3).all(|k| match slots[order[k]] {
                    Slot::Const(_) => true,
                    Slot::Var(v) => { let x = key[k]; if row[v] == UNBOUND { row[v] = x; true } else { row[v] == x } }
                });
                if !consistent { continue }
                if let Some(keep) = &keep { for (j, x) in row.iter_mut().enumerate() { if !keep.contains(&j) { *x = UNBOUND } } }
                out.push(row);
                if out.len() == need { break }
            }
            if out.len() == need { break }
        });
        if let Some(tr) = tr { tr.finish("first-k", out.len()) }
        Some(out)
    }

    pub(super) fn eval_slice(&self, inner: &GraphPattern, start: &usize, length: &Option<usize>, input: Vec<Row>) -> Vec<Row> {
        if let Some(l) = length {
            let direct = match inner {
                GraphPattern::OrderBy { .. } => true,
                GraphPattern::Project { inner, .. } => matches!(inner.as_ref(), GraphPattern::OrderBy { .. }),
                _ => false,
            };
            let top = start.saturating_add(*l);
            if direct { self.order_limit.set(Some(Limit::Rows(top))) }
            else if self.budget.is_none() && input.len() == 1 && input[0].iter().all(|&v| v == UNBOUND)
                && let Some(goal) = Limit::projected(inner, top, |v| self.var(v))
            {
                self.order_limit.set(Some(goal));
            }
            // An unordered slice may return any `start + l` solutions: a one-pattern BGP stops its scan there
            // instead of materializing every match (ASK and `LIMIT k` over one pattern, #153).
            else if let Some(rows) = self.first_matches(inner, &input, top) {
                return rows.into_iter().skip(*start).collect();
            }
        }
        let rows = self.eval(inner, input);
        self.order_limit.set(None);
        rows.into_iter().skip(*start).take(length.unwrap_or(usize::MAX)).collect()
    }
}
