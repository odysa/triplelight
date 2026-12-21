//! Verify the effect of directional degree estimates with and without
//! correlation. The expected bags come from the generating degrees.
use super::*;
use crate::opt::Stats;

// Reuse the same triples under a FROM override. Despite identical IDs
// and payload, that active graph has no contract with Options::stats.
struct Named<'a>(&'a Reader<'a>);
impl crate::storage::DatasetView for Named<'_> {
    fn default_graph(&self) -> &dyn Snapshot {
        self.0
    }
    fn graph(&self, name: TermId) -> Result<Option<&dyn Snapshot>, StorageError> {
        Ok((name == self.0.graph.ids[&iri("urn:l")]).then_some(self.0 as &dyn Snapshot))
    }
    fn graph_names(&self) -> Result<Vec<TermId>, StorageError> {
        Ok(vec![self.0.graph.ids[&iri("urn:l")]])
    }
}

fn data(
    reverse: bool,
    n: usize,
    heavy: u64,
    offset: usize,
) -> (MemSnap, Vec<Vec<Option<Term>>>, u64) {
    let mut triples = Vec::new();
    let mut groups = Vec::new();
    let mut total = 0;
    for i in 0..n {
        let x = iri(&format!("urn:s{i:03}"));
        let a = if i % 8 == 0 { heavy } else { 1 };
        let b = if i % 8 == offset { heavy } else { 1 };
        groups.push(vec![Some(x.clone()), number(a * b)]);
        total += a * b;
        for (p, degree) in [("urn:l", a), ("urn:r", b)] {
            for j in 0..degree {
                let y = iri(&format!("urn:w{i}:{j}"));
                let (s, o) = if reverse {
                    (y, x.clone())
                } else {
                    (x.clone(), y)
                };
                triples.push((s, iri(p), o));
            }
        }
    }
    let snap = MemSnap::new(triples);

    (snap, groups, total)
}

pub(super) fn verify(use_stats: bool) {
    // The two heavy cases on eight roots have identical direction,
    // marginal counts and profile sizes. Correlation alone changes the bag.
    for reverse in [false, true] {
        let (left, right) = if reverse {
            ("?l <urn:l> ?s .", "?r <urn:r> ?s .")
        } else {
            ("?s <urn:l> ?l .", "?s <urn:r> ?r .")
        };
        let text = format!("SELECT ?s (COUNT(*) AS ?n) WHERE {{ {left} {right} }} GROUP BY ?s");
        let optional = format!("WHERE {{ {left} OPTIONAL {{ {right} }} }}");
        let scalar = format!("SELECT (COUNT(*) AS ?n) {optional}");
        for (n, heavy, offset) in [(8, 1, 0), (8, 128, 0), (8, 128, 1), (96, 64, 0)] {
            let (snap, groups, total) = data(reverse, n, heavy, offset);
            let reader = Reader {
                access: Access::Ordered,
                graph: &snap,
                calls: std::sync::atomic::AtomicUsize::new(0),
                cancel: None,
            };
            let stats = Stats::from_spo(snap.range(Perm::Spo, &[]).iter().copied()).unwrap();
            let budget = MemoryBudget::new(16 << 20);
            let opts = Options {
                stats: Some(&stats),
                memory_budget: Some(&budget),
                ..Options::default()
            };
            let count = vec![vec![number(total)]];
            let computed = use_stats && heavy > 1;
            let route = if computed {
                "strategy=weighted-count "
            } else {
                "strategy=weighted-current "
            };
            for (q, expected) in [(&text, &groups), (&scalar, &count)] {
                let (answer, trace) =
                    plan_trace::capture(|| query_with(&reader, q, &opts).unwrap());
                assert_eq!(&sorted_rows(answer), expected, "{q}");
                let stage = trace
                    .iter()
                    .find(|t| t.contains(route))
                    .unwrap_or_else(|| panic!("{q} {trace:#?}"));
                if use_stats {
                    assert!(stage.contains("root_estimator=stats "), "{stage}");
                    let exact = if reverse && n > 64 { 0 } else { 1 };
                    let flags = if q == &text {
                        format!("{exact},{exact}")
                    } else {
                        exact.to_string()
                    };
                    assert!(stage.contains(&format!("root_exact={flags} ")), "{stage}");
                    if n == 8 {
                        let forecast = if heavy == 1 { 8 } else { 2048 };
                        let domains = if q == &text { "8,8" } else { "8" };
                        assert!(
                            stage.contains(&format!("root_domains={domains} "))
                                && stage.contains("estimated_roots=8 "),
                            "{stage}"
                        );
                        assert!(
                            stage.contains(&format!("estimated_rows={forecast} ")),
                            "{stage}"
                        );
                    }
                } else {
                    assert!(stage.contains("root_estimator=directory "), "{stage}");
                    let triples = n as u64 / 8 * (heavy + 7);
                    assert!(
                        stage.contains(&format!("estimated_roots={triples} ")),
                        "{stage}"
                    );
                    assert!(
                        stage.contains(&format!("estimated_rows={triples} ")),
                        "{stage}"
                    );
                }
                if computed {
                    assert!(
                        stage.contains(&format!("materialized_rows=0 implicit_rows={total} ")),
                        "{stage}"
                    );
                }
                assert_eq!(budget.used(), 0);
            }
            if use_stats && n == 8 && heavy == 128 && offset == 0 {
                // Inject a stale histogram whose exact predicate totals
                // visibly contradict the current prefix directory.
                let stale =
                    Stats::from_spo(snap.range(Perm::Spo, &[]).iter().skip(1).copied()).unwrap();
                for stats in [None, Some(&stale)] {
                    let (answer, trace) = plan_trace::capture(|| {
                        query_with(&reader, &text, &Options { stats, ..opts }).unwrap()
                    });
                    assert_eq!(sorted_rows(answer), groups);
                    assert!(
                        trace
                            .iter()
                            .any(|t| t.contains("root_estimator=directory ")),
                        "{trace:#?}"
                    );
                }
                let from = format!("SELECT (COUNT(*) AS ?n) FROM <urn:l> {optional}");
                let (answer, trace) = plan_trace::capture(|| {
                    crate::query_dataset_with(&reader, &Named(&reader), &from, &opts).unwrap()
                });
                assert_eq!(sorted_rows(answer), count);
                assert!(
                    trace
                        .iter()
                        .any(|t| t.contains("root_estimator=directory ")),
                    "{trace:#?}"
                );
                let guard = if reverse {
                    "<urn:w0:0> <urn:l> ?s ."
                } else {
                    "?s <urn:l> <urn:w0:0> ."
                };
                let guarded = format!(
                    "SELECT (COUNT(*) AS ?n) WHERE {{ {guard} {left} OPTIONAL {{ {right} }} }}"
                );
                let (answer, trace) =
                    plan_trace::capture(|| query_with(&reader, &guarded, &opts).unwrap());
                assert_eq!(sorted_rows(answer), vec![vec![number(heavy * heavy)]]);
                assert!(
                    trace
                        .iter()
                        .any(|t| t.contains("root_estimator=directory ")),
                    "{trace:#?}"
                );
                assert_eq!(budget.used(), 0);
            }
        }
    }
}
