mod algebra;

use super::*;
use crate::views::fixture::{MemSnap, int, iri};
use crate::{Options, QueryResult, query_with};
use triplelight_rdf::{
    BlankNode, Literal, Term,
    vocab::{rdf, xsd},
};

const ANCHOR: &str = "?k <urn:role> <urn:base>";
const P: &str = "OPTIONAL { ?k <urn:p> ?x }";
const Q: &str = "OPTIONAL { ?k <urn:q> ?y }";
const PRODUCT: &str = "<urn:set> <urn:member> ?t . ?t <urn:other> ?w";

fn fixture() -> MemSnap {
    let mut facts = Vec::new();
    for (key, p, q, m) in [
        ("urn:A", 3, 2, 2),
        ("urn:B", 0, 2, 1),
        ("urn:C", 1, 0, 0),
        ("urn:D", 1, 1, 1),
    ] {
        facts.push((iri(key), iri("urn:role"), iri("urn:base")));
        for (pred, n) in [("urn:p", p), ("urn:q", q), ("urn:left", m)] {
            for i in 1..=n {
                facts.push((iri(key), iri(pred), int(i)))
            }
        }
    }
    for (key, n) in [("urn:A", 2), ("urn:C", 1)] {
        for j in 0..n {
            facts.push((iri(&format!("urn:z{j}")), iri("urn:back"), iri(key)));
        }
    }
    for (key, n) in [("urn:X", 2), ("urn:Y", 1)] {
        facts.push((iri("urn:set"), iri("urn:member"), iri(key)));
        for i in 1..=n {
            facts.push((iri(key), iri("urn:other"), int(i)))
        }
    }
    facts.push((
        iri("urn:A"),
        iri("urn:typed"),
        Literal::new_typed_literal("01", xsd::INTEGER).into(),
    ));
    facts.push((iri("urn:B"), iri("urn:typed"), int(1)));
    facts.push((iri("urn:D"), iri("urn:link"), iri("urn:B")));
    facts.push((iri("urn:A"), iri("urn:loop"), iri("urn:A")));
    MemSnap::new(&facts)
}

fn query(
    snap: &MemSnap,
    text: &str,
    options: &Options<'_>,
) -> (Vec<Vec<Option<Term>>>, Vec<String>) {
    let (answer, trace) = plan_trace::capture(|| query_with(snap, text, options).unwrap());
    let typed = match answer {
        QueryResult::Ids(ids) => ids.decode(snap),
        x => x,
    };
    let QueryResult::Solutions { rows, .. } = typed else {
        unreachable!()
    };
    (rows, trace)
}

fn field(trace: &str, name: &str) -> u128 {
    trace
        .split_whitespace()
        .find_map(|kv| kv.strip_prefix(&format!("{name}=")))
        .unwrap()
        .parse()
        .unwrap()
}

fn heads(line: &str) -> u128 {
    if line.contains("heads_bytes=") {
        field(line, "heads_bytes")
    } else {
        0
    }
}

fn check(snap: &MemSnap, body: &str, expected: Option<i64>, accepted: bool) -> String {
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}");
    let reference = Options {
        count_pushdown: false,
        general_group: true,
        ..Options::default()
    };
    let (ordinary, _) = query(snap, &text, &reference);
    let (selected, _) = query(snap, &format!("SELECT * WHERE {{ {body} }}"), &reference);
    assert_eq!(
        ordinary,
        vec![vec![Some(int(selected.len() as i64))]],
        "{body}"
    );
    if let Some(n) = expected {
        assert_eq!(ordinary, vec![vec![Some(int(n))]], "{body}")
    }
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let options = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let (actual, log) = query(snap, &text, &options);
    assert_eq!(actual, ordinary, "{body}");
    assert_eq!(
        query(
            snap,
            &text,
            &Options {
                raw_ids: true,
                ..options
            }
        )
        .0,
        ordinary
    );
    assert_eq!(budget.used(), 0);
    let line = log.iter().find(|s| s.contains("strategy=optional-mass "));
    assert_eq!(line.is_some(), accepted, "{body} {log:?}");
    if let Some(t) = line {
        assert!(t.contains("outcome=accepted"));
        assert_eq!(
            field(t, "descriptor_bytes") + heads(t),
            budget.report().unwrap().peak_reserved_bytes as u128
        );
    }
    line.cloned().unwrap_or_default()
}

