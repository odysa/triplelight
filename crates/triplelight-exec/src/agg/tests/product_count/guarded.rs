//! A disconnected collection of unary restrictions plus at most
//! one private leaf on each root, tested through public evaluation.
use super::*;

const STAGE: &str = "strategy=count-product-guarded ";

fn shape(n: usize) -> String {
    format!("{} ?s0 <urn:q> 1 .", factors(n))
}

fn compare(snap: &MemSnap, q: &str, active: bool) {
    let generic = Options {
        count_pushdown: false,
        general_group: true,
        ..Options::default()
    };
    let (a, off) = plan_trace::capture(|| query_with(snap, q, &generic).unwrap());
    assert!(!off.iter().any(|line| line.contains(STAGE)));
    let (b, on) = plan_trace::capture(|| query_with(snap, q, &Options::default()).unwrap());
    assert_eq!(
        on.iter().filter(|line| line.contains(STAGE)).count(),
        usize::from(active),
        "{q}\n{on:#?}"
    );
    assert_eq!(sorted_rows(a), sorted_rows(b), "{q}");
}

fn exhaustive() {
    let blank = Term::BlankNode(triplelight_rdf::BlankNode::new("anon").unwrap());
    let s = iri("urn:s");
    let t = iri("urn:t");
    let one: Term = Literal::new_typed_literal("1", xsd::INTEGER).into();
    let other: Term = Literal::new_typed_literal("01", xsd::INTEGER).into();
    let facts = [
        (s.clone(), iri("urn:p"), one.clone()),
        (s.clone(), iri("urn:p"), other.clone()),
        (t.clone(), iri("urn:p"), one),
        (blank.clone(), iri("urn:p"), other),
        (s.clone(), iri("urn:g"), t.clone()),
        (t.clone(), iri("urn:g"), t.clone()),
        (blank.clone(), iri("urn:g"), t.clone()),
        (s.clone(), iri("urn:g"), blank),
    ];
    let choices = [
        "?r <urn:p> ?v . ?r <urn:g> <urn:t> . ?u <urn:p> ?w",
        "?r <urn:g> <urn:t> . ?r <urn:g> <urn:t> . ?u <urn:p> ?w",
        "?v <urn:p> ?r . <urn:s> <urn:p> ?r . ?u <urn:g> <urn:t>",
        "?r <urn:p> 1 . ?r <urn:g> <urn:t> . <urn:s> <urn:p> ?w",
        r#"?r <urn:p> "01"^^<http://www.w3.org/2001/XMLSchema#integer> .
           ?r <urn:g> <urn:t> . ?u <urn:p> ?w . ?u <urn:g> <urn:t>"#,
        "?r <urn:g> <urn:t> . <urn:s> <urn:g> ?r . ?t <urn:p> ?v . ?t <urn:g> <urn:t>",
    ]
    .map(scalar);
    for mask in 0..(1usize << facts.len()) {
        let mut triples = facts
            .iter()
            .enumerate()
            .filter(|(i, _)| mask & (1 << i) != 0)
            .map(|(_, f)| f.clone())
            .collect::<Vec<_>>();
        if let Some(f) = triples.first() {
            triples.push(f.clone());
        }
        let snap = MemSnap::new(triples);
        for q in &choices {
            compare(&snap, q, true);
        }
    }
}

