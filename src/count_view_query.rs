//! A declared count view is usable only for the immutable base and write snapshot that produced it.
//! Matching the SPARQL algebra alone never authorizes serving the stored scalar.

use std::collections::HashMap;

use sha2::{Digest, Sha256};

use crate::exec::{Entailment, IdSolutions, QueryResult};
use crate::exec::{RangeCountCandidate, RangeCountProvider};
use crate::model::{TermId, id_tag};
use crate::rdf::{Literal, NamedNode, Term, Variable};
use crate::sparql::count_view::{CountViewAggregate, CountViewRegistry};
use crate::storage::Dictionary;
use crate::store::views::ViewRefusal;
use crate::store::{Overlay, Store};
use triplelight_rdf::vocab::xsd;
use crate::range_view_source::StoredRangeView;

/// One request's v2 route. The provider and the ordinary executor receive the
/// same parsed algebra and snapshot. Its receipts are emitted with that request.
pub struct RangeCountServing<'a> {
    store: &'a Store,
    snapshot: &'a Overlay,
    registry: &'a CountViewRegistry,
    entailment: Entailment,
    enabled: bool,
    receipts: std::sync::Mutex<Vec<String>>,
}

impl<'a> RangeCountServing<'a> {
    pub fn new(store: &'a Store, snapshot: &'a Overlay, registry: &'a CountViewRegistry,
        entailment: Entailment, enabled: bool) -> Self {
        Self { store, snapshot, registry, entailment, enabled, receipts: std::sync::Mutex::new(Vec::new()) }
    }

    pub fn receipt(&self) -> String { self.receipts.lock().unwrap().join(",") }

    fn refusal(&self, id: &str, reason: &str) {
        self.receipts.lock().unwrap().push(format!("{id}:refused:{reason}"));
    }
}

impl RangeCountProvider for RangeCountServing<'_> {
    fn resolve<'q>(&self, group: &'q crate::sparql::GraphPattern) -> Option<RangeCountCandidate<'q>> {
        let (id, definition, matched) = self.registry.match_range_group(group)?;
        if !self.enabled { self.refusal(id, "disabled"); return None }
        if self.entailment != Entailment::Simple { self.refusal(id, "entailment"); return None }
        let loaded = match self.store.load_range_view(self.snapshot, id) {
            Ok(view) => view,
            Err(ViewRefusal::Stale { .. }) => { self.refusal(id, "predicate_touched"); return None },
            Err(ViewRefusal::MemoryBudget { .. }) => { self.refusal(id, "memory_budget"); return None },
            Err(ViewRefusal::Unavailable(_)) => { self.refusal(id, "unavailable_or_corrupt"); return None },
        };
        let manifest = loaded.view.manifest();
        let hash: [u8; 32] = Sha256::digest(definition.definition_bytes()).into();
        if manifest.definition != hash { self.refusal(id, "definition"); return None }
        if manifest.entailment != "simple" || manifest.dataset != "default" {
            self.refusal(id, "regime_or_dataset"); return None;
        }
        let mut expected = Vec::with_capacity(definition.predicates().len());
        for iri in definition.predicates() {
            let Ok(node) = NamedNode::new(iri.as_str()) else { self.refusal(id, "predicate"); return None };
            let Ok(Some(predicate)) = self.snapshot.lookup(&Term::from(node)) else {
                self.refusal(id, "predicate"); return None;
            };
            expected.push(predicate);
        }
        expected.sort_unstable();
        expected.dedup();
        let mut stored = manifest.predicates.clone();
        stored.sort_unstable();
        stored.dedup();
        if stored != expected { self.refusal(id, "predicate_manifest"); return None }
        let Ok(range_iri) = NamedNode::new(matched.range_predicate.as_str()) else {
            self.refusal(id, "predicate"); return None;
        };
        let Ok(Some(predicate)) = self.snapshot.lookup(&Term::from(range_iri)) else {
            self.refusal(id, "predicate"); return None;
        };
        Some(RangeCountCandidate {
            id: id.to_owned(),
            view: Box::new(StoredRangeView(loaded)),
            predicate,
            range: matched.range,
            group: matched.group,
            counts: matched.counts,
            filter: matched.filters,
        })
    }

    fn record(&self, id: &str, route: &str) {
        self.receipts.lock().unwrap().push(format!("{id}:{route}"));
    }
}

/// The route for one complete query, evaluated against one generation/snapshot pair.
#[derive(Debug)]
pub enum CountViewRoute {
    NoMatch,
    Refused {
        id: String,
        reason: String,
    },
    Served {
        id: String,
        output: Variable,
        count: u64,
    },
}

