//! Use both public result interfaces. The unbudgeted ordinary arm
//! deliberately disables the shortcut, even in the same process.
use super::*;

mod mixed;

const STAGE: &str = "strategy=anchor-product ";
const X: &str = "?x <urn:p>/<urn:q>* <urn:t>";
const Y: &str = "?y <urn:p>/<urn:q>* <urn:t>";
const IDENTITY: &str = "?x <urn:p>/<urn:none>* <urn:t>";

fn fixture() -> MemSnap {
    let node = |x: &str| iri(&format!("urn:{x}"));
    let mut rows = [
        ("r", "p", "m"),
        ("r", "p", "m"),
        ("r", "p", "n"),
        ("s", "p", "t"),
        ("m", "q", "t"),
        ("m", "q", "n"),
        ("n", "q", "t"),
        ("t", "q", "n"),
        ("s", "leaf", "m"),
    ]
    .map(|(s, p, o)| (node(s), node(p), node(o)))
    .to_vec();
    for n in ["01", "1"] {
        rows.push((
            node("r"),
            node("leaf"),
            Literal::new_typed_literal(n, xsd::INTEGER).into(),
        ));
    }
    for s in ["r", "s"] {
        let blank = triplelight_rdf::BlankNode::new("shared").unwrap();
        rows.push((node(s), node("leaf"), Term::BlankNode(blank)));
    }
    MemSnap::new(rows)
}

fn ordinary(snap: &MemSnap, q: &str) -> Vec<Vec<Option<Term>>> {
    let opts = Options {
        general_group: true,
        count_pushdown: false,
        ..Options::default()
    };
    let (answer, lines) = plan_trace::capture(|| query_with(snap, q, &opts));
    assert!(!lines.iter().any(|s| s.contains(STAGE)));
    sorted_rows(answer.unwrap())
}

fn compare(snap: &MemSnap, q: &str, active: bool) -> Vec<Vec<Option<Term>>> {
    let expected = ordinary(snap, q);
    for raw_ids in [false, true] {
        let budget = MemoryBudget::new(1 << 24).with_accounting();
        let opts = Options {
            raw_ids,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, lines) = plan_trace::capture(|| query_with(snap, q, &opts));
        let stages: Vec<_> = lines.iter().filter(|s| s.contains(STAGE)).collect();
        assert_eq!(stages.len(), usize::from(active), "{q}\n{lines:#?}");
        if let Some(stage) = stages.first() {
            assert!(stage.contains("outcome=accepted"), "{q}\n{stage}");
            if stage.contains("consumer=count") {
                assert!(
                    stage.contains("passes=1 ") && stage.contains("leaf_ids=0 cells=0 "),
                    "{stage}"
                );
            } else {
                let width = expected.first().map_or(0, |r| r.len());
                assert!(
                    stage.contains(&format!("cells={} ", width * expected.len())),
                    "{stage}"
                );
                assert!(stage.contains(if expected.is_empty() {
                    "passes=1 "
                } else {
                    "passes=2 "
                }));
            }
        }
        assert_eq!(budget.used(), 0);
        let decoded = match answer.unwrap() {
            QueryResult::Ids(ids) => {
                assert!(!ids.ids.contains(&crate::UNBOUND));
                let serialized = results::serialize_ids(&ids, snap).unwrap();
                let decoded = ids.decode(snap);
                assert_eq!(serialized, results::serialize(&decoded).1);
                decoded
            }
            answer => answer,
        };
        assert_eq!(sorted_rows(decoded), expected, "{q}");
    }
    expected
}

