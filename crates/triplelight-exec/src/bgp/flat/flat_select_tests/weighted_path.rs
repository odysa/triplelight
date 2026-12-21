//! End-to-end bag semantics on a six-index snapshot. An environment
//! switch is process-wide, so each setting runs in a fresh process.
use super::*;
use crate::storage::Dictionary;

fn term(s: &str) -> Term {
    iri(&format!("urn:{s}"))
}

fn graph() -> MemSnap {
    let edges = [
        ("a", "seed", "m1"),
        ("a", "seed", "m2"),
        ("b", "seed", "m1"),
        ("c", "seed", "m3"),
        ("t", "seed", "m4"),
        ("m1", "next", "u1"),
        ("m1", "next", "u2"),
        ("m2", "next", "u1"),
        ("m2", "next", "v"),
        ("m3", "next", "v"),
        ("m4", "next", "t"),
        ("a", "p", "u1"),
        ("a", "p", "u2"),
        ("a", "p", "t"),
        ("b", "p", "u2"),
        ("c", "p", "v"),
        ("t", "p", "u1"),
        ("a", "r", "u1"),
        ("a", "r", "u2"),
        ("a", "r", "t"),
        ("u1", "r", "t"),
        ("u2", "r", "t"),
        ("t", "r", "t"),
    ];
    MemSnap::new(&edges.map(|(s, p, o)| (term(s), term(p), term(o))))
}

fn check_bag(snap: &MemSnap, body: &str, names: &[&str], activated: bool) {
    let expected: Vec<_> = names.iter().map(|name| vec![Some(term(name))]).collect();
    let budget = MemoryBudget::new(1 << 16).with_accounting();
    let text = format!("PREFIX : <urn:> SELECT ?s WHERE {{ {body} }}");
    let options = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let (answer, trace) = plan_trace::capture(|| query_with(snap, &text, &options).unwrap());
    let QueryResult::Solutions { rows, .. } = answer else {
        unreachable!()
    };
    assert_eq!(rows, expected, "{text} {trace:?}");
    assert_eq!(
        trace.iter().any(|v| v.contains("strategy=path-factor ")),
        activated,
        "{text} {trace:?}"
    );
    assert_eq!(budget.used(), 0);
    let ids: Vec<_> = names
        .iter()
        .map(|name| snap.lookup(&term(name)).unwrap().unwrap())
        .collect();
    for (suffix, slice) in [
        ("", ids.as_slice()),
        (" OFFSET 1 LIMIT 3", &ids[1..ids.len().min(4)]),
    ] {
        let answer = query_with(
            snap,
            &format!("{text}{suffix}"),
            &Options {
                raw_ids: true,
                ..Options::default()
            },
        )
        .unwrap();
        let QueryResult::Ids(data) = answer else {
            unreachable!()
        };
        assert_eq!(data.ids, slice, "{text}{suffix}");
    }
    let count = format!("PREFIX : <urn:> SELECT (COUNT(*) AS ?n) WHERE {{ {body} }}");
    let QueryResult::Solutions { rows, .. } = query_with(snap, &count, &options).unwrap() else {
        unreachable!()
    };
    assert_eq!(rows, [vec![Some(int(names.len() as i64))]], "{count}");
    assert_eq!(budget.used(), 0);
}

fn semantics(tail: bool, bag: bool) {
    let snap = graph();
    // a appears once per seed and once for the nonempty closure, plus
    // three distinct p witnesses per seed. t has a self-loop.
    let common = ["a", "a", "a", "a", "a", "a", "a", "a", "b", "t", "t"];
    for path in ["?s (:r+|:p/:r*) :t", ":t ^(:r+|:p/:r*) ?s"] {
        check_bag(&snap, &format!("?s :seed ?m . {path}"), &common, bag);
    }
    check_bag(&snap, "?s :seed ?m . ?s (:p|:p/:r) :t", &common[..10], bag);
    check_bag(&snap, "?s :seed ?m . ?s (:p|:p) :t", &["a"; 4], bag);
    for op in ["+", "*", "?"] {
        check_bag(
            &snap,
            &format!("?s :seed ?m . ?s (:r|:r){op} :t"),
            &["a", "a", "t"],
            tail,
        );
    }
    check_bag(
        &snap,
        "?s :seed/:next/:r+ :t",
        &["a", "a", "a", "b", "b", "t"],
        tail,
    );
    check_bag(
        &snap,
        "?s :seed ?m . ?s (:r+|:p*) :t",
        &["a", "a", "a", "a", "t", "t"],
        false,
    );
}