fn supported(mode: &str) {
    let active = matches!(
        mode,
        "exceptions" | "direct" | "auto" | "race" | "intersect" | "union" | "joined" | "follow"
    );
    let snap = fixture();
    let separate = format!("{ANCHOR} {P} {Q}");
    let grouped = format!("{ANCHOR} OPTIONAL {{ ?k <urn:p> ?x . ?k <urn:q> ?y }}");
    let repeated = format!("{ANCHOR} {P} OPTIONAL {{ ?k <urn:p> ?y }}");
    let mixed = format!("{ANCHOR} . ?k <urn:left> ?m {P} {Q}");
    let disconnected = format!("{ANCHOR} . ?k <urn:left> ?m . {PRODUCT} {P} {Q}");
    let cases = [
        (separate.clone(), 10),
        (grouped, 9),
        (repeated, 12),
        (mixed.clone(), 15),
        (
            format!("{ANCHOR} . ?k <urn:left> ?m OPTIONAL {{ ?k <urn:left> ?u }}"),
            6,
        ),
        (
            format!("{ANCHOR} . ?k <urn:left> ?m OPTIONAL {{ ?k <urn:q> 9 }}"),
            4,
        ),
        (
            format!("{ANCHOR} . ?k <urn:left> ?m OPTIONAL {{ ?k <urn:absent> ?u }}"),
            4,
        ),
        (disconnected, 45),
        (format!("{ANCHOR} . ?k <urn:left> ?m . {PRODUCT}"), 12),
        (
            format!("{ANCHOR} . ?k <urn:left> ?m . {PRODUCT} OPTIONAL {{?t <urn:other> ?u}} {P}"),
            40,
        ),
        (format!("{ANCHOR} . {ANCHOR} {P}"), 6),
        (
            format!("{ANCHOR} OPTIONAL {{?k <urn:p> ?x . ?k <urn:missing> ?z}} {Q}"),
            6,
        ),
        (
            format!("{ANCHOR} OPTIONAL {{?k <urn:missing> ?z . ?k <urn:p> ?x}} {Q}"),
            6,
        ),
        (format!("{ANCHOR} OPTIONAL {{?z <urn:back> ?k}}"), 5),
        (
            format!("{ANCHOR} OPTIONAL {{?k <urn:typed> 1 . ?k <urn:p> ?x}}"),
            4,
        ),
        (format!("?k <urn:typed> 1 {P}"), 1),
        (
            format!("?k <urn:typed> \"01\"^^<http://www.w3.org/2001/XMLSchema#integer> {P}"),
            3,
        ),
        (format!("?k <urn:absent> 1 {P}"), 0),
        (format!("?k <urn:left> ?m {P}"), 8),
    ];
    for (body, n) in cases {
        check(&snap, &body, Some(n), active);
    }
    typed_roles(active);
    if !active {
        return;
    }
    let line = check(&snap, &separate, Some(10), true);
    assert_eq!(
        field(&line, "exceptions"),
        u128::from(matches!(mode, "exceptions" | "union" | "joined" | "follow"))
    );
    if matches!(mode, "union" | "joined" | "follow") {
        assert_eq!(field(&line, "unions"), 1);
        assert_eq!(field(&line, "sources"), 2);
        assert_eq!(field(&line, "aliases"), 0);
        assert_eq!(heads(&line), u128::from(intersect::workspace(2)));
        let alias = check(
            &snap,
            &format!("{ANCHOR} {P} OPTIONAL {{ ?k <urn:p> ?y }}"),
            Some(12),
            true,
        );
        assert_eq!(field(&alias, "sources"), 1);
        assert_eq!(field(&alias, "aliases"), 1);
    }
    if mode == "intersect" {
        assert_eq!(field(&line, "intersections"), 0);
        assert_eq!(field(&line, "races"), 1);
    }
    if mode == "exceptions" {
        assert_eq!(field(&line, "repeated"), 3);
        assert_eq!(field(&line, "corrections"), 2);
    }
    let mut sparse: Vec<_> = (0..100)
        .map(|i| (iri(&format!("urn:k{i}")), iri("urn:role"), iri("urn:base")))
        .collect();
    for v in 0..3 {
        sparse.push((iri("urn:k0"), iri("urn:p"), int(v)))
    }
    sparse.push((iri("urn:k1"), iri("urn:p"), int(1)));
    let line = check(
        &MemSnap::new(&sparse),
        &format!("{ANCHOR} {P}"),
        Some(102),
        true,
    );
    assert_eq!(field(&line, "exceptions"), u128::from(mode != "direct"));
    if matches!(mode, "intersect" | "union" | "joined" | "follow") {
        assert_eq!(field(&line, "intersections"), 1);
        assert_eq!(heads(&line), 0);
        assert_eq!(field(&line, "meetings"), 2);
        assert_eq!(field(&line, "races"), 0);
        assert_eq!(field(&line, "abandoned"), 0);
        assert!(2 * (field(&line, "seeks") + field(&line, "counts")) <= 3 * 7);
    } else if mode == "race" {
        assert_eq!(field(&line, "races"), 1);
        let probes = field(&line, "seeks") + field(&line, "counts");
        assert_eq!(probes - field(&line, "abandoned"), 7);
        assert!(probes <= 17);
    } else {
        assert_eq!(
            field(&line, "seeks"),
            if mode == "direct" { 101 } else { 3 }
        );
    }
    let full = (0..15)
        .map(|i| format!(" OPTIONAL {{ ?k <urn:absent> ?u{i} }}"))
        .collect::<String>();
    check(&snap, &format!("{ANCHOR}{full}"), Some(4), true);
    unsupported(&snap);
    charged(&snap, &separate, 10);
    if matches!(mode, "joined" | "follow") {
        let tr = check(&snap, &mixed, Some(15), true);
        assert_eq!(field(&tr, "live"), 3);
        assert_eq!(field(&tr, "joined"), 1);
        assert_eq!(field(&tr, "base_probes"), 11);
        assert_eq!(field(&tr, "races"), 0);
        charged(&snap, &mixed, 15);
        charged(&snap, &format!("{ANCHOR} . ?k <urn:left> ?m {P}"), 8);
    }
}

