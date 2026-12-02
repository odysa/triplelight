//! Byte classification for the first typed-ID family.
//!
//! Callers pass a serialized RDF term, never an unparsed input token. This
//! keeps bulk loading, lookup, expressions, and updates on one lexical path.

use crate::model::TermId;
use crate::typed_date::{XSD_DATE, date_id};
use triplelight_rdf::Term;

const DATE_SUFFIX: &[u8] = b"\"^^<http://www.w3.org/2001/XMLSchema#date>";

/// Extracts the ten lexical bytes from an exact, canonical serialized
/// `xsd:date` literal. Date validity and ID encoding belong to `date_id`;
/// this function only proves the serialized term's datatype and envelope.
fn canonical_date_lexical(term: &[u8]) -> Option<&[u8; 10]> {
    let lexical = term.strip_prefix(b"\"")?.strip_suffix(DATE_SUFFIX)?;
    lexical.try_into().ok()
}

/// Returns the typed ID of an eligible, serialized RDF term. The caller must
/// enable this only for a store whose format fence declares typed IDs.
pub fn inline_typed_bytes(term: &[u8]) -> Option<TermId> {
    date_id(canonical_date_lexical(term)?).map(TermId)
}

/// The parsed-term route through the same byte classifier used by bulk load.
/// Serializing first also makes escaped input syntax equivalent to its term.
pub fn inline_typed_term(term: &Term) -> Option<TermId> {
    let Term::Literal(literal) = term else { return None };
    if literal.datatype().as_str() != XSD_DATE || literal.value().len() != 10 {
        return None;
    }
    inline_typed_bytes(term.to_string().as_bytes())
}

#[cfg(test)]
mod tests {
    use super::{canonical_date_lexical, inline_typed_bytes, inline_typed_term};
    use triplelight_rdf::{Literal, NamedNode, Term};

    #[test]
    fn accepts_only_the_exact_date_term_envelope() {
        const DATE: &[u8] = b"\"2007-01-01\"^^<http://www.w3.org/2001/XMLSchema#date>";
        assert_eq!(canonical_date_lexical(DATE), Some(b"2007-01-01"));
        assert_eq!(inline_typed_bytes(DATE), crate::typed_date::date_id(b"2007-01-01").map(crate::model::TermId));
        for text in [
            b"\"2007-01-01\"^^<http://www.w3.org/2001/XMLSchema#dateTime>".as_slice(),
            b"\"2007-01-01\"@en".as_slice(),
            b"\"2007-01-01Z\"^^<http://www.w3.org/2001/XMLSchema#date>".as_slice(),
            b"\"2007\\u002D01-01\"^^<http://www.w3.org/2001/XMLSchema#date>".as_slice(),
            b"\"2007-01-01\"^^<http://www.w3.org/2001/XMLSchema#date> ".as_slice(),
        ] {
            assert_eq!(canonical_date_lexical(text), None, "{text:?}");
        }
    }

    #[test]
    fn parsed_term_and_serialized_bytes_agree() {
        let date = NamedNode::new(crate::typed_date::XSD_DATE).unwrap();
        for lexical in ["0001-01-01", "2007-01-01", "9999-12-31", "1900-02-29", "2007-01-01Z"] {
            let term: Term = Literal::new_typed_literal(lexical, date.clone()).into();
            assert_eq!(inline_typed_term(&term), inline_typed_bytes(term.to_string().as_bytes()));
        }
    }
}
