//! A BGP can supply the sources of a nullable path before a unary
//! suffix. Propagate possible witnesses backwards first, then select on
//! the source column as the BGP is produced. The producer still determines
//! input order and multiplicity, including repeated values of that column.
mod factors;
mod support;

use super::{Ctx, GraphPattern, Row, Slot, Snapshot, UNBOUND};
use crate::triple_term_free;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// A fixed-endpoint closure over a slot produced by the BGP is a
    /// unary selection, with no extra columns or duplicate elimination.
    pub(crate) fn try_path_selection(&self, left: &GraphPattern, right: &GraphPattern, input: &[Row]) -> Option<Vec<Row>> {
        let GraphPattern::Path { subject, path, object } = right else { return None };
        let (base, first) = match left {
            GraphPattern::Join { left, right } if matches!(right.as_ref(), GraphPattern::Path { .. }) => (left.as_ref(), Some(right.as_ref())),
            _ => (left, None),
        };
        if let GraphPattern::Join { left: bgp, right: anchor } = base {
            return self.anchored_chain(bgp, [anchor, first?, right], input);
        }
        let GraphPattern::Bgp { patterns } = base else { return None };
        if patterns.is_empty() || !triple_term_free(patterns)
            || input.len() != 1 || input[0].iter().any(|&id| id != UNBOUND)
        {
            return None;
        }
        if let Some(rows) = self.path_star(patterns, [Some(right), first], input) { return Some(rows) }
        if let Some(rows) = self.pull_support(patterns, first, right, &input[0]) { return Some(rows) }
        if first.is_some() { return None }
        if let Some(rows) = self.closed_prefix(patterns, right, &input[0]) { return Some(rows) }
        if let Some(rows) = self.demand_bgp(patterns, right, input) { return Some(rows) }
        if let Some(rows) = self.factor_unary(patterns, subject, path, object) { return Some(rows) }
        let (key, test) = self.membership_test(subject, path, object)?;
        if !patterns.iter().any(|t| self.slots(t).contains(&Slot::Var(key))) { return None }
        if let Some(rows) = self.path_product(patterns, input, key, right) { return Some(rows) }
        let flat = self.select_bgp_keys(patterns, key, test);
        let w = self.vars.len();
        let _flat = self.reserve(flat.capacity() as u64 * 8);
        self.fits(((flat.len() / w) as u64).saturating_mul(self.row_bytes()));
        Some(flat.chunks_exact(w).enumerate().map(|(i, row)| {
            if i.is_multiple_of(4096) { self.check() }
            row.to_vec()
        }).collect())
    }
}
