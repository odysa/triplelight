//! The SELECT and grounded-path suites share only the test dictionary
//! and reader. Their query fixtures and answer oracles are independent.
mod fixture;
mod grounded;
mod weighted_path;
use super::*;
use fixture::{MemSnap, int, iri};

fn fixture_snap() -> MemSnap {
    let mut triples = Vec::new();
    for p in 0..8 {
        let prod = iri(&format!("urn:p{p}"));
        let cat = iri(&format!("urn:c{}", p % 3));
        triples.push((prod.clone(), iri("urn:cat"), cat));
        triples.push((prod.clone(), iri("urn:score"), int(p as i64 * 10)));
        // Multiple offers per product to create duplicate projections and repeated EXISTS keys.
        for o in 0..12 {
            let offer = iri(&format!("urn:o{p}_{o}"));
            triples.push((offer.clone(), iri("urn:product"), prod.clone()));
            triples.push((offer, iri("urn:price"), int((p * 10 + o) as i64)));
        }
        if p % 2 == 0 {
            triples.push((
                prod.clone(),
                iri("urn:feat"),
                iri(&format!("urn:f{}", p % 4)),
            ));
            triples.push((prod.clone(), iri("urn:tag"), iri("urn:hot")));
        }
        if p % 3 == 0 {
            triples.push((prod, iri("urn:opt"), iri(&format!("urn:f{}", p % 4))));
        }
    }
    MemSnap::new(&triples)
}

fn assert_flat_select_matches_general(snap: &MemSnap, sparql: &str, expect_flat: bool) {
    let q = crate::sparql::parse_query(sparql, None).unwrap();
    let Query::Select { pattern, .. } = &q else {
        panic!("expected SELECT")
    };
    let opts = Options {
        raw_ids: true,
        ..Options::default()
    };
    let views = Views::new(None, snap as &dyn Snapshot, None, None, &[]).unwrap();
    let mut ctx = Ctx::for_query(
        snap,
        None,
        &views,
        Vec::new(),
        &q,
        &opts,
        udf::QueryExtensions::default(),
        path::CsrLimits::default(),
    );
    fn projected(p: &GraphPattern) -> Option<&Vec<Variable>> {
        match p {
            GraphPattern::Project { variables, .. } => Some(variables),
            GraphPattern::Slice { inner, .. }
            | GraphPattern::Distinct { inner }
            | GraphPattern::Reduced { inner } => projected(inner),
            _ => None,
        }
    }
    let vars = projected(pattern)
        .cloned()
        .unwrap_or_else(|| ctx.collect_visible(pattern));
    ctx.register_all(pattern);

    let flat = ctx.try_flat_select(pattern, &vars);
    assert_eq!(
        flat.is_some(),
        expect_flat,
        "unexpected flat fast-path eligibility for: {sparql}"
    );
    if let Some(flat_sol) = flat {
        let rows = ctx.eval(pattern, vec![ctx.empty_row()]);
        let idx: Vec<usize> = vars.iter().map(|v| ctx.var(v)).collect();
        let mut ids = Vec::with_capacity(rows.len() * idx.len());
        for r in &rows {
            for &i in &idx {
                ids.push(r[i]);
            }
        }
        assert_eq!(flat_sol.vars, vars, "vars mismatch for: {sparql}");
        assert_eq!(
            flat_sol.rows,
            rows.len(),
            "row count mismatch for: {sparql}"
        );
        assert_eq!(flat_sol.ids, ids, "ids mismatch for: {sparql}");
    }
}

