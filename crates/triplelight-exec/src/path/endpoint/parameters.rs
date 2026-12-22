//! SPARQL 1.1 substitutes bindings into EXISTS before evaluating paths.
//! Only a variable already bound on entry becomes a term. A variable
//! supplied by an ordinary join inside the pattern stays a column.
use super::{Ctx, Row, Snapshot, TermId, TermPattern, UNBOUND};
use crate::sparql::GraphPattern;
use std::cell::RefCell;

type Binding = (usize, TermId);

/// Key the substitution by the borrowed occurrence.
/// The pattern stays alive throughout evaluation. No address is dereferenced
/// or retained in the result cache. A subquery with the same names has
/// disjoint occurrences and starts its own scope.
#[derive(Default)]
pub(crate) struct Parameters(RefCell<Vec<Binding>>);

impl Parameters {
    pub(super) fn get(&self, term: &TermPattern) -> Option<TermId> {
        let bindings = self.0.borrow();
        let key = std::ptr::from_ref(term).addr();
        let i = bindings.binary_search_by_key(&key, |entry| entry.0).ok()?;
        Some(bindings[i].1)
    }
}

struct Frame<'a> {
    current: &'a Parameters,
    saved: Vec<Binding>,
}

impl Drop for Frame<'_> {
    fn drop(&mut self) {
        self.current.0.replace(std::mem::take(&mut self.saved));
    }
}

/// Collect path occurrences in the current scope only. Nested EXISTS in
/// expressions enters separately, using the solution at that point.
fn visit(pattern: &GraphPattern, f: &mut impl FnMut(&TermPattern)) {
    use GraphPattern::*;
    match pattern {
        Bgp { .. } | Values { .. } | Project { .. } | Service { .. } => {}
        Path {
            subject, object, ..
        } => {
            f(subject);
            f(object);
        }
        Join { left, right }
        | LeftJoin { left, right, .. }
        | Union { left, right }
        | Minus { left, right } => {
            visit(left, f);
            visit(right, f);
        }
        Filter { inner, .. }
        | Extend { inner, .. }
        | OrderBy { inner, .. }
        | Distinct { inner }
        | Reduced { inner }
        | Slice { inner, .. }
        | Group { inner, .. }
        | Graph { inner, .. } => visit(inner, f),
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn with_path_parameters(
        &self,
        pattern: &GraphPattern,
        row: Row,
        eval: impl FnOnce(Row) -> bool,
    ) -> bool {
        if matches!(
            pattern,
            GraphPattern::Bgp { .. } | GraphPattern::Values { .. }
        ) {
            return eval(row);
        }
        let mut bindings = self.list(size_of::<Binding>() as u64);
        visit(pattern, &mut |term| {
            if let TermPattern::Variable(v) = term
                && let Some(&slot) = self.vars.get(v.as_str())
                && let Some(&id) = row.get(slot)
                && id != UNBOUND
            {
                bindings.push((std::ptr::from_ref(term).addr(), id));
            }
        });
        if bindings.is_empty() {
            return eval(row);
        }
        bindings.values.sort_unstable_by_key(|entry| entry.0);
        // Keep the buffer reservation live until after the frame is dropped.
        let _frame = Frame {
            current: &self.path_parameters,
            saved: self
                .path_parameters
                .0
                .replace(std::mem::take(&mut bindings.values)),
        };
        eval(row)
    }
}
