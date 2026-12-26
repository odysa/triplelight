//! Lossless, value-ordered RDF literal IDs. Each tag has **one spelling per value**.
//! A failed encode means the original term must be interned unchanged. In particular,
//! equal SPARQL values may still be distinct RDF terms in the dictionary.
//!
//! Within a tag, unsigned ID order is value order. Across tags, callers must use
//! the SPARQL promotion and comparison rules. A range over one tag never covers
//! alternative lexical forms, other types, or unordered updates by itself.

use crate::model::{TermId, id_tag};
use crate::rdf::{Literal, Term, TermRef};
use std::ops::{Bound, Range};
use triplelight_rdf::vocab::xsd;

mod calendar;
mod number;

#[cfg(test)]
mod tests;

const MASK: u64 = (1 << 60) - 1;

/// The exact numeric value, without an RDF string allocation or a binary
/// conversion of integers or decimals. Decimal represents coefficient × 10^-scale.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum InlineNum {
    Integer(i64),
    Decimal { coefficient: i64, scale: u32 },
    Double(f64),
}

/// Accept only the supported canonical subset. No datatype substitution,
/// timezone normalization, rounding, or whitespace trimming is permitted.
pub fn try_encode_canonical<'a>(term: impl Into<TermRef<'a>>) -> Option<TermId> {
    let TermRef::Literal(lit) = term.into() else {
        return None;
    };
    let text = lit.value();
    let (tag, payload) = match lit.datatype() {
        xsd::BOOLEAN => (
            id_tag::INLINE_BOOL,
            match text {
                "false" => 0,
                "true" => 1,
                _ => return None,
            },
        ),
        xsd::INTEGER => (id_tag::INLINE_INT, number::integer(text)?),
        xsd::DECIMAL => (id_tag::INLINE_DEC, number::decimal(text)?),
        xsd::DOUBLE => (id_tag::INLINE_DBL, number::double(text)?),
        xsd::DATE => (id_tag::INLINE_DATE, calendar::encode(text, false)?),
        xsd::DATE_TIME => (id_tag::INLINE_DATETIME, calendar::encode(text, true)?),
        _ => return None,
    };
    Some(TermId(tag << 60 | payload))
}

/// Recover a numeric operand without looking up a lexical string. Reject
/// nonnumeric tags and unused double codes, including negative zero.
pub fn inline_num(id: TermId) -> Option<InlineNum> {
    let payload = id.0 & MASK;
    Some(match id_tag::of(id) {
        id_tag::INLINE_INT => InlineNum::Integer(number::signed(payload)),
        id_tag::INLINE_DEC => number::parts(payload),
        id_tag::INLINE_DBL => InlineNum::Double(number::float(payload)?),
        _ => return None,
    })
}

/// Recover the exact RDF literal, or reject foreign tags and unused payloads.
pub fn decode_inline(id: TermId) -> Option<Term> {
    let payload = id.0 & MASK;
    let (text, datatype) = match id_tag::of(id) {
        id_tag::INLINE_BOOL if payload <= 1 => return Some(Literal::from(payload == 1).into()),
        id_tag::INLINE_INT => return Some(Literal::from(number::signed(payload)).into()),
        id_tag::INLINE_DEC => (number::decimal_text(payload), xsd::DECIMAL),
        id_tag::INLINE_DBL => (number::scientific(number::float(payload)?), xsd::DOUBLE),
        id_tag::INLINE_DATE => (calendar::decode(payload, false)?, xsd::DATE),
        id_tag::INLINE_DATETIME => (calendar::decode(payload, true)?, xsd::DATE_TIME),
        _ => return None,
    };
    Some(Literal::new_typed_literal(text, datatype).into())
}

/// Half-open POS interval for one *valid inline tag*. At least one endpoint
/// must identify the tag. Empty intersections remain empty. `None` means the
/// requested comparison cannot be justified by a single tag's order.
/// The upper sentinel can be the beginning of the next tag.
pub fn inline_range_bounds(lower: Bound<TermId>, upper: Bound<TermId>) -> Option<Range<TermId>> {
    use Bound::{Excluded, Included, Unbounded};
    let anchor = match (lower, upper) {
        (Included(id) | Excluded(id), _) | (_, Included(id) | Excluded(id)) => id,
        _ => return None,
    };
    let tag = id_tag::of(anchor);
    for endpoint in [lower, upper] {
        if let Included(id) | Excluded(id) = endpoint
            && (id_tag::of(id) != tag || !valid(id))
        {
            return None;
        }
    }
    let start = match lower {
        Included(id) => id.0,
        Excluded(id) => id.0 + 1,
        Unbounded => tag << 60,
    };
    let end = match upper {
        Included(id) => id.0 + 1,
        Excluded(id) => id.0,
        Unbounded => (tag + 1) << 60,
    };
    Some(TermId(start)..TermId(start.max(end)))
}

/// Check the complete payload, including calendar holes. Foreign term tags
/// and unassigned codes cannot serve as range endpoints or stored literals.
pub fn valid(id: TermId) -> bool {
    let payload = id.0 & MASK;
    match id_tag::of(id) {
        id_tag::INLINE_BOOL => payload <= 1,
        id_tag::INLINE_INT | id_tag::INLINE_DEC => true,
        id_tag::INLINE_DBL => number::float(payload).is_some(),
        id_tag::INLINE_DATE => calendar::valid(payload),
        id_tag::INLINE_DATETIME => calendar::valid(payload / calendar::DAY),
        _ => false,
    }
}

/// Year of a supported calendar ID. Negative-year lexical order differs
/// from chronological order, which matters to the executor's term ordering.
pub fn calendar_year(id: TermId) -> Option<i32> {
    let payload = id.0 & MASK;
    let ordinal = match id_tag::of(id) {
        id_tag::INLINE_DATE => payload,
        id_tag::INLINE_DATETIME => payload / calendar::DAY,
        _ => return None,
    };
    Some(calendar::parts(ordinal)?.0)
}

/// Project an integer or decimal endpoint onto another exact numeric tag.
/// Return the first ID with value >= the endpoint (or > when `after`),
/// clamped to the two tag boundaries. None leaves the comparison residual.
/// No floating conversion or rounding to nearest is involved.
pub fn fixed_cut(id: TermId, target: u64, after: bool) -> Option<TermId> {
    number::cut(id, target, after)
}
