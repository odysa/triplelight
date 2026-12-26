//! The fixture cannot resolve an inline ID. A successful raw query therefore
//! tests dictionary independence as well as its actual result.
use super::*;
use crate::bgp::sorted_probe_tests::Triples;
use crate::model::TripleBatch;
use crate::storage::{Dictionary, StorageError};
use crate::views::fixture::{int, iri};
use crate::{IdSolutions, Options, QueryResult, query_with};
use std::sync::Mutex;
use triplelight_core::value_id::{decode_inline, try_encode_canonical};
use triplelight_rdf::{NamedNodeRef, Term};

const P: TermId = TermId((id_tag::IRI << 60) + 1);

fn lit(text: &str, dt: NamedNodeRef<'_>) -> Term {
    Literal::new_typed_literal(text, dt).into()
}

fn encoded(t: &Term) -> TermId {
    try_encode_canonical(t).unwrap()
}

struct Values {
    triples: Triples,
    exceptions: HashMap<TermId, Term>,
    mask: Option<u16>,
    starts: Mutex<Vec<TermId>>,
}

impl Values {
    fn new(objects: impl IntoIterator<Item = Term>) -> Self {
        let mut exceptions = HashMap::new();
        let mut mask = 0;
        let mut triples = Vec::new();
        for (i, term) in objects.into_iter().enumerate() {
            let id = try_encode_canonical(&term).unwrap_or_else(|| {
                let tag = match &term {
                    Term::Literal(l) if l.value().starts_with('+') || l.value().ends_with('Z') => {
                        id_tag::DELTA
                    }
                    _ => id_tag::LITERAL,
                };
                let id = TermId((tag << 60) | (i as u64 + 1));
                exceptions.insert(id, term);
                id
            });
            mask |= 1 << id_tag::of(id);
            triples.push([P.0 + 1 + i as u64, P.0, id.0]);
        }
        Self {
            triples: Triples::new(&triples),
            exceptions,
            mask: Some(mask),
            starts: Mutex::new(Vec::new()),
        }
    }

    fn run(&self, text: &str, numeric: bool) -> IdSolutions {
        let query = format!("PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> {text}");
        let opts = Options {
            numeric_range_pushdown: numeric,
            raw_ids: true,
            ..Options::default()
        };
        let QueryResult::Ids(ids) = query_with(self, &query, &opts).unwrap() else {
            panic!()
        };
        ids
    }

    fn values(&self, text: &str) -> Vec<Option<Term>> {
        let ids = self.run(text, true);
        ids.ids
            .iter()
            .map(|&id| {
                if id == UNBOUND {
                    return None;
                }
                Some(
                    decode_inline(id)
                        .or_else(|| ids.scratch.get(&id).cloned())
                        .unwrap_or_else(|| self.exceptions[&id].clone()),
                )
            })
            .collect()
    }
}

impl Dictionary for Values {
    fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> {
        Ok(if *t == iri("urn:p") {
            Some(P)
        } else {
            self.exceptions
                .iter()
                .find(|(_, term)| *term == t)
                .map(|(&id, _)| id)
        })
    }

    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.exceptions
            .get(&id)
            .cloned()
            .ok_or_else(|| StorageError::other(format!("decoded {id:?}")))
    }

    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        f(self.resolve(id)?.as_ref());
        Ok(())
    }
}

impl Snapshot for Values {
    fn object_tag_mask(&self, _: TermId) -> Option<u16> {
        self.mask
    }

    fn scan(
        &self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_> {
        self.triples.scan(perm, prefix)
    }

    fn scan_from(
        &self,
        perm: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + '_> {
        if perm == Perm::Pos && prefix == [P] {
            self.starts.lock().unwrap().push(from);
        }
        self.triples.scan_from(perm, prefix, from)
    }

    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.triples.count(perm, prefix)
    }

    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.triples.seek(perm, prefix, target)
    }
}

#[test]
fn direct_range_above_legacy_limit_preserves_other_conjuncts() {
    let data = Values::new((0..=CHECK_LIMIT as i64).map(int));
    let results = data.run(
        "SELECT ?v { ?s <urn:p> ?v FILTER(65532 < ?v && ?v <= 65535 && ?v != 65534) }",
        true,
    );
    assert_eq!(results.ids, [encoded(&int(65533)), encoded(&int(65535))]);
    assert_eq!(*data.starts.lock().unwrap(), [encoded(&int(65533))]);
}

#[test]
fn no_mask_cannot_exclude_new_tags_and_numeric_requires_opt_in() {
    let mut data = Values::new([int(5), int(6)]);
    let text = "SELECT ?v { ?s <urn:p> ?v FILTER(?v >= 6) }";
    assert_eq!(data.run(text, false).ids, [encoded(&int(6))]);
    data.mask = None;
    assert_eq!(data.run(text, true).ids, [encoded(&int(6))]);
    assert!(data.starts.lock().unwrap().is_empty());
}

#[test]
fn cross_type_bounds_check_only_their_own_tag_and_keep_unordered_values() {
    let data = Values::new([
        int(3),
        int(5),
        int(8),
        lit("4.5", xsd::DECIMAL),
        lit("2.5", xsd::DECIMAL),
        lit("5.0E0", xsd::DOUBLE),
        lit("6.0E0", xsd::DOUBLE),
        lit("05", xsd::INTEGER),
        lit("+5", xsd::INTEGER),
        lit("+3", xsd::INTEGER),
        lit("09", xsd::INTEGER),
    ]);
    let got = data.values("SELECT ?v { ?s <urn:p> ?v FILTER(?v >= 4 && ?v < 6.0) }");
    assert_eq!(
        got,
        [
            lit("05", xsd::INTEGER),
            int(5),
            lit("4.5", xsd::DECIMAL),
            lit("5.0E0", xsd::DOUBLE),
            lit("+5", xsd::INTEGER),
        ]
        .map(Some)
    );
    assert_eq!(data.starts.lock().unwrap().len(), 5);
}

