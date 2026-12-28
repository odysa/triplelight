//! Replay the ordinary BGP's row order, including the planner's second choice.
//! Use a fresh process for each mode because TL_PATH_REDUCE is read once.
mod exits;
use std::{env, process::Command};
use triplelight::{
    exec::{Options, QueryResult, plan_trace, query_with},
    opt::Stats,
    rdf::{NamedNode, Triple},
    storage::{
        MemorySnapshot, Snapshot,
        wide_tables::{BuildOptions, WithTables},
    },
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Shape {
    TwoSpokes,
    ThreeSpokes,
    Grouped,
}

fn iri(name: &str) -> NamedNode {
    NamedNode::new(format!("urn:{name}")).unwrap()
}

fn edge(s: &str, p: &str, o: &str) -> Triple {
    Triple::new(iri(s), iri(p), iri(o))
}

impl Shape {
    fn graph(self, n: usize) -> MemorySnapshot {
        let mut data = Vec::new();
        if self == Self::Grouped {
            // Only y joins. Two incoming and two outgoing edges make the
            // difference between (x,y,z) and (y,z,x) visible at OFFSET 1.
            for i in 0..n {
                data.push(edge(
                    &format!("x{i}"),
                    "p",
                    if i < 2 { "y" } else { "away" },
                ));
            }
            for i in 0..n {
                data.push(edge(
                    if i < 2 { "y" } else { "other" },
                    "q",
                    &format!("z{i}"),
                ));
            }
            data.extend([edge("z0", "h", "t"), edge("z1", "h", "t")]);
        } else {
            // x has two values per spoke. Disjoint extra subjects raise
            // estimates without growing the result. Type every center so
            // a real wide table covers all of the queried predicates.
            let kind = NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").unwrap();
            let typed = |s: &str| Triple::new(iri(s), kind.clone(), iri("C"));
            let spokes: &[&str] = if self == Self::ThreeSpokes {
                &["r", "p", "q"]
            } else {
                &["p", "q"]
            };
            for &p in spokes {
                let other = format!("away{p}");
                for i in 0..n - usize::from(p == "r") {
                    let s = if i < 2 { "x" } else { &other };
                    data.push(edge(s, p, &format!("{p}{i}")));
                }
                data.push(typed(&other));
            }
            data.extend([typed("x"), edge("x", "h", "t"), edge("p1", "g", "p0")]);
        }
        MemorySnapshot::from_triples(data)
    }

    fn query(self, closure: bool) -> String {
        let (vars, body) = match self {
            Self::TwoSpokes => ("?p ?q", "?x :p ?p . ?x :q ?q ."),
            Self::ThreeSpokes => ("?r ?p ?q", "?x :r ?r . ?x :p ?p . ?x :q ?q ."),
            Self::Grouped => ("?x ?y ?z", "?x :p ?y . ?y :q ?z ."),
        };
        let guard = if closure { "?p :g* :p0 ." } else { "" };
        let tail = if self == Self::Grouped {
            "?z :h+ :t"
        } else {
            "?x (:h|:h) :t"
        };
        format!("PREFIX : <urn:> SELECT {vars} WHERE {{ {body} {guard} {tail} }}")
    }

    fn order(self, planned: bool) -> &'static str {
        // In the three-spoke case r stays first. The planner breaks the
        // p/q tie by choosing p last, while greedy chooses p next.
        match (self, planned) {
            (Self::ThreeSpokes, true) => "order=0,2,1",
            (Self::ThreeSpokes, false) => "order=0,1,2",
            (_, true) => "order=1,0",
            (_, false) => "order=0,1",
        }
    }
}

fn select(graph: &impl Snapshot, text: &str, opts: Options<'_>) -> (Vec<Vec<String>>, String) {
    let (result, trace) = plan_trace::capture(|| query_with(graph, text, &opts).unwrap());
    let QueryResult::Solutions { rows, .. } = result else {
        panic!("SELECT expected")
    };
    let rows = rows
        .into_iter()
        .map(|row| {
            row.into_iter()
                .map(|t| t.expect("all variables bound").to_string())
                .collect()
        })
        .collect();
    (rows, trace.join("\n"))
}