// Graph equality is exact RDF term equality even for ill-typed literals.
// The two identical facts below form one triple, while two private variables
// can independently pick the very same object or blank node.
fn typed_roles(active: bool) {
    let blank = Term::BlankNode(BlankNode::new("A").unwrap());
    let bad = Term::Literal(Literal::new_typed_literal("bad", xsd::INTEGER));
    let lexical = Term::Literal(Literal::new_typed_literal("01", xsd::INTEGER));
    let a = iri("urn:A");
    let b = iri("urn:B");
    let role = Term::NamedNode(rdf::TYPE.into_owned());
    let snap = MemSnap::new(&[
        (a.clone(), role.clone(), iri("urn:T")),
        (blank.clone(), role, iri("urn:T")),
        (a.clone(), iri("urn:p"), blank.clone()),
        (a.clone(), iri("urn:p"), blank.clone()),
        (a.clone(), iri("urn:p"), a.clone()),
        (a.clone(), iri("urn:typed"), lexical),
        (a.clone(), iri("urn:typed"), bad.clone()),
        (b.clone(), iri("urn:typed"), int(1)),
        (blank, iri("urn:other"), int(1)),
        (a, iri("urn:other"), bad.clone()),
        (b, iri("urn:other"), bad),
    ]);
    for (body, n) in [
        ("?k a <urn:T> OPTIONAL { ?k <urn:p> ?x . ?k <urn:p> ?y }", 5),
        (
            "?k a <urn:T> OPTIONAL { ?k <urn:p> ?x } OPTIONAL { ?k <urn:other> ?y }",
            3,
        ),
        (
            "?k a <urn:T> OPTIONAL { ?k <urn:typed> 1 . ?k <urn:p> ?x }",
            2,
        ),
        (
            r#"?k <urn:typed> "bad"^^<http://www.w3.org/2001/XMLSchema#integer> OPTIONAL { ?k <urn:p> ?x }"#,
            2,
        ),
        ("?s <urn:typed> ?k OPTIONAL { ?t <urn:other> ?k }", 4),
        ("?s <urn:typed> ?k OPTIONAL { ?k <urn:p> ?x }", 3),
    ] {
        check(&snap, body, Some(n), active);
    }
    check(
        &snap,
        "?k a <urn:T> OPTIONAL { ?k <urn:typed> ?x FILTER(?x > 0) }",
        Some(2),
        false,
    );
}

