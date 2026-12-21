//! Two-step streaming is tested inside all three process-level switch arms.
mod recovery;
use super::*;
use crate::model::Perm;
use recovery::Paged;

pub(super) fn exercise(enabled: bool) {
    singleton_budget();
    different_orders();
    sparql_chain(enabled);
    if enabled {
        recovery::exercise();
        refusals();
        cancellation();
        storage_errors();
    }
}

fn patterns() -> [[Slot; 3]; 2] {
    [[Var(0), p(10), Var(1)], [Var(1), p(11), Var(2)]]
}

fn different_orders() {
    // Exhaust all subsets of two 2-by-2 relations. The oracle sorts the
    // actual triples, then takes their pairwise product with equality on
    // the middle ID. It never calls an executor extension or a probe.
    for graph in 0..256 {
        for flags in 0..4 {
            let mut pats = patterns();
            let mut data = Vec::new();
            let mut links = [Vec::new(), Vec::new()];
            for (i, pat) in pats.iter_mut().enumerate() {
                let inverse = flags & (1 << i) != 0;
                if inverse {
                    pat.swap(0, 2)
                }
                for e in 0..4 {
                    if graph & (1 << (4 * i + e)) == 0 {
                        continue;
                    }
                    let a = 10 * i as u64 + 1 + e as u64 / 2;
                    let b = 10 * i as u64 + 11 + e as u64 % 2;
                    let mut edge = [a, 10 + i as u64, b];
                    if inverse {
                        edge.swap(0, 2)
                    }
                    data.push(edge);
                    links[i].push((edge, a, b));
                }
            }
            let snap = Triples::new(&data);
            let budget = MemoryBudget::new(65_536);
            let plan = bgp(&snap, if graph % 2 == 0 { Some(&budget) } else { None });
            for order in [[0, 1], [1, 0]] {
                let key = 2 * order[1];
                let mut joined = Vec::new();
                for &(e, x, j) in &links[0] {
                    for &(f, m, y) in &links[1] {
                        if j == m {
                            joined.push((order.map(|i| [e, f][i]), [x, j, y].map(TermId)));
                        }
                    }
                }
                joined.sort();
                for mask in 0..4u64 {
                    let keep = |id: TermId| mask & (1 << (id.0 % 10 - 1)) != 0;
                    let expected: Vec<_> = joined
                        .iter()
                        .filter(|(_, row)| keep(row[key]))
                        .flat_map(|(_, row)| *row)
                        .collect();
                    for greedy in [false, true] {
                        if greedy && links[order[0]].len() > links[order[1]].len() {
                            continue;
                        }
                        let mut seen = Vec::new();
                        let mut choice: Option<Selection<'_>> = Some((
                            key,
                            Box::new(|x| {
                                seen.push(x);
                                keep(x)
                            }),
                        ));
                        let input = vec![UNBOUND; 3];
                        let out = if greedy {
                            // Reverse the textual order as well, so either
                            // side can win a stable tie of the exact counts.
                            let text = order.map(|i| pats[i]);
                            plan.eval_greedy_with(
                                &text,
                                &[],
                                false,
                                input,
                                &mut plain(),
                                &mut choice,
                                None,
                            )
                        } else {
                            plan.eval_order_with(
                                &pats,
                                &order,
                                input,
                                &mut plain(),
                                &mut choice,
                                None,
                            )
                        };
                        drop(choice);
                        assert_eq!(out, expected, "graph={graph} flags={flags} order={order:?}");
                        assert_eq!(seen, joined.iter().map(|(_, r)| r[key]).collect::<Vec<_>>());
                        assert_eq!(budget.used(), 0);
                    }
                }
            }
        }
    }
}

