mod pressure;

use super::*;
use crate::bgp::sorted_probe_tests::Triples;
use crate::{Interrupt, MemoryBudget};

const FIXED: [Layout; 2] = [Layout::Packed, Layout::Compact];
const METHODS: [Layout; 10] = [
    Layout::Packed,
    Layout::Compact,
    Layout::Single,
    Layout::Adaptive,
    Layout::Plain,
    Layout::Bits,
    Layout::Span,
    Layout::Route,
    Layout::Survey,
    Layout::Sparse,
];

fn step() -> Links {
    let p = |id| P::Link(Some(TermId(id)));
    let alt = |x, y| P::Alt(Box::new(x), Box::new(y));
    let links = Links::compile(&alt(alt(p(10), p(11)), alt(p(10), P::Link(None))), false).unwrap();
    assert_eq!(links.arms().len(), 2);
    links
}

fn check_graph(edges: &[[u64; 3]], nodes: &[u64]) {
    let mut reach = vec![vec![false; nodes.len()]; nodes.len()];
    let mut starts = Vec::new();
    for p in [10, 11] {
        for (i, &x) in nodes.iter().enumerate() {
            for &[a, label, b] in edges {
                if a == x && p == label {
                    if !starts.contains(&i) {
                        starts.push(i)
                    }
                    if let Some(j) = nodes.iter().position(|&t| t == b) {
                        reach[i][j] = true;
                    }
                }
            }
        }
    }
    // Floyd-Warshall on edges only. Identity is never seeded.
    for k in 0..nodes.len() {
        let through = reach[k].clone();
        for row in &mut reach {
            if row[k] {
                for (v, &hit) in row.iter_mut().zip(&through) {
                    *v |= hit
                }
            }
        }
    }
    let expected: Vec<_> = starts
        .into_iter()
        .filter(|&i| reach[i][i])
        .map(|i| vec![UNBOUND, TermId(nodes[i])])
        .collect();
    let graph = Triples::new(edges);
    let budget = MemoryBudget::new(65_536);
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    for layout in METHODS {
        let mut stats = Stats::default();
        let rows = evaluate(&scope, &step(), layout, &vec![UNBOUND; 2], 1, 0, &mut stats).unwrap();
        assert_eq!(rows, expected, "{layout:?} {edges:?}");
        if !FIXED.contains(&layout) {
            assert_eq!(stats.count_seeks, 0);
        } else if stats.candidates != 0 {
            assert_eq!(stats.count_seeks, stats.fill_seeks, "{edges:?}");
        }
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn union_diagonal_matches_positive_closure_even_when_links_overlap() {
    for a in 0u32..16 {
        for b in 0u32..16 {
            graph(&[2, 10], a, b);
        }
    }
    for mask in 0u32..512 {
        let cut = mask & 0b101010101;
        for (a, b) in [(cut, mask - cut), (mask, cut), (0, mask)] {
            graph(&[2, 11, u64::MAX], a, b);
        }
    }
    // A first-arm edge to a sink still sets the position of its source.
    check_graph(
        &[
            [12, 10, 99],
            [12, 11, 12],
            [3, 11, 3],
            [25, 10, 3],
            [1, 10, 12],
        ],
        &[3, 12],
    );

    fn graph(nodes: &[u64], a: u32, b: u32) {
        let mut edges = Vec::new();
        for (predicate, mask) in [(10, a), (11, b)] {
            for (i, &x) in nodes.iter().enumerate() {
                for (j, &y) in nodes.iter().enumerate() {
                    if mask & (1 << (i * nodes.len() + j)) != 0 {
                        edges.push([x, predicate, y]);
                    }
                }
            }
        }
        check_graph(&edges, nodes);
    }
}

#[test]
fn deep_union_search_and_rank_limits() {
    let n = 65_537;
    assert_eq!(Layout::Packed.scratch(n), Some(28 * n as u64));
    assert_eq!(Layout::Compact.scratch(n), Some(20 * n as u64));
    assert!(Layout::Compact.scratch(MAX_ACTIVE + 1).is_none());
    for layout in FIXED {
        let mut ids: Vec<_> = (1..=n as u64).map(TermId).collect();
        let mut ring = |x: TermId, from: TermId| {
            let y = TermId(x.0 % n as u64 + 1);
            (y >= from).then_some(y)
        };
        match layout {
            Layout::Packed => Search::packed(&mut ids, &mut ring, &|| {}),
            Layout::Compact => compact(&mut ids, &mut ring, &|| {}),
            _ => unreachable!(),
        }
        .unwrap();
        assert_eq!(ids.len(), n);
    }
}

#[test]
fn speculative_budget_covers_input_spare_stacks_and_output_before_commit() {
    let graph = Triples::new(&(1..=64).map(|i| [i, 10, i]).collect::<Vec<_>>());
    let mut input = Vec::with_capacity(8);
    input.resize(4, UNBOUND);
    for layout in METHODS {
        let run = |budget: &MemoryBudget, stats: &mut Stats| {
            let scope = Scope {
                graph: &graph,
                budget: Some(budget),
                interrupt: None,
            };
            let _input = budget.try_charge((size_of::<Row>() + 32) as u64).unwrap();
            evaluate(&scope, &step(), layout, &input, 2, 3, stats)
        };
        let full = MemoryBudget::new(65_536).with_accounting();
        let mut paid = Stats::default();
        assert_eq!(run(&full, &mut paid).unwrap().len(), 64);
        let peak = full.report().unwrap().peak_reserved_bytes;
        let header = size_of::<Row>() as u64;
        let retained = if matches!(
            layout,
            Layout::Sparse | Layout::Span | Layout::Route | Layout::Survey
        ) {
            assert_eq!(paid.fresh_bytes, 8);
            assert_eq!(paid.output_bytes, 64 * (header + 32));
            paid.id_bytes + paid.fresh_bytes
        } else {
            64 * 8
        };
        assert!(peak >= 4 * header + 8 * 8 + retained + 64 * (header + 32));
        assert_eq!(full.used(), 0);
        // The answer is wider than either workspace, so this last byte
        // matters only after the SCC traversal finished successfully.
        let small = MemoryBudget::new(peak - 1).with_accounting();
        let mut stats = Stats::default();
        assert!(run(&small, &mut stats).is_none());
        assert!(stats.edge_seeks > 0 && small.report().unwrap().refusals > 0);
        assert_eq!(small.used(), 0);
        let short = MemoryBudget::new(1400).with_accounting();
        let mut stats = Stats::default();
        assert!(run(&short, &mut stats).is_none());
        if FIXED.contains(&layout) {
            assert_eq!(stats.candidates, 64);
            assert_eq!(stats.fill_seeks, 0);
        } else {
            assert_eq!(stats.count_seeks, 0);
        }
        assert_eq!(short.used(), 0);
    }
}

#[test]
fn cancellation_stops_nested_union_frames() {
    for layout in FIXED {
        let interrupt = Interrupt::new();
        let result = std::panic::catch_unwind(|| {
            let mut ids: Vec<_> = (1..=64).map(TermId).collect();
            let mut edges = |x: TermId, _: TermId| {
                if x == TermId(20) {
                    interrupt.cancel()
                }
                Some(TermId(x.0 + 1))
            };
            let check = || interrupt.check();
            match layout {
                Layout::Packed => Search::packed(&mut ids, &mut edges, &check),
                Layout::Compact => compact(&mut ids, &mut edges, &check),
                _ => unreachable!(),
            }
        });
        assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
    }
}

#[test]
fn diagonal_union_select_dispatch() {
    use crate::views::fixture::{MemSnap, iri};
    use crate::{Options, QueryResult, query_with};

    const CHILD: &str = "TL_TEST_UNION_DIAGONAL342";
    if std::env::var_os(CHILD).is_none() {
        let name = concat!(module_path!(), "::diagonal_union_select_dispatch");
        for policy in [
            "off", "ADAPTIVE", "packed", "compact", "single", "adaptive", "plain", "bits", "span",
        ] {
            let mut cmd = std::process::Command::new(std::env::current_exe().unwrap());
            cmd.args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
                .env(CHILD, policy)
                .env_remove("TL_PATH_UNION")
                .env_remove("TL_CRJ")
                .env_remove("TL_TICKET_CONTROL")
                .env("TL_PATH_UNION_TRACE", "1");
            if policy != "off" {
                cmd.env("TL_PATH_UNION", policy);
            }
            let output = cmd.output().unwrap();
            let text = String::from_utf8_lossy(&output.stdout);
            let log = String::from_utf8_lossy(&output.stderr);
            assert!(
                output.status.success() && text.contains("1 passed"),
                "{policy}: {text} {log}"
            );
            let enabled = !matches!(policy, "off" | "ADAPTIVE");
            assert_eq!(log.contains("DIAGONAL342"), enabled, "{log}");
            if matches!(policy, "single" | "adaptive") {
                let width = if policy == "single" { 4 } else { 2 };
                let suffix =
                    format!(" id_capacity=3 rank_bytes={width} stack_capacity=3 domain_complete=1");
                assert!(
                    log.lines().any(|line| {
                        line.starts_with(&format!("DIAGONAL342 mode={policy} status=accepted "))
                            && line.contains(" count_seeks=0 ")
                            && line.ends_with(&suffix)
                    }),
                    "{log}"
                );
            } else if matches!(policy, "bits" | "plain") {
                let bytes = if policy == "bits" { 8 } else { 0 };
                let suffix =
                    format!(" id_capacity=3 fresh_bytes={bytes} stack_bytes=48 domain_complete=1");
                assert!(
                    log.lines().any(|line| {
                        line.starts_with(&format!("DIAGONAL342 mode={policy} status=accepted "))
                            && line.contains(" count_seeks=0 ")
                            && line.ends_with(&suffix)
                    }),
                    "{log}"
                );
            } else if policy == "span" {
                assert!(
                    log.lines().any(|line| {
                        line.starts_with("DIAGONAL342 mode=span status=accepted ")
                            && line.contains(" candidates=3 scc_bytes=68 count_seeks=0 ")
                            && line.contains(" rows=3 id_bytes=")
                            && line.contains(" id_peak_bytes=")
                            && line.contains(" fresh_bytes=8 stack_bytes=48 output_bytes=")
                            && line.contains(" component_peak_bytes=")
                            && line.ends_with(" domain_complete=1")
                    }),
                    "{log}"
                );
                assert!(
                    log.lines().any(|line| {
                        line.starts_with("DIAGONAL342 mode=span status=declined ")
                            && line.ends_with(" component_peak_bytes=0 domain_complete=0")
                    }),
                    "{log}"
                );
            } else {
                assert!(!log.contains(" id_capacity="), "{log}");
            }
        }
        return;
    }
    let name = std::env::var(CHILD).unwrap();
    let enabled = !matches!(name.as_str(), "off" | "ADAPTIVE");
    let t = |s: &str| iri(&format!("urn:{s}"));
    // All eight IRIs are known, but only p has an outgoing edge. Two
    // sets of eight cursor handles exceed this budget. Ordinary search
    // can still deliver the one binding after the private stage drops.
    let mut data = vec![(t("a"), t("p"), t("a"))];
    for key in ["q", "r", "s", "u", "v", "w", "z"] {
        data.push((t("a"), t("other"), t(key)));
    }
    let tiny = MemSnap::new(&data);
    let request = "PREFIX : <urn:> SELECT ?x WHERE { ?x (:p|:q|:r|:s|:u|:v|:w|:z)+ ?x }";
    let budget = MemoryBudget::new(512);
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let QueryResult::Solutions { rows, .. } = query_with(&tiny, request, &opts).unwrap() else {
        panic!("SELECT")
    };
    assert_eq!(rows, vec![vec![Some(t("a"))]]);
    let report = plan_trace::explain(&tiny, request, &opts).unwrap();
    assert_eq!(report.contains("status=declined"), enabled, "{report}");
    assert_eq!(budget.used(), 0);
    let store = MemSnap::new(&[
        (t("b"), t("q"), t("a")),
        (t("a"), t("p"), t("b")),
        (t("c"), t("p"), t("sink")),
        (t("c"), t("q"), t("c")),
        (t("root"), t("q"), t("a")),
    ]);
    for raw_ids in [true, false] {
        let budget = MemoryBudget::new(65536);
        let opts = Options {
            memory_budget: Some(&budget),
            raw_ids,
            ..Options::default()
        };
        let query = |body: &str| format!("PREFIX : <urn:> SELECT ?x WHERE {{ {body} }}");
        let run = |text: &str| {
            let answer = query_with(&store, text, &opts).unwrap();
            let answer = match answer {
                QueryResult::Ids(ids) => ids.decode(&store),
                other => other,
            };
            let QueryResult::Solutions { rows, .. } = answer else {
                panic!("SELECT")
            };
            rows
        };
        let text = query("?x (:p|:q|:p|:missing)+ ?x");
        let expected = vec![vec![Some(t("a"))], vec![Some(t("c"))], vec![Some(t("b"))]];
        assert_eq!(run(&text), expected);
        assert_eq!(run(&format!("{text} LIMIT 1 OFFSET 1")), expected[1..2]);
        let page = format!("{text} ORDER BY DESC(STR(?x)) LIMIT 2 OFFSET 1");
        assert_eq!(run(&page), [expected[2].clone(), expected[0].clone()]);
        let outer_inverse = query("?x ^((:p|:q|:p|:missing)+) ?x");
        assert_eq!(run(&outer_inverse), expected);
        assert!(run(&query("?x (:absent1|:absent2)+ ?x")).is_empty());
        let report = plan_trace::explain(&store, &text, &opts).unwrap();
        assert_eq!(report.contains("physical path-union"), enabled, "{report}");
        if enabled {
            assert!(
                report.contains(&format!("mode={name} status=accepted")),
                "{report}"
            )
        }
        for outside in [
            "?x (:p|^:q)+ ?x",
            "?x (:p|:q)* ?x",
            "?x (:p|:q)+ ?y",
            "?x (:p|:q/:p)+ ?x",
            "?x :p+ ?x",
            "VALUES ?x { :a :a } ?x (:p|:q)+ ?x",
        ] {
            let report = plan_trace::explain(&store, &query(outside), &opts).unwrap();
            assert!(
                !report.contains("physical path-union"),
                "{outside} {report}"
            );
        }
        let repeated = query("VALUES ?x { UNDEF UNDEF } ?x (:p|:q)+ ?x");
        assert_eq!(run(&repeated), [expected.clone(), expected].concat());
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn union_seek_failure_and_interrupt_unwind_every_reservation() {
    use crate::model::TripleBatch;
    use crate::storage::{Dictionary, StorageError};
    use std::sync::atomic::{AtomicBool, Ordering};
    use triplelight_rdf::{Term, TermRef};
    struct Fault<'a> {
        order: bool,
        saw_edges: AtomicBool,
        graph: Triples,
        stop: Option<&'a Interrupt>,
    }
    impl Dictionary for Fault<'_> {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            self.graph.lookup(term)
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            self.graph.resolve(id)
        }
        fn with_term(
            &self,
            id: TermId,
            f: &mut dyn FnMut(TermRef<'_>),
        ) -> Result<(), StorageError> {
            self.graph.with_term(id, f)
        }
    }
    impl Snapshot for Fault<'_> {
        fn scan<'a>(
            &'a self,
            p: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            self.graph.scan(p, prefix)
        }
        fn count(&self, p: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            self.graph.count(p, prefix)
        }
        fn seek(
            &self,
            p: Perm,
            prefix: &[TermId],
            from: TermId,
        ) -> Result<Option<TermId>, StorageError> {
            if prefix.len() == 2 {
                self.saw_edges.store(true, Ordering::Relaxed);
            }
            // Fail on the second root, or later when the first private
            // output row exists and the second is being ordered.
            let fail = if self.order {
                self.saw_edges.load(Ordering::Relaxed)
                    && p == Perm::Pso
                    && prefix == [TermId(10)]
                    && from == TermId(2)
            } else {
                prefix == [TermId(10), TermId(2)]
            };
            if fail {
                if let Some(s) = self.stop {
                    s.cancel()
                } else {
                    return Err(StorageError::other("injected failure"));
                }
            }
            self.graph.seek(p, prefix, from)
        }
    }
    for layout in METHODS {
        for (cancel, order) in [(true, false), (false, false), (true, true), (false, true)] {
            let interrupt = Interrupt::new();
            let budget = MemoryBudget::new(65536).with_accounting();
            let graph = Fault {
                order,
                saw_edges: AtomicBool::new(false),
                graph: Triples::new(&[[1, 10, 1], [2, 10, 2]]),
                stop: cancel.then_some(&interrupt),
            };
            let scope = Scope {
                graph: &graph,
                budget: Some(&budget),
                interrupt: graph.stop,
            };
            let err = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                evaluate(
                    &scope,
                    &step(),
                    layout,
                    &vec![UNBOUND],
                    0,
                    0,
                    &mut Stats::default(),
                )
            }))
            .unwrap_err();
            if cancel {
                assert!(err.is::<crate::limits::Interrupted>())
            } else {
                assert!(err.is::<crate::StorageFailure>())
            }
            assert_eq!(budget.used(), 0);
            assert!(budget.report().unwrap().unwound_bytes > 0);
        }
    }
}
