//! Compare typed result bags with enumeration. Launch a fresh test process
//! for each immutable environment policy so tests never race on configuration.
mod skew;

use super::*;
use crate::{
    MemoryBudget, Views, plan_trace,
    sparql::{GraphPattern, Query, parse_query_with_aggregates},
    storage::{Encoding, PrefixProfile},
};
use std::process::Command;

const SOURCE: &str = "?s <urn:k> <urn:A> . ?s <urn:q> <urn:yes> . ?s <urn:owner> ?u .";
const TARGET: &str = "?t <urn:k> <urn:B> . ?t <urn:name> ?v .";

fn fixture() -> MemSnap {
    let mut triples = Vec::new();
    let mut add = |s, p, o| triples.push((iri(s), iri(p), iri(o)));
    for s in ["urn:a", "urn:b", "urn:c"] {
        add(s, "urn:k", "urn:A");
        add(s, "urn:owner", "urn:o2");
    }
    for s in ["urn:a", "urn:b"] {
        add(s, "urn:q", "urn:yes");
    }
    for t in ["urn:a", "urn:d"] {
        add(t, "urn:k", "urn:B");
    }
    add("urn:a", "urn:owner", "urn:o1");
    add("urn:a", "urn:allow", "urn:z1");
    add("urn:b", "urn:allow", "urn:z2");
    add("urn:o1", "urn:rel", "urn:z1");
    add("urn:o2", "urn:rel", "urn:z1");
    add("urn:o2", "urn:rel", "urn:z3");
    add("urn:b", "urn:other", "urn:w1");
    add("urn:b", "urn:other", "urn:w2");
    add("urn:a", "urn:tag", "urn:v1");
    add("urn:a", "urn:tag", "urn:v2");
    add("urn:a", "urn:also", "urn:o2");
    add("urn:b", "urn:also", "urn:o2");
    add("urn:c", "urn:also", "urn:o2");
    for (s, lang) in [("urn:a", "en"), ("urn:d", "de"), ("urn:d", "en")] {
        let label = Literal::new_language_tagged_literal("word", lang).unwrap();
        triples.push((iri(s), iri("urn:name"), label.into()));
    }
    // A common endpoint with no positive-length return, two routes to
    // one target, and a cycle away from the common endpoint.
    for [s, o] in [
        ["urn:a", "urn:c"],
        ["urn:a", "urn:d"],
        ["urn:b", "urn:a"],
        ["urn:c", "urn:d"],
        ["urn:d", "urn:c"],
    ] {
        triples.push((iri(s), iri("urn:edge"), iri(o)));
    }
    MemSnap::new(triples)
}

fn compare(snap: &MemSnap, text: &str, expected_strategy: Option<&str>) -> Vec<Vec<Option<Term>>> {
    let baseline = Options {
        count_pushdown: false,
        general_group: true,
        ..Options::default()
    };
    let rows = sorted_rows(query_with(snap, text, &baseline).unwrap());
    for raw_ids in [false, true] {
        let (got, trace) = plan_trace::capture(|| {
            query_with(
                snap,
                text,
                &Options {
                    raw_ids,
                    ..Options::default()
                },
            )
            .unwrap()
        });
        let actual = match got {
            QueryResult::Ids(ids) => ids.decode(snap),
            other => other,
        };
        assert_eq!(sorted_rows(actual), rows, "{text}\n{trace:#?}");
        let hits = trace
            .iter()
            .filter(|s| {
                s.contains("strategy=weighted-count ") || s.contains("strategy=count-rows ")
            })
            .collect::<Vec<_>>();
        if let Some(mode) = expected_strategy {
            assert_eq!(hits.len(), 1, "{text}\n{trace:#?}");
            assert!(hits[0].contains(mode), "{text}\n{trace:#?}");
            if mode == "weighted-count" {
                assert!(hits[0].contains("materialized_rows=0 "), "{trace:#?}");
            }
        } else {
            assert!(hits.is_empty(), "{text}\n{trace:#?}");
        }
    }
    rows
}

fn number(n: u64) -> Option<Term> {
    Some(Literal::new_typed_literal(n.to_string(), triplelight_rdf::vocab::xsd::INTEGER).into())
}