fn refusals() {
    let mut data = vec![[1, 10, 2], [2, 11, 3]];
    data.extend((2..=8).map(|x| [x, 10, 4]));
    let snap = Paged::new(&data);
    let batch = snap.scan(Perm::Pso, &[TermId(10)]).nth(1).unwrap().unwrap();
    let batch_bytes = batch.cols.iter().map(Vec::capacity).sum::<usize>() as u64 * 8;
    let input = || {
        let mut row = Vec::with_capacity(16);
        row.resize(3, UNBOUND);
        row
    };
    let template = input().capacity() as u64 * 8;
    let total = template + batch_bytes + 24;
    for limit in [template - 1, total - 1, total] {
        let budget = MemoryBudget::new(limit).with_accounting();
        let plan = snap.plan(&budget);
        let mut row = input();
        let mut choice: Option<Selection<'_>> = Some((
            2,
            Box::new(|x| {
                assert_eq!(x, TermId(3));
                assert_eq!(budget.used(), template + batch_bytes);
                true
            }),
        ));
        let result = catch_unwind(AssertUnwindSafe(|| {
            plan.select_pair(&patterns(), [0, 1], &mut row, &plain(), &mut choice, None)
        }));
        if limit < template {
            assert!(result.unwrap().is_none() && choice.is_some());
            assert_eq!(row, [UNBOUND; 3]);
            assert_eq!(budget.report().unwrap().refusals, 1);
        } else if limit < total {
            assert!(result.unwrap_err().is::<crate::OverBudgetStop>());
            assert_eq!(
                budget.report().unwrap().unwound_bytes,
                template + batch_bytes
            );
        } else {
            assert_eq!(result.unwrap().unwrap(), [1, 2, 3].map(TermId));
            assert_eq!(budget.report().unwrap().peak_reserved_bytes, total);
        }
        assert_eq!(budget.used(), 0);
    }

    let plan = bgp(&snap.base, None);
    for pats in [
        [[Var(0), p(10), Var(0)], patterns()[1]],
        [[Var(1), p(10), Var(2)], patterns()[1]],
        [[p(1), p(10), Var(1)], patterns()[1]],
        [patterns()[0], [Var(2), p(11), Var(2)]],
        [patterns()[0], [Var(0), p(11), Var(1)]],
        [patterns()[0], [Var(1), Var(0), Var(2)]],
    ] {
        let mut choice: Option<Selection<'_>> = Some((2, Box::new(|_| panic!("consumed"))));
        let mut row = input();
        assert!(
            plan.select_pair(&pats, [0, 1], &mut row, &plain(), &mut choice, None)
                .is_none()
        );
        assert!(choice.is_some());
        assert_eq!(row, [UNBOUND; 3]);
    }
}

fn cancellation() {
    let mut data = vec![[1, 10, 2], [2, 10, 4], [3, 10, 4]];
    data.extend((3..203).map(|y| [2, 11, y]));
    let snap = Paged::new(&data);
    for at in [0, 1, 64, 65, 200] {
        let budget = MemoryBudget::new(65_536).with_accounting();
        let stop = Interrupt::new();
        let plan = Bgp {
            interrupt: Some(&stop),
            ..snap.plan(&budget)
        };
        if at == 0 {
            stop.cancel()
        }
        let mut calls = 0usize;
        let mut choice: Option<Selection<'_>> = Some((
            2,
            Box::new(|_| {
                calls += 1;
                if calls == at {
                    stop.cancel()
                }
                true
            }),
        ));
        let result = catch_unwind(AssertUnwindSafe(|| {
            plan.eval_order_with(
                &patterns(),
                &[0, 1],
                vec![UNBOUND; 3],
                &mut plain(),
                &mut choice,
                None,
            )
        }));
        drop(choice);
        assert!(result.unwrap_err().is::<crate::Interrupted>());
        assert_eq!(calls, at.next_multiple_of(64).min(200));
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().unwrap().unwound_bytes > 0, at > 0);
    }
}

fn sparql_chain(enabled: bool) {
    let mut data = Vec::new();
    for (s, predicate, o) in [
        ("a", "p", "j1"),
        ("b", "p", "j1"),
        ("a", "p", "j2"),
        ("j1", "q", "x"),
        ("j1", "q", "y"),
        ("j2", "q", "x"),
        ("j2", "q", "z"),
        ("x", "r", "t"),
        ("z", "r", "t"),
    ] {
        let term = |name| iri(&format!("urn:{name}"));
        data.push((term(s), term(predicate), term(o)));
    }
    let snap = MemSnap::new(&data);
    let expected: Vec<_> = ["a", "a", "a", "b"]
        .map(|id| Some(iri(&format!("urn:{id}"))))
        .to_vec();
    for chain in [
        "?s <urn:p> ?j . ?j <urn:q> ?k . ?k <urn:r>+ <urn:t>",
        "?s <urn:p>/<urn:q>/<urn:r>+ <urn:t>",
    ] {
        for (slice, wanted) in [
            ("", expected.as_slice()),
            ("OFFSET 2 LIMIT 2", &expected[2..]),
        ] {
            let text = format!("SELECT ?s WHERE {{ {chain} }} {slice}");
            let budget = MemoryBudget::new(1 << 20);
            let options = Options {
                memory_budget: (!slice.is_empty()).then_some(&budget),
                ..Options::default()
            };
            let (out, trace) = plan_trace::capture(|| query_with(&snap, &text, &options).unwrap());
            let QueryResult::Solutions { rows, .. } = out else {
                unreachable!()
            };
            assert_eq!(rows.into_iter().flatten().collect::<Vec<_>>(), wanted);
            let fused = enabled && slice.is_empty();
            let marker = if fused {
                "path_selection=pair"
            } else {
                "access=path-membership"
            };
            assert!(trace.iter().any(|s| s.contains(marker)), "{text} {trace:?}");
            if fused {
                assert!(
                    trace
                        .iter()
                        .any(|s| s.contains("selection_prefixes=3 selection_tests=6"))
                );
            }
            let QueryResult::Ids(ids) = query_with(
                &snap,
                &text,
                &Options {
                    raw_ids: true,
                    ..options
                },
            )
            .unwrap() else {
                unreachable!()
            };
            let expected_ids: Vec<_> = wanted
                .iter()
                .map(|t| snap.lookup(t.as_ref().unwrap()).unwrap().unwrap())
                .collect();
            assert_eq!(ids.ids, expected_ids);
            assert_eq!(budget.used(), 0);
        }
    }
}

