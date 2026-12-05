//! Declared count views (#192), wired together: the administrator's registry (`sparql::count_view`), the builder
//! (`exec::count_views`) and the store's view storage (`store::views`). `DeclaredViews` is the store's `ViewBuilder`:
//! compaction builds every declared view for the new base before switching to it, and `Store::build_views` builds
//! them for the current base on request. Views are never built on a query or at startup.

use std::path::Path;
use std::sync::Arc;
use std::time::Instant;

use sha2::{Digest, Sha256};

use crate::exec::{MemoryBudget, Options, count_views::build_count_view_query};
use crate::sparql::count_view::CountViewRegistry;
use crate::storage::{Snapshot, process_memory};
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
            let budget = MemoryBudget::new(u64::MAX).in_process(&process_memory());
            let options = Options { memory_budget: Some(&budget), ..Options::default() };
            let query = definition.build_query();
            let built = build_count_view_query(base.as_ref(), &query, self.union_default_graph, &options)
                .map_err(|e| e.to_string())
                .and_then(|table| {
                    // The builder refuses a predicate missing from the base, so every one resolves here.
                    let predicates = definition.predicates().iter().map(|iri| {
                        let term = crate::rdf::Term::from(crate::rdf::NamedNode::new(iri.as_str()).map_err(|e| e.to_string())?);
                        base.lookup(&term).map_err(|e| e.to_string())?.ok_or_else(|| format!("predicate {iri} absent from the base"))
                    }).collect::<Result<Vec<_>, String>>()?;
                    let hash: [u8; 32] = Sha256::digest(definition.definition_bytes()).into();
                    let ms = start.elapsed().as_millis() as u64;
                    write_view(&views_dir.join(id), hash, identity, ENTAILMENT, DATASET, &predicates, &table.rows, ms)
                        .map_err(|e| e.to_string())
                });
            if let Err(reason) = built { refused.push(format!("{id}: {reason}")) }
        }
        if refused.is_empty() { Ok(()) } else { Err(std::io::Error::other(format!("views not built: {}", refused.join("; ")))) }
    }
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
}