#[test]
fn count_arms() {
    let Ok(arm) = std::env::var("TL_TEST_FACTOR_CHILD") else {
        let test = std::thread::current().name().unwrap().to_owned();
        for arm in [
            "off", "invalid", "rows", "factor", "cursor", "auto", "stats",
        ] {
            let output = Command::new(std::env::current_exe().unwrap())
                .args(["--exact", &test, "--nocapture"])
                .env("TL_TEST_FACTOR_CHILD", arm)
                .env(
                    "TL_FACTOR_COUNT",
                    match arm {
                        "cursor" => "factor",
                        "stats" => "auto",
                        _ => arm,
                    },
                )
                .env(
                    "TL_FACTOR_ROOTS",
                    if arm == "stats" { "stats" } else { "directory" },
                )
                .env(
                    "TL_REPR_INTERSECT",
                    if arm == "cursor" { "cursor" } else { "packed" },
                )
                .env_remove("TL_REPR_LOG")
                .output()
                .unwrap();
            assert!(
                output.status.success()
                    && String::from_utf8_lossy(&output.stdout).contains("1 passed"),
                "arm={arm}\n{}\n{}",
                String::from_utf8_lossy(&output.stdout),
                String::from_utf8_lossy(&output.stderr)
            );
        }
        return;
    };
    if arm == "cursor" {
        ordered_kernel(&fixture(), false);
        return;
    }
    if matches!(arm.as_str(), "stats" | "auto") {
        skew::verify(arm == "stats");
        if arm == "stats" {
            return;
        }
    }
    let expected = match arm.as_str() {
        "factor" => Some("weighted-count"),
        "rows" => Some("count-rows"),
        _ => None,
    };
    let snap = fixture();
    let optional =
        format!("{SOURCE} OPTIONAL {{ ?s <urn:tag> ?v }} OPTIONAL {{ ?s <urn:other> ?w }}");
    let counts = "(COUNT(*) AS ?all) (COUNT(?v) AS ?vCount) (COUNT(?w) AS ?wCount) (COUNT(?u) AS ?mandatory) (COUNT(DISTINCT ?s) AS ?distinct) (COUNT(?missing) AS ?zero)";
    assert_eq!(
        compare(
            &snap,
            &format!("SELECT {counts} WHERE {{ {optional} }}"),
            expected
        ),
        vec![vec![
            number(6),
            number(4),
            number(2),
            number(6),
            number(2),
            number(0)
        ]]
    );
    assert_eq!(
        compare(
            &snap,
            &format!("SELECT ?s {counts} WHERE {{ {optional} }} GROUP BY ?s"),
            expected
        ),
        vec![
            vec![
                Some(iri("urn:a")),
                number(4),
                number(4),
                number(0),
                number(4),
                number(1),
                number(0)
            ],
            vec![
                Some(iri("urn:b")),
                number(2),
                number(0),
                number(2),
                number(2),
                number(1),
                number(0)
            ]
        ]
    );
    for (body, count) in [
        (SOURCE.to_owned(), 3),
        (format!("{SOURCE} {TARGET}"), 9),
        (format!("{SOURCE} ?u <urn:rel> ?z ."), 5),
        (format!("{SOURCE} ?u <urn:rel> ?z . ?s <urn:allow> ?z ."), 2),
        (format!("{SOURCE} ?s <urn:also> ?u ."), 2),
        (format!("{SOURCE} ?s <urn:owner> ?u ."), 3),
        (format!("{SOURCE} ?other <urn:owner> ?u ."), 7),
        (
            format!("{SOURCE} OPTIONAL {{ ?s <urn:owner> ?x . ?x <urn:rel> ?z . }}"),
            8,
        ),
        (format!("{SOURCE} OPTIONAL {{ ?s <urn:absent> ?x }}"), 3),
        (
            format!(
                "{SOURCE} OPTIONAL {{ ?s <urn:k> <urn:B> . ?s <urn:q> <urn:yes> . ?s <urn:tag> ?x }}"
            ),
            5,
        ),
        ("?s <urn:owner> [] . ?s <urn:also> ?u .".to_owned(), 4),
        ("?s <urn:owner> ?x . ?s <urn:absent> ?r .".to_owned(), 0),
    ] {
        let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}");
        assert_eq!(
            compare(&snap, &text, expected),
            vec![vec![number(count)]],
            "{text}"
        );
    }
    for q in [
        "SELECT ?s (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?x . ?s <urn:absent> ?r . } GROUP BY ?s",
        "SELECT ?s (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?x . ?x <urn:rel> ?z . } GROUP BY ?s HAVING(COUNT(*) > 1)",
        "SELECT ?v (COUNT(*) AS ?n) WHERE { ?s <urn:name> ?v } GROUP BY ?v",
        "SELECT ?s (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?u . ?s <urn:allow> ?z . ?u <urn:rel> ?z } GROUP BY ?s",
        "SELECT (COUNT(DISTINCT ?u) AS ?n) WHERE { ?s <urn:owner> ?u . ?u <urn:rel> ?z . }",
    ] {
        compare(&snap, q, expected);
    }

    for q in [
        "SELECT (COUNT(DISTINCT *) AS ?n) WHERE { ?s <urn:owner> [] }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?s }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?v }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:k> <urn:A> OPTIONAL { ?s <urn:owner> ?x } OPTIONAL { ?s <urn:also> ?x } }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?u OPTIONAL { ?s <urn:also> ?u } }",
        "SELECT (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?u OPTIONAL { ?s <urn:allow> ?z FILTER(?z != ?u) } }",
        "SELECT (COUNT(DISTINCT ?v) AS ?n) WHERE { ?s <urn:k> <urn:A> OPTIONAL { ?s <urn:tag> ?v } }",
        "SELECT (COUNT(?v) AS ?n) WHERE { VALUES ?v { UNDEF <urn:x> <urn:x> } }",
        "SELECT (COUNT(1/0) AS ?n) WHERE { ?s <urn:k> <urn:A> }",
        "SELECT ?s (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?v } GROUP BY ?s LIMIT 1",
        "SELECT ?s ?v (COUNT(*) AS ?n) WHERE { ?s <urn:owner> ?v } GROUP BY ?s ?v",
        "SELECT ?s ?t WHERE { ?s <urn:owner> ?u . ?t <urn:name> ?v . }",
    ] {
        compare(&snap, q, None);
    }
    if matches!(arm.as_str(), "auto" | "rows" | "factor") {
        fanout(&arm);
    }
    if arm == "factor" {
        invalid_stream(&snap);
        overflow_and_zero();
        budget_fallback(&snap);
        abort_and_recover(&snap);
        ordered_kernel(&snap, true);
        exhaustive();
    }
}

