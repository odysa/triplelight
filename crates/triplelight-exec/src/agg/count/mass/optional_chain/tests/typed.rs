//! Compare scalar output with a separate SELECT multiset, forcing
//! each process setting independently, including all declined shapes.
use crate::{
    MemoryBudget, Options, QueryResult, plan_trace, query_with,
    views::fixture::{MemSnap, int, iri},
};
use triplelight_rdf::{BlankNode, Literal, Term, vocab::xsd};

fn graph() -> MemSnap {
    let notion = |value: &str| iri(&format!("https://example.org/{value}"));
    let mut facts = [
        ("a", "k", "v"),
        ("b", "k", "v"),
        ("c", "k", "v"),
        ("a", "p", "u"),
        ("a", "p", "v"),
        ("b", "p", "v"),
        ("u", "q", "w"),
        ("v", "q", "w"),
        ("v", "q", "t"),
        ("h", "q", "v"),
        ("a", "r", "m"),
        ("a", "r", "n"),
        ("c", "r", "m"),
    ]
    .map(|(s, p, o)| (notion(s), notion(p), notion(o)))
    .to_vec();
    let blank: Term = BlankNode::new("key").unwrap().into();
    facts.extend([
        (notion("a"), notion("blank"), blank.clone()),
        (blank.clone(), notion("end"), int(9)),
        (blank, notion("end"), int(10)),
        (
            notion("a"),
            notion("n"),
            Literal::new_typed_literal("01", xsd::INTEGER).into(),
        ),
        (notion("b"), notion("n"), int(1)),
        (notion("extra"), notion("n"), int(1)),
    ]);
    MemSnap::new(&facts)
}

const PREFIX: &str = "PREFIX : <https://example.org/>";
const KEY: &str = "?x :k :v";
const FIRST: &str = "OPTIONAL { ?x :p ?y }";
const LAST: &str = "OPTIONAL { ?y :q ?z }";

fn query(
    snap: &MemSnap,
    text: &str,
    options: &Options<'_>,
) -> (Vec<Vec<Option<Term>>>, Vec<String>) {
    let (answer, trace) = plan_trace::capture(|| query_with(snap, text, options).unwrap());
    let resolved = match answer {
        QueryResult::Ids(ids) => ids.decode(snap),
        value => value,
    };
    let QueryResult::Solutions { rows, .. } = resolved else {
        unreachable!()
    };
    (rows, trace)
}