fn declines() {
    let snap = graph(2);
    for body in [
        "?s <urn:p> ?v . ?s <urn:q> ?r . ?a <urn:p> ?b",
        "?s <urn:p> ?v . ?s <urn:p> ?v . ?a <urn:p> ?b",
        "?s <urn:p> ?s . ?s <urn:p> 1 . ?a <urn:p> ?b",
        "?s ?p ?v . ?s <urn:q> 1 . ?a <urn:p> ?b",
        "_:x <urn:p> ?v . _:x <urn:q> 1 . ?a <urn:p> ?b",
        "?s <urn:p> ?v . ?s <urn:q> 1 . <urn:s> <urn:q> 1",
        "?s <urn:p> ?v . ?s <urn:q> 1 . ?s <urn:p> 1",
        "?s <urn:p> ?v . ?s <urn:q> 1 . ?a <urn:p> ?b FILTER(?v = 1)",
        "?s <urn:p> ?v . ?s <urn:q> 1 . ?a <urn:p> ?b OPTIONAL { ?a <urn:q> ?c }",
    ] {
        compare(&snap, &scalar(body), false);
    }
    let body = shape(2);
    for text in [
        format!("SELECT (COUNT(DISTINCT *) AS ?n) {{ {body} }}"),
        format!("SELECT (COUNT(*) AS ?n) {{ {body} }} GROUP BY ?s0"),
        format!("SELECT (COUNT(*) = 4 AS ?n) {{ {body} }}"),
        format!("SELECT (<http://www.w3.org/2001/XMLSchema#decimal>(COUNT(*)) AS ?n) {{ {body} }}"),
        format!("SELECT (COUNT(?s0) AS ?n) {{ {body} }}"),
        format!("{} LIMIT 0", scalar(&body)),
    ] {
        compare(&snap, &text, false);
    }
    let one = graph(1);
    compare(&one, &scalar(&shape(15)), true);
    compare(&one, &scalar(&shape(16)), false);
}

fn admission() {
    let snap = graph(3);
    let q = scalar(&shape(2));
    let run = |b: &MemoryBudget| {
        let opts = Options {
            memory_budget: Some(b),
            ..Options::default()
        };
        plan_trace::capture(|| query_with(&snap, &q, &opts))
    };
    let large = MemoryBudget::new(1 << 20).with_accounting();
    let (got, log) = run(&large);
    assert_eq!(sorted_rows(got.unwrap()), vec![vec![Some(number(9))]]);
    let stage = log.iter().find(|line| line.contains(STAGE)).unwrap();
    let bytes = stage
        .split_whitespace()
        .find_map(|v| v.strip_prefix("descriptor_bytes="))
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let report = large.report().unwrap();
    assert_eq!(
        report.peak_reserved_bytes,
        bytes + size_of::<TermId>() as u64
    );
    assert_eq!(report.materialized_rows, 0);
    let budget = MemoryBudget::new(report.peak_reserved_bytes).with_accounting();
    let held = budget.try_charge(1).unwrap();
    let (fallback, rejected) = run(&budget);
    assert!(
        rejected
            .iter()
            .any(|line| line.contains(STAGE) && line.contains("outcome=budget"))
    );
    match fallback {
        Ok(answer) => assert_eq!(sorted_rows(answer), vec![vec![Some(number(9))]]),
        Err(error) => assert_eq!(error.kind, QueryErrorKind::ResourceLimit),
    }
    assert_eq!(budget.used(), 1);
    assert!(budget.report().unwrap().refusals > 0);
    drop(held);
    let (again, admitted) = run(&budget);
    assert_eq!(sorted_rows(again.unwrap()), vec![vec![Some(number(9))]]);
    assert!(
        admitted
            .iter()
            .any(|line| line.contains(STAGE) && line.contains("bits=4 "))
    );
    assert_eq!(budget.used(), 0);
}