fn shared_proof(tail: bool) {
    let mut edges = vec![(term("m"), term("kind"), term("yes"))];
    for i in 0..384 {
        let source = term(&format!("s{i}"));
        edges.push((source.clone(), term("born"), term("m")));
        edges.push((
            source,
            term("job"),
            term(if i % 128 == 0 { "goal" } else { "other" }),
        ));
        edges.push((term(&format!("unused{i}")), term("job"), term("goal")));
    }
    let snap = MemSnap::new(&edges);
    let text = "PREFIX : <urn:> SELECT ?s WHERE { ?m :kind :yes . ?s :born ?m . ?s :job* :goal }";
    for cap in [4096, 1 << 20] {
        let budget = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, trace) = plan_trace::capture(|| query_with(&snap, text, &options));
        assert_eq!(budget.used(), 0);
        if !tail && cap == 4096 {
            assert!(matches!(answer,Err(e) if e.kind == QueryErrorKind::ResourceLimit));
        } else {
            let QueryResult::Solutions { rows, .. } = answer.unwrap() else {
                unreachable!()
            };
            assert_eq!(rows, ["s0", "s128", "s256"].map(|id| vec![Some(term(id))]));
            assert_eq!(
                trace
                    .iter()
                    .any(|line| line.contains("strategy=path-factor ")
                        && line.contains("support=1 ")),
                tail
            );
        }
    }
}

#[test]
fn weighted_path_switches() {
    const CHILD: &str = "TL_TEST_WEIGHTED_PATH_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        let tail = matches!(mode.as_str(), "both" | "compact" | "tail");
        let bag = matches!(mode.as_str(), "both" | "compact" | "bag" | "point");
        semantics(tail, bag);
        shared_proof(tail);
        if mode == "compact" {
            repeated_operators();
        }
        if matches!(mode.as_str(), "both" | "compact") {
            exact_replay(mode == "compact");
        }
        if bag {
            faults(false);
            sparse_product(mode != "point");
        }
        if tail {
            faults(true);
        }
        return;
    }
    let name = "bgp::flat::flat_select_tests::weighted_path::weighted_path_switches";
    for mode in [
        "unset", "invalid", "tail", "bag", "point", "both", "compact",
    ] {
        for bound in [false, true] {
            let mut command = std::process::Command::new(std::env::current_exe().unwrap());
            command
                .args(["--exact", name, "--nocapture"])
                .env(CHILD, mode);
            for (name, _) in std::env::vars_os() {
                let key = name.to_string_lossy();
                if key.starts_with("TL_FACTOR_") || key.starts_with("TL_CRJ") {
                    command.env_remove(name);
                }
            }
            if mode != "unset" {
                command.env("TL_FACTOR_PATH", mode);
            }
            if mode == "compact" {
                command
                    .env("TL_CRJ_OPEN", "compact")
                    .env("TL_CRJ_CLOSED", "packed");
            }
            if bound {
                command.env("TL_CRJ_SELECT", "bound");
            }
            let result = command.output().unwrap();
            let stdout = String::from_utf8_lossy(&result.stdout);
            assert!(
                result.status.success() && stdout.contains("1 passed"),
                "mode={mode} bound={bound} {stdout} {}",
                String::from_utf8_lossy(&result.stderr)
            );
        }
    }
}

