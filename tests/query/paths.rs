//! Property paths: multiplicity of fixed-length paths, set semantics of `*` / `+` / `?`, zero-length matches,
//! cycles and self-loops, and every combination of bound and unbound endpoints.
use triplelight::exec::{query, QueryResult};
use triplelight::storage::MemorySnapshot;

const DATA: &str = r#"
<http://ex/a> <http://ex/p> <http://ex/b> .
<http://ex/b> <http://ex/p> <http://ex/c> .
<http://ex/c> <http://ex/p> <http://ex/a> .
<http://ex/a> <http://ex/q> <http://ex/b> .
<http://ex/d> <http://ex/p> <http://ex/d> .
<http://ex/a> <http://ex/r> <http://ex/x1> .
<http://ex/a> <http://ex/r> <http://ex/x2> .
<http://ex/x1> <http://ex/s> <http://ex/y> .
<http://ex/x2> <http://ex/s> <http://ex/y> .
<http://ex/e> <http://ex/p> <http://ex/f> .
"#;

fn rows(q: &str) -> Vec<String> {
    let q = format!("PREFIX : <http://ex/> {q}");
    match query(&MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap(), &q).unwrap() {
        QueryResult::Solutions { rows, .. } => {
            let mut v: Vec<String> = rows.into_iter().map(|r| r.into_iter()
                .map(|t| t.map(|t| t.to_string().replace("http://ex/", "")).unwrap_or("-".into()))
                .collect::<Vec<_>>().join(" ")).collect();
            v.sort();
            v
        }
        r => panic!("{r:?}"),
    }
}

fn ask(q: &str) -> bool {
    let q = format!("PREFIX : <http://ex/> {q}");
    match query(&MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap(), &q).unwrap() {
        QueryResult::Boolean(b) => b,
        r => panic!("{r:?}"),
    }
}

fn v(xs: &[&str]) -> Vec<String> { let mut v: Vec<String> = xs.iter().map(|s| s.to_string()).collect(); v.sort(); v }

#[test]
fn one_or_more_follows_cycles_without_repeating() {
    assert_eq!(rows("SELECT ?o WHERE { :a :p+ ?o }"), v(&["<a>", "<b>", "<c>"]));
    assert_eq!(rows("SELECT ?s WHERE { ?s :p+ :a }"), v(&["<a>", "<b>", "<c>"]));
    assert_eq!(rows("SELECT ?o WHERE { :d :p+ ?o }"), v(&["<d>"]));
    assert_eq!(rows("SELECT ?o WHERE { :e :p+ ?o }"), v(&["<f>"]));
}

#[test]
fn zero_or_more_includes_the_start_even_outside_the_graph() {
    assert_eq!(rows("SELECT ?o WHERE { :a :p* ?o }"), v(&["<a>", "<b>", "<c>"]));
    assert_eq!(rows("SELECT ?o WHERE { :d :p* ?o }"), v(&["<d>"]));
    assert_eq!(rows("SELECT ?o WHERE { :zzz :p* ?o }"), v(&["<zzz>"]));
    assert_eq!(rows("SELECT ?o WHERE { :y :p? ?o }"), v(&["<y>"]));
}

#[test]
fn absent_links_keep_only_the_identity_of_a_fixed_term() {
    for path in [":none*", "^(:none*)", "(^:none)*", "(:none|^:missing)*", ":none?"] {
        let expected = v(&["<outside>", "<outside>", "<outside>"]);
        for body in [format!("?s {path} :outside"), format!(":outside {path} ?s")] {
            assert_eq!(rows(&format!("SELECT ?s WHERE {{ {body} }}")), v(&["<outside>"]));
            // Two supplied copies and one unbound input each contribute the identity.
            let q = format!("SELECT ?s WHERE {{ VALUES ?s {{ :a :outside UNDEF :outside }} {body} }}");
            assert_eq!(rows(&q), expected, "{body}");
        }
        let q = format!("SELECT ?s WHERE {{ VALUES ?s {{ :outside }} ?s {path} ?t }}");
        assert!(rows(&q).is_empty(), "two variable endpoints require a graph node");
    }
    assert!(rows("SELECT ?s WHERE { ?s (:none|^:missing)+ :outside }").is_empty());
    assert_eq!(rows("SELECT ?s WHERE { ?s (:none*|:missing*) :outside }"), v(&["<outside>", "<outside>"]));
    // An unsupported step may itself admit an empty walk.
    assert_eq!(rows("SELECT ?s WHERE { ?s (:none?)+ :outside }"), v(&["<outside>"]));
}

#[test]
fn absent_links_filter_a_wide_producer_before_its_first_allocation() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, plan_trace, query_with};
    use triplelight::opt::Stats;
    let mut nt = String::new();
    for i in 0..4096 {
        writeln!(nt, "<urn:k{i}> <urn:member> <urn:yes> .").unwrap();
        for j in 0..2 { writeln!(nt, "<urn:k{i}> <urn:edge> <urn:v{j}> .").unwrap() }
    }
    let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        for (path, n) in [
            ("?s :missing* :k0", 2), (":k0 ^(:missing*) ?s", 2), ("?s (:missing|^:absent)* :k0", 2),
            ("?s :missing? :k0", 2), ("?s :missing+ :k0", 0), ("?s :missing* :outside", 0),
        ] {
            let q = format!("PREFIX : <urn:> SELECT ?o ?s WHERE {{ ?s :member :yes . ?s :edge ?o . {path} }}");
            let budget = MemoryBudget::new(32 << 10);
            let opts = Options { stats, memory_budget: Some(&budget), ..Default::default() };
            let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts));
            let QueryResult::Solutions { rows, .. } = result.unwrap() else { panic!("SELECT") };
            assert_eq!(budget.used(), 0);
            assert!(trace.join(" ").contains("access=path-membership"), "{path}: {trace:?}");
            assert_eq!(rows.len(), n, "{path}");
            assert!(rows.iter().all(|r| r[1].as_ref().unwrap().to_string() == "<urn:k0>"));
        }
    }
}

#[test]
fn fixed_length_paths_keep_duplicates() {
    // Two different intermediates (x1, x2) give two solutions.
    assert_eq!(rows("SELECT ?o WHERE { :a :r/:s ?o }"), v(&["<y>", "<y>"]));
    // Alternative is a union: a reaches b by both :p and :q.
    assert_eq!(rows("SELECT ?o WHERE { :a :p|:q ?o }"), v(&["<b>", "<b>"]));
    // ...but a closure over the same path is a set.
    assert_eq!(rows("SELECT ?o WHERE { :a (:r/:s)* ?o }"), v(&["<a>", "<y>"]));
    assert_eq!(rows("SELECT ?o WHERE { :a (:p|:q)+ ?o }"), v(&["<a>", "<b>", "<c>"]));
}

#[test]
fn alternatives_keep_duplicate_edges_when_a_suffix_selects_either_column() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, plan_trace, query_with};
    let mut data = String::new();
    for i in 0..384 {
        writeln!(data, "<urn:s{i}> <urn:p> <urn:t{i}> .").unwrap();
        writeln!(data, "<urn:t{i}> <urn:q> <urn:s{i}> .").unwrap();
        writeln!(data, "<urn:t{i}> <urn:broad> <urn:goal> .").unwrap();
    }
    for i in [1, 11, 23] {
        writeln!(data, "<urn:t{i}> <urn:tag> <urn:goal> .").unwrap();
        writeln!(data, "<urn:s{i}> <urn:tag> <urn:goal> .").unwrap();
    }
    // Include a repeated object with a later subject to require an
    // ordered merge from the object index, and a smaller arm to scan.
    data.push_str("<urn:s99> <urn:p> <urn:t1> .\n<urn:s23> <urn:small> <urn:t1> .\n");
    let graph = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let eval = |body: &str, bytes| {
        let q = format!("PREFIX : <urn:> SELECT ?s ?t WHERE {{ {body} }}");
        let budget = MemoryBudget::new(bytes);
        let opts = Options { memory_budget: Some(&budget), ..Default::default() };
        let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts));
        assert_eq!(budget.used(), 0);
        result.map(|r| {
            let QueryResult::Solutions { rows, .. } = r else { panic!("SELECT") };
            (rows, trace.iter().any(|s| s.contains("strategy=path-choice-join ")))
        })
    };
    let choice = "?s (:p|^:q|:absent|:p|:small) ?t";
    let union = "{ ?s :p ?t } UNION { ?t :q ?s } UNION { ?s :p ?t } UNION { ?s :small ?t }";
    let raw = eval(choice, 52000).unwrap().0;
    assert_eq!(raw.len(), 1155);
    assert_eq!(raw, eval(union, 1 << 20).unwrap().0);
    assert_eq!(eval(&format!("{choice} . ?t :broad+ :goal"), 4096).unwrap_err().kind,
               QueryErrorKind::ResourceLimit);
    for tail in ["?t :tag+ :goal", "?t :tag :goal", "?s :tag* :goal", ":goal (^:tag)+ ?s", "?s :missing* :absent"] {
        let (rows, used) = eval(&format!("{choice} . {tail}"), 4096).unwrap();
        assert!(used, "{tail}");
        let expected = eval(&format!("{{ {union} }} {tail}"), 1 << 20).unwrap().0;
        assert_eq!(rows, expected, "{tail}");
        let (rev, used) = eval(&format!("?t ^(:p|^:q|:absent|:p|:small) ?s . {tail}"), 4096).unwrap();
        assert!(used, "{tail}");
        assert_eq!(rev, expected, "{tail}");
    }
}

#[test]
fn inverse_and_negated_sets() {
    assert_eq!(rows("SELECT ?x WHERE { :a ^:p ?x }"), v(&["<c>"]));
    assert_eq!(rows("SELECT ?x WHERE { :y ^:s/^:r ?x }"), v(&["<a>", "<a>"]));
    assert_eq!(rows("SELECT ?o WHERE { :a !:p ?o }"), v(&["<b>", "<x1>", "<x2>"]));
    assert_eq!(rows("SELECT ?o WHERE { :a !(:p|^:p) ?o }"), v(&["<b>", "<x1>", "<x2>"]));
    assert_eq!(rows("SELECT ?s WHERE { ?s !(:p|:q|:r) :y }"), v(&["<x1>", "<x2>"]));
}

#[test]
fn unbound_endpoints() {
    // Same variable at both ends: only nodes on a cycle.
    assert_eq!(rows("SELECT ?x WHERE { ?x :p+ ?x }"), v(&["<a>", "<b>", "<c>", "<d>"]));
    // Zero-length pairs for all 9 subjects/objects, plus the 4 :p edges that are not self-loops.
    assert_eq!(rows("SELECT ?s ?o WHERE { ?s :p? ?o }").len(), 13);
    assert_eq!(rows("SELECT ?s ?o WHERE { ?s :r/:s ?o }"), v(&["<a> <y>", "<a> <y>"]));
    assert_eq!(rows("SELECT ?s ?o WHERE { ?s :p+ ?o }").len(), 3 * 3 + 1 + 1);
}

