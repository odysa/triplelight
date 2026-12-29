//! Terminal SELECT only. Nested Project still clears its private slots and
//! joins its caller. Only a pure join under a covering terminal order
//! may emit witnesses in a different order.
use crate::sparql::{Expression, GraphPattern, OrderExpression};
use crate::{Ctx, IdSolutions, Options, Row, Snapshot, TermId, Variable, phase};

/// Projection positions refer to the order key tuple. A hidden sort column
/// is legal. Requiring coverage means a tuple also identifies its output.
struct Layout {
    keys: Vec<(usize, bool)>,
    projection: Vec<usize>,
}

impl Layout {
    fn read(
        variables: &[Variable],
        expression: &[OrderExpression],
        slot: impl Fn(&Variable) -> usize,
    ) -> Option<Self> {
        if !(1..=4).contains(&variables.len()) || !(1..=4).contains(&expression.len()) {
            return None;
        }
        let mut keys = Vec::with_capacity(expression.len());
        for key in expression {
            let (OrderExpression::Asc(Expression::Variable(v))
            | OrderExpression::Desc(Expression::Variable(v))) = key
            else {
                return None;
            };
            keys.push((slot(v), matches!(key, OrderExpression::Desc(_))));
        }
        let mut projection = Vec::with_capacity(variables.len());
        for v in variables {
            let col = slot(v);
            projection.push(keys.iter().position(|&(k, _)| k == col)?);
        }
        Some(Self { keys, projection })
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_ordered_project(
        &self,
        pattern: &GraphPattern,
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        let GraphPattern::Project {
            inner: order,
            variables,
        } = pattern
        else {
            return None;
        };
        let GraphPattern::OrderBy { inner, expression } = order.as_ref() else {
            return None;
        };
        if !opts.raw_ids
            || !self.plain_default(opts)
            || self.budget.is_some()
            || self.order_limit.get().is_some()
            || std::env::var("TL_IRI_RANK").as_deref() == Ok("1")
        {
            return None;
        }
        let compact = std::env::var("TL_ORDERED_PROJECT").as_deref() == Ok("1");
        let factor =
            matches!(inner.as_ref(), GraphPattern::Join { .. }) && self.factor_projection();
        if !compact && !factor {
            return None;
        }
        let layout = Layout::read(variables, expression, |v| self.var(v))?;
        // A speculative visitor is allowed only for this exact top-level
        // Join. The path module accepts a pure BGP with one positive path.
        // No nested LIMIT, aggregate, extension call or secondary order
        // can observe the order of this private stream.
        let groups = if factor && let GraphPattern::Join { left, right } = inner.as_ref() {
            let mode = compact
                .then(|| std::env::var("TL_GROUP_PROJECT").ok())
                .flatten();
            if matches!(mode.as_deref(), Some("mask" | "1")) {
                self.ordered_groups(
                    &layout.keys,
                    &layout.projection,
                    mode.as_deref() == Some("mask"),
                    |sink| self.visit_bridge(left, right, sink),
                )
            } else {
                self.materialize_factors(left, right).and_then(|rows| {
                    let n = rows.len();
                    let ids = if compact {
                        self.project_reordered(&rows, &layout.keys, &layout.projection)?
                    } else {
                        self.validate_reordered(&rows, &layout.keys)?;
                        self.sort_project(rows, expression, &layout)
                    };
                    Some((n, ids))
                })
            }
        } else {
            None
        };
        if !compact && groups.is_none() {
            return None;
        }
        let project = self.begin_op(pattern, 1);
        let ordered = self.begin_op(order, 1);
        let (n, ids) = groups.unwrap_or_else(|| {
            // A refusal means *all* tentative rows have been discarded.
            // Sort the original producer stably, including numeric ties and
            // unequal IDs with identical IRI strings. Evaluate volatile inputs
            // only once, even on a data-dependent compact-sort decline.
            let rows = self.eval(inner, vec![self.empty_row()]);
            let n = rows.len();
            let ids = phase::sort(|| {
                if let Some(ids) = self.project_ranked(&rows, &layout.keys, &layout.projection) {
                    return ids;
                }
                if std::env::var("TL_ORDERED_PROJECT_TRACE").as_deref() == Ok("1") {
                    eprintln!("ORDERED223 fallback rows={n}");
                }
                self.sort_project(rows, expression, &layout)
            });
            (n, ids)
        });
        ordered.finish(n);
        let scratch = self.collect_scratch(&ids);
        project.finish(n);
        self.check();
        Some(IdSolutions {
            vars: variables.clone(),
            ids,
            scratch,
            rows: n,
        })
    }
    fn sort_project(
        &self,
        rows: Vec<Row>,
        expression: &[OrderExpression],
        layout: &Layout,
    ) -> Vec<TermId> {
        let mut ids = Vec::with_capacity(rows.len() * layout.projection.len());
        let sorted = self.sort_rows(expression, None, rows, None);
        for (i, row) in sorted.into_iter().enumerate() {
            if i.is_multiple_of(1024) {
                self.check();
            }
            for &k in &layout.projection {
                ids.push(row[layout.keys[k].0]);
            }
        }
        ids
    }
}

#[cfg(test)]
mod tests;