fn has(trace: &str, field: &str) -> bool {
    trace.split_ascii_whitespace().any(|value| value == field)
}

// A forced table can choose a different traversal. Compare the full bag,
// then check its slice against its own order.
fn forced_table(
    graph: &impl Snapshot,
    opts: Options<'_>,
    query: &str,
    slice: &str,
    offset: usize,
    mut expected: Vec<Vec<String>>,
) {
    let run = |text: &str| {
        let forced = Options {
            force_wide_tables: true,
            ..opts
        };
        let (rows, trace) = select(graph, text, forced);
        assert!(has(&trace, "strategy=wide-forced"), "{trace}");
        assert!(!has(&trace, "strategy=path-power"), "{trace}");
        assert!(!has(&trace, "strategy=path-guarded-chain"), "{trace}");
        rows
    };
    let mut rows = run(query);
    assert_eq!(run(slice), &rows[offset..=offset]);
    expected.sort_unstable();
    rows.sort_unstable();
    assert_eq!(rows, expected);
}

fn check(shape: Shape, n: usize, above_gate: bool, enabled: bool) {
    let plain = shape.graph(n);
    let stats = Stats::from_snapshot(&plain).unwrap();
    let wide = WithTables::build(
        shape.graph(n),
        BuildOptions {
            min_fill: 0.0,
            min_share: 0.0,
        },
    )
    .unwrap();
    let wide_stats = Stats::from_snapshot(&wide).unwrap();
    let power = shape != Shape::Grouped;
    let offset = if power { 2 } else { 1 };
    let count = match shape {
        Shape::TwoSpokes => 8,
        Shape::ThreeSpokes => 16,
        Shape::Grouped => 4,
    };
    if power {
        assert!(wide.table_count() > 0);
    }
    for closure in [false, true] {
        if closure && !power {
            continue;
        }
        let text = shape.query(closure);
        let sliced = format!("{text} LIMIT 1 OFFSET {offset}");

        // Forcing tables suppresses the reducers. Without a catalog the
        // plain snapshot still uses the ordinary greedy or planned BGP.
        let control = |with_stats: bool| {
            let options = Options {
                stats: with_stats.then_some(&stats),
                force_wide_tables: true,
                ..Default::default()
            };
            let (rows, trace) = select(&plain, &text, options);
            let planned = with_stats && above_gate;
            let strategy = if planned {
                "strategy=planner"
            } else {
                "strategy=greedy"
            };
            assert!(
                has(&trace, strategy) && has(&trace, shape.order(planned)),
                "{text} {trace}"
            );
            assert_eq!(rows.len(), count, "{text} {trace}");
            rows
        };
        let greedy = control(false);
        let costed = control(true);
        assert_eq!(greedy[offset] != costed[offset], above_gate, "{text}");

        for (stats, reference) in [(None, greedy), (Some(&wide_stats), costed)] {
            let planned = stats.is_some() && above_gate;
            let opts = Options {
                stats,
                ..Default::default()
            };
            for auto_wide_tables in [false, true] {
                let opts = Options {
                    auto_wide_tables,
                    ..opts
                };
                for (query, expected) in [
                    (&text, &reference[..]),
                    (&sliced, &reference[offset..=offset]),
                ] {
                    let (actual, trace) = select(&wide, query, opts);
                    assert_eq!(actual, expected, "{query} {trace}");
                    assert!(!has(&trace, "strategy=wide-auto"), "{trace}");
                    let used_power = has(&trace, "strategy=path-power");
                    let grouped = has(&trace, "strategy=path-grouped");
                    assert_eq!(used_power, enabled && power, "{query} {trace}");
                    assert_eq!(grouped, enabled && !power && !planned, "{query} {trace}");
                    if used_power && planned {
                        assert!(has(&trace, shape.order(true)), "{trace}");
                    }
                }
            }
            if power && !closure {
                forced_table(&wide, opts, &text, &sliced, offset, reference);
            }
        }
    }
}