#[test]
fn diagonal_closures_preserve_graph_domain_and_first_occurrence_order() {
    use triplelight::exec::plan_trace;
    let data = format!("{DATA}<http://ex/aa> <http://ex/p> <http://ex/d> .\n");
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let run = |body: &str, slice: &str| {
        let q = format!("PREFIX : <http://ex/> SELECT ?x WHERE {{ {body} }} {slice}");
        let (answer, trace) = plan_trace::capture(|| query(&snap, &q).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
        (rows, trace.join("\n"))
    };
    for (p, strategy) in [
        (":p+", "path-cycles"), ("(^:p)+", "path-cycles"), ("^(:p+)", "path-cycles"),
        (":missing+", "path-cycles"), (":p*", "path-identity"), (":missing?", "path-identity"),
        ("(:r|:s)*", "path-identity"), ("(:p|:q)+", ""),
    ] {
        let (expected, _) = run(&format!("?x {p} ?y FILTER(sameTerm(?x, ?y))"), "");
        let body = format!("?x {p} ?x");
        let (answer, trace) = run(&body, "");
        assert_eq!(answer, expected, "{p}");
        if !strategy.is_empty() { assert!(trace.contains(strategy), "{p}: {trace}") }
        else { assert!(!trace.contains("path-cycles"), "{p}: {trace}") }
        assert_eq!(run(&body, "OFFSET 1 LIMIT 3").0, expected.iter().skip(1).take(3).cloned().collect::<Vec<_>>());
        // A mixed input also contains a bound absent ID, which must
        // not introduce an identity outside the active graph.
        assert_eq!(run(&format!("VALUES ?x {{ UNDEF :gone UNDEF }} {body}"), "").0,
                   expected.iter().chain(&expected).cloned().collect::<Vec<_>>());
    }
}

#[test]
fn cycle_membership_keeps_a_linear_working_set() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let mut data = String::new();
    for i in 0..256 {
        writeln!(data, "<urn:n{i}> <urn:ring> <urn:n{}> .", (i + 1) % 256).unwrap();
        writeln!(data, "<urn:n{i}> <urn:chain> <urn:n{}> .", i + 1).unwrap();
        if i < 128 { writeln!(data, "<urn:n{i}> <urn:loop> <urn:n{i}> .").unwrap() }
    }
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let run = |body: &str, bytes| {
        let budget = MemoryBudget::new(bytes);
        let q = format!("SELECT ?x WHERE {{ {body} }}");
        let result = query_with(&snap, &q, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result.map(|r| { let QueryResult::Solutions { rows, .. } = r else { panic!("SELECT") }; rows.len() })
    };
    assert_eq!(run("?x <urn:ring>+ ?x", 32768).unwrap(), 256);
    assert_eq!(run("?x (^<urn:ring>)+ ?x", 32768).unwrap(), 256);
    assert_eq!(run("?x <urn:ring>* ?x", 32768).unwrap(), 257);
    assert_eq!(run("?x <urn:chain>+ ?x", 32768).unwrap(), 0);
    assert_eq!(run("?x <urn:ring>+ ?y", 32768).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(run("?x <urn:ring>+ ?x", 1024).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    // Too little for the worst-case SCC stacks, enough for the
    // ordinary evaluation of this predicate of isolated self-loops.
    assert_eq!(run("?x <urn:loop>+ ?x", 7424).unwrap(), 128);
}

#[test]
fn bound_endpoints_and_joins() {
    assert!(ask("ASK { :a :p+ :a }"));
    assert!(!ask("ASK { :e :p* :a }"));
    assert!(ask("ASK { :zzz :p* :zzz }"));
    assert_eq!(rows("SELECT * WHERE { :a :p+ :c }"), v(&[""]));
    // A path joined with an ordinary pattern, endpoints bound from the left.
    assert_eq!(rows("SELECT ?x ?o WHERE { ?x :q ?m . ?m :p+ ?o }"), v(&["<a> <a>", "<a> <b>", "<a> <c>"]));
}

#[test]
fn fixed_endpoint_frontier_preserves_discovery_order_and_unbound_columns() {
    let snap = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let run = |select: &str, body: &str| {
        let q = format!("PREFIX : <http://ex/> SELECT {select} WHERE {{ {body} }}");
        let QueryResult::Solutions { rows, .. } = query(&snap, &q).unwrap() else { panic!("SELECT") };
        rows
    };
    for p in [":p+", ":p?", "(:r|:p|:r)+", "(^:p|:q|:r)*", "(:missing|:p)+", "^((:r|:p)?)"] {
        for reverse in [false, true] {
            let fixed = if reverse { format!("?x {p} :a") } else { format!(":a {p} ?x") };
            let pair = format!("VALUES ?root {{ :a }} {}", fixed.replace(":a", "?root"));
            for select in ["?x", "?x ?unbound"] {
                assert_eq!(run(select, &fixed), run(select, &pair), "{p} {reverse}");
            }
        }
    }
    assert_eq!(run("?x", ":outside (:r|:p)* ?x").len(), 1);
    assert!(run("?x", ":outside (:r|:p)+ ?x").is_empty());
}

fn sorted_sinks() -> MemorySnapshot {
    use std::fmt::Write;
    let mut data = String::new();
    for i in 0..512 { writeln!(data, "<urn:start> <urn:p> <urn:n{i}> .").unwrap(); }
    MemorySnapshot::from_ntriples(data.as_bytes()).unwrap()
}

#[test]
fn a_sorted_first_level_needs_no_hash_table_or_pair_list() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let snap = sorted_sinks();
    // 512 rows and one ID per queue entry fit. Adding the pair list
    // or a second copy of the first adjacency would cross the budget.
    let q = "SELECT DISTINCT ?x WHERE { <urn:start> <urn:p>+ ?x }";
    let run = |bytes| {
        let budget = MemoryBudget::new(bytes);
        let result = query_with(&snap, q, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result
    };
    let QueryResult::Solutions { rows, .. } = run(22000).unwrap() else { panic!("SELECT") };
    assert_eq!(rows.len(), 512);
    assert_eq!(run(1024).unwrap_err().kind, QueryErrorKind::ResourceLimit);
}

#[test]
fn one_projected_path_returns_its_ids_without_materializing_rows() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let graph = sorted_sinks();
    let run = |select: &str, body: &str, bytes| {
        let budget = MemoryBudget::new(bytes);
        let opts = Options { memory_budget: Some(&budget), raw_ids: true, ..Default::default() };
        let text = format!("PREFIX : <urn:> SELECT {select} WHERE {{ {body} }}");
        let result = query_with(&graph, &text, &opts);
        assert_eq!(budget.used(), 0);
        result.map(|r| match r { QueryResult::Ids(ids) => ids, _ => panic!("raw SELECT") })
    };
    let body = ":start :p+ ?x";
    let direct = run("?x", body, 4096).unwrap();
    assert_eq!(direct.len(), 512);
    assert_eq!(direct.ids.len(), 512);
    assert!(direct.scratch.is_empty());
    assert_eq!(run("*", "?x (^:p)+ :start", 4096).unwrap().ids, direct.ids);
    assert_eq!(run("?x", body, 4095).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(run("?x ?other", body, 4096).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(run("(?x AS ?v)", body, 1 << 20).unwrap().ids, direct.ids);
    let missing = run("?other", body, 1 << 20).unwrap();
    assert_eq!(missing.ids, vec![triplelight::exec::UNBOUND; 512]);

    let unknown = run("?x", ":outside (:p|^:p)* ?x", 4096).unwrap();
    assert_eq!(unknown.len(), 1);
    assert_eq!(unknown.scratch[&unknown.ids[0]].to_string(), "<urn:outside>");
    let QueryResult::Solutions { rows, .. } = unknown.decode(&graph) else { panic!("decoded SELECT") };
    assert_eq!(rows[0][0].as_ref().unwrap().to_string(), "<urn:outside>");
}

#[test]
fn endpoints_bound_by_earlier_patterns_must_be_graph_nodes() {
    // W3C values_and_path: the path is evaluated on its own, so its zero-length matches are graph nodes only.
    assert_eq!(rows("SELECT * WHERE { VALUES ?v { 1 } ?v :p? ?v }"), Vec::<String>::new());
    assert_eq!(rows("SELECT ?v WHERE { VALUES ?v { :a } ?v :p? ?v }"), v(&["<a>"]));
    // Sequences of alternatives are split by the parser on a blank node (W3C pp31).
    assert_eq!(rows("SELECT ?t WHERE { :a (:p|:q)/(:p|:q) ?t }"), v(&["<c>", "<c>"]));
}

#[test]
fn anchored_membership_filters_stably_in_both_directions() {
    use triplelight::exec::{query_with, MemoryBudget, Options, QueryErrorKind};
    let snap = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let values = "VALUES (?tag ?x) { (:u :a) (:v :d) (:w :b) (:w :b) (:x :e) (:y :c) (:z :gone) }";
    let run = |text: &str| {
        let q = format!("PREFIX : <http://ex/> SELECT ?tag ?x WHERE {{ {values} {text} }}");
        match query(&snap, &q).unwrap() {
            QueryResult::Solutions { rows, .. } => rows,
            _ => panic!("SELECT"),
        }
    };
    for (test, target) in [
        ("?x :p* :a", ":a"), ("?x :p+ :a", ":a"), (":a :p+ ?x", ":a"),
        (":a ^(:p+) ?x", ":a"), ("?x (^:p)* :a", ":a"), (":e :p+ ?x", ":e"),
        ("?x :p+ :f", ":f"), ("?x :p* :d", ":d"),
        ("?x (:p|:r)+ :x1", ":x1"), ("?x (:p|:q|^:q|:missing)* :a", ":a"),
        (":x1 ^((:r|:p)+) ?x", ":x1"), ("?x (:p|^:r|:p)+ :b", ":b"),
        // The union is outside the repetition. Both matches must survive.
        ("?x (:p+|:q+) :b", ":b"),
    ] {
        // Two variable endpoints exercise the previous per-pair traversal.
        // Each target appears in the data, including the sink.
        let pair = test.replace(target, "?target");
        let reference = run(&format!("VALUES ?target {{ {target} }} {pair}"));
        assert_eq!(run(test), reference, "{test}");
    }
    let matched = run("?x :p+ :a");
    assert_eq!(matched.len(), 4);
    assert_eq!(matched[1], matched[2]);
    let sliced = format!("PREFIX : <http://ex/> SELECT ?tag ?x WHERE {{ {values} ?x :p+ :a }} OFFSET 1 LIMIT 2");
    let QueryResult::Solutions { rows: page, .. } = query(&snap, &sliced).unwrap() else { panic!("SELECT") };
    assert_eq!(page, matched[1..3]);
    assert_eq!(run("?x :p* :gone").len(), 1);
    assert!(run("?x :p+ :gone").is_empty());
    // One unbound candidate must enumerate rather than test membership.
    assert_eq!(rows("SELECT ?x WHERE { VALUES ?x { :b UNDEF } ?x :p* :a }"), v(&["<a>", "<b>", "<b>", "<c>"]));

    let memory = MemoryBudget::new(640);
    let opts = Options { memory_budget: Some(&memory), ..Default::default() };
    assert_eq!(query_with(&snap, &sliced, &opts).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(memory.used(), 0);
    let enough = MemoryBudget::new(8192);
    let opts = Options { memory_budget: Some(&enough), ..Default::default() };
    let QueryResult::Solutions { rows: page, .. } = query_with(&snap, &sliced, &opts).unwrap() else { panic!("SELECT") };
    assert_eq!(page, matched[1..3]);
    assert_eq!(enough.used(), 0);
}

fn path_producers() -> MemorySnapshot {
    let mut nt = String::new();
    for i in 0..32 {
        nt.push_str(&format!("<urn:i{i}> <urn:entry> <urn:tag> .\n"));
        for j in 0..8 {
            let x = format!("<urn:x{i}_{j}>");
            nt.push_str(&format!("<urn:i{i}> <urn:edge> {x} .\n{x} <urn:inverse> <urn:i{i}> .\n"));
            nt.push_str(&format!("{x} <urn:cohort> <urn:yes> .\n{x} <urn:all> <urn:goal> .\n"));
            if i % 16 == 0 && j < 2 {
                nt.push_str(&format!("{x} <urn:loop> {x} .\n{x} <urn:via> <urn:middle> .\n"));
            }
        }
    }
    nt.push_str("<urn:middle> <urn:via> <urn:goal> .\n");
    MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap()
}

#[test]
fn membership_producers_match_unfused_order_and_multiplicity() {
    let graph = path_producers();
    let run = |projection: &str, body: &str, slice: &str| {
        let q = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }} {slice}");
        let QueryResult::Solutions { rows, .. } = query(&graph, &q).unwrap() else { panic!("SELECT") };
        rows
    };
    for (projection, producer, test, count) in [
        ("?i ?x", "?i :entry :tag . ?i :edge ?x", "?x :via+ :goal", 4),
        ("?i ?x", "?i :entry :tag . ?x :inverse ?i", ":goal ^(:via*) ?x", 4),
        ("?i ?x", "?i :entry :tag . ?x :cohort :yes", "?x :via+ :goal", 128),
        ("?i ?j ?x", "?i :entry :tag . ?j :edge ?x", ":goal (^:via)+ ?x", 128),
        ("?i ?j ?x", "?i :entry :tag . ?x :inverse ?j", "?x :via* :missing", 0),
        ("?i ?j ?x", "?i :entry :tag . ?x :inverse ?j", "?x :via+ :goal", 128),
        ("?i ?x", "?x :loop ?x . ?i :entry :tag", "?x :via* :goal", 128),
        ("?i ?x", "?i :entry :tag . ?x :cohort :yes . ?i :edge ?x", "?x :via+ :goal", 4),
        ("?i ?x", "?i :entry :tag . ?i ?pred ?x", "?x :via+ :goal", 4),
    ] {
        // BIND between the producer and closure keeps the same mappings
        // but prevents the BGP + Path optimization.
        let fused = format!("{producer} . {test}");
        let reference = format!("{producer} . BIND (1 AS ?guard) {test}");
        let rows = run(projection, &fused, "");
        assert_eq!(rows.len(), count, "{fused}");
        assert_eq!(rows, run(projection, &reference, ""), "{fused}");
        assert_eq!(run(projection, &fused, "OFFSET 1 LIMIT 2"),
                   run(projection, &reference, "OFFSET 1 LIMIT 2"), "{fused}");
    }
    let hidden = run("?i", "?i :entry :tag . ?i :edge/:via+ :goal", "");
    assert_eq!(hidden.len(), 4);
    assert_eq!(hidden[0], hidden[1]);
    assert_eq!(hidden[2], hidden[3]);
}

#[test]
fn membership_selection_precedes_a_disconnected_product_under_budget() {
    use triplelight::exec::{query_with, MemoryBudget, Options, QueryErrorKind};
    let graph = path_producers();
    let budget = MemoryBudget::new(32 * 1024);
    let opts = Options { memory_budget: Some(&budget), ..Default::default() };
    let run = |p: &str| {
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{ ?i :entry :tag . ?j :edge ?x . ?x {p}+ :goal }}");
        query_with(&graph, &q, &opts)
    };
    // The unfiltered 32 × 256 product needs at least 192 KiB of flat
    // IDs. Only four distinct candidates can reach the target via :via.
    for link in [":via", "(:via|:loop|^:inverse)"] {
        let QueryResult::Solutions { rows, .. } = run(link).unwrap() else { panic!("SELECT") };
        assert_eq!(rows.len(), 128);
        assert_eq!(budget.used(), 0);
        assert_eq!(run(":all").unwrap_err().kind, QueryErrorKind::ResourceLimit);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn anchored_membership_uses_only_the_active_snapshot() {
    use triplelight::exec::query_dataset_with;
    use triplelight::model::{Change, DatasetChange, GraphTarget};
    use triplelight::store::Overlay;
    use triplelight_rdf::{NamedNode, Triple};
    let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
    let edge = |s: &str, o: &str| Triple::new(iri(s), iri("p"), iri(o));
    let base = MemorySnapshot::from_triples([edge("a","b"), edge("b","c"), edge("c","goal")]);
    let old = Overlay::from_base(std::sync::Arc::new(base));
    let edited = old.with_dataset_changes(&[
        DatasetChange::Quad(GraphTarget::Default, Change::Delete, edge("b","c")),
        DatasetChange::Quad(GraphTarget::Default, Change::Insert, edge("new","goal")),
        DatasetChange::Quad(GraphTarget::Named(iri("left")), Change::Insert, edge("a","b")),
        DatasetChange::Quad(GraphTarget::Named(iri("right")), Change::Insert, edge("b","goal")),
    ]).unwrap().0;
    let evaluate = |ds: &Overlay, from: &str, select: &str, body: &str| {
        let q = format!("PREFIX : <urn:> SELECT ?x {from} WHERE {{ {select} {{ {body} }} }}");
        let QueryResult::Solutions { rows, .. } = query_dataset_with(ds, ds, &q, &Default::default()).unwrap() else { panic!("SELECT") };
        rows.into_iter().map(|r| r[0].as_ref().unwrap().to_string()).collect::<Vec<_>>()
    };
    let forward = ":a :p+ ?x";
    assert_eq!(evaluate(&old, "", "", forward), ["<urn:b>", "<urn:c>", "<urn:goal>"]);
    assert_eq!(evaluate(&edited, "", "", forward), ["<urn:b>"]);
    assert_eq!(evaluate(&edited, "FROM :left FROM :right", "", forward), ["<urn:b>", "<urn:goal>"]);
    assert!(evaluate(&edited, "FROM NAMED :left", "", forward).is_empty());
    let values = "VALUES ?x { :a :b :c :new :a } ?x :p+ :goal";
    assert_eq!(evaluate(&edited, "", "", values), ["<urn:c>", "<urn:new>"]);
    assert_eq!(evaluate(&edited, "", "GRAPH ?g", values), ["<urn:b>"]);
    assert_eq!(evaluate(&edited, "FROM :left FROM :right", "", values), ["<urn:a>", "<urn:b>", "<urn:a>"]);
    assert_eq!(evaluate(&old, "", "", values), ["<urn:a>", "<urn:b>", "<urn:c>", "<urn:a>"]);

    // A repeated producer must still bind its key just once. Crossing
    // the two named graphs is possible only in the merged default graph.
    let producer = "?x :p ?y . ?x :p ?y . ?y :p+ :goal";
    assert!(evaluate(&edited, "", "", producer).is_empty());
    assert!(evaluate(&edited, "", "GRAPH ?g", producer).is_empty());
    assert_eq!(evaluate(&edited, "FROM :left FROM :right", "", producer), ["<urn:a>"]);
    let mut old_rows = evaluate(&old, "", "", producer);
    old_rows.sort();
    assert_eq!(old_rows, ["<urn:a>", "<urn:b>"]);

    let closed = edited.with_dataset_changes(&[
        DatasetChange::Quad(GraphTarget::Default, Change::Insert, edge("goal","new")),
        DatasetChange::Quad(GraphTarget::Named(iri("right")), Change::Insert, edge("goal","a")),
    ]).unwrap().0;
    let diagonal = "?x :p+ ?x";
    assert!(evaluate(&edited, "", "", diagonal).is_empty());
    assert!(evaluate(&closed, "", "GRAPH ?g", diagonal).is_empty());
    let mut default = evaluate(&closed, "", "", diagonal);
    let mut merged = evaluate(&closed, "FROM :left FROM :right", "", diagonal);
    default.sort();
    merged.sort();
    assert_eq!(default, ["<urn:goal>", "<urn:new>"]);
    assert_eq!(merged, ["<urn:a>", "<urn:b>", "<urn:goal>"]);
}

#[test]
fn a_failed_or_cancelled_membership_probe_is_not_a_negative_answer() {
    use std::sync::atomic::{AtomicUsize, Ordering};
    use triplelight::exec::{query_with, Interrupt, MemoryBudget, Options, QueryErrorKind};
    use triplelight::model::{Perm, TermId, TripleBatch};
    use triplelight::storage::{Dictionary, Snapshot, StorageError};
    use triplelight_rdf::{Term, TermRef};

    struct Meter {
        graph: MemorySnapshot,
        interrupt: Option<Interrupt>,
        seeks: AtomicUsize,
    }
    impl Dictionary for Meter {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> { self.graph.lookup(term) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.graph.resolve(id) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.graph.with_term(id, f) }
    }
    impl Snapshot for Meter {
        fn scan<'a>(&'a self, p: Perm, k: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            self.graph.scan(p, k)
        }
        fn count(&self, p: Perm, k: &[TermId]) -> Result<u64, StorageError> { self.graph.count(p, k) }
        fn seek(&self, p: Perm, k: &[TermId], from: TermId) -> Result<Option<TermId>, StorageError> {
            if self.seeks.fetch_add(1, Ordering::Relaxed) == 1 {
                if let Some(stop) = &self.interrupt { stop.cancel() }
                else { return Err(StorageError::other("probe failed")) }
            }
            self.graph.seek(p, k, from)
        }
    }
    let source = "PREFIX : <urn:> SELECT * WHERE { ?i :edge ?x . ?i :peer ?y . ?x :via* ?m . ?m :finish+ :goal }";
    let product = "PREFIX : <urn:> SELECT * WHERE { ?a :entry :tag . ?j :edge ?x . ?x :via* :x0 }";
    let star = "PREFIX : <urn:> SELECT * WHERE { ?i :edge ?x . ?i :leaf ?y . ?x :via* :x0 }";
    let pair = "PREFIX : <urn:> SELECT ?x ?i WHERE { ?i :edge ?x . ?x :via* :x0 }";
    let hidden = "PREFIX : <urn:> SELECT * WHERE { ?i :edge/:via* :x0 }";
    let mixed = "PREFIX : <urn:> SELECT * WHERE { ?i :edge ?x . ?i :leaf ?y . ?j :peer ?z . ?x :via* :x0 }";
    let spokes = "PREFIX : <urn:> SELECT * WHERE { ?i :edge ?x . ?i :leaf ?y . ?i :peer ?z . ?x :via* :x0 }";
    for q in [
        product, star, pair, hidden, spokes, mixed, source,
        "PREFIX : <http://ex/> SELECT ?x WHERE { VALUES ?x { :c :d :b } ?x :p+ :a }",
        "PREFIX : <http://ex/> SELECT ?x WHERE { VALUES ?x { :c :d :b } ?x (:p|^:q)+ :a }",
        "PREFIX : <http://ex/> SELECT ?x WHERE { ?x :p ?y . ?x :p ?y . ?y :p+ :a }",
        "PREFIX : <http://ex/> SELECT ?x WHERE { ?x :p+ ?x }",
        "PREFIX : <http://ex/> SELECT ?x WHERE { :a (:r|:p)+ ?x }",
    ] {
        for expected in [QueryErrorKind::Storage, QueryErrorKind::Cancelled] {
            let snap = Meter {
                graph: if q == product { path_product_graph() } else if [star, pair, hidden, spokes, mixed, source].contains(&q) { path_star_graph() }
                    else { MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap() },
                interrupt: (expected == QueryErrorKind::Cancelled).then(Interrupt::default),
                seeks: 0.into(),
            };
            let memory = MemoryBudget::new(8192);
            let opts = Options { interrupt: snap.interrupt.as_ref(), memory_budget: Some(&memory), ..Default::default() };
            assert_eq!(query_with(&snap, q, &opts).unwrap_err().kind, expected);
            assert!(snap.seeks.load(Ordering::Relaxed) >= 2);
            assert_eq!(memory.used(), 0);
        }
    }
}

/// `Options::csr_paths` on and off give the same rows in the same order (the CSR keeps the seek BFS's discovery
/// order and the all-pairs start order, see `path/mod.rs`), on random graphs with cycles, self-loops, two predicates and
/// nodes that occur only as objects.
#[test]
fn csr_paths_match_seeks_row_for_row() {
    use triplelight::exec::{query_with, Options};
    let ordered = |snap: &MemorySnapshot, q: &str, csr_paths: bool| -> Vec<String> {
        let q = format!("PREFIX : <http://ex/> {q}");
        match query_with(snap, &q, &Options { csr_paths, ..Default::default() }).unwrap() {
            QueryResult::Solutions { rows, .. } => rows.into_iter().map(|r| r.into_iter()
                .map(|t| t.map(|t| t.to_string()).unwrap_or("-".into())).collect::<Vec<_>>().join(" ")).collect(),
            QueryResult::Boolean(b) => vec![b.to_string()],
            r => panic!("{r:?}"),
        }
    };
    let queries = [
        "SELECT * WHERE { ?x :p+ ?y }",
        "SELECT * WHERE { ?x :p* ?y }",
        "SELECT * WHERE { ?x ^:p+ ?y }",
        "SELECT * WHERE { ?x (^:p)* ?y }",
        "SELECT * WHERE { ?x ^(:p+) ?y }",
        "SELECT * WHERE { ?x :p+ ?x }",
        "SELECT * WHERE { ?x :q* ?y }",
        "SELECT * WHERE { :n3 :p+ ?y }",
        "SELECT * WHERE { :n3 :p* ?y }",
        "SELECT * WHERE { ?x :p+ :n3 }",
        "SELECT * WHERE { ?x :p* :n3 }",
        "SELECT * WHERE { :n3 ^:p+ ?y }",
        "SELECT * WHERE { :n3 :p+ :n4 }",
        "SELECT * WHERE { :zzz :p* ?y }",
        "SELECT * WHERE { ?x :p* :zzz }",
        "SELECT * WHERE { :sink1 :p* ?y }",
        "ASK { :zzz :p* :zzz }",
        // Many bound closures: seeks first, then the CSR once they add up to a share of :p's edges.
        "SELECT * WHERE { ?x :q ?m . ?m :p+ ?y }",
        "SELECT * WHERE { ?x :q ?m . ?y ^:p* ?m }",
        "SELECT * WHERE { ?x :p+ ?m . ?m :p+ ?y }",
    ];
    for seed in [0x2545_f491_4f6c_dd1du64, 0x9e37_79b9_7f4a_7c15, 42] {
        let mut rng = seed;
        let mut next = |m: u64| { rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17; rng % m };
        let mut nt = String::new();
        let mut edge = |s: String, p: &str, o: String| nt.push_str(&format!("<http://ex/{s}> <http://ex/{p}> <http://ex/{o}> .\n"));
        for _ in 0..120 { let (s, o) = (next(40), next(40)); edge(format!("n{s}"), if next(3) == 0 { "q" } else { "p" }, format!("n{o}")) }
        for x in 0..5 { edge(format!("n{x}"), "p", format!("n{x}")) }
        for x in 0..6 { let s = next(40); edge(format!("n{s}"), "p", format!("sink{x}")) }
        let snap = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
        for q in queries {
            assert_eq!(ordered(&snap, q, true), ordered(&snap, q, false), "{q} (seed {seed:#x})");
        }
    }
}

#[test]
fn a_constant_anchors_zero_length_paths_even_after_a_join() {
    // The path with a term endpoint contributes its identity row independently
    // of the input multiset. VALUES preserves duplicates of that identity.
    for p in [":p?", ":p*", "^:p*", "(:p?)+", "(:p|:q)*"] {
        for pattern in [format!("?x {p} :absent"), format!(":absent {p} ?x")] {
            let q = format!("SELECT ?x WHERE {{ VALUES ?x {{ :absent :other :absent }} {pattern} }}");
            assert_eq!(rows(&q), v(&["<absent>", "<absent>"]), "{q}");
        }
    }
    // A sequence expands to two paths joined on a fresh variable.
    assert!(ask("ASK { :absent :p*/:q? :absent }"));
    assert!(!ask("ASK { :absent :p*/:q? :other }"));
    assert_eq!(rows("SELECT * WHERE { :absent :p?/(:q*|:r*) :absent }"), v(&["", ""]));
    assert_eq!(rows("SELECT ?x WHERE { ?x :p*/:q* :absent }"), v(&[]));
    for q in ["?x :p* ?m . ?m :q* :absent", "?m :q* :absent . ?x :p* ?m"] {
        assert_eq!(rows(&format!("SELECT ?x WHERE {{ {q} }}")), v(&[]));
    }
    assert_eq!(rows("SELECT ?x WHERE { VALUES ?x { :absent } ?x :p+ :absent }"), v(&[]));
    // With two variable endpoints the path's identities still range over nodes(G).
    assert_eq!(rows("SELECT ?x WHERE { VALUES (?x ?y) { (:absent :absent) } ?x :p* ?y }"), v(&[]));
    assert_eq!(rows("SELECT ?x WHERE { VALUES ?x { :absent } ?x :p* ?y }"), v(&[]));
    // An IRI that occurs only in predicate position is not a graph node.
    assert_eq!(rows("SELECT ?x WHERE { VALUES ?x { :p } ?x :p? :p }"), v(&["<p>"]));
    assert_eq!(rows("SELECT ?x WHERE { VALUES ?x { :p } ?x :p? ?y }"), v(&[]));
}

#[test]
fn anchored_closure_preserves_each_join_edge_in_index_order() {
    use std::fmt::Write;
    use triplelight::exec::{plan_trace, Options};

    // Two categories per item. There are distinct paths to c0, a cycle
    // at c1 and a self-loop. The chain exceeds the speculative walk cap.
    let mut graph = String::new();
    for i in 0..1024 {
        for k in [i % 32, (i + 1) % 32] {
            writeln!(graph, "<urn:t:i{i}> <urn:t:edge> <urn:t:c{k}> .").unwrap();
            writeln!(graph, "<urn:t:c{k}> <urn:t:inv> <urn:t:i{i}> .").unwrap();
        }
    }
    for (a, b) in (1..25).map(|a| (a, 0)).chain([(1, 2), (2, 1), (3, 3)]) {
        writeln!(graph, "<urn:t:c{a}> <urn:t:up> <urn:t:c{b}> .").unwrap();
    }
    for a in 1..200 {
        writeln!(graph, "<urn:t:c{a}> <urn:t:step> <urn:t:c{}> .", a - 1).unwrap();
    }
    let snap = MemorySnapshot::from_ntriples(graph.as_bytes()).unwrap();
    let select = |q: &str| {
        let QueryResult::Solutions { rows, .. } = query(&snap, q).unwrap() else { panic!("{q}") };
        rows
    };
    // A union with a missing link denotes the same set but uses the
    // general path evaluator. Compare without sorting, even across ties.
    for (pattern, plan) in [
        ("?x :edge/:up* :c1", "path-probe"),
        ("?x :edge ?m . ?m :up+ :c0", "path-scan"),
        ("?m :inv ?x . ?m :up+ :c1", "path-probe"),
        ("?x :edge ?m . :c1 (^:up)* ?m", "path-probe"),
        ("?x :edge ?m . :c3 ^(:up+) ?m", "path-probe"),
        ("?x :edge ?m . :c3 :up? ?m", "path-probe"),
        ("?x :edge ?m . ?m :up* :missing", "path-probe"),
        ("?x :edge ?m . ?m :step* :c0", "fallback"),
    ] {
        let q = format!("PREFIX : <urn:t:> SELECT ?x ?m WHERE {{ {pattern} }}");
        let reference = q.replace(":up", "(:up|:never)").replace(":step", "(:step|:never)");
        let trace = plan_trace::explain(&snap, &q, &Options::default()).unwrap();
        if plan == "fallback" {
            assert!(!trace.contains("strategy=path-"), "{trace}");
        } else {
            assert!(trace.contains(plan), "{trace}");
        }
        let full = select(&reference);
        assert_eq!(select(&q), full, "{q}");
        for (offset, limit) in [(0, 1), (1, 10), (33, 7), (180, 150)] {
            let sliced = format!("{q} OFFSET {offset} LIMIT {limit}");
            let expected: Vec<_> = full.iter().skip(offset).take(limit).cloned().collect();
            assert_eq!(select(&sliced), expected, "{sliced}");
        }
        if plan != "fallback" {
            let sliced = format!("{q} OFFSET 5 LIMIT 17");
            let trace = plan_trace::explain(&snap, &sliced, &Options::default()).unwrap();
            assert!(trace.contains("first=22"), "{trace}");
            if plan == "path-probe" && pattern.starts_with("?x :edge") && full.len() > 22 {
                assert!(trace.contains("merge=1"), "{trace}");
                let all = format!("{q} LIMIT {}", full.len());
                let trace = plan_trace::explain(&snap, &all, &Options::default()).unwrap();
                assert!(!trace.contains("merge=1"), "{trace}");
                assert_eq!(select(&all), full, "{all}");
            }
        }
    }
}

#[test]
fn projected_edges_preserve_order_hidden_witnesses_and_the_output_budget() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, UNBOUND, plan_trace, query_with};
    let mut data = String::new();
    for i in 0..1024 {
        for k in [i % 32, (i + 1) % 32] {
            writeln!(data, "<urn:i{i}> <urn:p> <urn:x{k}> .").unwrap();
            writeln!(data, "<urn:x{k}> <urn:r> <urn:i{i}> .").unwrap();
        }
    }
    for k in 0..16 { writeln!(data, "<urn:x{k}> <urn:q> <urn:end> .").unwrap() }
    for k in 0..160 { writeln!(data, "<urn:x{k}> <urn:many> <urn:end> .").unwrap() }
    data.push_str("<urn:x1> <urn:t> <urn:x0> .\n<urn:x0> <urn:t> <urn:x1> .\n");
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let run = |projection: &str, body: &str, bytes| {
        let q = format!("PREFIX : <urn:> SELECT {projection} WHERE {{ {body} }}");
        let budget = MemoryBudget::new(bytes);
        let opts = Options { raw_ids: true, memory_budget: Some(&budget), ..Default::default() };
        let (result, plans) = plan_trace::capture(|| query_with(&snap, &q, &opts));
        assert_eq!(budget.used(), 0);
        result.map(|result| {
            let QueryResult::Ids(ids) = result else { panic!("raw SELECT") };
            assert_eq!(ids.ids.len(), ids.width() * ids.len());
            assert!(ids.scratch.is_empty());
            (ids, plans.join(" "))
        })
    };
    let broad = "?s :p ?o . ?o :q+ :end";
    for (body, count, strategy) in [
        (broad, 1024, "strategy=path-scan"),
        ("?o :r ?s . :end ^(:q+) ?o", 1024, "strategy=path-probe"),
        ("?s :p ?o . :x0 (^:t)* ?o", 128, "strategy=path-probe"),
        ("?s :p ?o . ?o :t+ :absent", 0, "strategy=path-probe"),
        ("?s :p ?o . ?o :many+ :end", 2048, "access=path-membership"),
    ] {
        // A harmless expression keeps the reference on ordinary rows.
        let reference = format!("{body} FILTER(BOUND(?s))");
        for projection in ["?s ?o", "?o ?s", "?s", "?o", "*"] {
            let (expected, trace) = run(projection, &reference, 1 << 20).unwrap();
            assert!(!trace.contains("edge_ids="), "{trace}");
            let (ids, trace) = run(projection, body, 1 << 20).unwrap();
            assert!(trace.contains(strategy), "{trace}");
            assert_eq!(trace.contains("edge_ids="), strategy.starts_with("strategy="), "{trace}");
            assert_eq!(ids.len(), count);
            assert_eq!(ids.vars, expected.vars);
            assert_eq!(ids.ids, expected.ids, "{projection} {body}");
        }
    }
    // A hidden path intermediate still contributes one solution per matching
    // edge. Projecting the subject alone requires one ID per match.
    let limit = 1024 * 16 + 16 * 64;
    let (pairs, _) = run("?o ?s", broad, limit).unwrap();
    let hidden_limit = 1024 * 8 + 16 * 64;
    let (hidden, trace) = run("*", "?s :p/:q+ :end", hidden_limit).unwrap();
    assert!(trace.contains("edge_bytes=8"), "{trace}");
    assert_eq!(run("*", "?s :p/:q+ :end", hidden_limit - 1).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert!(trace.contains("edge_ids=1"), "{trace}");
    assert_eq!(hidden.ids, pairs.ids.iter().skip(1).step_by(2).copied().collect::<Vec<_>>());
    assert!(hidden.ids.windows(2).any(|w| w[0] == w[1]));
    assert_eq!(run("*", broad, limit - 1).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    let (missing, trace) = run("?unused", broad, 1 << 20).unwrap();
    assert!(!trace.contains("edge_ids="));
    assert_eq!(missing.ids, vec![UNBOUND; 1024]);
    let (alias, trace) = run("(?s AS ?item)", broad, 1 << 20).unwrap();
    assert!(!trace.contains("edge_ids="));
    assert_eq!(alias.ids, hidden.ids);
}

#[test]
fn short_path_slices_are_exact_prefixes_of_full_evaluation() {
    use triplelight::exec::{plan_trace, Options};
    let snap = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let select = |q: &str| {
        let QueryResult::Solutions { rows, .. } = query(&snap, q).unwrap() else { panic!("{q}") };
        rows
    };
    // Reversing the entire closure keeps its start order and swaps
    // columns. Reversing its link changes the order of discovery.
    for path in [
        "?x :p* ?y", "?x :p+ ?y", "?x :p? ?y", "?x :p* ?x",
        "?x ^(:p+) ?y", "?x (^:p)+ ?y", "?x ^(:p*) ?y", "?x (^:p)* ?y",
        "?x :absent* ?y", "?x :absent+ ?y", "?x :absent? :z",
        ":a :p+ ?x", "?x :p+ :c", "?x ^:p* :a", ":z :p* ?x",
    ] {
        for projection in ["?x ?y", "?x"] {
            let base = format!("PREFIX : <http://ex/> SELECT {projection} WHERE {{ {path} }}");
            let full = select(&base);
            for (offset, limit) in [(0, 1), (1, 0), (1, 3), (4, 11), (20, 2)] {
                let q = format!("{base} OFFSET {offset} LIMIT {limit}");
                let want: Vec<_> = full.iter().skip(offset).take(limit).cloned().collect();
                assert_eq!(select(&q), want, "{q}");
            }
            let trace = plan_trace::explain(&snap, &format!("{base} LIMIT 2"), &Options::default()).unwrap();
            assert!(trace.contains("path-first-k"), "{path} {trace}");
        }
    }
}

#[test]
fn limited_walks_preserve_sequence_witnesses_and_release_every_reservation() {
    use triplelight::exec::{MemoryBudget, Options, query_with};
    let snap = MemorySnapshot::from_ntriples(DATA.as_bytes()).unwrap();
    let budget = MemoryBudget::new(1 << 20);
    let held = budget.try_charge(97).unwrap();
    for pattern in [
        "?s :p* ?o", "?s :p+ ?s", "?s (^:p)? ?o", "?s ^(:p*) ?o",
        "?s (:p+|^(:q*)) ?o", "?s (:p*/:p?) ?o", "?s (:p|:q)+ ?o",
        "?s (:p?/:q*) :b", ":a (:r/:s)+ ?o", "?s (!:q)+ ?o",
        "VALUES ?s { :a :a :b :a UNDEF } ?s :p+ ?o",
        "VALUES ?o { :b :b :x2 :zzz } ?s (:p?|:q*) ?o",
        "?s :q ?m . ?m :p+ ?o", "?s :p* ?m . ?m :p+ ?o",
    ] {
        let q = format!("PREFIX : <http://ex/> SELECT * WHERE {{ {pattern} }}");
        let run = |memory_budget| {
            let out = query_with(&snap, &q, &Options { memory_budget, ..Options::default() }).unwrap();
            let QueryResult::Solutions { rows, .. } = out else { panic!("{pattern}") };
            rows
        };
        assert_eq!(run(Some(&budget)), run(None), "{pattern}");
        assert_eq!(budget.used(), held.bytes(), "{pattern}");
    }
}

#[test]
fn shared_successors_need_one_adjacency_list_and_large_walks_stop_cleanly() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    use std::fmt::Write;
    let mut data = String::new();
    for i in 0..128 {
        writeln!(data, "<urn:start> <urn:p> <urn:a{i}> .").unwrap();
        writeln!(data, "<urn:b{i}> <urn:p> <urn:end> .").unwrap();
        for j in 0..128 {
            writeln!(data, "<urn:a{i}> <urn:p> <urn:b{j}> .").unwrap();
        }
    }
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    // The middle layer has 16,384 edges but only 128 new nodes.
    let budget = MemoryBudget::new(64 << 10);
    let run = |q: &str| query_with(&snap, q, &Options { memory_budget: Some(&budget), ..Options::default() });
    for q in [
        "SELECT * WHERE { ?s <urn:p>* ?o }",
        "SELECT * WHERE { ?s (<urn:p>*/<urn:p>*) ?o }",
        "SELECT * WHERE { ?s (<urn:p>+|^<urn:p>+) ?o }",
        "SELECT * WHERE { <urn:start> (<urn:p>/<urn:p>) ?o }",
        "SELECT * WHERE { ?s <urn:p> ?o . ?x <urn:none>* <urn:other> }",
    ] {
        assert_eq!(run(q).unwrap_err().kind, QueryErrorKind::ResourceLimit, "{q}");
        assert_eq!(budget.used(), 0);
    }
    let QueryResult::Solutions { rows, .. } = run("SELECT * WHERE { <urn:start> <urn:p>+ ?o }").unwrap() else { panic!() };
    assert_eq!(rows.len(), 257);
    assert_eq!(budget.used(), 0);
    let tiny = MemoryBudget::new(512);
    let q = "SELECT * WHERE { ?s <urn:absent>* ?o }";
    assert_eq!(query_with(&snap, q, &Options { memory_budget: Some(&tiny), ..Options::default() }).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(tiny.used(), 0);
}

#[test]
fn reversed_suffix_proofs_preserve_middle_terms_duplicate_routes_and_slices() {
    use triplelight::exec::{Options, plan_trace};
    use std::fmt::Write;
    let mut data = String::from(DATA);
    for i in 0..20 {
        // Multiply possible routes but keep two distinct middle terms.
        writeln!(data, "<http://ex/n{i}> <http://ex/q> <http://ex/a> .").unwrap();
        writeln!(data, "<http://ex/n{i}> <http://ex/p> <http://ex/n{}> .", (i + 1) % 20).unwrap();
        writeln!(data, "<http://ex/n{i}> <http://ex/p> <http://ex/leaf{i}> .").unwrap();
    }
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let run = |q: &str| {
        let (answer, trace) = plan_trace::capture(|| query(&snap, q).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else { panic!("{q}") };
        (rows, trace.join("\n"))
    };
    for (body, eligible) in [
        ("?s :p* ?k . ?k :q* :a", true),
        ("?s :p* ?k . ?k :q+ :a", true),
        ("?s :p? ?k . ?k :q? :a", true),
        ("?s :p? ?k . ?k :q :a", true),
        ("?s :p* ?k . :a :p* ?k", true),
        ("?s (^:p)* ?k . :n8 :p ?k", true),
        ("?s (^:p)? ?k . ?k :p* :leaf8", true),
        ("?s :unknown* ?k . ?k :q? :a", true),
        ("?s :p* ?k . ?k :unknown* :leaf8", true),
        ("?s :p* ?k . ?k :q* :absent", false),
        ("?s :p+ ?k . ?k :q* :a", false),
        ("?s :p* ?s . ?s :q* :a", false),
        ("?s :p* ?k . ?s :q* :a", false),
        ("?s :p* ?k . ?k (:p|:q) :a", false),
        ("?s :p* ?k . ?k ?pr :a", false),
        ("?s :p* ?k . ?k :q* ?another", false),
    ] {
        let q = |guard: &str| format!("PREFIX : <http://ex/> SELECT ?s ?k WHERE {{ {guard} {body} }}");
        let (answer, trace) = run(&q(""));
        let (expected, slow) = run(&q("VALUES ?unused { :unit }"));
        assert!(!slow.contains("path-witnesses"), "generic reference {body} {slow}");
        assert_eq!(answer, expected, "{body}");
        let explanation = plan_trace::explain(&snap, &q(""), &Options::default()).unwrap();
        assert_eq!(trace.contains("path-witnesses"), eligible, "{body} {explanation}");
        assert_eq!(run(&format!("{} OFFSET 3 LIMIT 11", q(""))).0, expected.into_iter().skip(3).take(11).collect::<Vec<_>>(), "{body}");
    }
    // Sequence syntax hides the middle variable. The projected bag
    // must still contain all distinct middle-term witnesses.
    let (answer, trace) = run("PREFIX : <http://ex/> SELECT ?s WHERE { ?s :p*/:q* :a }");
    assert!(trace.contains("path-witnesses"));
    assert_eq!(answer.iter().filter(|r| r[0].as_ref().unwrap().to_string() == "<http://ex/n0>").count(), 20);
}

#[test]
fn selective_nullable_chain_fits_without_materializing_the_domain() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let mut data = String::from(DATA);
    for i in 0..4096 {
        data.push_str(&format!("<urn:s{i}> <urn:unrelated> <urn:o{i}> .\n"));
    }
    let snap = MemorySnapshot::from_ntriples(data.as_bytes()).unwrap();
    let budget = MemoryBudget::new(8192);
    let run = |q: &str| query_with(&snap, q, &Options { memory_budget: Some(&budget), ..Options::default() });
    let q = "PREFIX : <http://ex/> SELECT ?s ?k WHERE { ?s :p* ?k . ?k :q* :b }";
    let QueryResult::Solutions { rows, .. } = run(q).unwrap() else { panic!() };
    assert_eq!(rows.len(), 6);
    assert_eq!(budget.used(), 0);
    let all = "SELECT ?s ?k WHERE { ?s <urn:unrelated>* ?k . ?k <urn:unrelated>* <urn:o1> }";
    let QueryResult::Solutions { rows, .. } = run(all).unwrap() else { panic!() };
    assert_eq!(rows.len(), 3);
    let wide = "SELECT ?s ?k WHERE { ?s <urn:unrelated>* ?k }";
    assert_eq!(run(wide).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(budget.used(), 0);
}

fn path_product_graph() -> MemorySnapshot {
    use std::fmt::Write;
    let mut nt = String::new();
    for i in 0..512 {
        writeln!(nt, "<urn:s{i}> <urn:edge> <urn:x{i}> .").unwrap();
        writeln!(nt, "<urn:x{i}> <urn:inverse> <urn:s{i}> .").unwrap();
        writeln!(nt, "<urn:dense> <urn:pool> <urn:s{i}> .").unwrap();
        writeln!(nt, "<urn:x{i}> <urn:all> <urn:x0> .").unwrap();
        writeln!(nt, "<urn:s{i}> <urn:skew> <urn:x0> .").unwrap();
    }
    nt.push_str(r#"
<urn:dense> <urn:pool> <urn:extra> .
<urn:dense> <urn:pool> <urn:last> .
<urn:s0> <urn:edge> <urn:x1> .
<urn:x1> <urn:inverse> <urn:s0> .
<urn:x1> <urn:via> <urn:x0> .
<urn:x0> <urn:via> <urn:x1> .
<urn:x2> <urn:via> <urn:x1> .
<urn:x2> <urn:via> <urn:x0> .
<urn:s0> <urn:entry> <urn:tag> .
<urn:s1> <urn:entry> <urn:tag> .
<urn:owner> <urn:slot> <urn:a> .
<urn:owner> <urn:slot> <urn:b> .
<urn:owner> <urn:slot> <urn:c> .
"#);
    MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap()
}

#[test]
fn sparse_edge_products_keep_the_unfiltered_plan_order_and_hidden_witnesses() {
    use triplelight::exec::{Options, plan_trace, query_with};
    use triplelight::opt::Stats;
    let graph = path_product_graph();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        let options = Options { stats, ..Default::default() };
        let run = |body: &str, slice: &str| {
            let q = format!("PREFIX : <urn:> SELECT ?a ?b ?j ?x ?unbound WHERE {{ {body} }} {slice}");
            let (answer, trace) = plan_trace::capture(|| query_with(&graph, &q, &options).unwrap());
            let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
            (rows, trace.join("\n"))
        };
        for (body, n) in [
            ("?a :entry :tag . ?j :edge ?x . ?x :via+ :x0", 8),
            (":owner :slot ?a . ?x :inverse ?j . :x0 ^(:via*) ?x", 12),
            ("?a :entry :tag . ?j :edge ?x . :owner :slot ?b . ?x :via* :x0", 24),
            ("?a :entry :tag . ?j :edge/:via* :x0", 8),
            ("?a :entry ?b . ?j :edge ?x . :x0 (^:via)+ ?x", 8),
            ("?j :edge ?x . :dense :pool ?a . ?x :via* :x0", 4 * 514),
            ("?a :entry :tag . ?j :edge ?x . ?x :via* :absent", 0),
        ] {
            // A missing alternative keeps every answer and forces the
            // ordinary BGP selection. Check order before applying a slice.
            let reference = body.replace(":via", "(:via|:missing)");
            let (expected, plan) = run(&reference, "");
            assert!(!plan.contains("path-product"), "{plan}");
            let (rows, plan) = run(body, "");
            assert!(plan.contains("path-product"), "{body}: {plan}");
            assert_eq!(rows.len(), n, "{body}");
            assert_eq!(rows, expected, "{body}");
            assert_eq!(run(body, "OFFSET 3 LIMIT 7").0,
                       rows.into_iter().skip(3).take(7).collect::<Vec<_>>(), "{body}");
        }
        for (body, n) in [
            ("?a :entry :tag . ?a :edge ?x . ?x :via* :x0", 3),
            ("?a :entry :tag . ?j :edge ?x . ?x :all+ :x0", 1026),
            ("?a :entry :tag . ?j :skew ?x . ?x :via* :x0", 1024),
        ] {
            let (rows, plan) = run(body, "");
            assert_eq!(rows.len(), n);
            assert!(!plan.contains("path-product"), "{plan}");
        }
    }
}

#[test]
fn an_empty_edge_selection_avoids_even_the_first_independent_interval() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let graph = path_product_graph();
    let budget = MemoryBudget::new(2048);
    let run = |body: &str| {
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{ {body} }}");
        let result = query_with(&graph, &q, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result.map(|answer| { let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") }; rows.len() })
    };
    // Neither 514-row interval alone would fit. A real output crossing
    // the limit still fails and the next small product can proceed.
    let body = ":dense :pool ?a . :dense :pool ?b . ?j :edge ?x . ?x :via*";
    assert_eq!(run(&format!("{body} :absent")).unwrap(), 0);
    assert_eq!(run(&format!("{body} :x0")).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(run("?a :entry :tag . ?j :edge ?x . ?x :via* :x0").unwrap(), 8);
}

#[test]
fn sparse_products_read_only_the_active_dataset_and_overlay() {
    use triplelight::exec::{plan_trace, query_dataset_with};
    use triplelight::model::{Change, DatasetChange, GraphTarget};
    use triplelight::store::Overlay;
    use triplelight_rdf::{NamedNode, Triple};
    let iri = |x: &str| NamedNode::new(format!("urn:{x}")).unwrap();
    let triple = |s: &str, p: &str, o: &str| Triple::new(iri(s), iri(p), iri(o));
    let left = GraphTarget::Named(iri("left"));
    let right = GraphTarget::Named(iri("right"));
    let mut changes = vec![
        DatasetChange::Quad(GraphTarget::Default, Change::Delete, triple("s0", "edge", "x1")),
        DatasetChange::Quad(GraphTarget::Default, Change::Insert, triple("new", "edge", "x1")),
        DatasetChange::Quad(left.clone(), Change::Insert, triple("a", "entry", "tag")),
        DatasetChange::Quad(right.clone(), Change::Insert, triple("x1", "via", "x0")),
        DatasetChange::Quad(right, Change::Insert, triple("s1", "edge", "x1")),
    ];
    for i in 0..256 {
        let edge = triple(&format!("s{i}"), "edge", &format!("x{i}"));
        changes.push(DatasetChange::Quad(left.clone(), Change::Insert, edge));
    }
    let base = Overlay::from_base(std::sync::Arc::new(path_product_graph()));
    let edited = base.with_dataset_changes(&changes).unwrap().0;
    let run = |ds: &Overlay, from: &str| {
        let q = format!("PREFIX : <urn:> SELECT ?i {from} WHERE {{ ?a :entry :tag . ?i :edge ?x . ?x :via+ :x0 }}");
        let (answer, plan) = plan_trace::capture(|| query_dataset_with(ds, ds, &q, &Default::default()).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
        let mut ids: Vec<_> = rows.into_iter().map(|r| r[0].as_ref().unwrap().to_string()).collect();
        ids.sort();
        (ids, plan.join("\n"))
    };
    let (merged, plan) = run(&edited, "FROM :left FROM :right");
    assert!(plan.contains("path-product"), "{plan}");
    assert_eq!(merged, ["<urn:s1>"]);
    assert!(run(&edited, "FROM :left").0.is_empty());
    assert!(run(&edited, "FROM :right").0.is_empty());
    let (current, plan) = run(&edited, "");
    assert!(plan.contains("path-product"), "{plan}");
    assert_eq!(current, ["<urn:new>", "<urn:new>", "<urn:s0>", "<urn:s0>", "<urn:s1>", "<urn:s1>", "<urn:s2>", "<urn:s2>"]);
    let original = run(&base, "").0;
    assert_eq!(original.len(), 8);
    assert!(original.iter().all(|s| s != "<urn:new>"));

    // A direct path projection must use the active graph as well, including
    // a duplicate crossing FROM graphs and a fresh overlay subject.
    for (ds, from, length) in [(&edited, "FROM :left FROM :right", 1), (&edited, "", 4), (&base, "", 4)] {
        let read = |filter: &str| {
            let q = format!("PREFIX : <urn:> SELECT ?x ?i {from} WHERE {{ ?i :edge ?x . ?x :via+ :x0 {filter} }}");
            let (answer, trace) = plan_trace::capture(|| query_dataset_with(ds, ds, &q, &Default::default()).unwrap());
            let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
            (rows, trace.join(" "))
        };
        let (rows, plan) = read("");
        assert!(plan.contains("edge_ids=2"), "{plan}");
        assert_eq!(rows.len(), length);
        assert_eq!(rows, read("FILTER(BOUND(?i))").0);
    }
}

fn path_star_graph() -> MemorySnapshot {
    use std::fmt::Write;
    let mut nt = String::new();
    for i in 0..512 {
        writeln!(nt, "<urn:s{i}> <urn:edge> <urn:x{i}> .").unwrap();
        writeln!(nt, "<urn:s{i}> <urn:tag> <urn:active> .").unwrap();
        writeln!(nt, "<urn:catalog> <urn:member> <urn:s{i}> .").unwrap();
        writeln!(nt, "<urn:s{i}> <urn:leaf> <urn:y{i}> .").unwrap();
        writeln!(nt, "<urn:s{i}> <urn:peer> <urn:y{i}> .").unwrap();
        writeln!(nt, "<urn:y{i}> <urn:owner> <urn:s{i}> .").unwrap();
        writeln!(nt, "<urn:x{i}> <urn:all> <urn:goal> .").unwrap();
        writeln!(nt, "<urn:s{i}> <urn:hub> <urn:x0> .").unwrap();
        writeln!(nt, "<urn:s0> <urn:wide> <urn:y{i}> .").unwrap();
    }
    nt.push_str(r#"
<urn:s0> <urn:edge> <urn:x1> .
<urn:s0> <urn:edge> <urn:x2> .
<urn:s0> <urn:peer> <urn:y1> .
<urn:s0> <urn:leaf> <urn:y1> .
<urn:s0> <urn:leaf> <urn:y2> .
<urn:s2> <urn:leaf> <urn:y0> .
<urn:y1> <urn:owner> <urn:s0> .
<urn:y2> <urn:owner> <urn:s0> .
<urn:y0> <urn:owner> <urn:s2> .
<urn:x1> <urn:via> <urn:x0> .
<urn:x1> <urn:via> <urn:x2> .
<urn:x2> <urn:via> <urn:x1> .
<urn:y1> <urn:reach> <urn:answer> .
<urn:y2> <urn:reach> <urn:y1> .
<urn:s0> <urn:support> <urn:anchor> .
<urn:s2> <urn:support> <urn:s0> .
<urn:x1> <urn:only> <urn:ok> .
<urn:x0> <urn:finish> <urn:goal> .
<urn:x1> <urn:finish> <urn:goal> .
"#);
    MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap()
}

#[test]
fn sparse_star_runs_preserve_both_leaf_orders_and_duplicate_projections() {
    use triplelight::exec::{Options, plan_trace, query_with};
    use triplelight::opt::Stats;
    let graph = path_star_graph();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        let opts = Options { stats, ..Default::default() };
        let run = |body: &str, suffix: &str| {
            let q = format!("PREFIX : <urn:> SELECT ?i ?x ?y ?unbound WHERE {{ {body} }} {suffix}");
            let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts).unwrap());
            let QueryResult::Solutions { rows, .. } = result else { panic!("SELECT") };
            (rows, trace.join("\n"))
        };
        for (body, count) in [
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :x0", 12),
            ("?i :peer ?y . ?i :edge ?x . :x0 ^(:via*) ?x", 8),
            ("?i :edge ?x . ?i :tag :active . ?x :via+ :x0", 4),
            ("?i :edge ?x . ?i :tag :active . ?x :via? :x0", 3),
            (":catalog :member ?i . ?i :edge ?x . ?x :via* :x0", 5),
            ("?i :leaf ?y . ?i :edge/:via* :x0", 12),
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :x0 . ?y :reach+ :answer", 8),
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :x0 . ?y (:reach|:none)+ :answer", 8),
            ("?i :edge ?x . ?i :leaf ?y . ?x :all+ :goal . ?y :reach+ :answer", 8),
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :x0 . ?i :support+ :anchor", 11),
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :x0 . ?x :only+ :ok", 4),
            ("?i :edge ?x . ?i :leaf ?y . ?x :via* :absent", 0),
        ] {
            let mut reference = body.to_string();
            for path in ["via", "all", "reach", "support", "only"] {
                reference = reference.replace(&format!(":{path}"), &format!("(:{path}|:missing)"));
            }
            let (expected, plan) = run(&reference, "");
            assert!(!plan.contains("path-star"), "{plan}");
            let (rows, plan) = run(body, "");
            assert!(plan.contains("path-star"), "{body}: {plan}");
            assert_eq!(rows.len(), count, "{body}");
            assert_eq!(rows, expected, "{body}");
            assert_eq!(run(body, "OFFSET 2 LIMIT 5").0,
                       rows.into_iter().skip(2).take(5).collect::<Vec<_>>(), "{body}");
        }
        // A leading inverse edge would be ordered by leaf, not center.
        // The optimizer may choose either side first.
        let inverse = "?i :edge ?x . ?y :owner ?i . ?x :via* :x0";
        let rows = run(inverse, "").0;
        assert_eq!(rows.len(), 12);
        assert_eq!(rows, run(&inverse.replace(":via", "(:via|:missing)"), "").0);
        for (body, n) in [
            ("?i :edge ?x . ?i :edge ?x . ?x :via* :x0", 5),
            ("?i :edge ?x . ?i :tag :active . ?x :all+ :goal", 514),
            ("?i :hub ?x . ?i :tag :active . ?x :via* :x0", 512),
            ("VALUES ?i { :s0 :s0 } ?i :edge ?x . ?i :leaf ?y . ?x :via* :x0", 18),
        ] {
            let (rows, plan) = run(body, "");
            assert_eq!(rows.len(), n);
            assert!(!plan.contains("path-star"), "{plan}");
        }
    }
}

#[test]
fn sparse_star_checks_both_filters_before_allocating_the_cross_product() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let graph = path_star_graph();
    let budget = MemoryBudget::new(4096);
    let run = |extra: &str| {
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{
            ?i :edge ?x . ?i :wide ?y . ?x :via* :x0 . {extra}
        }}");
        let result = query_with(&graph, &q, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result.map(|answer| { let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") }; rows.len() })
    };
    // One center has three accepted first leaves and 512 second
    // neighbors. Only two of the latter can reach the target.
    assert_eq!(run("?y :reach+ :answer").unwrap(), 6);
    assert_eq!(run("").unwrap_err().kind, QueryErrorKind::ResourceLimit);
    assert_eq!(run("?y :reach+ :absent").unwrap(), 0);
}

#[test]
fn sparse_spokes_use_the_first_unfiltered_center_even_when_it_is_atypical() {
    use std::fmt::Write;
    use triplelight::exec::{Options, plan_trace, query_with};
    use triplelight::opt::Stats;
    let mut nt = String::new();
    // The first center has just one A and three B neighbors. All later
    // centers have three A and two B neighbors. Only the second center
    // survives. A greedy plan based on survivors would visit B before A.
    for i in 0..1024 {
        writeln!(nt, "<urn:i{i:04}> <urn:tag> <urn:t> .").unwrap();
        writeln!(nt, "<urn:i{i:04}> <urn:edge> <urn:x{i}> .").unwrap();
        let label = if i % 2 == 0 { "even" } else { "odd" };
        writeln!(nt, "<urn:i{i:04}> <urn:{label}> <urn:t> .").unwrap();
        for (pred, n) in [("a", if i == 0 { 1 } else { 3 }), ("b", if i == 0 { 3 } else { 2 }),
                          ("late", if i == 0 { 0 } else { 2 })] {
            for j in 0..n { writeln!(nt, "<urn:i{i:04}> <urn:{pred}> <urn:v{j}> .").unwrap() }
        }
    }
    nt.push_str("<urn:x1> <urn:via> <urn:target> .\n");
    let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        let opts = Options { stats, ..Default::default() };
        let run = |body: &str, modifier: &str| {
            let q = format!("PREFIX : <urn:> SELECT ?b ?a ?outside WHERE {{ {body} }} {modifier}");
            let (r, plan) = plan_trace::capture(|| query_with(&graph, &q, &opts).unwrap());
            let QueryResult::Solutions { rows, .. } = r else { panic!("SELECT") };
            (rows, plan.join(" "))
        };
        let rest = "?i :a ?a . ?i :b ?b . ?i :edge ?x . ?x :via+ :target";
        for (prefix, n, greedy) in [
            ("?i :tag :t . ", 6, "order=0,1,3,2"),
            // The second prefix excludes the previous sample entirely.
            ("?i :tag :t . ?i :late ?z . ", 12, "order=0,1,4,3,2"),
        ] {
            let text = format!("{prefix}{rest}");
            let reference = text.replace(":via", "(:via|:absent)");
            let (full, plan) = run(&text, "");
            assert!(plan.contains("strategy=path-spokes"), "{plan}");
            if stats.is_none() { assert!(plan.contains(greedy), "{plan}") }
            assert_eq!(full.len(), n);
            assert!(full.iter().all(|row| row[2].is_none()));
            for suffix in ["", "OFFSET 1 LIMIT 4", "ORDER BY ?b LIMIT 7", "ORDER BY DESC(?outside) OFFSET 2 LIMIT 6"] {
                let (expected, plan) = run(&reference, suffix);
                assert!(!plan.contains("strategy=path-spokes"), "{plan}");
                assert_eq!(run(&text, suffix).0, expected, "{text} {suffix}");
            }
        }
        let empty = format!("?i :even :t . ?i :odd :t . {rest}");
        let (rows, plan) = run(&empty, "");
        assert!(rows.is_empty());
        if stats.is_none() { assert!(!plan.contains("path-spokes"), "{plan}") }
    }
}

#[test]
fn sparse_spokes_keep_duplicates_bindings_and_reject_unbounded_fanout() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, plan_trace, query_with};
    let graph = path_star_graph();
    let run = |body: &str, bytes| {
        let q = format!("PREFIX : <urn:> SELECT ?i ?x ?z ?free WHERE {{ {body} }}");
        let memory = MemoryBudget::new(bytes);
        let opts = Options { memory_budget: Some(&memory), ..Default::default() };
        let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts));
        assert_eq!(memory.used(), 0);
        result.map(|answer| {
            let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
            (rows, trace.join(" "))
        })
    };
    for (body, n, fast) in [
        ("?i :edge ?x . ?i :peer ?z . ?i :leaf ?y . ?x :via* :x0", 21, true),
        ("?i :edge ?x . ?i :peer ?z . ?y :owner ?i . ?x :via* :x0", 21, true),
        (":catalog :member ?i . ?i :edge ?x . ?i :peer ?z . :x0 ^(:via*) ?x", 8, true),
        ("?i :edge ?x . ?i :peer ?z . ?i :leaf ?y . ?x :via* :x0 . ?i :support+ :anchor", 20, true),
        ("?i :edge ?x . ?i :peer ?z . ?i :leaf ?y . ?x :all+ :goal . ?y :reach+ :answer", 14, true),
        ("?i :edge ?x . ?i :peer ?z . ?i :leaf ?y . ?x :via* :x0 . ?y :reach+ :answer", 14, true),
        ("?i :edge ?x . ?i :peer ?z . ?i :leaf ?z . ?x :via* :x0", 8, false),
        ("?i :edge ?x . ?i :peer ?z . ?i :tag :active . ?x :all+ :goal", 517, false),
        ("?i :hub ?x . ?i :peer ?z . ?i :tag :active . ?x :via* :x0", 513, false),
        ("VALUES ?i { :s0 :s0 } ?i :edge ?x . ?i :peer ?z . ?i :leaf ?y . ?x :via* :x0", 36, false),
    ] {
        let mut reference = body.to_string();
        for link in ["via", "reach", "all", "support"] {
            reference = reference.replace(&format!(":{link}"), &format!("(:{link}|:missing)"));
        }
        let (rows, plan) = run(body, 1 << 20).unwrap();
        assert_eq!(plan.contains("strategy=path-spokes"), fast, "{plan}");
        assert_eq!(rows.len(), n, "{body}");
        assert_eq!(rows, run(&reference, 1 << 20).unwrap().0, "{body}");
    }
    let wide = "?i :edge ?x . ?i :wide ?y . ?i :peer ?z . ?x :via* :x0";
    assert_eq!(run(wide, 4096).unwrap_err().kind, QueryErrorKind::ResourceLimit);
    for (suffix, n) in [("?y (:reach|:missing)+ :answer", 12), ("?z (:reach|:missing)+ :absent", 0)] {
        let (rows, plan) = run(&format!("{wide} . {suffix}"), 4096).unwrap();
        assert!(plan.contains("path-spokes"), "{plan}");
        assert_eq!(rows.len(), n);
    }
}

#[test]
fn sparse_path_component_precedes_disjoint_factor_access_and_keeps_replay_order() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, plan_trace, query_with};
    use triplelight::opt::Stats;
    let mut nt = String::new();
    for i in 0..400 {
        writeln!(nt,"<urn:u{i}> <urn:many> <urn:tag> .").unwrap();
        writeln!(nt,"<urn:u{i}> <urn:other> <urn:w{i}> .").unwrap();
        if i < 7 { writeln!(nt,"<urn:u{i}> <urn:few> <urn:tag> .").unwrap() }
        writeln!(nt, "<urn:i0> <urn:wide> <urn:w{i}> .").unwrap();
        if i == 0 { writeln!(nt, "<urn:u0> <urn:only> <urn:tag> .").unwrap() }
        if i >= 320 { continue }
        writeln!(nt,"<urn:i{i}> <urn:edge> <urn:x{i}> .").unwrap();
        writeln!(nt,"<urn:i{i}> <urn:peer> <urn:y{i}> .").unwrap();
        writeln!(nt,"<urn:i{i}> <urn:status> <urn:tag> .").unwrap();
        if i > 1 { writeln!(nt,"<urn:i{i}> <urn:late> <urn:y{i}> .").unwrap() }
    }
    nt.push_str("<urn:i0> <urn:peer> <urn:bonus> .\n<urn:x0> <urn:via> <urn:t> .\n<urn:x1> <urn:via> <urn:t> .\n");
    let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        let run = |body: &str, tail: &str, bytes| {
            let q = format!("PREFIX : <urn:> SELECT ?u ?x ?unused WHERE {{ {body} }} {tail}");
            let budget = MemoryBudget::new(bytes);
            let opts = Options { stats, memory_budget: Some(&budget), ..Default::default() };
            let (answer, plan) = plan_trace::capture(|| query_with(&graph, &q, &opts));
            assert_eq!(budget.used(), 0, "{body}");
            answer.map(|answer| {
                let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
                (rows, plan.join(" "))
            })
        };
        let lead = "?i :edge ?x . ?i :peer ?y . ";
        let suffix = " . ?x :via+ :t";
        for (other, n, outer) in [
            ("?u :few :tag", 21, "interval"),
            ("?u :many :tag", 1200, "star"),
            ("?u :other ?w", 1200, "star"),
            ("?i :status :tag . ?u :many :tag", 1200, "star"),
        ] {
            let body = format!("{lead}{other}{suffix}");
            let reference = body.replace(":via", "(:via|:missing)");
            for tail in ["", "OFFSET 3 LIMIT 9", "ORDER BY ?u OFFSET 4 LIMIT 11"] {
                let (rows, plan) = run(&body, tail, 1 << 20).unwrap();
                assert!(plan.contains("strategy=path-factor"), "{plan}");
                if stats.is_none() { assert!(plan.contains(&format!("outer={outer}")), "{plan}") }
                if tail.is_empty() { assert_eq!(rows.len(), n) }
                assert!(rows.iter().all(|r| r[2].is_none()));
                let (expected, ordinary) = run(&reference, tail, 1 << 27).unwrap();
                assert!(!ordinary.contains("path-factor"), "{ordinary}");
                assert_eq!(rows, expected, "{body} {tail}");
            }
        }
        // An independently joined pair of patterns can dwarf the budget.
        // An absent key or a rejected center annihilates the product.
        for body in [
            "?i :edge ?x . ?u :many :tag . ?u :other ?w . ?x :via+ :missing",
            "?i :edge ?x . ?i :late ?y . ?u :many :tag . ?u :other ?w . ?x :via+ :t",
            "?i :edge ?x . ?i :late ?y . ?u :other ?u . ?x :via+ :t",
        ] {
            let (rows, plan) = run(body, "", 4096).unwrap();
            assert!(rows.is_empty());
            assert!(plan.contains("path-factor-empty"), "{plan}");
        }
        // One 400-row factor fits. Keeping a second copy would exhaust
        // this budget even though the other interval has one tuple.
        let one = "?i :edge ?x . ?i :wide ?w . ?u :only :tag . ?x :via+ :t";
        let (rows, plan) = run(one, "", 40 << 10).unwrap();
        assert!(plan.contains("strategy=path-factor"), "{plan}");
        assert_eq!(rows.len(), 400);
        assert_eq!(rows, run(&one.replace(":via", "(:via|:missing)"), "", 1 << 27).unwrap().0);
        let too_large = format!("{lead}?u :many :tag{suffix}");
        assert_eq!(run(&too_large, "", 4096).unwrap_err().kind, QueryErrorKind::ResourceLimit);
        // A shared variable is a join constraint and prevents factorization.
        for body in [
            "?i :edge ?x . ?i :peer ?y . ?y :other ?u . ?x :via+ :t",
            "?i :edge ?x . ?i :edge ?x . ?u :few :tag . ?x :via+ :t",
            "?i :edge ?x . ?i :peer ?y . ?u :other ?u . ?x :via+ :t",
            "VALUES ?i { :i0 :i0 } ?i :edge ?x . ?i :peer ?y . ?u :few :tag . ?x :via+ :t",
        ] {
            let (rows, plan) = run(body, "", 1 << 27).unwrap();
            assert!(!plan.contains("path-factor"), "{plan}");
            let reference = body.replace(":via", "(:via|:missing)");
            assert_eq!(rows, run(&reference, "", 1 << 27).unwrap().0);
        }
    }
}

