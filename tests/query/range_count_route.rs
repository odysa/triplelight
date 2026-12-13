use triplelight::count_view_query::RangeCountServing;
use triplelight::count_views::DeclaredViews;
use triplelight::exec::{query_parsed_with, Entailment, Options, RangeCountProvider};
use triplelight::rdf::{Literal, NamedNode, Term, Triple};
use triplelight::sparql::count_view::CountViewRegistry;
use triplelight::store::{Change, Store};
use triplelight_rdf::vocab::xsd;

const DECL: &str = "SELECT ?date ?product (COUNT(*) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . } GROUP BY ?date ?product";
const QUERY: &str = "SELECT ?product ?n WHERE { { SELECT ?product (COUNT(?review) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . FILTER(?date >= \"2008-04-01\"^^<http://www.w3.org/2001/XMLSchema#date> && ?date < \"2008-05-01\"^^<http://www.w3.org/2001/XMLSchema#date>) } GROUP BY ?product } }";

fn iri(value: &str) -> NamedNode { NamedNode::new(value).unwrap() }
fn triple(s: &str, p: &str, o: Term) -> Triple { Triple::new(iri(s), iri(p), o) }
fn text(result: triplelight::exec::QueryResult) -> String { triplelight::exec::results::serialize(&result).1 }

#[test]
fn a_write_to_the_non_date_declared_predicate_refuses_and_keeps_answers() {
    let dir = std::env::temp_dir().join(format!("tl-range-route-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Store::open_with(&dir, None, Box::new(triplelight::storage::DiskBase { workers: 1 })).unwrap();
    let mut registry = CountViewRegistry::default();
    registry.register_range("reviews", DECL).unwrap();
    let views = DeclaredViews::new(registry, false);
    store.set_view_builder(Some(views.clone()));
    let date: Term = Literal::new_typed_literal("2008-04-26", xsd::DATE).into();
    store.commit(&[
        (Change::Insert, triple("urn:r1", "urn:reviewFor", iri("urn:p1").into())),
        (Change::Insert, triple("urn:r1", "urn:date", date.clone())),
        (Change::Insert, triple("urn:r2", "urn:date", date)),
    ]).unwrap();
    store.compact().unwrap();
    let parsed = triplelight::sparql::parse_query(QUERY, None).unwrap();
    let run = |snapshot: &triplelight::store::Overlay| {
        let baseline = text(query_parsed_with(snapshot, &parsed, &Options::default()).unwrap());
        let provider = RangeCountServing::new(&store, snapshot, views.registry(), Entailment::Simple, true);
        let opts = Options { range_count_provider: Some(&provider as &dyn RangeCountProvider), ..Options::default() };
        let served = text(query_parsed_with(snapshot, &parsed, &opts).unwrap());
        (baseline, served, provider.receipt())
    };
    let (_, before, receipt) = run(&store.snapshot());
    assert!(receipt.contains("reviews:hit"), "{receipt}");
    store.commit(&[(Change::Insert, triple("urn:r2", "urn:reviewFor", iri("urn:p1").into()))]).unwrap();
    let (baseline, served, receipt) = run(&store.snapshot());
    assert_eq!(served, baseline);
    assert!(receipt.contains("reviews:refused:predicate_touched"), "{receipt}");
    assert_ne!(before, baseline, "the non-date write adds a joined solution");
    drop(store);
    std::fs::remove_dir_all(dir).unwrap();
}

/// Views v2 protocol v8: numeric ranges are outside the first gate. An otherwise eligible grouped-range query with a
/// numeric bound must return the normal-plan answer and never take the view route. The receipt is printed so the
/// untimed bar records whether the subtree was ineligible at matching (no entry) or refused after matching.
#[test]
fn a_numeric_range_never_takes_the_view_route() {
    const NUM_DECL: &str = "SELECT ?score ?product (COUNT(*) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:score> ?score . } GROUP BY ?score ?product";
    const NUM_QUERY: &str = "SELECT ?product ?n WHERE { { SELECT ?product (COUNT(?review) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:score> ?score . FILTER(?score >= 3 && ?score < 5) } GROUP BY ?product } }";
    let dir = std::env::temp_dir().join(format!("tl-range-route-num-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Store::open_with(&dir, None, Box::new(triplelight::storage::DiskBase { workers: 1 })).unwrap();
    let mut registry = CountViewRegistry::default();
    registry.register_range("scores", NUM_DECL).unwrap();
    let views = DeclaredViews::new(registry, false);
    store.set_view_builder(Some(views.clone()));
    let int = |v: &str| -> Term { Literal::new_typed_literal(v, xsd::INTEGER).into() };
    let mut changes = Vec::new();
    for (i, (score, product)) in [("2", "p1"), ("3", "p1"), ("4", "p2"), ("4", "p1"), ("5", "p2"), ("10", "p2")].iter().enumerate() {
        let review = format!("urn:r{i}");
        changes.push((Change::Insert, triple(&review, "urn:reviewFor", iri(&format!("urn:{product}")).into())));
        changes.push((Change::Insert, triple(&review, "urn:score", int(score))));
    }
    store.commit(&changes).unwrap();
    store.compact().unwrap();
    let snapshot = store.snapshot();
    let parsed = triplelight::sparql::parse_query(NUM_QUERY, None).unwrap();
    let baseline = text(query_parsed_with(&*snapshot, &parsed, &Options::default()).unwrap());
    let provider = RangeCountServing::new(&store, &snapshot, views.registry(), Entailment::Simple, true);
    let opts = Options { range_count_provider: Some(&provider as &dyn RangeCountProvider), ..Options::default() };
    let served = text(query_parsed_with(&*snapshot, &parsed, &opts).unwrap());
    let receipt = provider.receipt();
    eprintln!("numeric-range receipt: {:?}", receipt);
    assert_eq!(served, baseline, "a numeric range must keep the normal-plan answer");
    assert!(!receipt.contains(":hit") && !receipt.contains(":proven_empty"), "numeric range took the view route: {receipt}");
    drop(store);
    std::fs::remove_dir_all(dir).unwrap();
}