impl CountViewRoute {
    /// A stable route receipt for EXPLAIN and correctness gates.
    pub fn receipt(&self) -> String {
        match self {
            Self::NoMatch => "count_view path=base reason=no_registered_match".into(),
            Self::Refused { id, reason } => format!("count_view id={id} path=base reason={reason}"),
            Self::Served { id, .. } => format!("count_view id={id} path=view"),
        }
    }

    /// The ordinary executor remains the sole path for a non-match or refusal.
    pub fn answer(self, raw_ids: bool) -> Option<QueryResult> {
        let Self::Served { output, count, .. } = self else {
            return None;
        };
        let term: Term = Literal::new_typed_literal(count.to_string(), xsd::INTEGER).into();
        if !raw_ids {
            return Some(QueryResult::Solutions {
                vars: vec![output],
                rows: vec![vec![Some(term)]],
            });
        }
        let id = TermId(id_tag::SCRATCH << 60);
        Some(QueryResult::Ids(IdSolutions {
            vars: vec![output],
            ids: vec![id],
            scratch: HashMap::from([(id, term)]),
            rows: 1,
        }))
    }
}

/// Checks a query against explicitly registered views. `generation` and `snapshot` must come from the same
/// `Store::generation_snapshot()` call. A failed read or check falls through before any answer is emitted.
pub fn route(
    store: &Store,
    generation: u64,
    snapshot: &Overlay,
    registry: &CountViewRegistry,
    query_text: &str,
    entailment: Entailment,
    enabled: bool,
) -> CountViewRoute {
    let Ok(query) = crate::sparql::parse_query(query_text, None) else {
        return CountViewRoute::NoMatch;
    };
    route_parsed(
        store, generation, snapshot, registry, &query, entailment, enabled,
    )
}

/// Matches a query already parsed by the executor, so the ordinary fallback shares that parse.
pub fn route_parsed(
    store: &Store,
    generation: u64,
    snapshot: &Overlay,
    registry: &CountViewRegistry,
    query: &crate::sparql::Query,
    entailment: Entailment,
    enabled: bool,
) -> CountViewRoute {
    let Some((id, definition, matched)) = registry.match_algebra(query) else {
        return CountViewRoute::NoMatch;
    };
    let refuse = |reason: &str| CountViewRoute::Refused {
        id: id.into(),
        reason: reason.into(),
    };
    if !enabled {
        return refuse("disabled");
    }
    if entailment != Entailment::Simple {
        return refuse("entailment");
    }
    let view = match store.load_view(generation, id) {
        Ok(view) => view,
        Err(ViewRefusal::MemoryBudget { .. }) => return refuse("memory_budget"),
        Err(ViewRefusal::Unavailable(_)) => return refuse("unavailable_or_corrupt"),
        Err(ViewRefusal::Stale { .. }) => return refuse("predicate_touched"),
    };
    let manifest = &view.manifest;
    let hash: [u8; 32] = Sha256::digest(definition.definition_bytes()).into();
    if manifest.definition != hash {
        return refuse("definition");
    }
    if manifest.entailment != "simple" || manifest.dataset != "default" {
        return refuse("regime_or_dataset");
    }
    // Whole-count answers read the two scalars already in the verified, resident manifest.
    // The stored rows are not read, so their disk size is not part of this route's cost.
    // A manifest must name every predicate in the declaration, including rdf:type. This check protects the
    // write fence even if a manifest with a valid checksum was written with an incomplete predicate list.
    let mut predicates = Vec::with_capacity(definition.predicates().len());
    for iri in definition.predicates() {
        let Ok(node) = NamedNode::new(iri.as_str()) else {
            return refuse("predicate");
        };
        let Ok(Some(id)) = snapshot.lookup(&Term::from(node)) else {
            return refuse("predicate");
        };
        predicates.push(id);
    }
    predicates.sort_unstable();
    predicates.dedup();
    let mut stored = manifest.predicates.clone();
    stored.sort_unstable();
    stored.dedup();
    if stored != predicates {
        return refuse("predicate_manifest");
    }
    if predicates
        .into_iter()
        .any(|p| snapshot.touches_predicate(p))
    {
        return refuse("overlay_write");
    }
    let count = match matched.aggregate {
        CountViewAggregate::All => manifest.total_witnesses,
        CountViewAggregate::DistinctKey => manifest.positive_keys(),
    };
    CountViewRoute::Served {
        id: id.into(),
        output: matched.output,
        count,
    }
}