// Fail exactly one seek. A fallback that retries the same storage fault
// would now appear to succeed and mask the lost partial computation.
fn faults(reverse: bool) {
    use crate::{
        model::{Perm, TripleBatch},
        storage::StorageError,
    };
    use std::sync::atomic::{AtomicBool, Ordering};
    use triplelight_rdf::TermRef;
    struct Broken {
        snap: MemSnap,
        fail: (Perm, [TermId; 2]),
        fired: AtomicBool,
    }
    impl Dictionary for Broken {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            self.snap.lookup(term)
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            self.snap.resolve(id)
        }
        fn with_term(
            &self,
            id: TermId,
            f: &mut dyn FnMut(TermRef<'_>),
        ) -> Result<(), StorageError> {
            self.snap.with_term(id, f)
        }
    }
    impl Snapshot for Broken {
        fn scan<'b>(
            &'b self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
            self.snap.scan(perm, prefix)
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            self.snap.count(perm, prefix)
        }
        fn seek(
            &self,
            perm: Perm,
            prefix: &[TermId],
            target: TermId,
        ) -> Result<Option<TermId>, StorageError> {
            if perm == self.fail.0
                && prefix == self.fail.1
                && !self.fired.swap(true, Ordering::Relaxed)
            {
                return Err(StorageError::other("unary factor fault"));
            }
            self.snap.seek(perm, prefix, target)
        }
    }
    let snap = graph();
    let id = |s| snap.lookup(&term(s)).unwrap().unwrap();
    let (fail, path) = if reverse {
        ((Perm::Pos, [id("r"), id("t")]), "(:r|:r)+")
    } else {
        ((Perm::Pso, [id("p"), id("b")]), "(:p|:p/:r)")
    };
    let broken = Broken {
        snap,
        fail,
        fired: AtomicBool::new(false),
    };
    let text = format!("PREFIX : <urn:> SELECT ?s WHERE {{ ?s :seed ?m . ?s {path} :t }}");
    let budget = MemoryBudget::new(1 << 16);
    let result = query_with(
        &broken,
        &text,
        &Options {
            memory_budget: Some(&budget),
            ..Options::default()
        },
    );
    assert!(
        matches!(result,Err(e) if e.kind==QueryErrorKind::Storage && e.to_string().contains("unary factor fault"))
    );
    assert!(broken.fired.load(Ordering::Relaxed));
    assert_eq!(budget.used(), 0);
}

