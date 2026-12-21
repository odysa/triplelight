//! Decide when outer mappings may restrict the evaluation of a right operand.
//! Both ordinary JOIN and OPTIONAL use this rule before passing in bindings.

#[cfg(not(feature = "rdf-12"))]
use crate::sparql::TermPattern;
use crate::sparql::{Expression, GraphPattern, NamedNodePattern};
use crate::storage::Snapshot;
#[cfg(feature = "rdf-12")]
use crate::triple_term;
use crate::{Ctx, Row, UNBOUND, expr_vars, walk_vars};
use std::collections::HashSet;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Does joining the input into this group early preserve its answer bag?
    /// In particular an inner OPTIONAL may bind a variable missing on its
    /// mandatory side. Restricting that match by an incompatible outer value
    /// would turn a successful match into a spurious unmatched left row.
    pub(crate) fn can_bind(&self, pattern: &GraphPattern, input: &[Row]) -> bool {
        let safe = |p| self.can_bind(p, input);
        match pattern {
            GraphPattern::Bgp { .. } | GraphPattern::Path { .. } | GraphPattern::Values { .. } => {
                true
            }
            GraphPattern::Filter { expr, inner } => safe(inner) && local(expr, inner),
            GraphPattern::Extend {
                inner, expression, ..
            } => safe(inner) && local(expression, inner),
            GraphPattern::Join { left, right } | GraphPattern::Union { left, right } => {
                safe(left) && safe(right)
            }
            GraphPattern::Minus { left, right } | GraphPattern::LeftJoin { left, right, .. } => {
                if !safe(left) || !safe(right) {
                    return false;
                }
                // For MINUS a new binding can introduce a shared variable or
                // destroy compatibility. A slot that is unbound on the whole
                // input cannot do either. Keep such groups on the probe path.
                let mandatory = certainly_bound(left);
                let mut mentioned = Vec::new();
                walk_vars(right, &mut mentioned);
                let exposed: Vec<_> = mentioned
                    .iter()
                    .filter(|name| !mandatory.contains(*name))
                    .filter_map(|name| self.vars.get(name).copied())
                    .collect();
                if !exposed.is_empty()
                    && input.chunks(4096).any(|chunk| {
                        self.check();
                        chunk
                            .iter()
                            .any(|row| exposed.iter().any(|&slot| row[slot] != UNBOUND))
                    })
                {
                    return false;
                }
                if let GraphPattern::LeftJoin {
                    expression: Some(expr),
                    ..
                } = pattern
                {
                    let other = certainly_bound(right);
                    return expr_vars(expr)
                        .iter()
                        .all(|name| mandatory.contains(name) || other.contains(name));
                }
                true
            }
            // These operators must see the subquery's own bag. In particular
            // DISTINCT after joining back would collapse duplicate outer rows.
            GraphPattern::Slice { .. }
            | GraphPattern::Distinct { .. }
            | GraphPattern::Reduced { .. }
            | GraphPattern::Group { .. } => false,
            // Project evaluates its input from an empty row and joins back
            // after hiding local variables, so it is a scope boundary already.
            GraphPattern::Project { .. } => true,
            GraphPattern::OrderBy { inner, .. }
            | GraphPattern::Graph { inner, .. }
            | GraphPattern::Service { inner, .. } => safe(inner),
        }
    }
}

fn local(expr: &Expression, inner: &GraphPattern) -> bool {
    let bound = certainly_bound(inner);
    expr_vars(expr).iter().all(|name| bound.contains(name))
}

/// Variables bound in every solution of `p` (an under-approximation): a variable that may be unbound (VALUES UNDEF,
/// OPTIONAL, one UNION branch, a BIND whose expression can fail) is excluded, so an outer value can never leak into it.
pub(super) fn certainly_bound(p: &GraphPattern) -> HashSet<String> {
    match p {
        GraphPattern::Bgp { patterns } => {
            let mut v = Vec::new();
            walk_vars(
                &GraphPattern::Bgp {
                    patterns: patterns.clone(),
                },
                &mut v,
            );
            v.into_iter().collect()
        }
        #[cfg(not(feature = "rdf-12"))]
        GraphPattern::Path {
            subject, object, ..
        } => [subject, object]
            .into_iter()
            .filter_map(|t| match t {
                TermPattern::Variable(v) => Some(v.as_str().to_string()),
                _ => None,
            })
            .collect(),
        // Variables nested in a triple-term endpoint are bound by its unification too.
        #[cfg(feature = "rdf-12")]
        GraphPattern::Path {
            subject, object, ..
        } => {
            let mut b = HashSet::new();
            for t in [subject, object] {
                triple_term::term_names(t, false, &mut |n: String| {
                    b.insert(n);
                })
            }
            b
        }
        GraphPattern::Values {
            variables,
            bindings,
        } => variables
            .iter()
            .enumerate()
            .filter(|(i, _)| {
                bindings
                    .iter()
                    .all(|row| row.get(*i).is_some_and(Option::is_some))
            })
            .map(|(_, v)| v.as_str().to_string())
            .collect(),
        GraphPattern::Join { left, right } => {
            let mut a = certainly_bound(left);
            a.extend(certainly_bound(right));
            a
        }
        GraphPattern::Union { left, right } => {
            let b = certainly_bound(right);
            certainly_bound(left)
                .into_iter()
                .filter(|v| b.contains(v))
                .collect()
        }
        GraphPattern::LeftJoin { left, .. } | GraphPattern::Minus { left, .. } => {
            certainly_bound(left)
        }
        GraphPattern::Filter { inner, .. }
        | GraphPattern::Extend { inner, .. }
        | GraphPattern::OrderBy { inner, .. }
        | GraphPattern::Distinct { inner }
        | GraphPattern::Reduced { inner }
        | GraphPattern::Slice { inner, .. }
        | GraphPattern::Service { inner, .. } => certainly_bound(inner),
        GraphPattern::Graph { name, inner } => {
            let mut b = certainly_bound(inner);
            if let NamedNodePattern::Variable(v) = name {
                b.insert(v.as_str().to_string());
            }
            b
        }
        GraphPattern::Project { inner, variables } => {
            let b = certainly_bound(inner);
            variables
                .iter()
                .map(|v| v.as_str().to_string())
                .filter(|v| b.contains(v))
                .collect()
        }
        // Aggregates such as SAMPLE over an empty group can leave
        // their output variable unbound. Only count mandatory keys.
        GraphPattern::Group {
            inner, variables, ..
        } => {
            let bound = certainly_bound(inner);
            variables
                .iter()
                .map(|v| v.as_str().to_string())
                .filter(|v| bound.contains(v))
                .collect()
        }
    }
}
