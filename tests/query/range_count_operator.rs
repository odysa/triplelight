//! Views v2 range-sum operator, dual path: every query runs on the normal plan and through the declared view on the
//! same snapshot. Answers must be equal (as bags, or exactly when the query orders them), and the per-request receipt
//! must name the route that actually ran. Elapsed time is printed for information only; it is never asserted.
use std::time::Instant;
use triplelight::count_view_query::RangeCountServing;
use triplelight::count_views::DeclaredViews;
use triplelight::exec::{query_parsed_with, Entailment, Options, QueryResult, RangeCountProvider};
use triplelight::rdf::{Literal, NamedNode, Term, Triple};
use triplelight::sparql::count_view::CountViewRegistry;
use triplelight::store::{Change, Store};
use triplelight_rdf::vocab::xsd;

const DECL: &str = "SELECT ?date ?product (COUNT(*) AS ?n) WHERE { ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . } GROUP BY ?date ?product";
const D: &str = "^^<http://www.w3.org/2001/XMLSchema#date>";

fn iri(value: &str) -> NamedNode { NamedNode::new(value).unwrap() }
fn triple(s: &str, p: &str, o: Term) -> Triple { Triple::new(iri(s), iri(p), o) }
fn date(v: &str) -> Term { Literal::new_typed_literal(v, xsd::DATE).into() }
fn d(v: &str) -> String { format!("\"{v}\"{D}") }

fn bag(result: QueryResult) -> Vec<String> {
    let QueryResult::Solutions { rows, .. } = result else { panic!("expected solutions") };
    let mut rows: Vec<String> = rows.into_iter().map(|row| format!("{row:?}")).collect();
    rows.sort();
    rows
}
fn ordered(result: QueryResult) -> Vec<String> {
    let QueryResult::Solutions { rows, .. } = result else { panic!("expected solutions") };
    rows.into_iter().map(|row| format!("{row:?}")).collect()
}

/// A compacted store with the declared view built, over reviews chosen to hit the exactness edges: a review with two
/// dates, a review of two products, dates on both window endpoints, and an `xsd:string` whose text sorts inside the
/// date interval (the interval admits it; the FILTER must reject it).
struct Fixture { dir: std::path::PathBuf, store: Store, views: std::sync::Arc<DeclaredViews> }

