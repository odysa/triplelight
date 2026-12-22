//! Independent mandatory stars with a per-component u64 bound. The
//! existing star cursor owns all key and degree semantics. Only the
//! product across components needs a wider integer here.
use super::{MAX_ATOMS, Mode, Proof, descriptors, visit_components};
use crate::{
    MemoryBudget, Reservation,
    pattern::Slot,
    plan_trace::Trace,
    sparql::{GraphPattern, TermPattern, TriplePattern},
    storage::Snapshot,
};

use triplelight_rdf::Variable;

pub(in crate::agg::count) struct Guarded<'a>(Proof<'a>);

impl<'a> Guarded<'a> {
    pub(in crate::agg::count) fn new(
        body: &'a GraphPattern,
        column: impl Fn(&Variable) -> usize,
        check: &dyn Fn(),
    ) -> Option<Self> {
        if !matches!(body, GraphPattern::Bgp { .. }) {
            return None;
        }
        let proof = Proof::recognize(body, column)?;
        let mut bounded = true;
        proof.visit(|_, atoms| {
            check();
            // Every unary restriction is a set on the root. With
            // at most one private leaf, each successful binding maps
            // injectively to one triple of its binary posting. Without
            // a leaf, any unary posting gives the same upper bound.
            bounded = atoms
                .filter(|(p, _)| {
                    matches!(p.subject, TermPattern::Variable(_))
                        && matches!(p.object, TermPattern::Variable(_))
                })
                .take(2)
                .count()
                <= 1;
            bounded
        });
        bounded.then_some(Self(proof))
    }

    /// One admission for the reused descriptor buffer and terminal ID.
    /// A refusal before dictionary access leaves ordinary planning intact.
    pub(in crate::agg::count) fn reserve<'b>(
        &self,
        budget: Option<&'b MemoryBudget>,
        output: u64,
        trace: &mut Option<Trace>,
    ) -> Option<Option<Reservation<'b>>> {
        let bytes = descriptors(&self.0)?;
        if let Some(t) = trace {
            t.note("descriptor_bytes", bytes);
        }
        let amount = output.checked_add(bytes)?;
        match budget.map(|b| b.try_charge(amount)).transpose() {
            Ok(held) => Some(held),
            Err(_) => {
                if let Some(mut t) = trace.take() {
                    t.note("outcome", "budget");
                    t.finish("count-product-guarded", 0);
                }
                None
            }
        }
    }

    pub(in crate::agg::count) fn counts<S: Snapshot + ?Sized>(
        &self,
        graph: &S,
        compile: impl Fn(&TriplePattern) -> [Slot; 3],
        check: &dyn Fn(),
        trace: &mut Option<Trace>,
    ) -> impl Iterator<Item = u64> {
        let mut values = [0; MAX_ATOMS];
        let mut used = 0;
        let work = visit_components(&self.0, Mode::Direct, graph, compile, check, |value| {
            values[used] = value.exact();
            used += 1;
        });
        if let Some(t) = trace {
            t.note("components", work.components);
            t.note("seeks", work.seeks);
            t.note("counts", work.counts);
        }
        values.into_iter().take(used)
    }
}