#[test]
fn guarded_products() {
    const CHILD: &str = "TL_TEST_GUARDED_CHILD";
    let Ok(mode) = std::env::var(CHILD) else {
        let name = std::thread::current().name().unwrap().to_owned();
        for label in ["off", "wide", "direct", "guarded", "both"] {
            let mut command = Command::new(std::env::current_exe().unwrap());
            command
                .args(["--exact", &name, "--nocapture"])
                .env(CHILD, label)
                .env_remove("TL_FACTOR_COUNT")
                .env_remove("TL_FACTOR_PRODUCT")
                .env_remove("TL_OPTIONAL_MASS")
                .env_remove("TL_OPTIONAL_ROOTS");
            if matches!(label, "guarded" | "both") {
                command.env("TL_FACTOR_PRODUCT", "guarded");
            }
            if label == "wide" {
                command.env("TL_FACTOR_PRODUCT", "wide");
            }
            if matches!(label, "direct" | "both") {
                command.env("TL_OPTIONAL_MASS", "direct");
            }
            let out = command.output().unwrap();
            assert!(
                out.status.success(),
                "{label} {}",
                String::from_utf8_lossy(&out.stderr)
            );
        }
        return;
    };
    let active = matches!(mode.as_str(), "guarded" | "both");
    check_stage(&graph(2), &scalar(&shape(2)), Some(4), active, STAGE);
    if !active && mode != "direct" {
        return;
    }
    let snap = graph(1024);
    check_stage(
        &snap,
        &scalar(&shape(7)),
        active.then_some(1 << 70),
        active,
        STAGE,
    );
    check_stage(
        &snap,
        &scalar(&shape(12)),
        active.then_some(1 << 120),
        active,
        STAGE,
    );
    check_stage(&snap, &scalar(&shape(13)), None, active, STAGE);
    for zero in ["?r <urn:p> <urn:s>", "?r <urn:missing> ?v"] {
        for text in [
            format!("{} {zero}", shape(13)),
            format!("{zero} . {}", shape(13)),
        ] {
            check_stage(&snap, &scalar(&text), Some(0), active, STAGE);
        }
    }
    if mode == "guarded" {
        check(&graph(256), &scalar(&factors(10)), Some(1 << 80), true);
        check_recovery(&graph(256), &scalar(&shape(10)));
        exhaustive();
        active_graph();
        declines();
        admission();
    }
}

struct Dataset {
    default: MemSnap,
    named: [(TermId, MemSnap); 2],
}
impl crate::storage::DatasetView for Dataset {
    fn default_graph(&self) -> &dyn Snapshot {
        &self.default
    }
    fn graph(&self, name: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
        Ok(self
            .named
            .iter()
            .find(|(key, _)| *key == name)
            .map(|(_, g)| g as &dyn Snapshot))
    }
    fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
        Ok(self.named.iter().map(|(id, _)| *id).collect())
    }
    fn shares_blank_nodes(&self, _: &[TermId]) -> Result<Option<bool>, StorageError> {
        Ok(Some(false))
    }
}

fn active_graph() {
    // All snapshots intern the same terms in the same order. The two
    // named graphs overlap on all default triples plus one new edge each.
    let terms = vec![
        (iri("urn:a"), iri("urn:p"), iri("urn:v")),
        (iri("urn:a"), iri("urn:q"), Literal::from(1).into()),
        (iri("urn:a"), iri("urn:g"), iri("urn:left")),
        (iri("urn:a"), iri("urn:g"), iri("urn:right")),
    ];
    let default = MemSnap::new(terms.clone());
    let named = ["urn:left", "urn:right"].map(|name| {
        let mut triples = terms.clone();
        triples.push((iri("urn:a"), iri("urn:p"), iri(name)));
        let id = default.lookup(&iri(name)).unwrap().unwrap();
        (id, MemSnap::new(triples))
    });
    let dataset = Dataset { default, named };
    for (source, expected) in [
        ("", 1),
        ("FROM NAMED <urn:left>", 0),
        ("FROM <urn:left>", 4),
        ("FROM <urn:left> FROM <urn:left>", 4),
        ("FROM <urn:left> FROM <urn:right>", 9),
    ] {
        let q = format!("SELECT (COUNT(*) AS ?n) {source} WHERE {{ {} }}", shape(2));
        let (result, log) = plan_trace::capture(|| {
            crate::query_dataset_with(&dataset.default, &dataset, &q, &Options::default()).unwrap()
        });
        assert!(log.iter().any(|s| s.contains(STAGE)), "{q} {log:?}");
        assert_eq!(
            sorted_rows(result),
            vec![vec![Some(number(expected))]],
            "{q}"
        );
    }
}