impl Fixture {
    fn new(name: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("tl-range-op-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(triplelight::storage::DiskBase { workers: 1 })).unwrap();
        let mut registry = CountViewRegistry::default();
        registry.register_range("reviews", DECL).unwrap();
        let views = DeclaredViews::new(registry, false);
        store.set_view_builder(Some(views.clone()));
        let mut changes = Vec::new();
        let mut add = |s: &str, p: &str, o: Term| changes.push((Change::Insert, triple(s, p, o)));
        add("urn:r1", "urn:reviewFor", iri("urn:p1").into()); add("urn:r1", "urn:date", date("2008-04-01"));
        add("urn:r2", "urn:reviewFor", iri("urn:p1").into()); add("urn:r2", "urn:date", date("2008-04-26"));
        add("urn:r3", "urn:reviewFor", iri("urn:p2").into()); add("urn:r3", "urn:date", date("2008-04-26"));
        add("urn:r4", "urn:reviewFor", iri("urn:p2").into()); add("urn:r4", "urn:date", date("2008-05-01"));
        add("urn:r5", "urn:reviewFor", iri("urn:p3").into()); add("urn:r5", "urn:date", date("2008-03-30"));
        // Two dates: two BGP solutions, counted under each date.
        add("urn:r6", "urn:reviewFor", iri("urn:p1").into());
        add("urn:r6", "urn:date", date("2008-04-01")); add("urn:r6", "urn:date", date("2008-04-30"));
        // Two products: one solution per product.
        add("urn:r7", "urn:reviewFor", iri("urn:p2").into()); add("urn:r7", "urn:reviewFor", iri("urn:p3").into());
        add("urn:r7", "urn:date", date("2008-04-30"));
        // Inside the ID interval by text, but a type error (false) under the date FILTER.
        add("urn:r8", "urn:reviewFor", iri("urn:p3").into());
        add("urn:r8", "urn:date", Literal::new_simple_literal("2008-04-27").into());
        store.commit(&changes).unwrap();
        store.compact().unwrap();
        Fixture { dir, store, views }
    }

    /// `(normal, served, receipt)` for `query` on the current snapshot.
    fn run(&self, query: &str) -> (QueryResult, QueryResult, String) {
        let parsed = triplelight::sparql::parse_query(query, None).unwrap();
        let snapshot = self.store.snapshot();
        let t = Instant::now();
        let normal = query_parsed_with(&snapshot, &parsed, &Options::default()).unwrap();
        let normal_t = t.elapsed();
        let provider = RangeCountServing::new(&self.store, &snapshot, self.views.registry(), Entailment::Simple, true);
        let opts = Options { range_count_provider: Some(&provider as &dyn RangeCountProvider), ..Options::default() };
        let t = Instant::now();
        let served = query_parsed_with(&snapshot, &parsed, &opts).unwrap();
        eprintln!("info only: normal {normal_t:?} served {:?} [{}]", t.elapsed(), provider.receipt());
        (normal, served, provider.receipt())
    }

    /// Bag-equal answers, and the receipt shows `route` for the `reviews` view.
    fn check(&self, query: &str, route: &str) {
        let (normal, served, receipt) = self.run(query);
        assert!(receipt.contains(&format!("reviews:{route}")), "route {route} expected, got {receipt} for {query}");
        assert_eq!(bag(served), bag(normal), "{query}");
    }
}

impl Drop for Fixture {
    fn drop(&mut self) { let _ = std::fs::remove_dir_all(&self.dir); }
}

fn grouped(filter: &str) -> String {
    format!("SELECT ?product ?n WHERE {{ {{ SELECT ?product (COUNT(?review) AS ?n) WHERE {{ ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . {filter} }} GROUP BY ?product }} }}")
}

#[test]
fn closed_windows_and_endpoint_inclusivity_match_the_normal_plan() {
    let f = Fixture::new("closed");
    let (a, b) = (d("2008-04-01"), d("2008-05-01"));
    f.check(&grouped(&format!("FILTER(?date >= {a} && ?date < {b})")), "hit");
    f.check(&grouped(&format!("FILTER(?date > {a} && ?date <= {b})")), "hit");
    f.check(&grouped(&format!("FILTER(?date >= {a} && ?date <= {b})")), "hit");
    f.check(&grouped(&format!("FILTER(?date > {a} && ?date < {b})")), "hit");
    // A window with no stored date on either endpoint.
    f.check(&grouped(&format!("FILTER(?date >= {} && ?date < {})", d("2008-04-02"), d("2008-04-29"))), "hit");
}

#[test]
fn reversed_operands_and_nested_filters_match_the_normal_plan() {
    let f = Fixture::new("forms");
    let (a, b) = (d("2008-04-01"), d("2008-05-01"));
    f.check(&grouped(&format!("FILTER({a} <= ?date && {b} > ?date)")), "hit");
    f.check(&grouped(&format!("FILTER(?date >= {a}) FILTER(?date < {b})")), "hit");
}

#[test]
fn one_sided_windows_match_the_normal_plan() {
    let f = Fixture::new("onesided");
    f.check(&grouped(&format!("FILTER(?date >= {})", d("2008-04-26"))), "hit");
    f.check(&grouped(&format!("FILTER(?date < {})", d("2008-04-26"))), "hit");
}

#[test]
fn an_inverted_window_is_proven_empty_with_no_groups() {
    let f = Fixture::new("empty");
    let q = grouped(&format!("FILTER(?date >= {} && ?date < {})", d("2008-05-01"), d("2008-04-01")));
    let (normal, served, receipt) = f.run(&q);
    assert!(receipt.contains("reviews:proven_empty"), "{receipt}");
    let normal = bag(normal);
    assert!(normal.is_empty());
    assert_eq!(bag(served), normal);
}

#[test]
fn a_string_inside_the_id_interval_is_rejected_by_the_filter() {
    let f = Fixture::new("string");
    // r8's "2008-04-27" (xsd:string) sorts between the bounds; only the normal FILTER semantics may decide it.
    f.check(&grouped(&format!("FILTER(?date >= {} && ?date < {})", d("2008-04-26"), d("2008-04-28"))), "hit");
}

#[test]
fn a_write_to_the_date_predicate_refuses_and_keeps_answers() {
    let f = Fixture::new("datewrite");
    let q = grouped(&format!("FILTER(?date >= {} && ?date < {})", d("2008-04-01"), d("2008-05-01")));
    let (_, before, receipt) = f.run(&q);
    assert!(receipt.contains("reviews:hit"), "{receipt}");
    f.store.commit(&[(Change::Insert, triple("urn:r4", "urn:date", date("2008-04-15")))]).unwrap();
    let (normal, served, receipt) = f.run(&q);
    assert!(receipt.contains("reviews:refused:predicate_touched"), "{receipt}");
    let normal = bag(normal);
    assert_eq!(bag(served), normal);
    assert_ne!(bag(before), normal, "the date write adds a solution inside the window");
}

#[test]
fn q3_shape_two_windows_having_and_top_k_match_exactly() {
    let f = Fixture::new("q3");
    let sub = |name: &str, lo: &str, hi: &str, having: &str| format!(
        "{{ SELECT ?product (COUNT(?review) AS ?{name}) WHERE {{ ?review <urn:reviewFor> ?product . ?review <urn:date> ?date . FILTER(?date >= {} && ?date < {}) }} GROUP BY ?product {having} }}",
        d(lo), d(hi));
    let q = format!(
        "SELECT ?product ?ratio WHERE {{ {} {} BIND(<http://www.w3.org/2001/XMLSchema#float>(?cur) / ?prev AS ?ratio) }} ORDER BY DESC(?ratio) ?product LIMIT 2",
        sub("cur", "2008-04-26", "2008-05-24", ""),
        sub("prev", "2008-03-29", "2008-04-26", "HAVING(COUNT(?review) > 0)"));
    let (normal, served, receipt) = f.run(&q);
    assert_eq!(receipt.matches("reviews:hit").count(), 2, "both subqueries hit: {receipt}");
    // p1 and p3 tie on ?ratio; the second key ?product orders them, so the top-k is fully defined (protocol rule 4).
    assert_eq!(ordered(served), ordered(normal), "ordered top-k rows, ratio tie resolved by ?product");
}
