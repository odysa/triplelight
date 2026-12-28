//! A BGP can supply the sources of a nullable path before a unary
//! suffix. Propagate possible witnesses backwards first, then select on
//! the source column as the BGP is produced. The producer still determines
//! input order and multiplicity, including repeated values of that column.
mod anchor;
mod chain;
mod factors;
mod grouped;
mod powers;
mod support;

use super::{Ctx, GraphPattern, Row, Slot, Snapshot, UNBOUND};
use crate::triple_term_free;

/// The three alternatives can be selected independently. A single
/// dispatch keeps the baseline path free of speculative data access.
#[derive(Clone, Copy)]
enum Reduction {
    Chain,
    Group,
    Power,
    All,
}

fn reduction() -> Option<Reduction> {
    use std::sync::OnceLock;
    static MODE: OnceLock<Option<Reduction>> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TL_PATH_REDUCE").as_deref() {
        Ok("chain") => Some(Reduction::Chain),
        Ok("group") => Some(Reduction::Group),
        Ok("power") => Some(Reduction::Power),
        Ok("all") => Some(Reduction::All),
        _ => None,
    })
}

// Private escape from a Boolean selection callback. It may decline
// the entire speculation, never a single unclassified binding.
struct Declined;

// Charge separately from the outer join. Two modest vertex sets can
// still induce quadratically many edges inside one membership proof.
const PROOF_SEEKS: usize = 1 << 24;

fn proof_meter(mut remaining: usize) -> impl FnMut(usize) {
    move |arms| {
        remaining = remaining.checked_sub(arms).unwrap_or_else(|| {
            std::panic::resume_unwind(Box::new(Declined))
        });
    }
}

// Each attempt is read-only. Roll back a speculative quota refusal
// before the ordinary plan, preserving interrupts and storage failures.
fn attempt<T>(run: impl FnOnce() -> Option<T>) -> Option<T> {
    crate::phase::bgp(|| match std::panic::catch_unwind(std::panic::AssertUnwindSafe(run)) {
        Ok(result) => result,
        Err(stop) if stop.is::<crate::OverBudgetStop>() || stop.is::<Declined>() => None,
        Err(stop) => std::panic::resume_unwind(stop),
    })
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    // Keep quota and proof refusals inside the outer phase. A declined
    // attempt still did work. Poll even after an empty scan or a refusal
    // so cancellation raised by the last storage request wins over retry.
    fn path_attempt<T>(&self, run: impl FnOnce() -> Option<T>) -> Option<T> {
        self.check();
        let result = attempt(run);
        self.check();
        result
    }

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
        // Forced wide plans are an independent access path and provide
        // the ordinary producer order for verification without a catalog.
        if let Some(mode) = reduction() && !self.force_wide_tables && anchor::eligible(path, first) {
            if first.is_none() && matches!(mode, Reduction::Chain | Reduction::All)
                && let Some(rows) = self.guarded_chain(patterns, subject, path, object)
            {
                return Some(rows);
            }
            if matches!(mode, Reduction::Power | Reduction::All)
                && let Some(rows) = self.power_anchor(patterns, [Some(right), first], input)
            {
                return Some(rows);
            }
            if matches!(mode, Reduction::Group | Reduction::All)
                && let Some(rows) = self.grouped_anchor(patterns, [Some(right), first], input)
            {
                return Some(rows);
            }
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