fn overflow_and_zero() {
    let mut triples = vec![(iri("urn:other"), iri("urn:stop"), iri("urn:key"))];
    let mut body = String::new();
    for i in 0..20 {
        for j in 0..128 {
            triples.push((
                iri("urn:s"),
                iri(&format!("urn:p{i}")),
                iri(&format!("urn:o{j}")),
            ));
        }
        body.push_str(&format!("?s <urn:p{i}> ?x{i} . "));
        if i != 8 && i != 19 {
            continue;
        }
        // Two roots of mass 2^63 fit separately even though their sum
        // cannot be narrowed to u64. At degree 128^20 a single root
        // exceeds the contract. Reject either axis order and free both.
        let mut axes = triples.clone();
        if i == 8 {
            axes.extend(
                triples
                    .iter()
                    .skip(1)
                    .map(|(_, p, o)| (iri("urn:s2"), p.clone(), o.clone())),
            );
        }
        let pair = MemSnap::new(axes);
        let text = format!("{body} ?t <urn:stop> <urn:key> .");
        endpoint_query(
            &pair,
            &text,
            &MemoryBudget::new(1 << 20),
            |ctx, patterns, endpoints| {
                for (roots, first) in [(endpoints, 0), ([endpoints[1], endpoints[0]], 1)] {
                    let result = ctx.try_endpoint_factors(patterns, roots);
                    if i == 8 {
                        let factors = result.unwrap();
                        assert_eq!(factors[first].mass(), 1u128 << 64);
                        assert_eq!(
                            factors[first].entries().map(|(_, w)| w).collect::<Vec<_>>(),
                            [1u64 << 63; 2]
                        );
                        assert_eq!(factors[1 - first].mass(), 1);
                    } else {
                        assert!(result.is_none());
                    }
                }
            },
        );
        let snap = MemSnap::new(triples.clone());
        let query = |text: &str| query_with(&snap, text, &Options::default());
        let global = query(&format!("SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}"));
        if i == 8 {
            assert_eq!(sorted_rows(global.unwrap()), vec![vec![number(1 << 63)]]);
        } else {
            assert!(
                global
                    .unwrap_err()
                    .to_string()
                    .contains("aggregate count overflow")
            );
        }
        let grouped = query(&format!(
            "SELECT ?s (COUNT(*) AS ?n) WHERE {{ {body} }} GROUP BY ?s"
        ));
        assert!(
            grouped
                .unwrap_err()
                .to_string()
                .contains("aggregate count overflow")
        );
        let absent = query(&format!(
            "SELECT (COUNT(*) AS ?n) WHERE {{ {body} ?s <urn:stop> ?z }}"
        ))
        .unwrap();
        assert_eq!(sorted_rows(absent), vec![vec![number(0)]]);
        let present = query(&format!(
            "SELECT (COUNT(DISTINCT ?s) AS ?n) WHERE {{ {body} }}"
        ))
        .unwrap();
        assert_eq!(sorted_rows(present), vec![vec![number(1)]]);
    }
}