fn path_sources() -> MemorySnapshot {
    use std::fmt::Write;
    let mut data = String::new();
    for i in 0..256 {
        writeln!(data, "<urn:i{i}> <urn:edge> <urn:s{i}> .").unwrap();
        writeln!(data, "<urn:s{i}> <urn:all> <urn:goal> .").unwrap();
    }
    for i in 0..48 {
        writeln!(data, "<urn:i{i}> <urn:label> <urn:tag> .").unwrap();
    }
    for (s, p, o) in [
        ("i0", "edge", "m1"), ("i1", "edge", "m1"),
        ("m1", "finish", "goal"), ("m2", "finish", "goal"),
        ("s0", "via", "m2"), ("s0", "via", "m1"), ("s0", "via", "s1"),
        ("s1", "via", "m2"), ("s1", "via", "s0"), ("s2", "via", "m2"),
        ("s3", "via", "s2"), ("s3", "via", "s4"),
    ] {
        writeln!(data, "<urn:{s}> <urn:{p}> <urn:{o}> .").unwrap();
    }
    MemorySnapshot::from_ntriples(data.as_bytes()).unwrap()
}

#[test]
fn source_selection_replays_middle_witnesses_in_producer_order() {
    use triplelight::exec::plan_trace;
    let graph = path_sources();
    let eval = |select: &str, body: &str, prefix: &str, suffix: &str| {
        let text = format!("PREFIX : <urn:> SELECT {select} WHERE {{ {prefix} {body} }} {suffix}");
        let (result, trace) = plan_trace::capture(|| query(&graph, &text).unwrap());
        let QueryResult::Solutions { rows, .. } = result else { panic!("SELECT") };
        (rows, trace.iter().any(|s| s.contains("strategy=path-sources ")))
    };
    for (select, body, optimized) in [
        ("?i ?s ?m", "?i :edge ?s . ?s :via* ?m . ?m :finish+ :goal", true),
        ("?i ?s ?m", "?i :edge ?s . ?m (^:via)* ?s . ?m :finish :goal", true),
        ("?i ?s ?m", "?i :edge ?s . ?s :via? ?m . :goal (^:finish)* ?m", true),
        ("?i ?s", "?i :label :tag . ?i :edge ?s . ?s :via*/:finish+ :goal", true),
        ("?i ?s ?m", "?i :edge ?s . ?s :via* ?m . ?m :missing+ :goal", true),
        // The middle is already bound, the suffix has too many keys,
        // or there is no source column. All must leave the join alone.
        ("?i ?s", "?i :edge ?s . ?s :via* ?i . ?i :finish+ :goal", false),
        ("?i ?s ?m", "?i :edge ?s . ?s :via* ?m . ?m :all+ :goal", false),
        ("?i ?s ?m", "?i :edge ?s . ?u :via* ?m . ?m :finish+ :goal", false),
    ] {
        for suffix in ["", "OFFSET 2 LIMIT 4"] {
            let (rows, used) = eval(select, body, "", suffix);
            let (reference, optimized_reference) = eval(select, body, "VALUES ?seed { :tag }", suffix);
            assert_eq!(used, optimized, "{body} {suffix}");
            assert!(!optimized_reference);
            assert_eq!(rows, reference, "{body} {suffix}");
        }
    }
}