#[test]
fn sampled_competitors_preserve_unsampled_matches_and_order_sensitive_plans() {
    let mut triples = Vec::new();
    for i in 0..768 {
        let s = iri(&format!("urn:s{i}"));
        triples.push((s.clone(), iri("urn:lead"), int(1)));
        // The first row suggests expanding the large edge first. The
        // sampled rows all miss the rare edge, but its final match counts.
        if i != 0 {
            for value in 0..5 {
                triples.push((s.clone(), iri("urn:expand"), int(value)));
            }
        }
        if i == 0 || i == 767 {
            triples.push((s, iri("urn:rare"), int(1)));
        }
        triples.push((iri(&format!("urn:outside{i}")), iri("urn:rare"), int(2)));
    }
    let snap = MemSnap::new(&triples);
    let body = "?s <urn:lead> ?seed . ?s <urn:expand> ?out . ?s <urn:rare> ?flag";
    let select = format!("SELECT ?s ?flag WHERE {{ {body} }}");
    let (answer, trace) = plan_trace::capture(|| query(&snap, &select).unwrap());
    let QueryResult::Solutions { rows, .. } = answer else {
        unreachable!()
    };
    assert_eq!(rows, vec![vec![Some(iri("urn:s767")), Some(int(1))]; 5]);
    assert!(
        trace
            .iter()
            .any(|t| t.contains("sampled_steps=1") && t.contains("order=0,2,1")),
        "{trace:?}"
    );
    for sql in [
        format!("{select} LIMIT 2"),
        format!("{select} ORDER BY ?flag"),
        format!("SELECT DISTINCT ?s ?flag WHERE {{ {body} }}"),
        format!("SELECT ?s ?flag WHERE {{ {body} FILTER(?flag = 1) }}"),
    ] {
        let (_, trace) = plan_trace::capture(|| query(&snap, &sql).unwrap());
        assert!(
            trace.iter().all(|t| !t.contains("sampled_steps=")),
            "{sql}: {trace:?}"
        );
    }
}

#[test]
fn sampled_semijoin_prunes_before_expansion_but_keeps_guard_multiplicity() {
    let mut triples = Vec::new();
    for i in 0..400 {
        let s = iri(&format!("urn:s{i}"));
        // Two input bindings per key. Each has four incoming edges,
        // and the last quarter of keys has twenty outgoing ones.
        for v in 0..2 {
            triples.push((s.clone(), iri("urn:lead"), int(v)));
        }
        for v in 0..4 {
            triples.push((iri(&format!("urn:from{v}")), iri("urn:in"), s.clone()));
        }
        if i >= 300 {
            for v in 0..20 {
                triples.push((s.clone(), iri("urn:out"), int(v)));
            }
        }
    }
    let snap = MemSnap::new(&triples);
    let sql = "SELECT ?s ?v WHERE { ?s <urn:lead> ?k . ?x <urn:in> ?s . ?s <urn:out> ?v }";
    let (answer, trace) = plan_trace::capture(|| query(&snap, sql).unwrap());
    assert!(
        trace
            .iter()
            .any(|t| t.contains("semijoin=2") && t.contains("pruned=600")),
        "{trace:?}"
    );
    let QueryResult::Solutions { rows, .. } = answer else {
        unreachable!()
    };
    let mut counts = HashMap::new();
    for row in rows {
        *counts.entry(row).or_insert(0) += 1;
    }
    assert_eq!(counts.len(), 2000);
    for i in 300..400 {
        for v in 0..20 {
            assert_eq!(
                counts[&vec![Some(iri(&format!("urn:s{i}"))), Some(int(v))]],
                8
            );
        }
    }
}

