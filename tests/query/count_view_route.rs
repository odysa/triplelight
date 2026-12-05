use sha2::{Digest, Sha256};
use triplelight::count_view_query::{CountViewRoute, route};
use triplelight::exec::{Entailment, query};
use triplelight::rdf::{NamedNode, Term, Triple};
use triplelight::sparql::count_view::CountViewRegistry;
use triplelight::storage::Dictionary;
use triplelight::store::views::{base_identity, write_view};
use triplelight::store::{Change, Store};

const DEFINITION: &str =
    "SELECT ?x (COUNT(*) AS ?witness_count) WHERE { ?x <urn:p> ?y } GROUP BY ?x";
const ALL: &str = "SELECT (COUNT(*) AS ?n) WHERE { ?subject <urn:p> ?object }";
const DISTINCT: &str = "SELECT (COUNT(DISTINCT ?subject) AS ?n) WHERE { ?subject <urn:p> ?object }";

fn triple(subject: &str, predicate: &str, object: &str) -> Triple {
    Triple::new(
        NamedNode::new(subject).unwrap(),
        NamedNode::new(predicate).unwrap(),
        NamedNode::new(object).unwrap(),
    )
}

fn result_text(result: triplelight::exec::QueryResult) -> String {
    triplelight::exec::results::serialize(&result).1
}