fn differential(snap: &MemSnap) {
    let pair = format!("{X} . {Y}");
    let unknown = IDENTITY.replace('*', "+");
    let rev = "?y <urn:q>/(^<urn:q>)+ <urn:m>";
    let guard = "?x <urn:leaf> 1";
    // Four factors expose a stride longer than a cancellation interval.
    // Equal terms across different columns must survive all repetitions.
    let expanded = [("x", "a"), ("y", "b"), ("u", "c"), ("v", "d")]
        .map(|(root, leaf)| {
            let anchor = X.replace("?x", &format!("?{root}"));
            format!("{anchor} . ?{root} <urn:leaf> ?{leaf}")
        })
        .join(" . ");
    for (body, size) in [
        (pair.clone(), 9),
        (expanded, 4096),
        (
            format!("{} . {Y}", X.replace("<urn:t>", "<urn:missing>")),
            0,
        ),
        (format!("{pair} . ?x <urn:leaf> <urn:missing>"), 0),
        (format!("{pair} . ?x <urn:none> ?a"), 0),
        (pair.replace('*', "+"), 9),
        (format!("{IDENTITY} . {Y}"), 3),
        (format!("{unknown} . {Y}"), 0),
        (format!("{pair} . ?y <urn:q> ?z"), 0),
        (format!("{X} . ?y ^<urn:q>/<urn:q>* <urn:t>"), 12),
        (format!("{X} . {rev}"), 12),
        (format!("{X} . {rev} . <urn:r> <urn:p> ?y"), 9),
        (format!("{X} . {rev} . ?z <urn:p> ?y"), 12),
        (format!("{X} . ?y <urn:leaf>/<urn:q>* 1"), 3),
        (format!("{pair} . {guard} . {guard}"), 6),
        (format!("{pair} . ?x <urn:leaf> ?a . ?y <urn:leaf> ?b"), 64),
        (format!("{pair} . ?x <urn:leaf> ?a . ?x <urn:leaf> ?b"), 66),
        (format!("{pair} . {}", X.replace("?x", "?z")), 27),
        (
            format!("{pair} . {}", pair.replace("?x", "?u").replace("?y", "?v")),
            81,
        ),
    ] {
        let bag = compare(snap, &format!("SELECT * {{ {body} }}"), true);
        assert_eq!(bag.len(), size, "{body}");
        let value = compare(snap, &scalar(&body), true);
        assert_eq!(value, vec![vec![Some(number(size as u128))]]);
    }
    let projected = format!("SELECT ?a ?y ?x {{ {pair} . ?x <urn:leaf> ?a }}");
    let bag = compare(snap, &projected, true);
    for spelling in ["01", "1"] {
        let term = Some(Literal::new_typed_literal(spelling, xsd::INTEGER).into());
        assert_eq!(bag.iter().filter(|row| row[0] == term).count(), 6);
    }
}

fn rejected(snap: &MemSnap) {
    let pair = format!("{X} . {Y}");
    for q in [
        format!("SELECT ?x {{ {pair} }}"),
        format!("SELECT * {{ {X} . {X} }}"),
        format!(
            "SELECT * {{ {pair} . {} . {} . {} }}",
            X.replace("?x", "?a"),
            X.replace("?x", "?b"),
            X.replace("?x", "?c")
        ),
        format!("SELECT * {{ {pair} . ?x <urn:p> ?y }}"),
        format!("SELECT * {{ {pair} . ?x <urn:leaf> ?v . ?y <urn:leaf> ?v }}"),
        format!("SELECT * {{ {pair} . ?x ?p ?o }}"),
        format!("SELECT * {{ {pair} . ?z <urn:p> ?a }}"),
        format!("SELECT * {{ {pair} . ?x <urn:p> ?x }}"),
        format!("SELECT * {{ {pair} FILTER (?x != ?y) }}"),
        format!("SELECT * {{ {pair} FILTER EXISTS {{ ?x <urn:leaf> 1 }} }}"),
        format!("SELECT * {{ {pair} VALUES ?x {{ <urn:r> }} }}"),
        format!("SELECT * {{ {pair} OPTIONAL {{ ?x <urn:leaf> ?a }} }}"),
        format!("SELECT * {{ {pair} }} LIMIT 2"),
        format!("SELECT * {{ {pair} }} ORDER BY ?x"),
        format!("SELECT DISTINCT * {{ {pair} }}"),
        format!("SELECT ?y (?x AS ?a) WHERE {{ {pair} }}"),
        format!("SELECT (COUNT(?x) AS ?n) {{ {pair} }}"),
        format!("SELECT (COUNT(DISTINCT *) AS ?n) {{ {pair} }}"),
        format!("SELECT (COUNT(*) + 1 AS ?n) {{ {pair} }}"),
        format!("SELECT * {{ {{ SELECT (COUNT(*) AS ?n) {{ {pair} }} }} }}"),
        format!(
            "SELECT * {{ {} . {Y} }}",
            X.replace("<urn:q>", "(<urn:q>|<urn:p>)")
        ),
    ] {
        compare(snap, &q, false);
    }
}