#[test]
fn fractional_datetimes_and_dates_use_independent_intervals() {
    let instant = lit("2020-03-01T01:00:00.1", xsd::DATE_TIME);
    let zoned = lit("2020-03-02T00:00:00Z", xsd::DATE_TIME);
    let day = lit("2020-03-01", xsd::DATE);
    let data = Values::new([
        lit("2020-03-01T01:00:00", xsd::DATE_TIME),
        instant.clone(),
        zoned.clone(),
        day.clone(),
        lit("2019-01-01", xsd::DATE),
    ]);
    let got = data.values(
        r#"SELECT ?v { ?s <urn:p> ?v FILTER(?v >= "2020-03-01T01:00:00.1"^^xsd:dateTime) }"#,
    );
    assert_eq!(got, [Some(instant.clone()), Some(zoned)]);
    assert_eq!(data.starts.lock().unwrap()[0], encoded(&instant));
    assert_eq!(
        data.values(r#"SELECT ?v { ?s <urn:p> ?v FILTER(?v >= "2020-03-01"^^xsd:date) }"#),
        [Some(day)]
    );
}

const FOLDS: &str =
    "SELECT (SUM(?v) AS ?s) (AVG(?v) AS ?a) (MIN(?v) AS ?lo) (MAX(?v) AS ?hi) { ?i <urn:p> ?v }";

#[test]
fn exact_folds_keep_promotion_ties_and_overflow() {
    let decimal = lit("1.0", xsd::DECIMAL);
    let data = Values::new([int(1), decimal.clone()]);
    assert_eq!(
        data.values(FOLDS),
        [lit("2.0", xsd::DECIMAL), decimal.clone(), int(1), decimal].map(Some)
    );
    let top = int((1_i64 << 59) - 1);
    let data = Values::new(std::iter::repeat_n(top.clone(), 17));
    assert_eq!(
        data.values(FOLDS),
        [None, None, Some(top.clone()), Some(top)]
    );
}

#[test]
fn temporal_extrema_follow_lexical_order_even_for_negative_years() {
    let early = lit("-0002-01-01", xsd::DATE);
    let late = lit("-0001-01-01", xsd::DATE);
    let data = Values::new([early.clone(), late.clone()]);
    let got = data.values("SELECT (MIN(?v) AS ?lo) (MAX(?v) AS ?hi) { ?i <urn:p> ?v }");
    assert_eq!(got, [Some(late), Some(early)]);
}

#[test]
fn mixed_lexical_forms_stay_distinct_during_numeric_folds() {
    let one = lit("01", xsd::INTEGER);
    let three = lit("+3", xsd::INTEGER);
    let data = Values::new([one.clone(), int(2), three.clone()]);
    let got = data.values(FOLDS);
    assert_eq!(
        got,
        [int(6), lit("2.0", xsd::DECIMAL), one, three].map(Some)
    );
}

#[test]
fn promotion_differs_from_total_order_above_binary64_integer_precision() {
    let larger = int(9_007_199_254_740_993);
    let smaller = lit("9.007199254740992E15", xsd::DOUBLE);
    let data = Values::new([larger.clone(), smaller.clone()]);
    let got = data.values("SELECT (MIN(?v) AS ?lo) (MAX(?v) AS ?hi) { ?i <urn:p> ?v }");
    assert_eq!(got, [Some(smaller), Some(larger)]);
    let got = data.run(
        "SELECT ?v { ?i <urn:p> ?v FILTER(?v = 9.007199254740992E15) }",
        true,
    );
    assert_eq!(got.len(), 2);
}

#[test]
fn empty_interval_does_not_discard_cross_type_promotions() {
    let data = Values::new([int(1), int(2), lit("1.5", xsd::DECIMAL)]);
    let got = data.values("SELECT ?v { ?i <urn:p> ?v FILTER(?v > 1 && ?v < 2) }");
    assert_eq!(got, [Some(lit("1.5", xsd::DECIMAL))]);
    assert_eq!(
        *data.starts.lock().unwrap(),
        [encoded(&lit("1.000001", xsd::DECIMAL))]
    );
}

#[test]
fn extrema_refine_numeric_ties_by_rdf_term_independently_of_input_order() {
    let extrema = "SELECT (MIN(?v) AS ?lo) (MAX(?v) AS ?hi) { ?i <urn:p> ?v }";
    let decimal = lit("1.0", xsd::DECIMAL);
    for (lo, hi) in [
        (lit("+1", xsd::INTEGER), int(1)),
        (decimal.clone(), lit("1.00", xsd::DECIMAL)),
        (lit("1", xsd::INT), int(1)),
        (int(1), decimal.clone()),
        (int(1), lit("1.0E0", xsd::DOUBLE)),
        (decimal.clone(), lit("1.0E0", xsd::DOUBLE)),
        (lit("01.0", xsd::DECIMAL), int(1)),
        (lit("+1", xsd::INTEGER), lit("1.00", xsd::DECIMAL)),
    ] {
        for order in [[lo.clone(), hi.clone()], [hi.clone(), lo.clone()]] {
            let data = Values::new(order);
            assert_eq!(data.values(extrema), [Some(lo.clone()), Some(hi.clone())]);
        }
    }
}