fn budget_fallback(snap: &MemSnap) {
    let budget = MemoryBudget::new(512);
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {SOURCE} }}");
    let (out, trace) = plan_trace::capture(|| {
        query_with(
            snap,
            &text,
            &Options {
                memory_budget: Some(&budget),
                ..Options::default()
            },
        )
        .unwrap()
    });
    assert_eq!(sorted_rows(out), vec![vec![number(3)]]);
    assert!(
        trace.iter().any(|t| t.contains("weighted-fallback")),
        "{trace:#?}"
    );
    assert_eq!(budget.used(), 0);
}

fn exhaustive() {
    // Every three-node directed graph, including loops. The independently
    // enumerated rows below use no query evaluator or storage primitive.
    let nodes = [iri("urn:0"), iri("urn:1"), iri("urn:2")];
    let optional = "SELECT ?x (COUNT(*) AS ?all) (COUNT(?z) AS ?a) (COUNT(?w) AS ?b)
         WHERE { ?x <urn:k> <urn:yes> OPTIONAL { ?x <urn:p> ?y . ?y <urn:p> ?z }
                 OPTIONAL { ?w <urn:p> ?x } } GROUP BY ?x";
    let triangle = "SELECT ?x (COUNT(*) AS ?all)
        WHERE { ?x <urn:p> ?y . ?y <urn:p> ?z . ?z <urn:p> ?x . ?y <urn:p> ?w } GROUP BY ?x";
    for mask in 0..512u16 {
        let connected = |x: usize, y: usize| mask & (1 << (3 * x + y)) != 0;
        let mut triples = Vec::new();
        let mut triangles = Vec::new();
        let mut optionals = Vec::new();
        for x in 0..3 {
            triples.push((nodes[x].clone(), iri("urn:k"), iri("urn:yes")));
            let (mut paths, mut incoming, mut witnesses) = (0u64, 0u64, 0u64);
            for y in 0..3 {
                incoming += u64::from(connected(y, x));
                if !connected(x, y) {
                    continue;
                }
                triples.push((nodes[x].clone(), iri("urn:p"), nodes[y].clone()));
                for z in 0..3 {
                    if !connected(y, z) {
                        continue;
                    }
                    paths += 1;
                    if connected(z, x) {
                        witnesses += (0..3).filter(|&w| connected(y, w)).count() as u64;
                    }
                }
            }
            if witnesses != 0 {
                triangles.push(vec![Some(nodes[x].clone()), number(witnesses)]);
            }
            optionals.push(vec![
                Some(nodes[x].clone()),
                number(paths.max(1) * incoming.max(1)),
                number(paths * incoming.max(1)),
                number(paths.max(1) * incoming),
            ]);
        }
        let snap = MemSnap::new(triples);
        for (q, answer) in [(optional, optionals), (triangle, triangles)] {
            let (out, trace) =
                plan_trace::capture(|| query_with(&snap, q, &Options::default()).unwrap());
            assert_eq!(sorted_rows(out), answer, "mask={mask} q={q}");
            assert!(
                trace.iter().any(|s| s.contains("strategy=weighted-count ")),
                "{trace:#?}"
            );
        }
    }
}