fn wide() {
    let snap = graph(1024);
    let axes = "?x <urn:q>/<urn:none>* 1 . ?y <urn:q>/<urn:none>* 1";
    let leaves = |n| {
        (0..n)
            .map(|i| format!(" . ?x <urn:p> ?v{i}"))
            .collect::<String>()
    };
    for (body, expected) in [
        (format!("{axes}{}", leaves(12)), Some(1 << 120)),
        (format!("{axes}{}", leaves(14)), None),
        (
            format!("{axes}{} . ?x <urn:missing> ?b", leaves(13)),
            Some(0),
        ),
        (
            format!(
                "{}{}",
                axes.replace("?y <urn:q>/<urn:none>*", "?y <urn:q>/<urn:none>+"),
                leaves(14)
            ),
            Some(0),
        ),
    ] {
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, lines) = plan_trace::capture(|| query_with(&snap, &scalar(&body), &opts));
        let stage = lines.iter().find(|l| l.contains(STAGE)).unwrap();
        assert!(stage.contains("leaf_ids=0 cells=0 "));
        if let Some(n) = expected {
            assert!(stage.contains("outcome=accepted"));
            assert_eq!(sorted_rows(answer.unwrap()), vec![vec![Some(number(n))]]);
        } else {
            assert!(stage.contains("outcome=overflow"));
            assert!(
                answer
                    .unwrap_err()
                    .message
                    .contains("aggregate count overflow")
            );
        }
        assert_eq!(budget.used(), 0);
    }
}

fn pressure(snap: &MemSnap) {
    // Exactly enough for the second three-key walk and six output
    // cells. One byte less makes the second walk decline on replay,
    // after the first component has assigned three cells.
    let q = format!("SELECT * {{ {IDENTITY} . {Y} }}");
    let expected = ordinary(snap, &q);
    let size = 128 * (8 + 3) + 6 * size_of::<TermId>() as u64;
    let budget = MemoryBudget::new(size).with_accounting();
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    for (held, status) in [
        (1, "frontier"),
        (0, "accepted"),
        (size - 1151, "budget"),
        (0, "accepted"),
    ] {
        let pin = budget.try_charge(held).unwrap();
        let (res, log) = plan_trace::capture(|| query_with(snap, &q, &opts));
        let stage = log.iter().find(|l| l.contains(STAGE)).unwrap();
        assert!(stage.contains(&format!("outcome={status}")), "{stage}");
        if status == "frontier" {
            assert!(stage.contains("cells=3 ") && stage.contains("passes=2 "));
        }
        match res {
            Ok(answer) => assert_eq!(sorted_rows(answer), expected),
            Err(error) if held > 0 => assert_eq!(error.kind, QueryErrorKind::ResourceLimit),
            Err(error) => panic!("{error}"),
        }
        assert_eq!(budget.used(), held);
        drop(pin);
    }
    let report = budget.report().unwrap();
    assert_eq!(report.peak_reserved_bytes, size);
    assert!(report.refusals > 0);
    assert_eq!(budget.used(), 0);
}

