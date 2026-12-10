//! Declared count views (#192), wired together: the administrator's registry (`sparql::count_view`), the builder
//! (`exec::count_views`) and the store's view storage (`store::views`). `DeclaredViews` is the store's `ViewBuilder`:
//! compaction builds every declared view for the new base before switching to it, and `Store::build_views` builds
//! them for the current base on request. Views are never built on a query or at startup.

use std::path::Path;
use std::sync::Arc;
use std::time::Instant;

use sha2::{Digest, Sha256};

use crate::exec::{MemoryBudget, Options, count_views::{build_count_view_query, build_range_count_view_query}};
use crate::sparql::count_view::CountViewRegistry;
use crate::sparql::count_view::range::RangeCountDefinition;
use crate::storage::{Snapshot, process_memory};
use crate::store::range_views::{RangeViewBuilder, RangeViewHeader};
use crate::store::views::{ViewBuilder, base_identity, write_view};

/// The entailment regime and dataset mode every version 1 view is built and served under.
pub const ENTAILMENT: &str = "simple";
pub const DATASET: &str = "default";

/// A store's declared count views: the registry, and whether the store's default graph is the union of its named
/// graphs (then nothing is built: version 1 views need the simple default graph).
pub struct DeclaredViews {
    registry: CountViewRegistry,
    union_default_graph: bool,
}

impl DeclaredViews {
    pub fn new(registry: CountViewRegistry, union_default_graph: bool) -> Arc<Self> {
        Arc::new(DeclaredViews { registry, union_default_graph })
    }

    /// The definition hash a stored view of declaration `id` must carry.
    pub fn definition_hash(&self, id: &str) -> Option<[u8; 32]> {
        self.registry.get(id).map(|d| Sha256::digest(d.definition_bytes()).into())
    }

    pub fn registry(&self) -> &CountViewRegistry { &self.registry }
}

impl ViewBuilder for DeclaredViews {
    /// Builds each declared view of the immutable `base` (in `base_dir`) under `views_dir/<id>/`. Every view is
    /// attempted; the error, if any, names each one that was not built (its queries take the base plan).
    fn build_views(&self, base_dir: &Path, views_dir: &Path, base: &Arc<dyn Snapshot>) -> std::io::Result<()> {
        let identity = base_identity(base_dir)?;
        let mut refused = Vec::new();
        for (id, definition) in self.registry.iter() {
            let start = Instant::now();
            let budget = MemoryBudget::in_process(u64::MAX, &process_memory());
            let options = Options { memory_budget: Some(&budget), ..Options::default() };
            let query = definition.build_query();
            let built = build_count_view_query(base.as_ref(), &query, self.union_default_graph, &options)
                .map_err(|e| e.to_string())
                .and_then(|table| {
                    // The builder refuses a predicate missing from the base, so every one resolves here.
                    let predicates = resolve_predicates(base, definition.predicates())?;
                    let hash: [u8; 32] = Sha256::digest(definition.definition_bytes()).into();
                    let ms = start.elapsed().as_millis() as u64;
                    write_view(&views_dir.join(id), hash, identity, ENTAILMENT, DATASET, &predicates, &table.rows, ms)
                        .map_err(|e| e.to_string())
                });
            if let Err(reason) = built { refused.push(format!("{id}: {reason}")) }
        }
        for (id, definition) in self.registry.iter_range() {
            if let Err(reason) = build_range_view(base_dir, views_dir, base, identity, self.union_default_graph, id, definition) {
                refused.push(format!("{id}: {reason}"));
            }
        }
        if refused.is_empty() { Ok(()) } else { Err(std::io::Error::other(format!("views not built: {}", refused.join("; ")))) }
    }
}

/// The sort buffer a range view's build holds while it groups solutions; larger views spill to disk.
const RANGE_SORT_BYTES: u64 = 32 << 20;

/// Builds one range-count view (views v2) of `base` under `views_dir/<id>/`: the declaration's BGP solutions are
/// counted per `(R, X)` by the executor and grouped by the storage builder, which spills past `RANGE_SORT_BYTES`.
fn build_range_view(
    base_dir: &Path, views_dir: &Path, base: &Arc<dyn Snapshot>, identity: [u8; 32], union_default_graph: bool, id: &str,
    definition: &RangeCountDefinition,
) -> Result<(), String> {
    let start = Instant::now();
    let budget = MemoryBudget::in_process(u64::MAX, &process_memory());
    let _sort = budget.try_charge(RANGE_SORT_BYTES).map_err(|e| format!("sort buffer over the memory budget: {e:?}"))?;
    let options = Options { memory_budget: Some(&budget), ..Options::default() };
    let predicates = resolve_predicates(base, definition.predicates())?;
    let mut builder = RangeViewBuilder::new(base_dir, RANGE_SORT_BYTES as usize).map_err(|e| e.to_string())?;
    build_range_count_view_query(base.as_ref(), &definition.build_query(), union_default_graph, &options, |r, x, n| builder.push_count(r, x, n))
        .map_err(|e| e.to_string())?;
    let header = RangeViewHeader {
        definition: Sha256::digest(definition.definition_bytes()).into(),
        base: identity,
        entailment: ENTAILMENT,
        dataset: DATASET,
        predicates: &predicates,
    };
    let ms = start.elapsed().as_millis() as u64;
    builder.finish(&views_dir.join(id), &header, ms).map(|_| ()).map_err(|e| e.to_string())
}