#[test]
fn binder_restriction_can_precede_a_path_and_a_product_under_budget() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let graph = path_sources();
    let budget = MemoryBudget::new(65536);
    let run = |predicate: &str| {
        let text = format!("PREFIX : <urn:> SELECT * WHERE {{
            ?i :label :tag . ?j :edge ?s . ?s :via* ?m . ?m :{predicate}+ :goal
        }}");
        let result = query_with(&graph, &text, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result
    };
    // 48 × 258 × four IDs cannot fit. Two repeated m1 occurrences,
    // two ambiguous cyclic sources, two sources with a single witness.
    assert_eq!(run("all").unwrap_err().kind, QueryErrorKind::ResourceLimit);
    let QueryResult::Solutions { rows, .. } = run("finish").unwrap() else { panic!("SELECT") };
    assert_eq!(rows.len(), 48 * (2 + 2 * 2 + 2));
}

#[test]
fn sparse_witness_probes_preserve_middle_order_and_hidden_multiplicity() {
    use triplelight::exec::{Options, plan_trace, query_with};
    use triplelight::opt::Stats;
    let graph = path_star_graph();
    let stats = Stats::from_snapshot(&graph).unwrap();
    for stats in [None, Some(&stats)] {
        let opts = Options { stats, ..Default::default() };
        let run = |body: &str, suffix: &str| {
            let q = format!("PREFIX : <urn:> SELECT ?i ?x ?y ?m ?free WHERE {{ {body} }} {suffix}");
            let (result, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts).unwrap());
            let QueryResult::Solutions { rows, .. } = result else { panic!("SELECT") };
            (rows, trace.join("\n"))
        };
        for (edges, path, count, probed) in [
            ("?i :edge ?x", "?x :via* ?m . ?m :finish+ :goal", 9, true),
            ("?x :all ?i", "?m (^:via)* ?x . ?m :finish :goal", 5, true),
            ("?i :edge ?x . ?i :leaf ?y", "?x :via* ?m . ?m :finish+ :goal", 21, true),
            ("?i :peer ?y . ?i :edge ?x", "?x :via*/:finish+ :goal", 14, true),
            ("?y :support :anchor . ?i :edge ?x", "?x :via* ?m . ?m :finish+ :goal", 9, true),
            ("?i :edge ?x . :x1 :via ?y", "?x :via*/:finish+ :goal", 18, true),
            (":catalog :member ?i . ?i :edge ?x", "?x :via? ?m . ?m :finish :goal", 7, true),
            ("?i :edge ?x . ?i :edge ?x", "?x :via* ?m . ?m :finish+ :goal", 9, false),
            ("?i :hub ?x", "?x :via* ?m . ?m :finish+ :goal", 512, false),
            ("VALUES ?i { :s0 :s0 } ?i :edge ?x", "?x :via* ?m . ?m :finish+ :goal", 10, false),
        ] {
            let body = format!("{edges} . {path}");
            // Only rewrite the path. The same predicate in the producer
            // must remain an ordinary BGP edge for its original order.
            let reference = format!("{edges} . {}", path.replace(":via", "(:via|:missing)"));
            let (expected, ordinary) = run(&reference, "");
            assert!(!ordinary.contains("path-source-probe"), "{ordinary}");
            let (rows, plan) = run(&body, "");
            assert_eq!(plan.contains("path-source-probe"), probed, "{body}: {plan}");
            assert_eq!(rows.len(), count, "{body}");
            assert_eq!(rows, expected, "{body}");
            assert_eq!(run(&body, "OFFSET 2 LIMIT 5").0,
                       rows.into_iter().skip(2).take(5).collect::<Vec<_>>(), "{body}");
        }
        // A leading inverse companion would be ordered by its leaf.
        let inverse = "?y :owner ?i . ?i :edge ?x . ?x :via* ?m . ?m :finish+ :goal";
        assert_eq!(run(inverse, "").0, run(&inverse.replace(":via", "(:via|:missing)"), "").0);
    }
}

