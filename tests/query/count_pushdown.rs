use triplelight_rdf::{NamedNode, Term, Triple};
use triplelight::{
    exec::{QueryErrorKind, QueryResult, query},
    model::{Perm, TermId, TripleBatch},
    storage::{Dictionary, MemorySnapshot, Snapshot, StorageError},
};
use std::sync::atomic::{AtomicUsize, Ordering};
fn n(x: &str) -> NamedNode {
    NamedNode::new(format!("urn:{x}")).unwrap()
}
fn graph() -> MemorySnapshot {
    MemorySnapshot::from_triples(
        [
            ("a", "p", "x"),
            ("a", "p", "y"),
            ("a", "p", "a"),
            ("b", "p", "x"),
            ("a", "q", "z"),
            ("b", "q", "z"),
            ("c", "q", "z"),
        ]
        .into_iter()
        .map(|(s, p, o)| Triple::new(n(s), n(p), n(o))),
    )
}
fn scalar<S: Snapshot>(s: &S, q: &str) -> u64 {
    let QueryResult::Solutions { rows, .. } = query(s, q).unwrap() else {
        panic!("expected solutions")
    };
    assert_eq!(rows.len(), 1);
    let Some(Term::Literal(v)) = &rows[0][0] else {
        panic!("expected count")
    };
    v.value().parse().unwrap()
}
struct IndexOnly {
    inner: MemorySnapshot,
    scans: AtomicUsize,
    fail_count: bool,
    fail_seek: bool,
}
impl Dictionary for IndexOnly {
    fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> {
        self.inner.lookup(t)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.inner.resolve(id)
    }
    fn with_term(
        &self,
        id: TermId,
        f: &mut dyn FnMut(triplelight_rdf::TermRef<'_>),
    ) -> Result<(), StorageError> {
        self.inner.with_term(id, f)
    }
}
impl Snapshot for IndexOnly {
    fn scan<'a>(
        &'a self,
        p: Perm,
        k: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.scans.fetch_add(1, Ordering::Relaxed);
        self.inner.scan(p, k)
    }
    fn count(&self, p: Perm, k: &[TermId]) -> Result<u64, StorageError> {
        if self.fail_count {
            Err(StorageError::new(
                std::io::ErrorKind::PermissionDenied,
                "count probe failed",
            ))
        } else {
            self.inner.count(p, k)
        }
    }
    fn seek(&self, p: Perm, k: &[TermId], t: TermId) -> Result<Option<TermId>, StorageError> {
        if self.fail_seek {
            Err(StorageError::new(
                std::io::ErrorKind::PermissionDenied,
                "seek probe failed",
            ))
        } else {
            self.inner.seek(p, k, t)
        }
    }
}
fn indexed() -> IndexOnly {
    IndexOnly {
        inner: graph(),
        scans: AtomicUsize::new(0),
        fail_count: false,
        fail_seek: false,
    }
}
#[test]
fn single_pattern_counts_distinct_and_unbound_use_index_only() {
    let s = indexed();
    for (q, want) in [
        ("SELECT (COUNT(*) AS ?n) WHERE {?s ?p ?o}", 7),
        ("SELECT (COUNT(DISTINCT *) AS ?n) WHERE {?s <urn:p> ?o}", 4),
        ("SELECT (COUNT(?s) AS ?n) WHERE {?s <urn:p> ?o}", 4),
        ("SELECT (COUNT(DISTINCT ?s) AS ?n) WHERE {?s <urn:p> ?o}", 2),
        ("SELECT (COUNT(DISTINCT ?o) AS ?n) WHERE {?s <urn:p> ?o}", 3),
        ("SELECT (COUNT(DISTINCT ?p) AS ?n) WHERE {?s ?p ?o}", 2),
        ("SELECT (COUNT(?missing) AS ?n) WHERE {?s ?p ?o}", 0),
        (
            "SELECT (COUNT(DISTINCT ?missing) AS ?n) WHERE {?s ?p ?o}",
            0,
        ),
        ("SELECT (COUNT(*) AS ?n) WHERE {?s <urn:absent> ?o}", 0),
        ("SELECT (COUNT(*) AS ?n) WHERE {<urn:a> <urn:p> <urn:x>}", 1),
        ("SELECT (COUNT(*) AS ?n) WHERE {<urn:z> <urn:p> <urn:x>}", 0),
        ("SELECT (COUNT(*) AS ?n) WHERE {}", 1),
    ] {
        assert_eq!(scalar(&s, q), want, "{q}");
    }
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(*) AS ?n) WHERE {?a <urn:p> ?b . ?x <urn:q> ?y}"
        ),
        12
    );
    assert_eq!(s.scans.load(Ordering::Relaxed), 0);
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(*) AS ?n) WHERE {?a <urn:p> ?b . ?a <urn:q> ?c}"
        ),
        4
    );
    // A star (any join on one variable) is counted from range counts too; a chain on two still scans.
    assert_eq!(s.scans.load(Ordering::Relaxed), 0);
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(*) AS ?n) WHERE {?a <urn:p> ?b . ?b <urn:q> ?c . ?c ?r ?d}"
        ),
        0
    );
    assert!(s.scans.load(Ordering::Relaxed) > 0);
}
#[test]
fn star_counts_match_the_evaluator() {
    // Subjects 0..40 with 0-3 values per predicate, objects shared, so centers in both positions, empty products and
    // repeated leaf values all occur.
    let mut triples = Vec::new();
    for s in 0..40u32 {
        for (k, p) in ["p", "q", "r"].iter().enumerate() {
            for j in 0..(s * (k as u32 + 3)) % 4 {
                triples.push(Triple::new(n(&format!("s{s}")), n(p), n(&format!("o{}", (s + j) % 7))));
            }
        }
        triples.push(Triple::new(n(&format!("o{}", s % 7)), n("t"), n(&format!("s{s}"))));
    }
    let snap = MemorySnapshot::from_triples(triples);
    let bgps = [
        "?c <urn:p> ?x . ?c <urn:q> ?y",
        "?c <urn:p> ?x . ?c <urn:q> ?y . ?c <urn:r> ?z",
        "?c <urn:p> <urn:o3> . ?c <urn:q> ?y",
        "?c <urn:p> ?x . ?c ?p ?y",
        "?c <urn:p> ?x . ?w <urn:t> ?c",
        "?x <urn:p> ?c . ?y <urn:q> ?c . ?c <urn:t> ?z",
        "?c <urn:p> ?x . ?c <urn:absent> ?y",
        "?c <urn:p> <urn:o1> . ?c <urn:q> <urn:o1>",
    ];
    for bgp in bgps {
        for agg in ["COUNT(*)", "COUNT(?c)", "COUNT(DISTINCT ?c)", "COUNT(DISTINCT ?x)", "COUNT(?y)"] {
            let pushed = format!("SELECT ({agg} AS ?n) WHERE {{ {bgp} }}");
            let evaluated = format!("SELECT ({agg} AS ?n) WHERE {{ {{ SELECT * WHERE {{ {bgp} }} }} }}");
            assert_eq!(scalar(&snap, &pushed), scalar(&snap, &evaluated), "{pushed}");
        }
    }
}
#[test]
fn prefix_groups_preserve_counts_duplicates_and_unbound_keys() {
    let s = indexed();
    let QueryResult::Solutions{vars,rows}=query(&s,"SELECT ?s (COUNT(*) AS ?n) (COUNT(DISTINCT ?o) AS ?d) (COUNT(DISTINCT ?s) AS ?one) WHERE {?s <urn:p> ?o} GROUP BY ?s").unwrap()else{unreachable!()};
    let col = |name: &str| vars.iter().position(|v| v.as_str() == name).unwrap();
    let mut values: Vec<_> = rows
        .iter()
        .map(|r| {
            (
                r[col("s")].as_ref().unwrap().to_string(),
                r[col("n")].as_ref().unwrap().to_string(),
                r[col("d")].as_ref().unwrap().to_string(),
                r[col("one")].as_ref().unwrap().to_string(),
            )
        })
        .collect();
    values.sort();
    assert_eq!(values.len(), 2);
    assert!(values[0].0.contains("urn:a"));
    for (row, n) in values.iter().zip([3, 1]) {
        assert_eq!(row.1, triplelight_rdf::Literal::from(n).to_string());
        assert_eq!(row.2, row.1);
        assert_eq!(row.3, triplelight_rdf::Literal::from(1).to_string());
    }
    let QueryResult::Solutions { rows, .. } = query(
        &s,
        "SELECT ?missing (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o} GROUP BY ?missing",
    )
    .unwrap() else {
        unreachable!()
    };
    assert_eq!(rows.len(), 1);
    assert!(rows[0][0].is_none());
    let QueryResult::Solutions { rows, .. } = query(
        &s,
        "SELECT ?s (COUNT(*) AS ?n) WHERE {?s <urn:absent> ?o} GROUP BY ?s",
    )
    .unwrap() else {
        unreachable!()
    };
    assert!(rows.is_empty());
    assert_eq!(s.scans.load(Ordering::Relaxed), 0);
}
#[test]
fn factorized_counts_equal_materialized_bag_sizes_for_many_graphs() {
    for seed in 0..16u64 {
        let mut rng = seed + 1;
        let mut triples = Vec::new();
        for i in 0..60 {
            rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1);
            triples.push(Triple::new(
                n(&format!("v{}", rng % 7)),
                n(if i % 2 == 0 { "p" } else { "q" }),
                n(&format!("v{}", (rng >> 32) % 7)),
            ));
        }
        let s = MemorySnapshot::from_triples(triples);
        for bgp in [
            "?a <urn:p> ?b . ?b <urn:q> ?c",
            "?a <urn:p> ?b . ?b <urn:q> ?c . ?c <urn:p> ?a",
            "?a <urn:p> ?b . ?x <urn:q> ?y",
            "?a <urn:p> ?b . ?a <urn:p> ?b",
        ] {
            let QueryResult::Solutions { rows, .. } =
                query(&s, &format!("SELECT * WHERE {{{bgp}}}")).unwrap()
            else {
                unreachable!()
            };
            for agg in ["COUNT(*)", "COUNT(DISTINCT *)", "COUNT(?a)"] {
                assert_eq!(
                    scalar(&s, &format!("SELECT ({agg} AS ?n) WHERE {{{bgp}}}")),
                    rows.len() as u64,
                    "seed={seed} {agg} {bgp}"
                );
            }
        }
    }
}
#[test]
fn unsupported_algebra_and_repeated_variables_keep_semantics() {
    let s = graph();
    assert_eq!(
        scalar(&s, "SELECT (COUNT(*) AS ?n) WHERE {?x <urn:p> ?x}"),
        1
    );
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o FILTER(?s != ?o)}"
        ),
        3
    );
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(DISTINCT ?s) AS ?n) WHERE {?s <urn:p> ?o . ?s <urn:q> ?z}"
        ),
        2
    );
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(*) AS ?n) WHERE {{SELECT DISTINCT ?s WHERE {?s <urn:p> ?o}}}"
        ),
        2
    );
}
#[test]
fn index_failures_do_not_become_zero_aggregates() {
    let mut s = indexed();
    s.fail_count = true;
    let err = query(&s, "SELECT (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o}").unwrap_err();
    assert_eq!(err.kind, QueryErrorKind::Storage);
    assert!(err.message.contains("count probe failed"));
    let mut s = indexed();
    s.fail_seek = true;
    let err = query(
        &s,
        "SELECT (COUNT(DISTINCT ?s) AS ?n) WHERE {?s <urn:p> ?o}",
    )
    .unwrap_err();
    assert_eq!(err.kind, QueryErrorKind::Storage);
    assert!(err.message.contains("seek probe failed"));
}

