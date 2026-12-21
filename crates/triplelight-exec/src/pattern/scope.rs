//! Decide when outer mappings may restrict the evaluation of a right operand.
//! Both ordinary JOIN and OPTIONAL use this rule before passing in bindings.

#[cfg(not(feature = "rdf-12"))]
use crate::sparql::TermPattern;
use crate::sparql::{Expression, GraphPattern, NamedNodePattern};
#[cfg(feature = "rdf-12")]
use crate::triple_term;
use crate::{expr_vars, impure, memo_safe, walk_vars};
use std::collections::HashSet;

/// Does joining the input into this group early preserve its answer bag?
/// In particular an inner OPTIONAL may bind a variable missing on its
/// mandatory side. Restricting that match by an incompatible outer value
/// would turn a successful match into a spurious unmatched left row.
pub(crate) fn accepts_bindings(pattern: &GraphPattern, bound: &impl Fn(&str) -> bool) -> bool {
    let safe = |p| accepts_bindings(p, bound);
    match pattern {
        GraphPattern::Bgp { .. } | GraphPattern::Path { .. } | GraphPattern::Values { .. } => true,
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
            if mentioned
                .iter()
                .any(|name| !mandatory.contains(name) && bound(name))
            {
                return false;
            }
            if let GraphPattern::LeftJoin {
                expression: Some(expr),
                ..
            } = pattern
            {
                let other = certainly_bound(right);
                return !impure(expr)
                    && expr_vars(expr)
                        .iter()
                        .all(|name| mandatory.contains(name) || other.contains(name));
            }
            true
        }
        // These operators must see the subquery's own bag. In particular
        // DISTINCT after joining back would collapse duplicate outer rows.
        GraphPattern::Slice { .. }
        | GraphPattern::OrderBy { .. }
        | GraphPattern::Distinct { .. }
        | GraphPattern::Reduced { .. }
        | GraphPattern::Group { .. } => false,
        // Project starts with an empty row, hiding the outer bindings,
        // but an OPTIONAL probe may invoke it once per left row. A fresh
        // term in the projected group would then be generated repeatedly.
        GraphPattern::Project { inner, .. } => memo_safe(inner),
        GraphPattern::Graph { inner, .. } | GraphPattern::Service { inner, .. } => safe(inner),
    }
}

fn local(expr: &Expression, inner: &GraphPattern) -> bool {
    // Scope includes the number of evaluations. An expression can have
    // no free variables yet still depend on its particular invocation.
    if impure(expr) {
        return false;
    }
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
