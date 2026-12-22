use super::*;
use crate::views::fixture::{MemSnap, iri};
use crate::{ChainReport, MemoryBudget, QueryResult, query_with};
use triplelight_rdf::{Literal, NamedNode};

mod admission;
mod limits;
mod native;

const MODES: [ChainMode; 10] = [
    ChainMode::Replay,
    ChainMode::Weighted,
    ChainMode::Masked,
    ChainMode::Layered,
    ChainMode::ClosedFifo,
    ChainMode::ClosedLayered,
    ChainMode::PaidFifo,
    ChainMode::PaidHeads,
    ChainMode::PaidReturns,
    ChainMode::PaidPivots,
];
const THREE: &str = "SELECT * WHERE { ?x :p*/:p*/:p* :a }";

fn node(name: &str) -> Term {
    iri(&format!("urn:{name}"))
}

fn fixture(items: &[(&str, &str, &str)]) -> MemSnap {
    MemSnap::new(
        &items
            .iter()
            .map(|&(a, b, c)| (node(a), node(b), node(c)))
            .collect::<Vec<_>>(),
    )
}

fn query(text: &str) -> String {
    format!("PREFIX : <urn:> {text}")
}

fn bag(
    graph: &MemSnap,
    text: &str,
    budget: Option<&MemoryBudget>,
    raw_ids: bool,
) -> (Vec<String>, Vec<Vec<String>>) {
    let result = query_with(
        graph,
        &query(text),
        &Options {
            raw_ids,
            memory_budget: budget,
            ..Default::default()
        },
    )
    .unwrap();
    let result = match result {
        QueryResult::Ids(ids) if raw_ids => ids.decode(graph),
        r @ QueryResult::Solutions { .. } if !raw_ids => r,
        _ => panic!("unexpected SELECT interface"),
    };
    let QueryResult::Solutions { vars, rows } = result else {
        unreachable!()
    };
    let mut rows = rows
        .into_iter()
        .map(|r| {
            r.into_iter()
                .map(|t| t.map_or_else(String::new, |t| t.to_string()))
                .collect::<Vec<_>>()
        })
        .collect::<Vec<_>>();
    rows.sort();
    (
        vars.into_iter().map(|v| v.as_str().to_owned()).collect(),
        rows,
    )
}

fn budget(policy: ChainMode) -> MemoryBudget {
    MemoryBudget::new(1 << 22)
        .with_accounting()
        .with_anchored_chain(policy, 1 << 23, 1 << 19)
}

fn counters(limit: &MemoryBudget) -> ChainReport {
    assert_eq!(limit.used(), 0);
    assert_eq!(limit.report().unwrap().reserved_bytes, 0);
    let r = limit.anchored_chain_report().expect("admitted");
    assert_eq!(
        r.work,
        r.lookups
            + r.seeds
            + r.seeks
            + r.probes
            + r.initialization
            + r.arrivals
            + r.reductions
            + r.transfers
            + r.rows
            + r.seed_tests
            + r.alias_work
            + r.raw_choices
            + r.closed_choices
            + r.price_work
    );
    r
}

fn differential(graph: &MemSnap, text: &str) -> (Vec<Vec<String>>, [ChainReport; 10]) {
    let expected = bag(graph, text, None, false);
    let reports = MODES.map(|mode| {
        let first = budget(mode);
        assert_eq!(
            bag(graph, text, Some(&first), true),
            expected,
            "{mode:?} {text}"
        );
        let r = counters(&first);
        assert_eq!(r.outcome, ChainOutcome::Complete);
        assert_eq!(r.rows, expected.1.len() as u64);
        let second = budget(mode);
        assert_eq!(
            bag(graph, text, Some(&second), false),
            expected,
            "{mode:?} {text}"
        );
        assert_eq!(counters(&second), r);
        r
    });
    (expected.1, reports)
}

#[test]
fn all_three_node_graphs_against_independent_boolean_closure_and_bag_products() {
    let names = ["a", "b", "c"];
    for mask in 0..512 {
        let mut edge = [[false; 3]; 3];
        let mut triples = vec![];
        for (i, s) in names.iter().enumerate() {
            triples.push((*s, "node", *s)); // All three are active despite missing p.
            for (j, t) in names.iter().enumerate() {
                if mask & (1 << (3 * i + j)) != 0 {
                    triples.push((*s, "p", *t));
                    edge[i][j] = true;
                }
            }
            edge[i][i] = true;
        }
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    edge[i][j] |= edge[i][k] && edge[k][j];
                }
            }
        }
        let mut rows = Vec::new();
        for (i, s) in names.iter().enumerate() {
            for j in 0..3 {
                for k in 0..3 {
                    if edge[i][j] && edge[j][k] && edge[k][0] {
                        rows.push(vec![node(s).to_string()]);
                    }
                }
            }
        }
        let g = fixture(&triples);
        let expected = bag(&g, THREE, None, false);
        assert_eq!(expected.1, rows, "ordinary plan mask {mask}");
        for mode in MODES {
            let b = budget(mode);
            assert_eq!(bag(&g, THREE, Some(&b), true), expected, "{mask} {mode:?}");
            assert_eq!(counters(&b).outcome, ChainOutcome::Complete);
        }
    }
}