#[test]
fn sparse_witness_pairs_precede_wide_scans_within_budget() {
    use triplelight::exec::{MemoryBudget, Options, QueryErrorKind, query_with};
    let graph = path_star_graph();
    let budget = MemoryBudget::new(12288);
    let run = |leaf: &str| {
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{
            ?i :edge ?x . ?i :{leaf} ?y . ?x :via* ?m . ?m :finish+ :goal
        }}");
        let result = query_with(&graph, &q, &Options { memory_budget: Some(&budget), ..Default::default() });
        assert_eq!(budget.used(), 0);
        result
    };
    assert_eq!(run("wide").unwrap_err().kind, QueryErrorKind::ResourceLimit);
    let QueryResult::Solutions { rows, .. } = run("peer").unwrap() else { panic!("SELECT") };
    assert_eq!(rows.len(), 14);
}

#[test]
fn a_depleted_sparse_replay_discards_every_provisional_row() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, plan_trace, query_with};
    let mut nt = String::from("<urn:a> <urn:end> <urn:goal> .\n<urn:b> <urn:end> <urn:goal> .\n");
    for i in 0..512 {
        let x = match i { 0 => "a", 1 => "branch", _ => "unrelated" };
        writeln!(nt, "<urn:i{i}> <urn:edge> <urn:{x}> .").unwrap();
    }
    // Both proofs fit. Only forward replay sees the dead edges, and
    // the second run exceeds the 512 visits allowed by this producer.
    for (p, n) in [("near", 480), ("late", 600)] {
        for key in ["a", "b"] { writeln!(nt, "<urn:branch> <urn:{p}> <urn:{key}> .").unwrap() }
        for i in 0..n { writeln!(nt, "<urn:branch> <urn:{p}> <urn:dead{i}> .").unwrap() }
    }
    let graph = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let memory = MemoryBudget::new(256 * 1024);
    let run = |p: &str| {
        let q = format!("PREFIX : <urn:> SELECT ?i ?x WHERE {{ ?i :edge ?x . ?x :{p}*/:end+ :goal }}");
        let opts = Options { memory_budget: Some(&memory), ..Default::default() };
        let (answer, trace) = plan_trace::capture(|| query_with(&graph, &q, &opts).unwrap());
        assert_eq!(memory.used(), 0);
        let QueryResult::Solutions { rows, .. } = answer else { panic!("SELECT") };
        assert!(trace.iter().any(|s| s.contains("strategy=path-source-probe ")));
        assert_eq!(trace.iter().any(|s| s.contains("strategy=path-sources ")), p == "near");
        rows
    };
    let expected = run("near");
    assert_eq!(expected.len(), 3);
    assert_eq!(expected[1], expected[2]);
    assert_eq!(run("late"), expected);
}