fn storage_errors() {
    use crate::model::TripleBatch;
    use triplelight_rdf::{Term, TermRef};

    // One accepted witness, then either the outer scan or inner probe
    // fails. The fixed-order route must never attempt a second plan.
    enum Broken {
        Outer,
        Inner,
    }
    impl Dictionary for Broken {
        fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> {
            unreachable!()
        }
        fn resolve(&self, _: TermId) -> Result<Term, StorageError> {
            unreachable!()
        }
        fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            unreachable!()
        }
    }
    impl Snapshot for Broken {
        fn scan<'a>(
            &'a self,
            perm: Perm,
            prefix: &[TermId],
        ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            assert_eq!((perm, prefix), (Perm::Pso, &[TermId(10)][..]));
            let first = TripleBatch {
                cols: [10, 1, 2].map(|id| vec![TermId(id)]),
            };
            let fault = matches!(self, Broken::Outer).then(|| Err(StorageError::other("outer")));
            Box::new(std::iter::once(Ok(first)).chain(fault))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            assert_eq!((perm, prefix), (Perm::Pso, &[TermId(10)][..]));
            Ok(3)
        }
        fn seek(
            &self,
            perm: Perm,
            prefix: &[TermId],
            target: TermId,
        ) -> Result<Option<TermId>, StorageError> {
            assert_eq!((perm, prefix), (Perm::Pso, &[TermId(11), TermId(2)][..]));
            if target <= TermId(3) {
                Ok(Some(TermId(3)))
            } else if matches!(self, Broken::Inner) {
                Err(StorageError::other("inner"))
            } else {
                Ok(None)
            }
        }
    }

    for snap in [Broken::Outer, Broken::Inner] {
        let budget = MemoryBudget::new(4096).with_accounting();
        let plan = Bgp {
            snap: &snap,
            w: 3,
            budget: Some(&budget),
            interrupt: None,
            sorted_probe: false,
            ranges: None,
        };
        let mut seen = Vec::new();
        let mut choice: Option<Selection<'_>> = Some((
            2,
            Box::new(|x| {
                seen.push(x);
                true
            }),
        ));
        let result = catch_unwind(AssertUnwindSafe(|| {
            plan.eval_order_with(
                &patterns(),
                &[0, 1],
                vec![UNBOUND; 3],
                &mut plain(),
                &mut choice,
                None,
            )
        }));
        assert!(result.unwrap_err().is::<crate::StorageFailure>());
        assert!(choice.is_none());
        drop(choice);
        assert_eq!(seen, [TermId(3)]);
        assert_eq!(budget.used(), 0);
        assert!(budget.report().unwrap().unwound_bytes >= 48);
    }
}

// A missing link admits only the zero-length arm. The test is an
// identity check and has no proof allocations to mask the scan cost.
fn singleton_budget() {
    let snap = MemSnap::new(&[
        (iri("urn:a"), iri("urn:p"), iri("urn:b")),
        (iri("urn:b"), iri("urn:q"), iri("urn:c")),
    ]);
    let text = "SELECT ?s WHERE { ?s <urn:p> ?j . ?j <urn:q> ?k . ?k <urn:missing>* <urn:c> }";
    for cap in [48, 71, 72, 95, 96, 119, 120, 143, 144, 192, 256, 512, 1024] {
        let budget = MemoryBudget::new(cap).with_accounting();
        let options = Options {
            memory_budget: Some(&budget),
            ..Options::default()
        };
        let answer = query_with(&snap, text, &options);
        if cap < 72 {
            assert!(
                matches!(answer, Err(error) if error.kind == crate::QueryErrorKind::ResourceLimit)
            );
        } else {
            let QueryResult::Solutions { rows, .. } = answer.unwrap() else {
                unreachable!()
            };
            assert_eq!(rows, [vec![Some(iri("urn:a"))]]);
            assert_eq!(budget.report().unwrap().peak_reserved_bytes, 48);
        }
        assert_eq!(budget.used(), 0);
    }
}
