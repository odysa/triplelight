//! Exercise admitted pages through query execution. Rebuild the reference RDF
//! graph after each edit so a bad patch cannot also affect the expected answer.
use std::{collections::HashMap, sync::Arc};
use triplelight::exec::{Options, QueryResult, plan_trace, query_with};
use triplelight::storage::{
    Dictionary, DiskSnapshot, MemorySnapshot, Snapshot, write_disk_snapshot,
};
use triplelight::store::{Change, Overlay};
use triplelight_rdf::{Literal, NamedNode, Term, Triple, vocab::xsd};

const READINGS: &str = "SELECT ?site (COUNT(*) AS ?n) (SUM(?v) AS ?sum) (AVG(?v) AS ?avg)
    WHERE { ?e <urn:site> ?site . ?e <urn:value> ?v } GROUP BY ?site";
const WINDOWS: &str = r#"PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
    SELECT ?site ?a ?b WHERE {
      { SELECT ?site (COUNT(?e) AS ?a) WHERE {
          ?e <urn:site> ?site . ?e <urn:date> ?d . FILTER(?d < "2025-04-20"^^xsd:date)
        } GROUP BY ?site }
      { SELECT ?site (COUNT(?e) AS ?b) WHERE {
          ?e <urn:site> ?site . ?e <urn:date> ?d . FILTER(?d >= "2025-04-10"^^xsd:date)
        } GROUP BY ?site }
    }"#;
const CHANNELS: &str = "SELECT ?site (COUNT(?channel) AS ?n) WHERE {
    ?e <urn:site> ?site . ?e <urn:device> ?d . ?d <urn:channel> ?channel
    } GROUP BY ?site";

fn iri(name: &str) -> NamedNode {
    NamedNode::new(format!("urn:{name}")).unwrap()
}

fn edge(s: &str, p: &str, o: impl Into<Term>) -> Triple {
    Triple::new(iri(s), iri(p), o)
}

fn date(day: usize) -> Literal {
    Literal::new_typed_literal(format!("2025-04-{day:02}"), xsd::DATE)
}

fn observations() -> Vec<Triple> {
    let mut graph = Vec::new();
    // Concentrate multi-valued sites and readings in the first page.
    // Later pages have holes, dense pairs and sparse device runs.
    for i in 0..8192 {
        let event = format!("event:{i:05}");
        let site = |i: usize| iri(&format!("station:{}", i % 23));
        let device = |i: usize| iri(&format!("meter:{}", i % 41));
        if i >= 3000 || i % 3 != 0 {
            graph.push(edge(&event, "site", site(i)));
            if i < 3000 && i % 31 == 0 {
                graph.push(edge(&event, "site", site(i + 1)));
            }
        }
        if !(1700..3400).contains(&i) {
            graph.push(edge(&event, "value", Literal::from((i % 101) as i64 - 50)));
            if i < 3000 && i % 11 == 0 {
                graph.push(edge(&event, "value", Literal::from(91i64)));
            }
        }
        if i % 7 != 0 {
            graph.push(edge(&event, "date", date(i % 28 + 1)));
            if i % 13 == 0 {
                graph.push(edge(&event, "date", date((i + 11) % 28 + 1)));
            }
        }
        if i % 5 != 0 {
            graph.push(edge(&event, "device", device(i)));
            if i % 17 == 0 {
                graph.push(edge(&event, "device", device(i + 1)));
            }
        }
    }
    for d in 0..41 {
        for c in 0..=d % 4 {
            graph.push(edge(
                &format!("meter:{d}"),
                "channel",
                iri(&format!("ch:{c}")),
            ));
        }
    }
    // A single event shared across two sites. Its meters contribute 2 + 3
    // channel bindings, including repeated channel IDs on different meters.
    for station in ["north", "west"] {
        graph.push(edge("sample", "site", iri(station)));
    }
    for v in [-3i64, 2, 7] {
        graph.push(edge("sample", "value", Literal::from(v)));
    }
    for d in [3, 15, 27] {
        graph.push(edge("sample", "date", date(d)));
    }
    for d in ["meter:1", "meter:2"] {
        graph.push(edge("sample", "device", iri(d)));
    }
    graph
}

// Every test query projects its group key first. Check uniqueness as well
// as RDF term types, unbound positions and exact aggregate values.
type Groups = HashMap<Term, Vec<Option<Term>>>;

fn groups(snap: &impl Snapshot, query: &str, general: bool) -> Groups {
    let opts = Options {
        general_group: general,
        count_pushdown: !general,
        range_pushdown: !general,
        ..Options::default()
    };
    let QueryResult::Solutions { rows, .. } = query_with(snap, query, &opts).unwrap() else {
        panic!("expected SELECT results");
    };
    let mut out = Groups::new();
    for mut row in rows {
        let key = row.remove(0).expect("bound site");
        assert!(
            out.insert(key, row).is_none(),
            "duplicate group for {query}"
        );
    }
    out
}

