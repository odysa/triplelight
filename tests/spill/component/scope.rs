//! An eligible child must never replace a surrounding scope or inherit
//! a graph different from the one checked for a mandatory witness.
use super::{BASE, BODY, decode, evaluate, guarded, query, report, store};
use triplelight::exec::{ComponentOutcome, MemoryBudget, Options, query_dataset_with};
use triplelight::model::TermId;
use triplelight::rdf::{NamedNode, Term};
use triplelight::storage::{DatasetView, Dictionary, MemorySnapshot, Snapshot, StorageError};

#[test]
fn modifiers_optional_union_and_aliases_do_not_activate() {
    let db = store(&format!("{BASE}<urn:c> <urn:p> <urn:t> .\n"));
    let root = query(BODY);
    let wrap = |extra: &str| query(&format!("{{ {root} }} {extra}"));
    let controls = [
        format!("{root} LIMIT 1"),
        format!("{root} ORDER BY ?z"),
        root.replacen("SELECT", "SELECT DISTINCT", 1),
        root.replacen("SELECT *", "SELECT ?x", 1),
        root.replacen("SELECT *", "SELECT (COUNT(*) AS ?n)", 1),
        root.replace("?leaf", "?x"),
        root.replace("?leaf", "?z"),
        root.replace("?leaf", "_:leaf"),
        root.replace("?z", "_:other"),
        root.replace("?z", "<urn:a>"),
        root.replace("<urn:pass>", "?x"),
        root.replace("<urn:pass>", "?leaf"),
        root.replace("<urn:tag>", "?pred"),
        root.replace("(<urn:q>)*", "(<urn:q>)+"),
        root.replace("<urn:t>", "?leaf"),
        root.replace("<urn:tag> ?leaf", "<urn:tag> \"literal\""),
        wrap("OPTIONAL { ?x <urn:tag> ?other }"),
        wrap("MINUS { ?x <urn:tag> ?other }"),
        wrap("FILTER(EXISTS { ?x <urn:p> ?leaf })"),
        wrap("BIND(RAND() > -1 AS ?flag)"),
        wrap("VALUES ?x { <urn:c> <urn:c> }"),
        query(&format!("{{ {root} }} UNION {{ ?x <urn:tag> ?leaf }}")),
        query(&format!("VALUES ?x {{ <urn:c> }} OPTIONAL {{ {BODY} }}")),
        query(&format!("{{ {BODY} }} UNION {{ ?x <urn:tag> ?leaf }}")),
        query(&format!("{{ {root} }} FILTER(!BOUND(?outer))")),
        query(&format!("{BODY} FILTER(!BOUND(?hidden))")),
        query(
            "?x <urn:tag> ?leaf . <urn:pass> <urn:g> ?z . ?x <urn:p> _:k . _:k <urn:p> ?v . _:k <urn:q>* <urn:t>",
        ),
    ];
    for q in controls {
        let old = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
        assert!(old.is_ok(), "{q}: {old:?}");
        for align in [false, true] {
            let b = guarded(1 << 20, 32, 1000, align);
            assert_eq!(evaluate(&db, &q, &b, align), old, "{q}");
            assert!(b.component_report().is_none(), "{q}");
        }
    }
}

#[test]
fn a_single_existential_bridge_and_projection_order_are_safe() {
    let db = store(&format!("{BASE}<urn:c> <urn:p> <urn:t> .\n"));
    let root = query(BODY);
    for q in [
        root.replace("(<urn:p>/(<urn:q>)*)", "<urn:p> _:x . _:x <urn:q>*"),
        root.replace("SELECT *", "SELECT ?z ?x ?leaf"),
        root.replace("<urn:pass> <urn:g> ?z", "?z <urn:g> ?z"),
        root.replace(
            "<urn:pass> <urn:g> ?z",
            "<urn:pass> <urn:g> ?z . <urn:pass> <urn:g> ?z",
        ),
    ] {
        let old = evaluate(&db, &q, &MemoryBudget::new(1 << 20), false);
        assert!(old.is_ok(), "{q}: {old:?}");
        for align in [false, true] {
            let b = guarded(1 << 20, 32, 1000, align);
            assert_eq!(evaluate(&db, &q, &b, align), old, "{q}");
            assert_eq!(report(&b).outcome, ComponentOutcome::Witness);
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
fn graph_and_dataset_substitution_are_excluded() {
    let db = store(&format!("{BASE}<urn:c> <urn:p> <urn:t> .\n"));
    let name = Term::NamedNode(NamedNode::new_unchecked("urn:t"));
    let ds = Dataset(&db, db.lookup(&name).unwrap().unwrap());
    let q = query(BODY);
    for text in [
        q.clone(),
        q.replace("WHERE", "FROM <urn:t> WHERE"),
        query(&format!("GRAPH <urn:t> {{ {BODY} }}")),
        query(&format!("GRAPH ?name {{ {BODY} }}")),
        format!("SELECT * FROM NAMED <urn:t> WHERE {{ GRAPH <urn:t> {{ {BODY} }} }}"),
    ] {
        for align in [false, true] {
            let b = guarded(1 << 20, 32, 1000, align);
            let opt = Options {
                memory_budget: Some(&b),
                raw_ids: align,
                ..Options::default()
            };
            let got = query_dataset_with(&db, &ds, &text, &opt).unwrap();
            assert_eq!(decode(&db, got, align).unwrap().1.len(), 2);
            assert_eq!(b.used(), 0);
            assert!(b.component_report().is_none());
        }
    }
}
