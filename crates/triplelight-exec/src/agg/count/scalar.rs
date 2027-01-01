//! Shared recognition and RDF output for exact COUNT. A wider
//! integer may bypass the expression engine only at a proven terminal.
use crate::{
    Ctx, IdSolutions, Options,
    model::TermId,
    sparql::{AggregateExpression, Expression, GraphPattern},
    storage::Snapshot,
};
use triplelight_rdf::{Literal, Variable, vocab::xsd};

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn count_literal(&self, n: impl ToString) -> TermId {
        self.intern(&Literal::new_typed_literal(n.to_string(), xsd::INTEGER).into())
    }

    /// The result cannot feed a cast, expression, inner group or
    /// ORDER BY. Call only on the original top-level projection.
    pub(crate) fn terminal_count<'q>(
        &self,
        pattern: &'q GraphPattern,
    ) -> Option<(&'q Variable, &'q GraphPattern)> {
        let (projected, inner, AggregateExpression::CountSolutions { distinct: false }) =
            self.terminal_scalar(pattern)?
        else {
            return None;
        };
        Some((projected, inner))
    }

    pub(super) fn terminal_scalar<'q>(
        &self,
        pattern: &'q GraphPattern,
    ) -> Option<(&'q Variable, &'q GraphPattern, &'q AggregateExpression)> {
        if !self.count_pushdown {
            return None;
        }
        let GraphPattern::Project { inner, variables } = pattern else {
            return None;
        };
        let [projected] = variables.as_slice() else {
            return None;
        };
        let GraphPattern::Extend {
            inner,
            variable,
            expression: Expression::Variable(source),
        } = inner.as_ref()
        else {
            return None;
        };
        if projected != variable || source == variable {
            return None;
        }
        let GraphPattern::Group {
            inner,
            variables,
            aggregates,
        } = inner.as_ref()
        else {
            return None;
        };
        let [(output, aggregate)] = aggregates.as_slice() else {
            return None;
        };
        if !variables.is_empty() || source != output {
            return None;
        }
        Some((projected, inner, aggregate))
    }

    /// Only invoked by run_select before any correlations or inner
    /// projections. A decline never exposes partial rows to the caller.
    pub(crate) fn try_anchor_product(
        &self,
        pattern: &GraphPattern,
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        let GraphPattern::Project { inner, .. } = pattern else {
            return None;
        };
        let (body, scalar) = match self.terminal_count(pattern) {
            Some((_, body)) if !self.general_group => (body, true),
            _ => (inner.as_ref(), false),
        };
        self.budget?;
        if !self.simple_select(opts)
            || !matches!(body, GraphPattern::Join { .. })
            || std::env::var("TL_FACTOR_ANCHORS").as_deref() != Ok("product")
        {
            return None;
        }

        let intern = |value: u128| self.count_literal(value);
        let count: Option<&dyn Fn(u128) -> TermId> = if scalar { Some(&intern) } else { None };
        self.project_anchors(pattern, body, count)
    }
}