/// The base's IDs of a declaration's predicates; one the base lacks refuses the view.
fn resolve_predicates(base: &Arc<dyn Snapshot>, iris: &[String]) -> Result<Vec<crate::model::TermId>, String> {
    iris.iter().map(|iri| {
        let term = crate::rdf::Term::from(crate::rdf::NamedNode::new(iri.as_str()).map_err(|e| e.to_string())?);
        base.lookup(&term).map_err(|e| e.to_string())?.ok_or_else(|| format!("predicate {iri} absent from the base"))
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::DeclaredViews;
    use crate::model::Change;
    use crate::rdf::{NamedNode, Triple};
    use crate::sparql::count_view::CountViewRegistry;
    use crate::store::Store;
    use crate::store::views::view_builds_failed;

    const DECL: &str = "SELECT ?x (COUNT(*) AS ?n) WHERE { ?x <urn:knows> ?y . ?y <urn:likes> ?z } GROUP BY ?x";

    fn t(s: &str, p: &str, o: &str) -> Triple {
        Triple::new(NamedNode::new(s).unwrap(), NamedNode::new(p).unwrap(), NamedNode::new(o).unwrap())
    }

    /// Compaction builds a declared view whose scalars equal the query's answers; a declaration over a predicate the
    /// base does not have is refused (no view), so a later write introducing that predicate cannot be missed.
    #[test]
    fn compaction_builds_declared_views_and_refuses_an_absent_predicate() {
        let dir = std::env::temp_dir().join(format!("tl-declared-views-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::storage::DiskBase { workers: 1 })).unwrap();
        let invalid = crate::sparql::parse_query("SELECT ?x (SUM(?y) AS ?n) WHERE { ?x <urn:knows> ?y } GROUP BY ?x", None).unwrap();
        let err = crate::exec::count_views::build_count_view_query(&*store.snapshot(), &invalid, false, &crate::exec::Options::default()).unwrap_err();
        assert_eq!(err.kind, crate::exec::QueryErrorKind::Unsupported);
        let mut registry = CountViewRegistry::default();
        registry.register("pairs", DECL).unwrap();
        registry.register("absent", "SELECT ?x (COUNT(*) AS ?n) WHERE { ?x <urn:absent> ?y } GROUP BY ?x").unwrap();
        let views = DeclaredViews::new(registry, false);
        store.set_view_builder(Some(views.clone()));
        // a knows b and c; b likes d and e; c likes d: a has 3 witnesses. f knows b: 2 witnesses.
        let edges = [t("urn:a", "urn:knows", "urn:b"), t("urn:a", "urn:knows", "urn:c"), t("urn:b", "urn:likes", "urn:d"),
                     t("urn:b", "urn:likes", "urn:e"), t("urn:c", "urn:likes", "urn:d"), t("urn:f", "urn:knows", "urn:b")];
        store.commit(&edges.iter().cloned().map(|e| (Change::Insert, e)).collect::<Vec<_>>()).unwrap();
        let failed = view_builds_failed();
        store.compact().unwrap();
        assert!(view_builds_failed() > failed, "the absent-predicate declaration was refused");
        let (generation, snapshot) = store.generation_snapshot();
        let view = store.load_view(generation, "pairs").unwrap();
        assert_eq!((view.manifest.total_witnesses, view.manifest.positive_keys()), (5, 2), "COUNT(*) 5, COUNT(DISTINCT ?x) 2");
        assert_eq!(view.manifest.definition, views.definition_hash("pairs").unwrap());
        assert!(store.load_view(generation, "absent").is_err(), "no view over a predicate the base lacks");
        assert!(view.manifest.predicates.iter().all(|&p| !snapshot.touches_predicate(p)), "eligible before any write");
        // A write introducing the absent predicate leaves no view to go stale (the serve path's tests check that the
        // query then takes the base plan with the true count).
        store.commit(&[(Change::Insert, t("urn:a", "urn:absent", "urn:b"))]).unwrap();
        assert!(store.load_view(generation, "absent").is_err());
        // A write to a view predicate makes the view ineligible for the snapshots after it.
        store.commit(&[(Change::Insert, t("urn:f", "urn:knows", "urn:c"))]).unwrap();
        assert!(view.manifest.predicates.iter().any(|&p| store.snapshot().touches_predicate(p)));
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// Compaction builds a declared range view whose rows are the declaration's grouped bag counts: duplicate
    /// (date, product) solutions through two reviews count twice, and a review with two dates counts under each.
    #[test]
    fn compaction_builds_declared_range_views() {
        let dir = std::env::temp_dir().join(format!("tl-declared-range-views-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::storage::DiskBase { workers: 1 })).unwrap();
        let mut registry = CountViewRegistry::default();
        registry.register_range("by_day", "SELECT ?d ?p (COUNT(*) AS ?n) WHERE { ?r <urn:date> ?d . ?r <urn:for> ?p } GROUP BY ?d ?p").unwrap();
        store.set_view_builder(Some(DeclaredViews::new(registry, false)));
        // r1, r2 review p1 on d1; r3 reviews p2 on d1 and d2.
        let edges = [t("urn:r1", "urn:date", "urn:d1"), t("urn:r1", "urn:for", "urn:p1"), t("urn:r2", "urn:date", "urn:d1"),
                     t("urn:r2", "urn:for", "urn:p1"), t("urn:r3", "urn:date", "urn:d1"), t("urn:r3", "urn:date", "urn:d2"),
                     t("urn:r3", "urn:for", "urn:p2")];
        store.commit(&edges.iter().cloned().map(|e| (Change::Insert, e)).collect::<Vec<_>>()).unwrap();
        store.compact().unwrap();
        let snapshot = store.snapshot();
        let view = store.load_range_view(&snapshot, "by_day").unwrap();
        assert_eq!((view.view.manifest.rows, view.view.manifest.solutions), (3, 4));
        let id = |iri: &str| {
            use crate::storage::Dictionary;
            snapshot.lookup(&crate::rdf::Term::from(NamedNode::new(iri).unwrap())).unwrap().unwrap()
        };
        let mut rows = Vec::new();
        view.view.for_each_between(crate::model::TermId(0), crate::model::TermId(u64::MAX), |r, x, n| rows.push((r, x, n))).unwrap();
        rows.sort();
        let mut expected = vec![(id("urn:d1"), id("urn:p1"), 2), (id("urn:d1"), id("urn:p2"), 1), (id("urn:d2"), id("urn:p2"), 1)];
        expected.sort();
        assert_eq!(rows, expected);
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    /// The staleness guard through the production builder: each compaction declares the view's predicates by the
    /// new base's IDs (resolved from the IRIs, never carried over), so after a second compaction that renumbers
    /// terms an unrelated write keeps the view and a write to a declared predicate refuses it as stale.
    #[test]
    fn a_declared_range_view_goes_stale_on_a_write_after_each_compaction() {
        use crate::storage::Dictionary;
        use crate::store::views::ViewRefusal;
        let dir = std::env::temp_dir().join(format!("tl-range-view-stale-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        let store = Store::open_with(&dir, None, Box::new(crate::storage::DiskBase { workers: 1 })).unwrap();
        let mut registry = CountViewRegistry::default();
        registry.register_range("by_day", "SELECT ?d ?p (COUNT(*) AS ?n) WHERE { ?r <urn:date> ?d . ?r <urn:for> ?p } GROUP BY ?d ?p").unwrap();
        store.set_view_builder(Some(DeclaredViews::new(registry, false)));
        let id = |iri: &str| store.snapshot().lookup(&crate::rdf::Term::from(NamedNode::new(iri).unwrap())).unwrap().unwrap();
        store.commit(&[(Change::Insert, t("urn:r1", "urn:date", "urn:d1")), (Change::Insert, t("urn:r1", "urn:for", "urn:p1"))]).unwrap();
        store.compact().unwrap();
        let first = id("urn:date");
        // New terms interned before the next compaction, which then numbers the whole dictionary afresh.
        store.commit(&[(Change::Insert, t("urn:a0", "urn:a1", "urn:a2")), (Change::Insert, t("urn:b0", "urn:b1", "urn:b2"))]).unwrap();
        store.compact().unwrap();
        let (date, product) = (id("urn:date"), id("urn:for"));
        assert_ne!(date, first, "the second compaction renumbered the declared predicate");
        let view = store.load_range_view(&store.snapshot(), "by_day").unwrap();
        let mut declared = view.view.manifest().predicates.clone();
        declared.sort();
        let mut expected = vec![date, product];
        expected.sort();
        assert_eq!(declared, expected, "declared by the new base's IDs");
        store.commit(&[(Change::Insert, t("urn:a0", "urn:a1", "urn:a3"))]).unwrap();
        assert!(store.load_range_view(&store.snapshot(), "by_day").is_ok(), "an unrelated write keeps the view");
        store.commit(&[(Change::Insert, t("urn:r2", "urn:date", "urn:d2"))]).unwrap();
        assert_eq!(store.load_range_view(&store.snapshot(), "by_day").err(), Some(ViewRefusal::Stale { predicate: date }));
        drop(store);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