fn sparse_product(sparse: bool) {
    for (n, first) in [
        (0, false),
        (2, false),
        (256, false),
        (256, true),
        (257, true),
    ] {
        let mut edges = vec![
            (term("a"), term("broad"), term("c1")),
            (term("a"), term("broad"), term("c2")),
            (term("b"), term("broad"), term("c3")),
            (term("a"), term("p"), term("t")),
            (term("a"), term("p"), term("z")),
            (term("b"), term("p"), term("z")),
            (term("t"), term("back"), term("z")),
            // Keep both constants present when the selected side is empty.
            (term("axis"), term("other"), term("z")),
            (term("unused"), term("side"), term("z")),
        ];
        for i in 3..256 {
            edges.push((term(&format!("unused{i}")), term("broad"), term("noise")));
        }
        let side: Vec<_> = (0..n).map(|i| term(&format!("item{i}"))).collect();
        for t in &side {
            edges.push((term("axis"), term("side"), t.clone()));
        }
        let snap = MemSnap::new(&edges);
        let edge = "?s :broad ?o .";
        let companion = ":axis :side ?v .";
        let bgp = if first {
            format!("{companion} {edge}")
        } else {
            format!("{edge} {companion}")
        };
        let body =
            format!("PREFIX : <urn:> SELECT ?s ?o ?v WHERE {{ {bgp} ?s (:p|:p/^:back) :t }}");
        let budget = MemoryBudget::new(1 << 24).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let (answer, trace) = plan_trace::capture(|| query_with(&snap, &body, &options).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else {
            unreachable!()
        };
        assert_eq!(budget.used(), 0);
        let selected = [("a", "c1", 2), ("a", "c2", 2), ("b", "c3", 1)];
        let mut expected = Vec::new();
        let mut copy = |(s, o, copies), v: &Term| {
            for _ in 0..copies {
                expected.push(vec![Some(term(s)), Some(term(o)), Some(v.clone())]);
            }
        };
        if n < 256 || n == 256 && first {
            for v in &side {
                for pair in selected {
                    copy(pair, v)
                }
            }
        } else {
            for pair in selected {
                for v in &side {
                    copy(pair, v)
                }
            }
        }
        assert_eq!(rows, expected, "n={n} first={first}");
        assert_eq!(
            trace
                .iter()
                .any(|s| s.contains("preimage=3 source_keys=2 survivors=3")),
            sparse,
            "{trace:?}"
        );
    }
}

fn exact_replay(compact: bool) {
    for dense in [false, true] {
        let mut triples = Vec::new();
        let mut expected = Vec::new();
        for i in 0..128 {
            let x = term(&format!("source{i}"));
            triples.push((x.clone(), term("seed"), term("u")));
            triples.push((x.clone(), term("r"), term("t")));
            expected.push(vec![Some(x.clone()), Some(term("u"))]);
            if i == 0 || dense {
                triples.push((x.clone(), term("p"), term("t")));
                expected.push(vec![Some(x), Some(term("u"))]);
            }
        }
        let snap = MemSnap::new(&triples);
        let text = "PREFIX : <urn:> SELECT ?s ?v WHERE { ?s :seed ?v . ?s (:r+|:p/:r*) :t }";
        for cap in [1 << 20, 32768, 7272, 7271, 1024] {
            let budget = MemoryBudget::new(cap).with_accounting();
            let opts = Options {
                memory_budget: Some(&budget),
                ..Options::default()
            };
            let (result, trace) = plan_trace::capture(|| query_with(&snap, text, &opts));
            let used = budget.report().unwrap();
            let has = |part: &str| trace.iter().any(|s| s.contains(part));
            assert_eq!(budget.used(), 0);
            assert!(used.peak_reserved_bytes <= cap);
            let ok = match result {
                Ok(QueryResult::Solutions { rows, .. }) => {
                    assert_eq!(rows, expected, "dense={dense} cap={cap}");
                    true
                }
                Err(e) if e.kind == QueryErrorKind::ResourceLimit => false,
                _ => unreachable!(),
            };
            if cap >= 32768 {
                assert!(ok, "{trace:?}");
                assert_eq!(
                    has("exception_keys="),
                    compact && !(dense && cap == 32768),
                    "{trace:?}"
                );
                assert_eq!(
                    has("exception_refused=true"),
                    compact && dense && cap == 32768,
                    "{trace:?}"
                );
            }
            if compact && !dense {
                if cap == 7272 {
                    assert!(ok && has("exception_keys=1"), "{trace:?}");
                    assert_eq!(used.peak_reserved_bytes, cap);
                } else if cap == 7271 {
                    assert!(has("path-factor-decline"), "{trace:?}");
                }
            }
            if cap == (1 << 20) && !dense {
                if compact {
                    assert!(used.peak_reserved_bytes < 12000, "{used:?}");
                } else {
                    assert!(used.peak_reserved_bytes >= 25000, "{used:?}");
                }
            }
        }
    }
}

// Each branch has a different use of repeated links. A closed walk
// filters prefix bindings, an open walk enumerates suffix witnesses,
// and the last branch restores a multiplicity on a bound source.
fn repeated_operators() {
    let snap = graph();
    let text = "PREFIX : <urn:> SELECT ?s WHERE {
        { ?s :r ?m . ?m :r+ ?s }
        UNION { ?s :r* ?z . ?z :r ?v }
        UNION { ?s :seed ?v . ?s (:r+|:p/:r*) :t }
    }";
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let opts = Options {
        memory_budget: Some(&budget),
        ..Options::default()
    };
    let (result, trace) = plan_trace::capture(|| query_with(&snap, text, &opts).unwrap());
    let QueryResult::Solutions { rows, .. } = result else {
        unreachable!()
    };
    assert_eq!(rows.len(), 23);
    for (value, expected) in [("a", 14), ("b", 1), ("u1", 2), ("u2", 2), ("t", 4)] {
        let cell = Some(term(value));
        assert_eq!(rows.iter().filter(|row| row[0] == cell).count(), expected);
    }
    for route in [
        "strategy=closed-packed ",
        "strategy=open-witness ",
        "strategy=path-factor ",
        "exception_keys=2",
    ] {
        assert!(trace.iter().any(|s| s.contains(route)), "{route} {trace:?}");
    }
    assert_eq!(budget.used(), 0);
}