#[test]
fn counted_results_keep_projection_under_limit_and_distinct() {
    let s = graph();
    let QueryResult::Solutions { vars, rows } = query(
        &s,
        "SELECT DISTINCT (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o} LIMIT 1",
    )
    .unwrap() else {
        unreachable!()
    };
    assert_eq!(vars.len(), 1);
    assert_eq!(vars[0].as_str(), "n");
    assert_eq!(rows.len(), 1);
    assert_eq!(rows[0][0], Some(triplelight_rdf::Literal::from(4).into()));
    let QueryResult::Solutions { vars, rows } =
        query(&s, "SELECT (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o} LIMIT 0").unwrap()
    else {
        unreachable!()
    };
    assert_eq!(vars.len(), 1);
    assert!(rows.is_empty());
}
#[test]
fn distinct_counts_preserve_literal_lexical_and_datatype_identity() {
    let one = triplelight_rdf::Literal::new_typed_literal("1", triplelight_rdf::vocab::xsd::INT);
    let zero_one = triplelight_rdf::Literal::new_typed_literal("01", triplelight_rdf::vocab::xsd::INT);
    let integer = triplelight_rdf::Literal::new_typed_literal("1", triplelight_rdf::vocab::xsd::INTEGER);
    let s = MemorySnapshot::from_triples([
        Triple::new(n("a"), n("p"), one.clone()),
        Triple::new(n("a"), n("p"), zero_one),
        Triple::new(n("a"), n("p"), integer),
        Triple::new(n("b"), n("p"), one),
    ]);
    assert_eq!(
        scalar(
            &s,
            "SELECT (COUNT(DISTINCT ?o) AS ?n) WHERE {?s <urn:p> ?o}"
        ),
        3
    );
    assert_eq!(
        scalar(&s, "SELECT (COUNT(*) AS ?n) WHERE {?s <urn:p> ?o}"),
        4
    );
}
/// A star of `?x p o` lists only is counted as the size of the lists' intersection (`count_star`, scan the smallest
/// and seek the rest): three lists of different sizes, in memory and on disk, small enough to stay on one thread and
/// large enough to split across workers, against a plain set intersection; an empty list gives zero.
#[test]
fn a_star_of_center_lists_counts_their_intersection() {
    use std::collections::BTreeSet;
    for subjects in [3_000u64, 100_000] {
        let (a, b, c) = (|x: u64| x.is_multiple_of(2), |x: u64| x.is_multiple_of(3), |x: u64| x % 5 != 1);
        let mut nt = String::new();
        for x in 0..subjects {
            if a(x) { nt.push_str(&format!("<urn:s{x}> <urn:a> <urn:A> .\n")) }
            if b(x) { nt.push_str(&format!("<urn:s{x}> <urn:b> <urn:B> .\n")) }
            if c(x) { nt.push_str(&format!("<urn:s{x}> <urn:c> <urn:C> .\n")) }
        }
        nt.push_str("<urn:E> <urn:b> <urn:B> .\n"); // urn:E exists, but nothing has `urn:a urn:E`
        let memory = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
        let dir = std::env::temp_dir().join(format!("triplelight-star-lists-{subjects}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        triplelight::storage::write_disk_snapshot(&dir, &memory).unwrap();
        let disk = triplelight::storage::DiskSnapshot::open(&dir).unwrap();
        let set = |f: &dyn Fn(u64) -> bool| (0..subjects).filter(|&x| f(x)).collect::<BTreeSet<u64>>();
        let want = set(&a).intersection(&set(&b)).filter(|&&x| c(x)).count() as u64;
        let q = "SELECT (COUNT(*) AS ?n) WHERE { ?x <urn:c> <urn:C> . ?x <urn:a> <urn:A> . ?x <urn:b> <urn:B> }";
        let distinct = "SELECT (COUNT(DISTINCT ?x) AS ?n) WHERE { ?x <urn:a> <urn:A> . ?x <urn:c> <urn:C> . ?x <urn:b> <urn:B> }";
        let empty = "SELECT (COUNT(*) AS ?n) WHERE { ?x <urn:a> <urn:E> . ?x <urn:b> <urn:B> }";
        fn check<S: Snapshot>(snap: &S, name: &str, queries: [(&str, u64); 3]) {
            for (q, want) in queries { assert_eq!(scalar(snap, q), want, "{name}: {q}") }
        }
        let queries = [(q, want), (distinct, want), (empty, 0)];
        check(&memory, &format!("memory {subjects}"), queries);
        check(&disk, &format!("disk {subjects}"), queries);
        drop(disk);
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

/// Count and emit the same unary intersection. The extra leaf variable
/// and the hidden witness both change the multiplicity of a center.
#[cfg(unix)]
#[test]
fn packed_unary_intersection_preserves_witnesses_slices_and_typed_values() {
    use std::fmt::Write;
    use triplelight::exec::{MemoryBudget, Options, query_with};
    use triplelight::storage::{DiskSnapshot, write_disk_snapshot};

    fn rows(graph: &impl Snapshot, query: &str) -> Vec<Vec<Option<Term>>> {
        let text = format!("PREFIX : <urn:> SELECT {query}");
        let budget = MemoryBudget::new(32 << 20);
        let options = Options {
            memory_budget: Some(&budget),
            ..Default::default()
        };
        let QueryResult::Solutions { rows, .. } = query_with(graph, &text, &options).unwrap() else {
            panic!("{text}")
        };
        assert_eq!(budget.used(), 0);
        rows
    }

    const N: usize = 3073;
    let mut nt = String::new();
    for i in 0..N {
        let x = format!("<urn:x{i:04}>");
        writeln!(nt, "<urn:root> <urn:all> {x} .").unwrap();
        writeln!(nt, "{x} <urn:leaf> \"a\"@en .").unwrap();
        if i % 2 == 0 {
            writeln!(nt, "{x} <urn:two> <urn:yes> .").unwrap();
        }
        if i % 3 == 0 {
            writeln!(nt, "{x} <urn:three> <urn:yes> .").unwrap();
        }
        if i % 4 == 0 {
            writeln!(nt, "{x} <urn:leaf> \"b\"@fr .").unwrap();
        }
    }
    let memory = MemorySnapshot::from_ntriples(nt.as_bytes()).unwrap();
    let dir = std::env::temp_dir().join(format!("rdf-packed-bags-{}", std::process::id()));
    write_disk_snapshot(&dir, &memory).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    let patterns = "?x :two :yes . ?x :three :yes . :root :all ?x";
    let n = N.div_ceil(6);
    let twice = N.div_ceil(12);
    for (body, expected) in [
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y }}"),
            n + twice,
        ),
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y . ?x :leaf [] }}"),
            n + 3 * twice,
        ),
        (
            format!("?x WHERE {{ {patterns} . ?x :leaf ?hidden . ?x :two :yes }}"),
            n + twice,
        ),
        (
            format!("DISTINCT ?x WHERE {{ {patterns} . ?x :leaf ?hidden }}"),
            n,
        ),
        (
            format!("?x ?y WHERE {{ {patterns} . ?x :leaf ?y }} ORDER BY ?x ?y OFFSET 11 LIMIT 37"),
            37,
        ),
    ] {
        let mut want = rows(&memory, &body);
        let mut got = rows(&disk, &body);
        assert_eq!(want.len(), expected);
        if !body.contains("ORDER BY") {
            let key = |row: &Vec<Option<Term>>| {
                row.iter()
                    .map(|v| v.as_ref().unwrap().to_string())
                    .collect::<Vec<_>>()
            };
            want.sort_by_cached_key(key);
            got.sort_by_cached_key(key);
        }
        assert_eq!(got, want, "{body}");
    }
    for (body, count) in [
        (patterns.to_string(), n),
        (format!("{patterns} . ?x :leaf []"), n + twice),
    ] {
        let query = format!("(COUNT(*) AS ?n) WHERE {{ {body} }}");
        assert_eq!(
            rows(&disk, &query),
            vec![vec![Some(Term::from(triplelight_rdf::Literal::from(
                count as i64
            )))]]
        );
    }
    drop(disk);
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn distinct_solutions_count_variables_and_keep_witness_multiplicity_for_plain_count() {
    use triplelight::exec::{Options, query_with};
    let snap = graph();
    // The same object x is witnessed by two subjects. For two p steps
    // sharing a subject, b contributes a second (x,x) mapping.
    for (body, distinct, total) in [
        ("[] :p ?o", 3, 4),
        ("?s :p []", 2, 4),
        ("[] :p []", 1, 4),
        ("[] :missing []", 0, 0),
        ("?s :p ?o", 4, 4),
        ("_:x :p ?o . _:x :p ?v", 9, 10),
        ("?s :p/^:p ?o", 4, 6),
        ("{ [] :p ?_o } UNION { [] :p ?_o }", 3, 8),
        ("VALUES (?u ?v) { (:x UNDEF) (UNDEF :x) (:x UNDEF) }", 2, 3),
    ] {
        let q = format!("PREFIX : <urn:> SELECT (COUNT(DISTINCT *) AS ?d) (COUNT(*) AS ?n) WHERE {{ {body} }}");
        for (general_group, count_pushdown) in [(false, true), (false, false), (true, false)] {
            let opts = Options { general_group, count_pushdown, ..Default::default() };
            let QueryResult::Solutions { rows, .. } = query_with(&snap, &q, &opts).unwrap() else { panic!("{q}") };
            let want: Vec<_> = [distinct, total].map(|n| Some(Term::from(triplelight_rdf::Literal::from(i64::from(n))))).into();
            assert_eq!(rows, [want], "{q}, general={general_group}, pushdown={count_pushdown}");
        }
    }
}