#[test]
fn flat_select_matches_general_path_across_shapes() {
    let snap = fixture_snap();
    let flat_queries = [
        "SELECT ?p WHERE { ?p <urn:cat> <urn:c0> . ?p <urn:tag> <urn:hot> }",
        "SELECT DISTINCT ?p WHERE { ?p <urn:tag> <urn:hot> . ?p <urn:cat> <urn:c0> } LIMIT 1 OFFSET 1",
        "SELECT ?p WHERE { <urn:o0_0> <urn:product> ?p . ?p <urn:cat> <urn:c0> }",
        "SELECT ?p WHERE { ?p <urn:cat> <urn:absent> . ?p <urn:tag> <urn:hot> }",
        "SELECT ?p WHERE { ?p <urn:cat> ?c }",
        "SELECT ?p ?c WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s }",
        "SELECT ?p ?c ?s WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s }",
        "SELECT ?p ?missing WHERE { ?p <urn:cat> ?c }",
        "SELECT ?x WHERE {}",
        "SELECT ?p ?s WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s FILTER(?s > 20 && ?s < 60) }",
        "SELECT DISTINCT ?c WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c }",
        "SELECT REDUCED ?c ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c }",
        "SELECT DISTINCT ?c ?p ?s WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:score> ?s }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 5 LIMIT 17",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } LIMIT 0",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 500 LIMIT 10",
        "SELECT DISTINCT ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 2 LIMIT 4",
        "SELECT DISTINCT ?c ?s WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:score> ?s FILTER(?s >= 20) } OFFSET 1 LIMIT 3",
    ];
    for q in flat_queries {
        assert_flat_select_matches_general(&snap, q, true);
    }
    assert_flat_select_matches_general(
        &snap,
        "SELECT ?p WHERE { ?p <urn:score> ?s } ORDER BY ?s",
        false,
    );
    assert_flat_select_matches_general(&snap, "SELECT ?p WHERE { ?p <urn:cat> ?c } LIMIT 3", false);
}

#[test]
fn exists_batch_matches_row_by_row_for_repeated_keys_and_unbounds() {
    let snap = fixture_snap();
    let queries = [
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { ?p <urn:tag> <urn:hot> } }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { ?p <urn:tag> <urn:hot> } }",
        "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:feat> ?f FILTER EXISTS { ?p <urn:feat> ?f . ?p <urn:tag> <urn:hot> } }",
        "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:feat> ?f FILTER NOT EXISTS { ?p <urn:opt> ?f } }",
        "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p OPTIONAL { ?p <urn:opt> ?f } FILTER EXISTS { ?p <urn:feat> ?f } }",
        "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p OPTIONAL { ?p <urn:opt> ?f } FILTER NOT EXISTS { ?p <urn:feat> ?f } }",
        "SELECT ?p ?c WHERE { ?p <urn:cat> ?c FILTER EXISTS { ?p <urn:tag> <urn:hot> } }",
        "SELECT ?p ?c WHERE { ?p <urn:cat> ?c FILTER NOT EXISTS { ?p <urn:tag> <urn:hot> } }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { { ?p <urn:tag> <urn:hot> } UNION { ?p <urn:opt> ?f } } }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { { ?p <urn:tag> <urn:hot> } UNION { ?p <urn:opt> ?f } } }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { <urn:p0> <urn:tag> <urn:hot> } }",
        "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { <urn:p0> <urn:tag> <urn:missing> } }",
    ];
    for sparql in queries {
        let q = crate::sparql::parse_query(sparql, None).unwrap();
        let Query::Select { pattern, .. } = &q else {
            panic!("expected SELECT")
        };
        let GraphPattern::Project { inner, .. } = pattern else {
            panic!("expected Project")
        };
        let GraphPattern::Filter {
            expr,
            inner: filter_inner,
        } = inner.as_ref()
        else {
            panic!("expected Filter")
        };

        let opts = Options::default();
        let views = Views::new(None, &snap as &dyn Snapshot, None, None, &[]).unwrap();
        let mut ctx = Ctx::for_query(
            &snap,
            None,
            &views,
            Vec::new(),
            &q,
            &opts,
            udf::QueryExtensions::default(),
            path::CsrLimits::default(),
        );
        ctx.register_all(pattern);

        let input_rows = ctx.eval(filter_inner, vec![ctx.empty_row()]);
        let batched = ctx
            .exists_batch(expr, &input_rows)
            .expect("exists_batch should handle query");
        let expected: Vec<Row> = input_rows
            .into_iter()
            .filter(|r| ctx.ebv(expr, r))
            .collect();
        assert_eq!(batched, expected, "exists_batch mismatch for: {sparql}");
    }
}