fn endpoint_query(
    snap: &MemSnap,
    body: &str,
    budget: &MemoryBudget,
    check: impl FnOnce(&Ctx<'_, MemSnap>, &[crate::sparql::TriplePattern], [usize; 2]),
) {
    let query =
        parse_query_with_aggregates(&format!("SELECT ?s ?t WHERE {{ {body} }}"), None, None)
            .unwrap();
    let Query::Select { ref pattern, .. } = query else {
        unreachable!()
    };
    let GraphPattern::Project { inner, .. } = pattern else {
        unreachable!()
    };
    let GraphPattern::Bgp { patterns } = &**inner else {
        unreachable!()
    };
    let views = Views::new(None, snap, None, None, &[]).unwrap();
    let opts = Options {
        memory_budget: Some(budget),
        ..Options::default()
    };
    let mut ctx = Ctx::for_query(
        snap,
        None,
        &views,
        Vec::new(),
        &query,
        &opts,
        Default::default(),
        Default::default(),
    );
    ctx.register_all(pattern);
    check(&ctx, patterns, [ctx.vars["s"], ctx.vars["t"]]);
    assert_eq!(budget.used(), 0);
}

// Emit the native input and result of this fixed ASCII fixture for a
// separate checker. Numeric arrays use JSON-compatible integer syntax.
fn report_fixture(
    ctx: &Ctx<'_, MemSnap>,
    patterns: &[crate::sparql::TriplePattern],
    axes: &[crate::agg::WeightedFactor<'_>; 2],
) {
    use crate::pattern::Slot;
    let snap = ctx.snap;
    let dictionary = snap
        .terms
        .iter()
        .enumerate()
        .map(|(i, term)| format!(r#""{}":{:?}"#, i + 1, term.to_string()))
        .collect::<Vec<_>>()
        .join(",");
    let triples = snap
        .range(Perm::Spo, &[])
        .iter()
        .map(|t| t.map(|key| key.0))
        .collect::<Vec<_>>();
    let edge = snap.ids[&iri("urn:edge")].0;
    let term = |slot| match slot {
        Slot::Const(Some(id)) => id.0.to_string(),
        Slot::Const(None) => panic!("fixture has an unknown constant"),
        Slot::Var(i) => {
            let (name, _) = ctx.vars.iter().find(|(_, idx)| **idx == i).unwrap();
            format!(r#""?{name}""#)
        }
    };
    let axis = |i: usize, root: &str| {
        let root_slot = Slot::Var(ctx.vars[root]);
        let patterns = patterns
            .iter()
            .map(|p| ctx.slots(p))
            .filter(|slots| slots.contains(&root_slot))
            .map(|slots| format!("[{}]", slots.map(term).join(",")))
            .collect::<Vec<_>>()
            .join(",");
        let entries = axes[i]
            .entries()
            .map(|(key, w)| [key.0, w])
            .collect::<Vec<_>>();
        let mass = axes[i].mass();
        format!(
            r#"{{"root":"{root}","patterns":[{patterns}],"entries":{entries:?},"mass":{mass}}}"#
        )
    };
    let source = axis(0, "s");
    let target = axis(1, "t");
    println!(
        r#"weighted_fixture {{"dictionary":{{{dictionary}}},"triples":{triples:?},"source":{source},"target":{target},"edge":{edge}}}"#
    );
}

#[test]
fn endpoint_weights_reservations_and_refusal() {
    let snap = fixture();
    let budget = MemoryBudget::new(1 << 20);
    let body = format!("{TARGET} {SOURCE}");
    endpoint_query(&snap, &body, &budget, |ctx, patterns, endpoints| {
        let axes = ctx.try_endpoint_factors(patterns, endpoints).unwrap();
        let mut expected = [
            vec![(snap.ids[&iri("urn:a")], 2), (snap.ids[&iri("urn:b")], 1)],
            vec![(snap.ids[&iri("urn:a")], 1), (snap.ids[&iri("urn:d")], 2)],
        ];
        for (want, actual) in expected.iter_mut().zip(&axes) {
            want.sort_unstable();
            assert_eq!(actual.entries().collect::<Vec<_>>(), *want);
            assert_eq!(actual.mass(), 3);
        }
        report_fixture(ctx, patterns, &axes);
        assert_eq!(budget.used(), 2 * 8 * 16);
        drop(axes);
        assert_eq!(budget.used(), 0);
        assert!(
            ctx.try_endpoint_factors(patterns, [endpoints[0]; 2])
                .is_none()
        );
        let mut reverse = endpoints;
        reverse.reverse();
        let swapped = ctx.try_endpoint_factors(patterns, reverse).unwrap();
        assert_eq!(swapped[0].entries().collect::<Vec<_>>(), expected[1]);
        assert_eq!(swapped[1].entries().collect::<Vec<_>>(), expected[0]);
    });
    // Enough for the plan and the first endpoint but not its partner.
    let limited = MemoryBudget::new(5 * 1024 + 4 * 128 + 128);
    endpoint_query(&snap, &body, &limited, |ctx, patterns, endpoints| {
        assert!(ctx.try_endpoint_factors(patterns, endpoints).is_none());
    });
    for text in [
        format!("{body} ?s <urn:p> ?t"),
        format!("{body} ?z <urn:q> <urn:yes>"),
        format!("{SOURCE} ?t <urn:name> ?u"),
        "?s ?p ?u . ?t <urn:k> <urn:A>".to_owned(),
    ] {
        endpoint_query(&snap, &text, &budget, |ctx, patterns, endpoints| {
            assert!(ctx.try_endpoint_factors(patterns, endpoints).is_none());
        });
    }
}

// Fail only after a positive prefix of the source factor was read. The
// caller must drop staging buffers, report the interruption, and allow
// the same worker to execute another query with the original budget.
#[derive(Clone, Copy, PartialEq)]
enum Access {
    RejectSeed,
    WideBounds,
    BadSeek,
    Duplicate,
    WrongCount,
    PartialRefusal,
    FailingSeek,
    FailingTail,
    Refused,
    Ordered,
}

struct Reader<'a> {
    access: Access,
    graph: &'a MemSnap,
    calls: std::sync::atomic::AtomicUsize,
    cancel: Option<&'a crate::Interrupt>,
}

impl Dictionary for Reader<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.graph.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.graph.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.graph.with_term(id, f)
    }
}

impl Snapshot for Reader<'_> {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.graph.scan(perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        if self.access == Access::RejectSeed && prefix.len() == 1 {
            return Err(StorageError::other("unexpected root seed count"));
        }
        self.graph.count(perm, prefix)
    }
    fn prefix_profile(&self, perm: Perm, prefix: &[TermId]) -> Option<PrefixProfile> {
        let n = self.graph.range(perm, prefix).len() as u64;
        let bounds = if self.access == Access::WideBounds {
            (0, u64::MAX)
        } else {
            (n, n)
        };
        Some(PrefixProfile::new(
            Encoding::Packed,
            bounds,
            1,
            n,
            n * 2,
            0,
            false,
            false,
        ))
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        if self.access == Access::BadSeek {
            return Ok(Some(crate::UNBOUND));
        }
        if self.access == Access::FailingSeek
            && self
                .calls
                .fetch_add(1, std::sync::atomic::Ordering::Relaxed)
                == 3
        {
            if let Some(i) = self.cancel {
                i.cancel();
            } else {
                return Err(StorageError::other("injected prefix failure"));
            }
        }
        self.graph.seek(perm, prefix, target)
    }

    fn intersect_tails(
        &self,
        lists: &[(Perm, [TermId; 2])],
        check: &dyn Fn(),
        mut emit: Option<&mut dyn FnMut(TermId)>,
    ) -> Result<Option<u64>, StorageError> {
        if matches!(self.access, Access::FailingSeek | Access::BadSeek) {
            return Ok(None);
        }
        self.calls
            .fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        if self.access == Access::Refused {
            return Ok(None);
        }
        let [(perm, prefix), rest @ ..] = lists else {
            return Ok(None);
        };
        let mut delivered = 0;
        for row in self.graph.range(*perm, prefix) {
            check();
            let id = row[2];
            if rest
                .iter()
                .all(|(p, h)| self.graph.range(*p, h).iter().any(|r| r[2] == id))
            {
                if let Some(f) = &mut emit {
                    f(id);
                    if self.access == Access::Duplicate {
                        f(id);
                    }
                }
                if self.access == Access::PartialRefusal {
                    return Ok(None);
                }
                delivered += 1;
                if self.access == Access::FailingTail {
                    if let Some(i) = self.cancel {
                        i.cancel();
                        check();
                    }
                    return Err(StorageError::other("injected prefix failure"));
                }
            }
        }
        Ok(Some(
            delivered + u64::from(self.access == Access::WrongCount),
        ))
    }
}

