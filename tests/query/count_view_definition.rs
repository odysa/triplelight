use sha2::{Digest, Sha256};
use triplelight::sparql::count_view::CountViewDefinition;

#[test]
fn q9_declared_view_definition_hash_is_stable() {
    let declaration = "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#>
        SELECT ?X (COUNT(*) AS ?witness_count) WHERE {
          ?X rdf:type ub:UndergraduateStudent . ?Y rdf:type ub:FullProfessor .
          ?Z rdf:type ub:Course . ?X ub:advisor ?Y .
          ?Y ub:teacherOf ?Z . ?X ub:takesCourse ?Z
        } GROUP BY ?X";
    let definition = CountViewDefinition::parse(declaration).unwrap();
    let digest = Sha256::digest(definition.definition_bytes());
    let digest_hex: String = digest.iter().map(|byte| format!("{byte:02x}")).collect();
    assert_eq!(
        digest_hex,
        "b66cb5be869fa9b75561c3c17bd0d519917b818337b4def2918ae74b77580341"
    );
}