#[test]
fn distinct_solution_groups_match_general_across_spill_and_unbound_keys() {
    use triplelight::exec::{MemoryBudget, Options, query_with};
    let snap = graph();
    let scratch = std::env::temp_dir().join(format!("tl-count-mappings-{}", std::process::id()));
    std::fs::create_dir_all(&scratch).unwrap();
    // A singleton, a repeated mapping, then groups with several distinct
    // mappings. Projection, hidden witnesses and lexical identity matter.
    for q in [
        r#"SELECT ?g ?k (COUNT(DISTINCT *) AS ?n) (COUNT(*) AS ?m) WHERE {
             VALUES (?k ?x ?g) { (1 0 1) (1 0 2) (1 0 2) (1 0 3) (1 1 3) (1 0 3)
              (UNDEF "01"^^<http://www.w3.org/2001/XMLSchema#integer> 4)
              (UNDEF 1 4) (UNDEF UNDEF 4) }
           } GROUP BY ?g ?k"#,
        "SELECT ?s ?o (COUNT(DISTINCT *) AS ?d) WHERE { { ?s <urn:p> ?o } UNION { ?s <urn:p> ?o } } GROUP BY ?o ?s",
        "SELECT ?s (COUNT(DISTINCT *) AS ?d) (COUNT(*) AS ?n) WHERE { ?s <urn:p> [] } GROUP BY ?s",
        // Reordered contiguous keys, sparse keys and repeated mappings
        // exercise independent whole-solution, term and expression sets.
        r#"SELECT ?g ?k (COUNT(DISTINCT *) AS ?n) (COUNT(*) AS ?m) (SUM(?v) AS ?sum) WHERE {
             VALUES (?k ?g ?v) { (2 1 10) (1 1 20) (2 1 10) (2 UNDEF 30) (2 1 40) }
           } GROUP BY ?g ?k"#,
        r#"SELECT ?g ?k (COUNT(DISTINCT *) AS ?n) (COUNT(DISTINCT ?v) AS ?m)
             (SUM(DISTINCT (?v + 1)) AS ?sum) WHERE {
             VALUES (?k ?g ?v ?u) { (2 1 10 5) (1 1 20 5) (2 1 10 6) (2 UNDEF 30 4) (2 1 40 6) }
           } GROUP BY ?g ?k"#,
        r#"SELECT ?g ?k (COUNT(*) AS ?n) (COUNT(?v) AS ?count) (COUNT(DISTINCT ?v) AS ?d) WHERE {
             VALUES (?k ?v ?g) { (1 UNDEF 1) (2 2 1) (2 2 1) (3 2 1) (3 UNDEF 1) (4 UNDEF 1) (5 1 1) }
           } GROUP BY ?g ?k"#,
        r#"SELECT ?g ?k ?z (COUNT(*) AS ?n) (SUM(?v) AS ?sum) WHERE {
             VALUES (?k ?v ?g ?z) { (1 2 1 1) (2 3 1 1) (3 2 1 1) (2 2 1 1) (2 1 1 UNDEF) }
           } GROUP BY ?z ?g ?k"#,
        r#"SELECT ?g ?k (COUNT(*) AS ?n) (SUM(?v + 1) AS ?sum) WHERE {
             VALUES (?k ?v ?g) { (2 10 1) (1 20 1) (2 10 1) (2 30 UNDEF) (2 40 1) }
           } GROUP BY ?g ?k"#,
    ] {
        let opts = Options { general_group: true, count_pushdown: false, ..Default::default() };
        let want = query_with(&snap, q, &opts).unwrap();
        for spill in [false, true] {
            let mut budget = MemoryBudget::new(8 << 20);
            if spill { budget = budget.with_scratch_dir(&scratch).with_spill_rows(2) }
            let opts = Options { count_pushdown: false, memory_budget: Some(&budget), ..Default::default() };
            let got = query_with(&snap, q, &opts).unwrap();
            assert_eq!(format!("{got:?}"), format!("{want:?}"), "{q}, spill={spill}");
            assert_eq!(budget.used(), 0);
        }
    }
    assert_eq!(std::fs::read_dir(&scratch).unwrap().count(), 0);
    std::fs::remove_dir(&scratch).unwrap();
}
