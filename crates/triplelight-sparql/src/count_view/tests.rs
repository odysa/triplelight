use super::*;

const PREFIX: &str = "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#>";
const Q9: &str = "?X rdf:type ub:UndergraduateStudent . ?Y rdf:type ub:FullProfessor . ?Z rdf:type ub:Course . ?X ub:advisor ?Y . ?Y ub:teacherOf ?Z . ?X ub:takesCourse ?Z";
const Q2: &str = "?X rdf:type ub:GraduateStudent . ?Y rdf:type ub:University . ?Z rdf:type ub:Department . ?X ub:memberOf ?Z . ?Z ub:subOrganizationOf ?Y . ?X ub:undergraduateDegreeFrom ?Y";

fn parsed(text: &str) -> Query {
    crate::parse_query(text, None).unwrap()
}
fn declaration() -> CountViewDefinition {
    CountViewDefinition::parse(&format!(
        "{PREFIX} SELECT ?X (COUNT(*) AS ?witness_count) WHERE {{ {Q9} }} GROUP BY ?X"
    ))
    .unwrap()
}
fn aggregate(body: &str, expr: &str) -> Query {
    parsed(&format!(
        "{PREFIX} SELECT ({expr} AS ?answer) WHERE {{ {body} }}"
    ))
}

#[test]
fn matches_declared_join_with_alpha_renaming_and_pattern_reorder() {
    let def = declaration();
    assert_eq!(def.predicates().len(), 4);
    assert_eq!(
        def.match_algebra(&aggregate(Q9, "COUNT(*)"))
            .unwrap()
            .aggregate,
        CountViewAggregate::All
    );
    assert_eq!(
        def.match_algebra(&aggregate(Q9, "COUNT(DISTINCT ?X)"))
            .unwrap()
            .aggregate,
        CountViewAggregate::DistinctKey
    );
    let renamed = "?c ub:teacherOf ?z . ?x ub:takesCourse ?z . ?c rdf:type ub:FullProfessor . ?x rdf:type ub:UndergraduateStudent . ?x ub:advisor ?c . ?z rdf:type ub:Course";
    assert_eq!(
        def.match_algebra(&aggregate(renamed, "COUNT(DISTINCT ?x)"))
            .unwrap()
            .aggregate,
        CountViewAggregate::DistinctKey
    );
    assert_eq!(
        def.match_algebra(&aggregate(renamed, "COUNT(*)"))
            .unwrap()
            .aggregate,
        CountViewAggregate::All
    );
    let renamed_def = CountViewDefinition::parse(&format!(
        "{PREFIX} SELECT ?x (COUNT(*) AS ?n) WHERE {{ {renamed} }} GROUP BY ?x"
    ))
    .unwrap();
    assert_eq!(def.definition_bytes(), renamed_def.definition_bytes());
    let q2 = CountViewDefinition::parse(&format!(
        "{PREFIX} SELECT ?X (COUNT(*) AS ?n) WHERE {{ {Q2} }} GROUP BY ?X"
    ))
    .unwrap();
    assert_eq!(
        q2.match_algebra(&aggregate(Q2, "COUNT(DISTINCT ?X)"))
            .unwrap()
            .aggregate,
        CountViewAggregate::DistinctKey
    );
    assert!(def.match_algebra(&aggregate(Q2, "COUNT(*)")).is_none());
    assert_ne!(def.definition_bytes(), q2.definition_bytes());
}

#[test]
fn q9_definition_bytes_are_frozen() {
    let bytes = declaration().definition_bytes();
    let actual: String = bytes.iter().map(|byte| format!("{byte:02x}")).collect();
    let expected: String = include_str!("q9-definition-v1.hex")
        .split_whitespace()
        .collect();
    // SHA-256 of the pinned 601 bytes: b66cb5be869fa9b75561c3c17bd0d519917b818337b4def2918ae74b77580341.
    assert_eq!(actual, expected);
}

#[test]
#[ignore = "run in release mode under the benchmark lock"]
fn q9_match_cost_under_50_microseconds() {
    let definition = declaration();
    let query = aggregate(Q9, "COUNT(*)");
    let iterations = 20_000;
    let start = std::time::Instant::now();
    for _ in 0..iterations {
        assert!(
            std::hint::black_box(&definition)
                .match_algebra(std::hint::black_box(&query))
                .is_some()
        );
    }
    let nanos_per_match = start.elapsed().as_nanos() / iterations;
    eprintln!("q9 count-view algebra match: {nanos_per_match} ns/iteration");
    assert!(
        nanos_per_match < 50_000,
        "{nanos_per_match} ns per q9 match"
    );
}

#[test]
fn registry_requires_explicit_distinct_safe_declarations() {
    let mut registry = CountViewRegistry::default();
    let q9 = format!("{PREFIX} SELECT ?X (COUNT(*) AS ?n) WHERE {{ {Q9} }} GROUP BY ?X");
    let q2 = format!("{PREFIX} SELECT ?X (COUNT(*) AS ?n) WHERE {{ {Q2} }} GROUP BY ?X");
    assert!(registry.match_algebra(&aggregate(Q9, "COUNT(*)")).is_none());
    assert!(registry.register("q9", &q9).is_ok());
    assert!(registry.register("q2", &q2).is_ok());
    assert_eq!(
        registry
            .match_algebra(&aggregate(Q9, "COUNT(*)"))
            .unwrap()
            .0,
        "q9"
    );
    assert_eq!(
        registry
            .match_algebra(&aggregate(Q2, "COUNT(*)"))
            .unwrap()
            .0,
        "q2"
    );
    assert!(registry.register("q9", &q2).is_err());
    assert!(registry.register("../other", &q2).is_err());
    assert!(registry.register("duplicate", &q9).is_err());
}

#[test]
fn rejects_changed_equality_topology_or_pattern_multiset() {
    let def = declaration();
    let unified = Q9.replace("?Z", "?Y");
    assert!(
        def.match_algebra(&aggregate(&unified, "COUNT(*)"))
            .is_none()
    );
    let duplicate = format!("{Q9} . ?X ub:advisor ?Y");
    assert!(
        def.match_algebra(&aggregate(&duplicate, "COUNT(*)"))
            .is_none()
    );
    assert!(
        def.match_algebra(&aggregate(
            &Q9.replace("ub:advisor", "ub:memberOf"),
            "COUNT(*)"
        ))
        .is_none()
    );
    assert!(
        def.match_algebra(&aggregate(Q9, "COUNT(DISTINCT ?Y)"))
            .is_none()
    );
}

#[test]
fn rejects_outer_modifiers_dataset_and_extra_algebra() {
    let def = declaration();
    for suffix in ["LIMIT 0", "OFFSET 1", "ORDER BY ?answer"] {
        let q = parsed(&format!(
            "{PREFIX} SELECT (COUNT(*) AS ?answer) WHERE {{ {Q9} }} {suffix}"
        ));
        assert!(def.match_algebra(&q).is_none(), "{suffix}");
    }
    let distinct = parsed(&format!(
        "{PREFIX} SELECT DISTINCT (COUNT(*) AS ?answer) WHERE {{ {Q9} }}"
    ));
    assert!(def.match_algebra(&distinct).is_none());
    let from = parsed(&format!(
        "{PREFIX} SELECT (COUNT(*) AS ?answer) FROM <urn:g> WHERE {{ {Q9} }}"
    ));
    assert!(def.match_algebra(&from).is_none());
    assert!(
        def.match_algebra(&aggregate(&format!("{Q9} FILTER(?X = ?Y)"), "COUNT(*)"))
            .is_none()
    );
}