fn invalid_stream(snap: &MemSnap) {
    let budget = MemoryBudget::new(1 << 20);
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {SOURCE} {TARGET} }}");
    for (access, message) in [
        (Access::BadSeek, "non-monotone factor seek"),
        (Access::Duplicate, "non-monotone tail intersection"),
        (Access::WrongCount, "inconsistent tail intersection"),
        (Access::PartialRefusal, "inconsistent tail intersection"),
    ] {
        let reader = Reader {
            access,
            graph: snap,
            calls: std::sync::atomic::AtomicUsize::new(0),
            cancel: None,
        };
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let error = query_with(&reader, &text, &opts).unwrap_err();
        assert_eq!(error.kind, crate::QueryErrorKind::Storage);
        assert!(error.message.contains(message), "{error}");
        assert_eq!(budget.used(), 0);
    }
}

fn fanout(arm: &str) {
    let budget = MemoryBudget::new(1 << 23);
    let optional = "SELECT (COUNT(*) AS ?n) WHERE {
        <urn:root> <urn:k> ?s . OPTIONAL { ?s <urn:left> ?u } OPTIONAL { ?v <urn:right> ?s }
    }";
    let grouped = "SELECT ?s (COUNT(*) AS ?n) (COUNT(?v) AS ?b) WHERE {
        <urn:root> <urn:k> ?s . ?s <urn:left> ?u . ?v <urn:right> ?s
    } GROUP BY ?s";
    for degree in [1, 128] {
        let mut triples = vec![(iri("urn:root"), iri("urn:k"), iri("urn:s"))];
        for i in 0..degree {
            let witness = iri(&format!("urn:w{i}"));
            triples.push((iri("urn:s"), iri("urn:left"), witness.clone()));
            triples.push((witness, iri("urn:right"), iri("urn:s")));
        }
        let graph = MemSnap::new(triples);
        let n = degree * degree;
        let mut reader = Reader {
            access: if arm == "factor" {
                Access::RejectSeed
            } else {
                Access::Ordered
            },
            graph: &graph,
            calls: std::sync::atomic::AtomicUsize::new(0),
            cancel: None,
        };
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        for (q, answer) in [
            (optional, vec![vec![number(n)]]),
            (
                grouped,
                vec![vec![Some(iri("urn:s")), number(n), number(n)]],
            ),
        ] {
            let (out, trace) = plan_trace::capture(|| query_with(&reader, q, &opts).unwrap());
            assert_eq!(sorted_rows(out), answer);
            let expected = match arm {
                "rows" => "strategy=count-rows ",
                "auto" if degree == 1 => "strategy=weighted-current ",
                _ => "strategy=weighted-count ",
            };
            let stage = trace
                .iter()
                .find(|t| t.contains(expected))
                .unwrap_or_else(|| panic!("{trace:#?}"));
            if arm == "auto" {
                assert!(
                    stage.contains(&format!("factor_reason=Cost estimated_rows={n} ")),
                    "{stage}"
                );
            }
            if arm == "rows" {
                assert!(
                    stage.contains(&format!("materialized_rows={n} ")),
                    "{stage}"
                );
            } else if stage.contains("strategy=weighted-count ") {
                assert!(stage.contains("factor_seeks=0 degree_probes=2 "), "{stage}");
                assert!(
                    stage.contains(&format!("materialized_rows=0 implicit_rows={n} ")),
                    "{stage}"
                );
            }
            assert_eq!(budget.used(), 0);
        }
        if arm == "auto" && degree == 1 {
            let (_, missing) = plan_trace::capture(|| query_with(&graph, grouped, &opts).unwrap());
            assert!(
                missing
                    .iter()
                    .any(|t| t.contains("factor_reason=MissingProfile ")),
                "{missing:#?}"
            );
            reader.access = Access::WideBounds;
            let (_, limited) = plan_trace::capture(|| query_with(&reader, grouped, &opts).unwrap());
            assert!(
                limited.iter().any(|t| t.contains("factor_reason=Budget ")),
                "{limited:#?}"
            );
            assert_eq!(budget.used(), 0);
        }
    }
}