fn check(
    snap: &MemSnap,
    mode: &str,
    packed: bool,
    body: &str,
    hand: Option<usize>,
    eligible: bool,
) {
    let select = format!("{PREFIX} SELECT * WHERE {{ {body} }}");
    let count = format!("{PREFIX} SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}");
    let ordinary = Options {
        count_pushdown: false,
        general_group: true,
        ..Options::default()
    };
    let n = query(snap, &select, &ordinary).0.len();
    if let Some(expected) = hand {
        assert_eq!(n, expected, "{body}");
    }
    let expected = vec![vec![Some(int(n as i64))]];
    assert_eq!(query(snap, &count, &ordinary).0, expected, "{body}");
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    for raw_ids in [false, true] {
        let options = Options {
            raw_ids,
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (rows, log) = query(snap, &count, &options);
        assert_eq!(rows, expected, "{body} {log:?}");
        assert_eq!(budget.used(), 0);
        let chain = log.iter().find(|s| s.contains("strategy=optional-chain "));
        assert_eq!(
            chain.is_some(),
            eligible && mode.starts_with("chain"),
            "{body} {log:?}"
        );
        if let Some(line) = chain {
            let policy = match mode {
                "chain" => "Root",
                "chain-reverse" => "Reverse",
                "chain-race" => "Race",
                _ => unreachable!(),
            };
            assert!(line.contains(&format!("policy={policy} ")));
            assert!(line.contains(&format!("packed={} ", u8::from(packed))));
            assert!(line.contains("outcome=accepted"));
            assert!(line.contains("descriptor_bytes="));
        }
    }
}

fn exercise(mode: &str, packed: bool) {
    let snap = graph();
    for (body, n) in [
        (format!("{KEY} {FIRST} {LAST}"), 9),
        (format!("{KEY} {FIRST} OPTIONAL {{ ?z :q ?y }}"), 7),
        (format!("{KEY} OPTIONAL {{ ?x :missing ?y }} {LAST}"), 12),
        (format!("{KEY} {FIRST} OPTIONAL {{ ?y :missing ?z }}"), 4),
        (
            format!("{KEY} OPTIONAL {{ ?x :missing ?y }} OPTIONAL {{ ?y :missing ?z }}"),
            3,
        ),
        (format!("{KEY} {FIRST} OPTIONAL {{ ?y :p ?z }}"), 6),
        (format!("{KEY} {FIRST} OPTIONAL {{ ?z :p ?y }}"), 8),
        (format!("{KEY} {FIRST} OPTIONAL {{ ?x :r ?m }} {LAST}"), 12),
        (format!("{KEY} {FIRST} {LAST} OPTIONAL {{ ?x :r ?m }}"), 12),
        (
            format!("{KEY} . ?x :r ?m {FIRST} OPTIONAL {{ ?x :k ?m }} {LAST}"),
            10,
        ),
        (format!("{KEY} . ?x :k :v {FIRST} {LAST}"), 9),
        (
            format!("{KEY} {FIRST} OPTIONAL {{ ?x :missing :v }} {LAST}"),
            9,
        ),
        (
            format!("{KEY} OPTIONAL {{ ?x :n ?y }} OPTIONAL {{ ?z :n ?y }}"),
            6,
        ),
        (
            format!("{KEY} OPTIONAL {{ ?x :blank ?y }} OPTIONAL {{ ?y :end ?z }}"),
            6,
        ),
        (format!("?x :k :u {FIRST} {LAST}"), 0),
    ] {
        check(&snap, mode, packed, &body, Some(n), true);
    }
    for extra in [15, 16] {
        let private = (0..extra)
            .map(|index| format!("OPTIONAL {{ ?x :k ?m{index} }} "))
            .collect::<String>();
        let body = format!("{KEY} {private} {FIRST} {LAST}");
        check(&snap, mode, packed, &body, Some(9), extra == 15);
    }
    for body in [
        format!("{KEY} {FIRST}"),
        format!("{KEY} {LAST} {FIRST}"),
        format!("{KEY} {FIRST} OPTIONAL {{ ?y :q ?x }}"),
        format!("{KEY} {FIRST} OPTIONAL {{ ?y :q ?y }}"),
        format!("{KEY} {FIRST} OPTIONAL {{ ?y ?pred ?z }}"),
        format!("{KEY} {FIRST} OPTIONAL {{ ?y :q :w }}"),
        format!("{KEY} {FIRST} OPTIONAL {{ ?y :q ?z FILTER (?z = :t) }}"),
        format!("{KEY} OPTIONAL {{ ?x :p ?y . ?y :q ?z }}"),
        format!("{KEY} OPTIONAL {{ ?x :p ?y {LAST} }}"),
        format!("{KEY} {FIRST} {LAST} OPTIONAL {{ ?y :p ?t }}"),
        format!("{KEY} {FIRST} {LAST} OPTIONAL {{ ?z :p ?t }}"),
        format!("{KEY} . ?x :p ?y {FIRST} {LAST}"),
        format!("{KEY} . ?x :r ?m . ?x :p ?m {FIRST} {LAST}"),
        format!("{KEY} . ?other :r ?m {FIRST} {LAST}"),
        format!("{KEY} OPTIONAL {{ ?y :p ?x }} {LAST}"),
    ] {
        check(&snap, mode, packed, &body, None, false);
    }
    for text in [
        format!("SELECT (COUNT(?z) AS ?n) WHERE {{ {KEY} {FIRST} {LAST} }}"),
        format!("SELECT (COUNT(DISTINCT *) AS ?n) WHERE {{ {KEY} {FIRST} {LAST} }}"),
        format!(
            "SELECT ?x (COUNT(*) AS ?n) WHERE {{ {KEY} {FIRST} {LAST} }} GROUP BY ?x ORDER BY ?x"
        ),
    ] {
        let text = format!("{PREFIX} {text}");
        let (actual, log) = query(&snap, &text, &Options::default());
        let ordinary = Options {
            count_pushdown: false,
            general_group: true,
            ..Options::default()
        };
        assert_eq!(query(&snap, &text, &ordinary).0, actual);
        assert!(log.iter().all(|s| !s.contains("strategy=optional-chain ")));
    }
}

#[test]
fn all_plans_align_with_typed_select() {
    const CHILD: &str = "TL_TEST_CHAIN_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(
            &mode,
            std::env::var("TL_OPTIONAL_ROOTS").as_deref() == Ok("packed"),
        );
        return;
    }
    let name = concat!(module_path!(), "::all_plans_align_with_typed_select");
    for mode in ["off", "chain", "chain-reverse", "chain-race"] {
        for packed in [false, true] {
            let mut child = std::process::Command::new(std::env::current_exe().unwrap());
            child
                .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, mode)
                .env_remove("TL_OPTIONAL_ROOTS")
                .env_remove("TL_OPTIONAL_MASS");
            if packed {
                child.env("TL_OPTIONAL_ROOTS", "packed");
            }
            if mode != "off" {
                child.env("TL_OPTIONAL_MASS", mode);
            }
            let out = child.output().unwrap();
            let stdout = String::from_utf8_lossy(&out.stdout);
            assert!(
                out.status.success() && stdout.contains("1 passed"),
                "{mode} packed={packed} {stdout} {}",
                String::from_utf8_lossy(&out.stderr)
            );
        }
    }
}
