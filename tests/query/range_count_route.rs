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