fn abort_and_recover(snap: &MemSnap) {
    let budget = MemoryBudget::new(1 << 20);
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {SOURCE} {TARGET} }}");
    for (access, cancelled) in [
        (Access::FailingSeek, false),
        (Access::FailingSeek, true),
        (Access::FailingTail, false),
        (Access::FailingTail, true),
    ] {
        let interrupt = crate::Interrupt::new();
        let guarded = Reader {
            access,
            graph: snap,
            calls: std::sync::atomic::AtomicUsize::new(0),
            cancel: cancelled.then_some(&interrupt),
        };
        let opts = Options {
            interrupt: Some(&interrupt),
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let error = query_with(&guarded, &text, &opts).unwrap_err();
        if cancelled {
            assert_eq!(error.kind, crate::QueryErrorKind::Cancelled);
        } else {
            assert_eq!(error.kind, crate::QueryErrorKind::Storage);
            assert!(error.message.contains("injected prefix failure"));
        }
        assert_eq!(budget.used(), 0);
        let clean = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        assert_eq!(
            sorted_rows(query_with(snap, &text, &clean).unwrap()),
            vec![vec![number(9)]]
        );
        assert_eq!(budget.used(), 0);
    }
}

fn ordered_kernel(snap: &MemSnap, direct: bool) {
    let budget = MemoryBudget::new(1 << 20);
    let text = format!("SELECT (COUNT(*) AS ?n) WHERE {{ {SOURCE} {TARGET} }}");
    for access in [Access::Ordered, Access::Refused] {
        let reader = Reader {
            access,
            graph: snap,
            calls: std::sync::atomic::AtomicUsize::new(0),
            cancel: None,
        };
        let opts = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (out, trace) = plan_trace::capture(|| query_with(&reader, &text, &opts).unwrap());
        assert_eq!(sorted_rows(out), vec![vec![number(9)]]);
        let accepted = direct && access == Access::Ordered;
        let stage = trace
            .iter()
            .find(|t| t.contains("strategy=weighted-endpoints "))
            .unwrap();
        assert!(stage.contains("source_mass=3 target_mass=3"), "{stage}");
        if accepted {
            assert!(
                stage.contains("tail_intersections=2 tail_keys=4 cursor_fallbacks=0"),
                "{stage}"
            );
        } else {
            assert!(
                stage.contains("tail_intersections=0 tail_keys=0 cursor_fallbacks=2"),
                "{stage}"
            );
        }
        assert_eq!(
            reader.calls.load(std::sync::atomic::Ordering::Relaxed),
            if direct { 2 } else { 0 }
        );
        if accepted {
            // Both guards hit for a. The first guard for b skips to d.
            // That miss must end the lookup without testing d anywhere.
            let guarded = format!(
                "SELECT (COUNT(*) AS ?n) WHERE {{
                {SOURCE} OPTIONAL {{ ?s <urn:k> <urn:B> . ?s <urn:q> <urn:yes> . ?s <urn:tag> ?x }}
            }}"
            );
            let (out, trace) =
                plan_trace::capture(|| query_with(&reader, &guarded, &opts).unwrap());
            assert_eq!(sorted_rows(out), vec![vec![number(5)]]);
            assert!(
                trace
                    .iter()
                    .any(|t| t.contains("factor_seeks=3 degree_probes=3 ")),
                "{trace:#?}"
            );
        }
        assert_eq!(budget.used(), 0);
    }
}
