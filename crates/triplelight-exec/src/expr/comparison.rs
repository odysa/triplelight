//! SPARQL operator dispatch. Term identity, value equality and the total
//! ordering used for sorting have different rules. In particular, a numeric
//! NaN is unordered but a comparison against it is still a valid boolean.
use super::{is_stringish, num, num_cmp, xsd_local};
use oxsdatatypes::{Boolean, DateTime};
use std::cmp::Ordering;
use triplelight_rdf::{Literal, Term};

fn operand(literal: &Literal) -> &str {
    literal.value().trim_matches([' ', '\t', '\n', '\r'])
}

fn bool_value(literal: &Literal) -> Option<Boolean> {
    operand(literal).parse().ok()
}

fn timestamp(literal: &Literal) -> Option<DateTime> {
    operand(literal).parse().ok()
}

fn same_language(x: &Literal, y: &Literal) -> bool {
    #[cfg(feature = "rdf-12")]
    if x.direction() != y.direction() {
        return false;
    }
    x.language() == y.language()
}

pub(super) fn relation(a: &Term, b: &Term, test: impl FnOnce(Ordering) -> bool) -> Option<bool> {
    if let (Some(x), Some(y)) = (num(a), num(b)) {
        return Some(num_cmp(x, y).is_some_and(test));
    }
    let (Term::Literal(x), Term::Literal(y)) = (a, b) else {
        return None;
    };
    if x.datatype() != y.datatype() || !same_language(x, y) {
        return None;
    }
    let order = match xsd_local(x) {
        Some("boolean") => bool_value(x)?.partial_cmp(&bool_value(y)?)?,
        Some("dateTime") => timestamp(x)?.partial_cmp(&timestamp(y)?)?,
        Some("date" | "time") => x.value().cmp(y.value()),
        _ if is_stringish(x) => x.value().cmp(y.value()),
        _ => return None,
    };
    Some(test(order))
}

pub(super) fn equal(a: &Term, b: &Term) -> Option<bool> {
    #[cfg(feature = "rdf-12")]
    if let (Term::Triple(x), Term::Triple(y)) = (a, b) {
        // sameValue propagates an error even if another component differs.
        let subjects = equal(&x.subject.clone().into(), &y.subject.clone().into())?;
        let objects = equal(&x.object, &y.object)?;
        return Some(subjects && x.predicate == y.predicate && objects);
    }
    let (Term::Literal(x), Term::Literal(y)) = (a, b) else {
        return Some(a == b);
    };
    // The common string case has no numeric promotion. RDF language tags
    // and, for SPARQL 1.2, base direction remain part of the literal.
    if is_stringish(x) || is_stringish(y) {
        return Some(x == y);
    }
    if let (Some(m), Some(n)) = (num(a), num(b)) {
        return Some(num_cmp(m, n) == Some(Ordering::Equal));
    }
    if x.datatype() == y.datatype() {
        match xsd_local(x) {
            Some("boolean") => return Some(bool_value(x)? == bool_value(y)?),
            Some("dateTime") => return Some(timestamp(x)? == timestamp(y)?),
            Some("date" | "time") => return Some(x.value() == y.value()),
            _ => {}
        }
    }
    // SPARQL 1.1 §17.4.1.7. Identical unsupported terms are equal. Distinct
    // typed literals without a value comparison raise an expression error.
    (x == y).then_some(true)
}