fn number(v: i64) -> Option<Term> {
    Some(Literal::from(v).into())
}

fn check_plans(snap: &impl Snapshot, reference: &MemorySnapshot, changed: bool) {
    let (n, sum, mean, right, channels) = if changed {
        (5, 132, "26.4", 3, 6)
    } else {
        (3, 6, "2.0", 2, 5)
    };
    let mean = Some(Literal::new_typed_literal(mean, xsd::DECIMAL).into());
    for (query, strategy, property, north) in [
        (
            READINGS,
            "column-integer-group",
            "value",
            vec![number(n), number(sum), mean],
        ),
        (
            WINDOWS,
            "shared-count-join-columns",
            "date",
            vec![number(2), number(right)],
        ),
        (
            CHANNELS,
            "factorized-tree",
            "device",
            vec![number(channels)],
        ),
    ] {
        let expected = groups(reference, query, true);
        assert_eq!(expected[&Term::from(iri("north"))], north, "{query}");
        assert_eq!(expected.contains_key(&Term::from(iri("west"))), !changed);
        if !changed {
            assert_eq!(groups(snap, query, false), expected, "cold {query}");
        }
        let (actual, trace) = plan_trace::capture(|| groups(snap, query, false));
        assert_eq!(actual, expected, "{query}");
        assert!(
            trace
                .iter()
                .any(|line| line.contains(&format!("strategy={strategy}"))),
            "{trace:?}"
        );
        // The factorized strategy also has index-only implementations.
        // A zero row cap proves the query itself admitted both operands.
        for name in ["site", property] {
            let p = snap.lookup(&iri(name).into()).unwrap().unwrap();
            let column = snap.predicate_column(p, 0, &|| {}).unwrap().expect(name);
            assert!(column.functional().is_none(), "expected pages for {name}");
        }
    }
}

fn edited(
    base: &Overlay,
    graph: &[Triple],
    changes: &[(Change, Triple)],
) -> (Overlay, MemorySnapshot) {
    let (snapshot, count) = base.with_changes(changes).unwrap();
    assert_eq!(count, changes.len());
    let mut rebuilt = graph.to_vec();
    for (change, edge) in changes {
        match change {
            Change::Insert => rebuilt.push(edge.clone()),
            Change::Delete => rebuilt.retain(|row| row != edge),
        }
    }
    (snapshot, MemorySnapshot::from_triples(rebuilt))
}

#[test]
fn sparse_pages_match_unprojected_groups_and_rebuilt_deltas() {
    use Change::{Delete, Insert};
    let graph = observations();
    let reference = MemorySnapshot::from_triples(graph.iter().cloned());
    let dir = std::env::temp_dir().join(format!("triplelight-adaptive-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    write_disk_snapshot(&dir, &reference).unwrap();
    let disk = DiskSnapshot::open(&dir).unwrap();
    check_plans(&disk, &reference, false);

    let base = Overlay::from_base(Arc::new(disk));
    let changes = [
        (Delete, edge("sample", "site", iri("west"))),
        (Delete, edge("sample", "value", Literal::from(-3i64))),
        (Insert, edge("sample", "value", Literal::from(119i64))),
        (Delete, edge("sample", "date", date(15))),
        (Delete, edge("sample", "device", iri("meter:1"))),
        (Insert, edge("new", "site", iri("north"))),
        (Insert, edge("new", "site", iri("east"))),
        (Insert, edge("new", "value", Literal::from(-5i64))),
        (Insert, edge("new", "value", Literal::from(9i64))),
        (Insert, edge("new", "date", date(17))),
        (Insert, edge("new", "date", date(29))),
        (Insert, edge("new", "device", iri("meter:0"))),
        (Insert, edge("new", "device", iri("added"))),
        (Insert, edge("added", "channel", iri("ch:0"))),
        (Insert, edge("added", "channel", iri("ch:2"))),
    ];
    let (changed, rebuilt) = edited(&base, &graph, &changes);
    check_plans(&changed, &rebuilt, true);

    for value in [
        Literal::new_simple_literal("missing"),
        Literal::from(i64::MAX),
    ] {
        let changes = [
            (Insert, edge("bad", "site", iri("isolated"))),
            (Insert, edge("bad", "value", Literal::from(1i64))),
            (Insert, edge("bad", "value", value)),
        ];
        let (bad, rebuilt) = edited(&base, &graph, &changes);
        let value = bad.lookup(&iri("value").into()).unwrap().unwrap();
        assert!(bad.predicate_column(value, 0, &|| {}).unwrap().is_some());
        let (actual, trace) = plan_trace::capture(|| groups(&bad, READINGS, false));
        assert_eq!(actual, groups(&rebuilt, READINGS, true));
        assert_eq!(
            actual[&Term::from(iri("isolated"))],
            [number(2), None, None]
        );
        assert!(
            !trace
                .iter()
                .any(|l| l.contains("strategy=column-integer-group"))
        );
    }
    std::fs::remove_dir_all(dir).unwrap();
}
