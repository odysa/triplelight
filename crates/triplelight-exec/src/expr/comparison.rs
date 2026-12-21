//! SPARQL operator dispatch. Term identity, value equality and the total
//! ordering used for sorting have different rules. In particular, a numeric
//! NaN is unordered but a comparison against it is still a valid boolean.
use super::{is_stringish, num, num_cmp, xsd_local};
use oxsdatatypes::{Boolean, Date, DateTime, Time};
use std::cmp::Ordering;
use triplelight_rdf::{Literal, Term};

fn value<T: std::str::FromStr>(literal: &Literal) -> Option<T> {
    literal
        .value()
        .trim_matches([' ', '\t', '\n', '\r'])
        .parse()
        .ok()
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
        Some("boolean") => value::<Boolean>(x)?.partial_cmp(&value(y)?)?,
        Some("dateTime") => value::<DateTime>(x)?.partial_cmp(&value(y)?)?,
        Some("date") => value::<Date>(x)?.partial_cmp(&value(y)?)?,
        Some("time") => value::<Time>(x)?.partial_cmp(&value(y)?)?,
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
    // SPARQL 1.1 §17.4.1.7. Once numerical promotion has ruled out
    // unordered values, identity also covers unsupported literal terms.
    if x == y {
        return Some(true);
    }
    if x.datatype() != y.datatype() {
        return None;
    }
    // Equality on a temporal type can be defined in cases where its
    // partial order is indeterminate. Do not derive one from the other.
    Some(match xsd_local(x)? {
        "boolean" => value::<Boolean>(x)? == value(y)?,
        "dateTime" => value::<DateTime>(x)? == value(y)?,
        "date" => value::<Date>(x)? == value(y)?,
        "time" => value::<Time>(x)? == value(y)?,
        _ => return None,
    })
}
