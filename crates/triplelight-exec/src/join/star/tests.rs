mod faults;

use super::*;
use crate::{
    MemoryBudget, Query, Views, path,
    storage::Dictionary,
    views::fixture::{MemSnap, iri},
};

const MODES: [Mode; 4] = [Mode::Direct, Mode::Gap, Mode::Alias, Mode::Share];

fn term(s: &str) -> triplelight_rdf::Term {
    iri(&format!("urn:{s}"))
}
fn graph(rows: &[(&str, &str, &str)]) -> MemSnap {
    MemSnap::new(
        &rows
            .iter()
            .map(|&(s, p, o)| (term(s), term(p), term(o)))
            .collect::<Vec<_>>(),
    )
}
fn id(snap: &MemSnap, key: &str) -> TermId {
    snap.lookup(&term(key)).unwrap().unwrap()
}

fn attempt(snap: &MemSnap, query: &str, mode: Mode, budget: &MemoryBudget) -> Option<IdSolutions> {
    let q = crate::sparql::parse_query(&format!("PREFIX : <urn:> {query}"), None).unwrap();
    let Query::Select { pattern, .. } = &q else {
        unreachable!()
    };
    let GraphPattern::Project { inner, variables } = pattern else {
        return None;
    };
    let opts = Options {
        raw_ids: true,
        memory_budget: Some(budget),
        ..Default::default()
    };
    let views = Views::new(None, snap as &dyn Snapshot, None, None, &[]).unwrap();
    let mut ctx = Ctx::for_query(
        snap,
        None,
        &views,
        Vec::new(),
        &q,
        &opts,
        Default::default(),
        path::CsrLimits::default(),
    );
    ctx.register_all(pattern);
    ctx.project_star(inner, variables, mode)
}