#[test]
fn choice_arms_add_and_hidden_paths_multiply() {
    let graph = fixture(&[
        ("a", "p", "b"),
        ("a", "p", "c"),
        ("b", "p", "a"),
        ("c", "p", "b"),
        ("b", "q", "d"),
        ("d", "q", "b"),
        ("c", "q", "e"),
        ("e", "q", "e"),
    ]);
    for text in [
        "SELECT * WHERE { ?x :q ?y . :a (:p/((:p)*|(:q)*)) ?x }",
        "SELECT ?y ?x WHERE { ?x :q ?y . :a (:p/(:p*|:q*)) ?x }",
        "SELECT ?x ?y WHERE { :a :p/:p* ?x . ?x :q ?y }",
        "SELECT * WHERE { :a (^:p)*/:q*/:p* ?x }",
        "SELECT * WHERE { :a ^(:p*)/:p*/^(:p*) ?x }",
        "SELECT * WHERE { ?x :q*/:p*/:p* :a }",
        "SELECT * WHERE { ?x :q/:p*/:p :a }",
    ] {
        differential(&graph, text);
    }
    let (rows, _) = differential(&graph, "SELECT * WHERE { :a :p/(:p*|:p*)/:q ?x }");
    assert_eq!(rows.len(), 8);
    let (_, [naive, weighted, masked, ..]) = differential(&graph, THREE);
    assert!(weighted.seeds < naive.seeds);
    assert!(masked.seeks < weighted.seeks);
    assert_eq!(weighted.reductions, masked.reductions);
}

#[test]
fn literal_identity_uses_exact_term_and_active_domain() {
    let integer = NamedNode::new_unchecked("http://www.w3.org/2001/XMLSchema#integer");
    let lexical = |s: &str| Term::Literal(Literal::new_typed_literal(s, integer.clone()));
    let graph = MemSnap::new(&[
        (node("a"), node("p"), lexical("01")),
        (node("b"), node("p"), lexical("1")),
        (
            node("c"),
            node("p"),
            Literal::new_language_tagged_literal("x", "fr")
                .unwrap()
                .into(),
        ),
    ]);
    for (text, source) in [
        ("\"01\"^^<http://www.w3.org/2001/XMLSchema#integer>", "a"),
        ("\"1\"^^<http://www.w3.org/2001/XMLSchema#integer>", "b"),
        ("\"x\"@FR", "c"),
    ] {
        let q = format!("SELECT ?x WHERE {{ ?x :missing*/:p/:missing* {text} }}");
        assert_eq!(
            differential(&graph, &q).0,
            vec![vec![node(source).to_string()]]
        );
    }
    for term in [":absent", ":p", "\"01\"", "\"x\"@de"] {
        let q = format!("SELECT ?x WHERE {{ ?x :missing*/:missing*/:missing* {term} }}");
        assert!(differential(&graph, &q).0.is_empty());
    }
    for term in [":a", ":missing"] {
        let q = format!("SELECT ?x WHERE {{ ?x :p*/:p*/:p* {term} }}");
        assert!(differential(&fixture(&[]), &q).0.is_empty());
    }
}
#[test]
fn thirty_two_parent_waves_restart_without_resetting_accumulated_weight() {
    let mut graph = vec![(node("hub"), node("q"), node("sink"))];
    for i in 0..65 {
        let owner = node(&format!("source{i}"));
        graph.push((node("a"), node("p"), owner.clone()));
        graph.push((owner, node("q"), node("hub")));
    }
    let g = MemSnap::new(&graph);
    let (rows, [_, weighted, masked, ..]) =
        differential(&g, "SELECT ?x { :a :p/(:q*|:q*)/:absent* ?x }");
    assert_eq!(rows.len(), 65 * 3 * 2);
    assert_eq!(rows.iter().filter(|r| r[0] == "<urn:sink>").count(), 65 * 2);
    assert_eq!(weighted.reductions, masked.reductions);
    assert!(masked.seeks < weighted.seeks);
}

#[test]
fn missing_left_anchor_and_stored_blank_do_not_alias_existential_connectors() {
    let blank = Term::BlankNode(triplelight_rdf::BlankNode::new_unchecked("slot"));
    let g = MemSnap::new(&[
        (node("a"), node("p"), blank.clone()),
        (blank.clone(), node("q"), node("c")),
    ]);
    for anchor in [":p", ":absent"] {
        let text = format!("SELECT ?x {{ {anchor} :p*/:p*/:p* ?x }}");
        assert!(differential(&g, &text).0.is_empty());
    }
    let (rows, _) = differential(
        &g,
        "SELECT ?x { :a :p _:slot . _:slot :q* _:last . _:last :absent* ?x }",
    );
    assert_eq!(
        rows,
        vec![vec![node("c").to_string()], vec![blank.to_string()]]
    );
}