fn unsupported(snap: &MemSnap) {
    for body in [
        format!("{ANCHOR} OPTIONAL {{?k <urn:p> ?x . ?k <urn:q> ?x}}"),
        format!("{ANCHOR} {P} OPTIONAL {{ ?k <urn:q> ?x }}"),
        format!("{ANCHOR} OPTIONAL {{ ?k <urn:p> ?x FILTER(?x=1) }}"),
        format!("{ANCHOR} {P} FILTER(?x = 2)"),
        format!("{ANCHOR} OPTIONAL {{ ?k <urn:loop> ?k }}"),
        format!("{ANCHOR} OPTIONAL {{ ?k <urn:p> [] }}"),
        format!("{ANCHOR} OPTIONAL {{ ?k ?pred ?x }}"),
        format!("{ANCHOR} OPTIONAL {{ ?k <urn:link> ?j OPTIONAL {{?j <urn:p> ?x}} }}"),
        format!("{ANCHOR} OPTIONAL {{ ?k <urn:link> ?j }} OPTIONAL {{ ?j <urn:p> ?x }}"),
        format!("{ANCHOR} OPTIONAL {{ ?s <urn:back> ?t }}"),
        format!("{ANCHOR} . {PRODUCT} OPTIONAL {{ ?k <urn:p> ?x . ?t <urn:other> ?u }}"),
        format!("{ANCHOR} . ?k <urn:p> ?x"),
        format!("{ANCHOR} . <urn:set> <urn:member> ?t"),
        format!("VALUES ?k {{ <urn:A> <urn:A> }} {ANCHOR} {P}"),
        format!("OPTIONAL {{?k <urn:role> <urn:absent>}} {P}"),
        format!(
            "{ANCHOR} {}",
            (0..16)
                .map(|i| format!(" OPTIONAL {{ ?k <urn:absent> ?u{i} }}"))
                .collect::<String>()
        ),
    ] {
        check(snap, &body, None, false);
    }
    for request in [
        "COUNT(DISTINCT *)",
        "COUNT(?x)",
        "COUNT(DISTINCT ?k)",
        "SUM(?x)",
    ] {
        let text = format!("SELECT ({request} AS ?n) WHERE {{ {ANCHOR} {P} }}");
        let (actual, log) = query(snap, &text, &Options::default());
        assert_eq!(
            actual,
            query(
                snap,
                &text,
                &Options {
                    general_group: true,
                    count_pushdown: false,
                    ..Options::default()
                }
            )
            .0
        );
        assert!(!log.iter().any(|s| s.contains("strategy=optional-mass ")));
    }
}

fn charged(snap: &MemSnap, body: &str, expected: i64) {
    let line = check(snap, body, Some(expected), true);
    let bytes = u64::try_from(field(&line, "descriptor_bytes")).unwrap();
    let extra = heads(&line) as u64;
    let full = bytes + extra;
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}");
    for limit in [bytes - 1, bytes, full - 1, full] {
        let budget = MemoryBudget::new(limit).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, log) = plan_trace::capture(|| query_with(snap, &text, &options));
        assert_eq!(budget.used(), 0);
        let tr = log
            .iter()
            .find(|s| s.contains("strategy=optional-mass "))
            .unwrap();
        if limit >= bytes {
            let QueryResult::Solutions { rows, .. } = answer.unwrap() else {
                unreachable!()
            };
            assert_eq!(rows, vec![vec![Some(int(expected))]]);
            let declined = limit < full;
            let report = budget.report().unwrap();
            assert_eq!(
                report.peak_reserved_bytes,
                if declined { bytes } else { full }
            );
            if extra != 0 {
                assert_eq!(field(tr, "heads_refused"), u128::from(declined));
                assert_eq!(field(tr, "unions"), u128::from(!declined));
                assert_eq!(field(tr, "races"), u128::from(declined));
                assert_eq!(report.refusals, u64::from(declined));
            }
            assert!(tr.contains("outcome=accepted"));
        } else {
            assert!(tr.contains("outcome=budget"));
            assert!(budget.report().unwrap().refusals >= 1);
            assert_eq!(
                answer.unwrap_err().kind,
                crate::QueryErrorKind::ResourceLimit
            );
        }
    }
}

#[test]
fn forced_and_automatic() {
    const CHILD: &str = "TL_TEST_OPTIONAL_MASS";
    if let Ok(mode) = std::env::var(CHILD) {
        supported(&mode);
        return;
    }
    let name = concat!(module_path!(), "::forced_and_automatic");
    for mode in [
        "unset",
        "unknown",
        "direct",
        "exceptions",
        "auto",
        "race",
        "intersect",
        "union",
        "joined",
        "follow",
    ] {
        let mut child = std::process::Command::new(std::env::current_exe().unwrap());
        child
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode);
        if mode == "unset" {
            child.env_remove("TL_OPTIONAL_MASS");
        } else {
            child.env("TL_OPTIONAL_MASS", mode);
        }
        let out = child.output().unwrap();
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && stdout.contains("1 passed"),
            "mode={mode} {stdout} {}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
}
