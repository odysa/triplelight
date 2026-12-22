//! SPARQL 1.1 §18.4 at a term outside nodes(G). No edge can touch
//! such a term. Only copies of the identity can survive, and their
//! multiplicity depends on which endpoints are terms in the syntax.
use super::{Endpoint, P};

/// Count the copies valid off graph and remember whether *additional*
/// empty witnesses require a graph node. Active multiplicity can be
/// exponential, so only track existence for those extra witnesses.
struct Identity {
    outside: usize,
    extra: bool,
}

impl Identity {
    const NONE: Self = Self {
        outside: 0,
        extra: false,
    };
    const ONE: Self = Self {
        outside: 1,
        extra: false,
    };

    fn possible(&self) -> bool {
        self.extra || self.outside != 0
    }

    fn of(path: &P, two_terms: bool) -> Self {
        match path {
            P::Link(_) | P::Neg(_) => Self::NONE,
            P::Star(_) | P::Opt(_) => Self::ONE,
            P::Rev(p) => Self::of(p, two_terms),
            P::Plus(p) => {
                // First apply the body to a fresh endpoint. A single
                // successful return suffices, even with two fixed terms.
                let one = Self::of(p, false);
                if one.outside > 0 { Self::ONE } else { one }
            }
            P::Alt(a, b) => {
                let a = Self::of(a, two_terms);
                let b = Self::of(b, two_terms);
                Self {
                    outside: a.outside + b.outside,
                    extra: a.extra || b.extra,
                }
            }
            P::Seq(a, b) => {
                // The fresh middle variable leaves a variable-only
                // operand unless both outer endpoints are explicit.
                let a = Self::of(a, false);
                let b = Self::of(b, false);
                if !a.possible() || !b.possible() {
                    return Self::NONE;
                }
                if !two_terms {
                    return Self {
                        outside: 0,
                        extra: true,
                    };
                }
                // A one-term count is bounded by the number of alternative
                // leaves. Products occur only here, never inside another
                // product. The parser limits a query to 10,000 operators.
                Self {
                    outside: a.outside * b.outside,
                    extra: a.extra || b.extra,
                }
            }
        }
    }
}

/// None means the ordinary walk is valid even outside nodes(G).
/// Otherwise a node check can replace that walk by exactly this many
/// copies. An input binding never changes the syntactic endpoint kind.
pub(in crate::path) fn outside(path: &P, s: Endpoint, o: Endpoint) -> Option<usize> {
    use Endpoint::{Column, Term};
    let identity = Identity::of(path, matches!((s, o), (Term(_), Term(_))));
    if matches!((s, o), (Column(_), Column(_))) {
        identity.possible().then_some(0)
    } else {
        identity.extra.then_some(identity.outside)
    }
}
