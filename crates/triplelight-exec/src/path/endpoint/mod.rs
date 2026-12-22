//! Endpoint semantics. Resolve explicit constants, substituted parameters
//! and columns before deciding which empty witnesses require nodes of G.
use super::{Ctx, P, Row, Snapshot, TermId, TermPattern, UNBOUND};

mod identity;
pub(super) use identity::outside;
#[cfg(not(feature = "rdf-12"))]
mod parameters;
#[cfg(not(feature = "rdf-12"))]
pub(crate) use parameters::Parameters;

/// A term in the syntax anchors even a zero-length match outside the
/// graph. A binding in an incoming row only restricts the path's result.
#[derive(Clone, Copy)]
pub(super) enum Endpoint {
    Term(TermId),
    Column(usize),
}

impl Endpoint {
    pub(super) fn value(self, row: &Row) -> Option<TermId> {
        match self {
            Self::Term(id) => Some(id),
            Self::Column(i) => (row[i] != UNBOUND).then_some(row[i]),
        }
    }

    pub(super) fn bind(self, row: &mut Row, id: TermId) -> bool {
        if let Self::Column(i) = self {
            // Both endpoints can denote the same variable.
            if row[i] != UNBOUND && row[i] != id {
                return false;
            }
            row[i] = id;
        }
        true
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn endpoint(&self, tp: &TermPattern) -> Option<Endpoint> {
        Some(match tp {
            TermPattern::Variable(v) => {
                #[cfg(not(feature = "rdf-12"))]
                if let Some(id) = self.path_parameters.get(tp) {
                    return Some(Endpoint::Term(id));
                }
                Endpoint::Column(self.var(v))
            }
            TermPattern::BlankNode(b) => Endpoint::Column(self.vars[&format!("_:b{}", b.as_str())]),
            TermPattern::NamedNode(n) => Endpoint::Term(self.intern(&n.clone().into())),
            TermPattern::Literal(l) => Endpoint::Term(self.intern(&l.clone().into())),
            // A non-ground triple pattern is a hidden variable until
            // unify_path_endpoints. An invalid ground term has no matches.
            #[cfg(feature = "rdf-12")]
            TermPattern::Triple(t) => match crate::triple_term::hidden_var(t) {
                Some(h) => Endpoint::Column(self.vars[&h]),
                None => Endpoint::Term(self.intern(&crate::triple_term::ground_term(t)?)),
            },
        })
    }
}