#[test]
fn declared_view_follows_its_generation_and_snapshot_writes() {
    let dir = std::env::temp_dir().join(format!("tl-count-view-route-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let store = Store::open_with(
        &dir,
        None,
        Box::new(triplelight::storage::DiskBase { workers: 1 }),
    )
    .unwrap();
    store
        .commit(&[(Change::Insert, triple("urn:a", "urn:p", "urn:b"))])
        .unwrap();
    store.compact().unwrap();
    let mut registry = CountViewRegistry::default();
    registry.register("v", DEFINITION).unwrap();
    let hash: [u8; 32] = Sha256::digest(registry.get("v").unwrap().definition_bytes()).into();
    let (generation, snapshot) = store.generation_snapshot();
    let base = dir.join(format!("base-{generation}"));
    let a = snapshot
        .lookup(&Term::from(NamedNode::new("urn:a").unwrap()))
        .unwrap()
        .unwrap();
    let p = snapshot
        .lookup(&Term::from(NamedNode::new("urn:p").unwrap()))
        .unwrap()
        .unwrap();
    write_view(
        &base.join("views/v"),
        hash,
        base_identity(&base).unwrap(),
        "simple",
        "default",
        &[p],
        &[(a, 1)],
        1,
    )
    .unwrap();

    let check = |generation, snapshot: &triplelight::store::Overlay, text: &str| {
        route(
            &store,
            generation,
            snapshot,
            &registry,
            text,
            Entailment::Simple,
            true,
        )
    };
    let served = check(generation, &snapshot, ALL);
    assert!(
        matches!(&served, CountViewRoute::Served { count: 1, .. }),
        "{served:?}"
    );
    assert_eq!(
        result_text(served.answer(false).unwrap()),
        result_text(query(&*snapshot, ALL).unwrap())
    );
    let distinct = check(generation, &snapshot, DISTINCT);
    assert!(
        matches!(&distinct, CountViewRoute::Served { count: 1, .. }),
        "{distinct:?}"
    );
    assert_eq!(
        result_text(distinct.answer(false).unwrap()),
        result_text(query(&*snapshot, DISTINCT).unwrap())
    );
    let raw = check(generation, &snapshot, ALL).answer(true).unwrap();
    let triplelight::exec::QueryResult::Ids(raw) = raw else {
        panic!("raw-ID route")
    };
    assert_eq!(
        triplelight::exec::results::serialize_ids_v(&raw, &*snapshot, false).unwrap(),
        result_text(query(&*snapshot, ALL).unwrap())
    );
    assert!(
        matches!(route(&store, generation, &snapshot, &registry, ALL, Entailment::Rdfs, true), CountViewRoute::Refused { reason, .. } if reason == "entailment")
    );
    assert!(
        matches!(route(&store, generation, &snapshot, &registry, ALL, Entailment::Simple, false), CountViewRoute::Refused { reason, .. } if reason == "disabled")
    );
    assert!(matches!(
        check(
            generation,
            &snapshot,
            "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:p> ?o } LIMIT 0"
        ),
        CountViewRoute::NoMatch
    ));

    // An unrelated write leaves this view eligible; a write to its predicate refuses it for the new snapshot.
    store
        .commit(&[(Change::Insert, triple("urn:c", "urn:q", "urn:d"))])
        .unwrap();
    let (same_generation, unrelated) = store.generation_snapshot();
    assert!(matches!(
        check(same_generation, &unrelated, ALL),
        CountViewRoute::Served { count: 1, .. }
    ));
    store
        .commit(&[(Change::Insert, triple("urn:e", "urn:p", "urn:f"))])
        .unwrap();
    let (same_generation, written) = store.generation_snapshot();
    assert!(
        matches!(check(same_generation, &written, ALL), CountViewRoute::Refused { reason, .. } if reason == "overlay_write")
    );
    assert!(result_text(query(&*written, ALL).unwrap()).contains("\"value\":\"2\""));
    // The earlier read snapshot still sees the old base and may use the view.
    assert!(matches!(
        check(generation, &snapshot, ALL),
        CountViewRoute::Served { count: 1, .. }
    ));

    // A new base without a rebuilt view cannot inherit an old scalar.
    store.compact().unwrap();
    let (next_generation, compacted) = store.generation_snapshot();
    assert!(next_generation > generation);
    assert!(
        matches!(check(next_generation, &compacted, ALL), CountViewRoute::Refused { reason, .. } if reason == "unavailable_or_corrupt")
    );
    let next_base = dir.join(format!("base-{next_generation}"));
    let mut keys = ["urn:a", "urn:e"].map(|iri| {
        compacted
            .lookup(&Term::from(NamedNode::new(iri).unwrap()))
            .unwrap()
            .unwrap()
    });
    keys.sort_unstable();
    write_view(
        &next_base.join("views/v"),
        hash,
        base_identity(&next_base).unwrap(),
        "simple",
        "default",
        &[],
        &[(keys[0], 1), (keys[1], 1)],
        1,
    )
    .unwrap();
    assert!(
        matches!(check(next_generation, &compacted, ALL), CountViewRoute::Refused { reason, .. } if reason == "predicate_manifest")
    );

    // A declaration over an absent predicate cannot return a stale zero after that predicate is inserted.
    let mut missing = CountViewRegistry::default();
    missing
        .register(
            "missing",
            "SELECT ?x (COUNT(*) AS ?w) WHERE { ?x <urn:absent> ?y } GROUP BY ?x",
        )
        .unwrap();
    let absent_query = "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:absent> ?o }";
    assert!(matches!(
        route(
            &store,
            next_generation,
            &compacted,
            &missing,
            absent_query,
            Entailment::Simple,
            true
        ),
        CountViewRoute::Refused { .. }
    ));
    store
        .commit(&[(
            Change::Insert,
            triple("urn:new", "urn:absent", "urn:object"),
        )])
        .unwrap();
    let (next_generation, with_absent) = store.generation_snapshot();
    assert!(matches!(
        route(
            &store,
            next_generation,
            &with_absent,
            &missing,
            absent_query,
            Entailment::Simple,
            true
        ),
        CountViewRoute::Refused { .. }
    ));
    assert!(result_text(query(&*with_absent, absent_query).unwrap()).contains("\"value\":\"1\""));
    drop((with_absent, compacted, written, unrelated, snapshot));
    drop(store);
    std::fs::remove_dir_all(dir).unwrap();
}