fn verify(snap: &MemSnap, query: &str, mut expected: Vec<Vec<TermId>>, width: usize) {
    expected.sort();
    for mode in MODES {
        let budget = MemoryBudget::new(1 << 25).with_accounting();
        let n = expected.len();
        let sol = attempt(snap, query, mode, &budget).unwrap_or_else(|| panic!("{query}"));
        assert_eq!((sol.rows, sol.vars.len()), (n, width));
        assert_eq!(sol.ids.len(), n * width);
        let mut bag = sol
            .ids
            .chunks_exact(width)
            .map(<[TermId]>::to_vec)
            .collect::<Vec<_>>();
        bag.sort();
        assert_eq!(bag, expected, "{query}");
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn grouping_retains_every_alias_and_pads_every_column_of_a_failing_arm() {
    // x and y read one physical list but their choices are independent.
    // b has two x values and no q values. Both y and z must stay unbound.
    let db = graph(&[
        ("a", "p", "c"),
        ("a", "p", "d"),
        ("b", "p", "c"),
        ("b", "p", "d"),
        ("a", "q", "e"),
        ("e", "r", "a"),
        ("f", "r", "a"),
        ("f", "r", "b"),
    ]);
    let [a, b, c, d, e, f] = ["a", "b", "c", "d", "e", "f"].map(|s| id(&db, s));
    let mut expected = Vec::new();
    for x in [c, d] {
        expected.push(vec![b, x, UNBOUND, UNBOUND, f]);
        for y in [c, d] {
            for v in [e, f] {
                expected.push(vec![a, x, y, e, v]);
            }
        }
    }
    let body = "{ ?k :p ?x OPTIONAL { ?k :p ?y . ?k :q ?z } OPTIONAL { ?v :r ?k } }";
    verify(&db, &format!("SELECT ?k ?x ?y ?z ?v {body}"), expected, 5);
    let mut centers = vec![vec![a]; 8];
    centers.extend([vec![b], vec![b]]);
    verify(&db, &format!("SELECT ?k {body}"), centers, 1);
    verify(
        &db,
        &format!("SELECT ?absent {body}"),
        vec![vec![UNBOUND]; 10],
        1,
    );
}

#[test]
fn mandatory_constants_select_roots_in_both_orders() {
    let db = graph(&[
        ("a", "p", "c"),
        ("b", "p", "c"),
        ("d", "q", "a"),
        ("d", "q", "b"),
        ("c", "t", "a"),
        ("a", "u", "d"),
        ("e", "t", "a"),
    ]);
    let [a, b, c, e] = ["a", "b", "c", "e"].map(|s| id(&db, s));
    verify(
        &db,
        "SELECT ?k ?x { ?k :p :c . :d :q ?k OPTIONAL { ?x :t ?k . ?k :u :d } }",
        vec![vec![a, c], vec![a, e], vec![b, UNBOUND]],
        2,
    );
    verify(
        &db,
        "SELECT ?k ?x { :d :q ?k OPTIONAL { ?x :t ?k . ?k :u :absent } }",
        vec![vec![a, UNBOUND], vec![b, UNBOUND]],
        2,
    );
    verify(
        &db,
        "SELECT ?k { ?k :p :absent OPTIONAL { ?k :u ?x } }",
        vec![],
        1,
    );
    verify(
        &db,
        "SELECT ?k ?x { ?k :p :c OPTIONAL { ?k :missing ?x } }",
        vec![vec![a, UNBOUND], vec![b, UNBOUND]],
        2,
    );
}

#[test]
fn all_subgraphs_preserve_aliases_within_and_across_groups() {
    // Two p, two q and one inverse r per root. Enumerate all 2^10
    // distinct graphs. Unused terms may also be absent from the dictionary.
    let body =
        "SELECT ?s ?u ?v ?w ?t { ?s :p ?u OPTIONAL { ?s :p ?v . ?s :q ?w } OPTIONAL { ?t :r ?s } }";
    for edges in 0u16..1024 {
        let mut triples = Vec::new();
        for (i, s) in ["a", "b"].into_iter().enumerate() {
            for (j, edge) in [
                (s, "p", "c"),
                (s, "p", "d"),
                (s, "q", "c"),
                (s, "q", "e"),
                ("f", "r", s),
            ]
            .into_iter()
            .enumerate()
            {
                if edges & (1 << (5 * i + j)) != 0 {
                    triples.push(edge);
                }
            }
        }
        let db = graph(&triples);
        let mut expected = Vec::new();
        for &(s, _, u) in triples.iter().filter(|e| e.1 == "p") {
            let t = if triples.contains(&("f", "r", s)) {
                id(&db, "f")
            } else {
                UNBOUND
            };
            let mut matched = false;
            for &(_, _, v) in triples.iter().filter(|e| e.0 == s && e.1 == "p") {
                for &(_, _, w) in triples.iter().filter(|e| e.0 == s && e.1 == "q") {
                    matched = true;
                    expected.push(vec![id(&db, s), id(&db, u), id(&db, v), id(&db, w), t]);
                }
            }
            if !matched {
                expected.push(vec![id(&db, s), id(&db, u), UNBOUND, UNBOUND, t]);
            }
        }
        verify(&db, body, expected, 5);
    }
}

#[test]
fn a_late_group_miss_erases_even_an_overflowing_partial_product() {
    let names = (0..64).map(|i| i.to_string()).collect::<Vec<_>>();
    let mut triples = vec![("s", "root", "k")];
    triples.extend(names.iter().map(|v| ("s", "p", v.as_str())));
    let db = graph(&triples);
    let roles = (0..14)
        .map(|i| format!("?s :p ?v{i} . "))
        .collect::<String>();
    let query =
        |last: &str| format!("SELECT ?s ?v0 {{ ?s :root :k OPTIONAL {{ {roles} {last} }} }}");
    verify(
        &db,
        &query("?s :missing ?last"),
        vec![vec![id(&db, "s"), UNBOUND]],
        2,
    );
    for m in MODES {
        let budget = MemoryBudget::new(1 << 20);
        let failure = crate::catching_query_failure(|| {
            let _ = attempt(&db, &query(""), m, &budget);
            Ok(())
        })
        .unwrap_err();
        assert_eq!(failure.kind, crate::QueryErrorKind::ResourceLimit);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn shared_readers_and_the_exact_final_vector_are_charged_together() {
    let db = graph(&[("a", "p", "c"), ("a", "p", "d"), ("a", "q", "e")]);
    let q = "SELECT ?k ?x ?y { ?k :p ?x OPTIONAL { ?k :p ?y . ?k :q ?z } }";
    let mut peaks = Vec::new();
    for m in MODES {
        let complete = |budget: &MemoryBudget| {
            let result = attempt(&db, q, m, budget);
            assert!(matches!(result, Some(ref sol) if sol.rows == 4));
            assert_eq!(budget.used(), 0);
            budget.report().unwrap().peak_reserved_bytes
        };
        let peak = complete(&MemoryBudget::new(1 << 20).with_accounting());
        assert_eq!(peak, complete(&MemoryBudget::new(peak).with_accounting()));
        let longer = q.replace("?y", "?long_leaf");
        let names = MemoryBudget::new(1 << 20).with_accounting();
        let result = attempt(&db, &longer, m, &names);
        assert!(matches!(result, Some(ref sol) if sol.rows == 4));
        assert_eq!(names.used(), 0);
        assert_eq!(
            names.report().unwrap().peak_reserved_bytes,
            peak + ("long_leaf".len() - "y".len()) as u64
        );
        let tight = MemoryBudget::new(peak - 1).with_accounting();
        let failure = crate::catching_query_failure(|| {
            let _ = attempt(&db, q, m, &tight);
            Ok(())
        })
        .unwrap_err();
        assert_eq!(failure.kind, crate::QueryErrorKind::ResourceLimit);
        assert_eq!(tight.used(), 0);
        assert_eq!(
            peak - tight.report().unwrap().peak_reserved_bytes,
            (4 * 3 * size_of::<TermId>()) as u64
        );
        peaks.push(peak);
    }
    assert_eq!(peaks[0], peaks[1]);
    assert_eq!(peaks[2], peaks[3]);
    assert!(peaks[2] < peaks[0]);
}