fn late_error(snap: &MemSnap) {
    let y = IDENTITY.replace("?x", "?y");
    let q = format!("SELECT * {{ {IDENTITY} . {y} . ?x <urn:leaf> ?a . ?y <urn:leaf> ?b }}");
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    for stop in [None, Some(Interrupt::new())] {
        let reader = Reader::new(snap, Access::FailingCount, stop.as_ref());
        let opts = Options {
            interrupt: stop.as_ref(),
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let error = query_with(&reader, &q, &opts).unwrap_err();
        assert_eq!(
            error.kind,
            if stop.is_some() {
                QueryErrorKind::Cancelled
            } else {
                QueryErrorKind::Storage
            }
        );
        assert_eq!(reader.calls(), 4);
        assert_eq!(budget.used(), 0);
        let clean = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        assert_eq!(
            sorted_rows(query_with(snap, &q, &clean).unwrap()),
            ordinary(snap, &q)
        );
        assert_eq!(budget.used(), 0);
    }
}

struct Catalog<'a>(&'a MemSnap);
impl crate::storage::DatasetView for Catalog<'_> {
    fn default_graph(&self) -> &dyn Snapshot {
        self.0
    }
    fn graph(&self, name: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
        Ok((self.0.lookup(&iri("urn:t"))? == Some(name)).then_some(self.0))
    }
    fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
        Ok(vec![self.0.lookup(&iri("urn:t"))?.unwrap()])
    }
}

fn scope(snap: &MemSnap) {
    let budget = MemoryBudget::new(1 << 20);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let catalog = Catalog(snap);
    for (clause, n) in [("", 9), ("FROM <urn:t>", 9), ("FROM NAMED <urn:t>", 0)] {
        let q = format!("SELECT * {clause} WHERE {{ {X} . {Y} }}");
        if !clause.is_empty() {
            let (answer, lines) = plan_trace::capture(|| query_with(snap, &q, &opts));
            assert!(!lines.iter().any(|l| l.contains(STAGE)));
            assert_eq!(answer.unwrap_err().kind, QueryErrorKind::Unsupported);
        }
        let (answer, lines) =
            plan_trace::capture(|| crate::query_dataset_with(snap, &catalog, &q, &opts));
        assert!(!lines.iter().any(|l| l.contains(STAGE)));
        assert_eq!(sorted_rows(answer.unwrap()).len(), n);
    }
    let q = scalar(&format!("{X} . {Y}"));
    for settings in [
        Options {
            force_wide_tables: true,
            ..opts
        },
        Options {
            count_pushdown: false,
            ..opts
        },
        Options {
            general_group: true,
            ..opts
        },
    ] {
        let (answer, lines) = plan_trace::capture(|| query_with(snap, &q, &settings));
        assert!(!lines.iter().any(|l| l.contains(STAGE)));
        assert_eq!(sorted_rows(answer.unwrap()), vec![vec![Some(number(9))]]);
    }
}

#[test]
fn terminal_anchors() {
    const CHILD: &str = "TL_TEST_ANCHORS_CHILD";
    let Ok(mode) = std::env::var(CHILD) else {
        let name = std::thread::current().name().unwrap().to_owned();
        for mode in ["off", "other", "product"] {
            let mut child = Command::new(std::env::current_exe().unwrap());
            child
                .args(["--exact", &name, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_FACTOR_ANCHORS")
                .env_remove("TL_FACTOR_PRODUCT");
            if mode != "off" {
                child.env("TL_FACTOR_ANCHORS", mode);
            }
            let result = child.output().unwrap();
            assert!(
                result.status.success(),
                "{mode} {}\n{}",
                String::from_utf8_lossy(&result.stdout),
                String::from_utf8_lossy(&result.stderr)
            );
        }
        return;
    };
    let snap = fixture();
    if mode == "product" {
        differential(&snap);
        rejected(&snap);
        pressure(&snap);
        late_error(&snap);
        scope(&snap);
        wide();
    } else {
        compare(&snap, &format!("SELECT * {{ {X} . {Y} }}"), false);
        compare(&snap, &scalar(&format!("{X} . {Y}")), false);
    }
}