fn repeated_chain(enabled: bool) {
    // Match through one compulsory hop and a nonempty suffix. Unlike
    // the grouped two-link join, this path filters a star by its center.
    let graph = || {
        let mut data = vec![
            edge("x", "a", "u"),
            edge("u", "b", "t"),
            edge("bad", "b", "t"),
        ];
        let kind = NamedNode::new("http://www.w3.org/1999/02/22-rdf-syntax-ns#type").unwrap();
        for center in ["x", "bad"] {
            data.push(Triple::new(iri(center), kind.clone(), iri("C")));
            for term in ["p", "q"] {
                for value in ["0", "1"] {
                    data.push(edge(center, term, &format!("{term}{value}")));
                }
            }
        }
        MemorySnapshot::from_triples(data)
    };
    let plain = graph();
    let wide = WithTables::build(
        graph(),
        BuildOptions {
            min_fill: 0.0,
            min_share: 0.0,
        },
    )
    .unwrap();
    assert!(wide.table_count() > 0);
    for expr in ["?x (:a/:b*)+ :t", ":t ^((:a/:b*)+) ?x", "?x (:a/:b*)* :t"] {
        let q = format!("PREFIX : <urn:> SELECT ?x ?p ?q WHERE {{ ?x :p ?p . ?x :q ?q . {expr} }}");
        let sliced = format!("{q} LIMIT 1 OFFSET 1");
        let opt = Options::default();
        let (expected, trace) = select(
            &plain,
            &q,
            Options {
                force_wide_tables: true,
                ..opt
            },
        );
        assert_eq!(expected.len(), 4);
        assert!(expected.iter().all(|row| row[0] == "<urn:x>"));
        assert!(!has(&trace, "strategy=path-guarded-chain"), "{trace}");
        for (text, truth) in [(&q, &expected[..]), (&sliced, &expected[1..2])] {
            let (actual, trace) = select(&wide, text, opt);
            assert_eq!(actual, truth, "{text} {trace}");
            assert_eq!(
                has(&trace, "strategy=path-guarded-chain"),
                enabled,
                "{text} {trace}"
            );
        }
        forced_table(&wide, opt, &q, &sliced, 1, expected);
    }
}

#[test]
fn path_reducers_preserve_bgp_order_and_slices() {
    const CHILD: &str = "TL_TEST_PATH_ORDER";
    if let Ok(mode) = env::var(CHILD) {
        if mode == "all" {
            exits::final_read();
            exits::refused_spoke();
        }
        if mode == "group" {
            exits::last_planning_count();
            return;
        }
        repeated_chain(mode != "off");
        if mode == "chain" {
            return;
        }
        // Each adjacent pair straddles the optimizer's 100,000-work gate.
        for (shape, low) in [
            (Shape::TwoSpokes, 445),
            (Shape::ThreeSpokes, 72),
            (Shape::Grouped, 445),
        ] {
            check(shape, low, false, mode == "all");
            check(shape, low + 1, true, mode == "all");
        }
        return;
    }
    let test = std::thread::current().name().unwrap().to_owned();
    for mode in ["off", "group", "chain", "all"] {
        let mut command = Command::new(env::current_exe().unwrap());
        for (key, _) in env::vars_os() {
            if key.to_string_lossy().starts_with("TL_") {
                command.env_remove(key);
            }
        }
        if mode != "off" {
            command.env("TL_PATH_REDUCE", mode);
        }
        let out = command
            .args(["--exact", &test, "--nocapture"])
            .env(CHILD, mode)
            .output()
            .unwrap();
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert!(
            out.status.success() && stdout.contains("1 passed"),
            "{mode}\n{stdout}\n{}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
}
