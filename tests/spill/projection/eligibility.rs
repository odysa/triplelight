//! Reject the whole query whenever a surrounding scope could matter.
//! No recognized descendant should replace only part of such a plan.
use super::{Fixture, ORDERS, leaf, ordered, pair};
use triplelight::exec::{MemoryBudget, Options, query_dataset_with, query_with};
use triplelight::model::TermId;
use triplelight::rdf::{NamedNode, Term};
use triplelight::storage::{DatasetView, Dictionary, MemorySnapshot, Snapshot, StorageError};

fn verify_unselected(b: &MemoryBudget) {
    let r = b.report().unwrap();
    assert_eq!(r.projection_joins, 0);
    assert_eq!(r.projection_counts, 0);
    assert_eq!(r.peak_projection_held_bytes, 0);
    assert_eq!(r.peak_projection_input_bytes, 0);
    assert_eq!(r.reserved_bytes, 0);
}

#[test]
fn no_partial_match_under_unsafe_syntax() {
    let f = Fixture::new(&[(0, 12), (2, 15)]);
    let p = &f.query;
    let a = leaf(0);
    let b = leaf(1);
    let nested = |extra: &str| format!("SELECT ?x WHERE {{ {{ {p} }} {extra} }}");
    let controls = [
        format!("{p} LIMIT 2 OFFSET 1"),
        format!("{p} ORDER BY DESC(?x)"),
        p.replacen("SELECT", "SELECT DISTINCT", 1),
        pair(&a, &format!("{b} LIMIT 1")),
        pair(&a, &format!("{b} ORDER BY ?x")),
        pair(&a, "SELECT ?x WHERE { ?x ?hidden <urn:value> }"),
        pair(&a, "SELECT ?x WHERE { ?x <urn:p:1> ?other }"),
        pair(
            &a,
            "SELECT ?x WHERE { ?x <urn:p:1> <urn:value> . ?x <urn:p:0> <urn:value> }",
        ),
        pair(
            &a,
            "SELECT ?x WHERE { ?x <urn:p:1> <urn:value> FILTER(!BOUND(?outer)) }",
        ),
        pair(
            &a,
            "SELECT ?x WHERE { ?x <urn:p:1> <urn:value> BIND(RAND() AS ?hidden) }",
        ),
        pair(&a, "SELECT ?x WHERE { ?x <urn:p:1> \"literal\" }"),
        pair(&a, "SELECT ?x WHERE { VALUES ?x { <urn:s:3> <urn:s:3> } }"),
        pair(&a, "SELECT ?x WHERE { ?x <urn:p:1>+ <urn:value> }"),
        pair(
            &a,
            "SELECT ?x WHERE { ?y <urn:p:1> <urn:value> BIND(?y AS ?x) }",
        ),
        pair(p, &b), // valid projected pair on the left, invalid whole chain
        nested("OPTIONAL { ?x <urn:p:1> <urn:value> }"),
        nested("FILTER(EXISTS { ?x <urn:p:0> <urn:value> })"),
        nested("BIND(RAND() AS ?z)"),
        nested("VALUES ?x { <urn:s:3> }"),
        format!("SELECT ?x WHERE {{ {{ {p} }} UNION {{ {a} }} }}"),
        format!("SELECT ?x WHERE {{ {{ {p} }} MINUS {{ {a} }} }}"),
    ];
    for q in controls {
        let mut reference = None;
        for (order, _) in ORDERS {
            let runtime = ordered(MemoryBudget::new(1 << 20), order).with_accounting();
            let options = Options {
                memory_budget: Some(&runtime),
                ..Options::default()
            };
            let rows = f.subjects(
                query_with(&f.db, &q, &options).unwrap_or_else(|error| panic!("{q}: {error:?}")),
            );
            assert_eq!(rows, *reference.get_or_insert_with(|| rows.clone()), "{q}");
            verify_unselected(&runtime);
        }
    }
}

struct Dataset<'a>(&'a MemorySnapshot, TermId);

impl DatasetView for Dataset<'_> {
    fn default_graph(&self) -> &dyn Snapshot {
        self.0
    }
    fn graph(&self, name: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
        Ok((name == self.1).then_some(self.0))
    }
    fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
        Ok(vec![self.1])
    }
}

#[test]
fn the_default_and_named_parts_of_a_dataset_are_excluded() {
    let f = Fixture::new(&[(0, 20), (12, 23)]);
    let name = Term::NamedNode(NamedNode::new("urn:value").unwrap());
    let dataset = Dataset(&f.db, f.db.lookup(&name).unwrap().unwrap());
    let controls = [
        f.query.clone(),
        f.query.replacen("WHERE", "FROM <urn:value> WHERE", 1),
        format!("SELECT ?x WHERE {{ GRAPH <urn:value> {{ {} }} }}", f.query),
    ];
    for q in controls {
        for (order, _) in ORDERS {
            let runtime = ordered(MemoryBudget::new(1 << 20), order).with_accounting();
            let options = Options {
                memory_budget: Some(&runtime),
                ..Options::default()
            };
            let mut rows = f.subjects(query_dataset_with(&f.db, &dataset, &q, &options).unwrap());
            rows.sort_unstable();
            assert_eq!(rows, f.expected);
            verify_unselected(&runtime);
        }
    }
}
