//! Bound unary tests preserve the BGP's bag, encounter order and memory contract.
mod pair;
use super::*;
use crate::bgp::{Bgp, Consumer, Selection, sorted_probe_tests::Triples};
use crate::storage::{Dictionary, StorageError};
use crate::views::fixture::{MemSnap, int, iri};
use Slot::{Const, Var};
use std::panic::{AssertUnwindSafe, catch_unwind};

fn p(i: u64) -> Slot {
    Const(Some(TermId(i)))
}

fn bgp<'a>(snap: &'a Triples, budget: Option<&'a MemoryBudget>) -> Bgp<'a, Triples> {
    Bgp {
        snap,
        w: 3,
        ranges: None,
        sorted_probe: true,
        interrupt: None,
        budget,
    }
}

fn plain() -> Consumer<'static> {
    Consumer {
        filter: None,
        distinct: None,
    }
}

fn repeated_keys(enabled: bool) {
    // All six possible edges in a three-by-two graph, in both directions.
    // Two occurrences of 2 have different hidden witnesses and 3 may miss.
    for graph in 0..64 {
        let mut data = vec![[7, 30, 8], [7, 30, 9]];
        for i in 0..6 {
            let x = 1 + i / 2;
            let y = 10 + i % 2;
            if graph & (1 << i) != 0 {
                data.extend([[x, 20, y], [y, 21, x], [x, 22, 99], [x, 23, x]]);
            }
        }
        let snap = Triples::new(&data);
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let plan = bgp(&snap, Some(&budget));
        let input: Vec<_> = [2, 1, 3, 2]
            .into_iter()
            .enumerate()
            .flat_map(|(i, key)| [TermId(key), UNBOUND, TermId(101 + i as u64)])
            .collect();
        for pat in [
            [Var(0), p(20), Var(1)],
            [Var(1), p(21), Var(0)],
            [p(7), p(30), Var(1)],
            [Var(0), Var(1), p(10)],
            [Var(0), p(22), p(99)],
            [Var(0), p(23), Var(0)],
        ] {
            let full = plan.extend(&pat, &input);
            for mask in 0u64..8 {
                let keep = |key: TermId| mask & (1 << (key.0 - 1)) != 0;
                let mut choice: Option<Selection<'_>> = Some((0, Box::new(keep)));
                let expected: Vec<_> = full
                    .as_chunks::<3>()
                    .0
                    .iter()
                    .filter(|r| keep(r[0]))
                    .flatten()
                    .copied()
                    .collect();
                let mut actual = plan.eval_order_with(
                    &[pat],
                    &[0],
                    input.clone(),
                    &mut plain(),
                    &mut choice,
                    None,
                );
                assert_eq!(choice.is_none(), enabled);
                if let Some(filter) = choice {
                    crate::bgp::selection::retain_selected(&mut actual, 3, filter, || {});
                }
                assert_eq!(actual, expected, "graph={graph} pat={pat:?} mask={mask}");
                assert_eq!(budget.used(), 0);
            }
        }
    }
}

fn budget_and_cancellation() {
    // 8 prefixes, each with 16 possible witnesses. Only one prefix survives.
    let data: Vec<_> = (1..=8)
        .flat_map(|key| (10..26).map(move |x| [key, 20, x]))
        .collect();
    let snap = Triples::new(&data);
    let pat = [Var(0), p(20), Var(1)];
    let input = || {
        let mut rows = Vec::with_capacity(48);
        for key in 1..=8 {
            rows.extend([TermId(key), UNBOUND, TermId(40 + key)]);
        }
        rows
    };
    let capacity = input().capacity() as u64 * 8;
    let needed = capacity + 16 * 3 * 8;
    for limit in [needed, needed - 1] {
        let budget = MemoryBudget::new(limit).with_accounting();
        let plan = bgp(&snap, Some(&budget));
        let filter: Selection<'_> = (
            0,
            Box::new(|x| {
                assert_eq!(budget.used(), capacity);
                x == TermId(2)
            }),
        );
        let actual = catch_unwind(AssertUnwindSafe(|| {
            plan.eval_order_with(&[pat], &[0], input(), &mut plain(), &mut Some(filter), None)
        }));
        if limit == needed {
            let expected: Vec<_> = (10..26)
                .flat_map(|x| [TermId(2), TermId(x), TermId(42)])
                .collect();
            assert_eq!(actual.unwrap(), expected);
        } else {
            assert!(actual.unwrap_err().is::<crate::OverBudgetStop>());
        }
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().unwrap().peak_reserved_bytes, capacity);
    }
    // A declined charge has consumed no predicate or input. The original
    // suffix still fits because its two live row lengths fit together.
    let mut rows = input();
    rows.truncate(3);
    let tiny = MemoryBudget::new(512).with_accounting();
    let plan = bgp(&snap, Some(&tiny));
    let mut choice: Option<Selection<'_>> =
        Some((0, Box::new(|_| panic!("consumed after refusal"))));
    let mut short = rows.clone();
    short.reserve_exact(128);
    let out = plan.eval_order_with(&[pat], &[0], short, &mut plain(), &mut choice, None);
    assert_eq!(out.len(), 48);
    assert!(choice.is_some());
    assert_eq!(tiny.report().unwrap().refusals, 1);
    assert_eq!(tiny.used(), 0);

    let stop = Interrupt::new();
    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let plan = Bgp {
        interrupt: Some(&stop),
        ..bgp(&snap, Some(&budget))
    };
    let filter: Selection<'_> = (
        0,
        Box::new(|x| {
            if x == TermId(4) {
                stop.cancel();
            }
            x != TermId(1)
        }),
    );
    let result = catch_unwind(AssertUnwindSafe(|| {
        plan.eval_order_with(&[pat], &[0], input(), &mut plain(), &mut Some(filter), None)
    }));
    assert!(result.unwrap_err().is::<crate::Interrupted>());
    assert_eq!(budget.used(), 0);
    assert_eq!(budget.report().unwrap().unwound_bytes, capacity);

    let budget = MemoryBudget::new(1 << 20).with_accounting();
    let plan = bgp(&snap, Some(&budget));
    let fail: Selection<'_> = (
        0,
        Box::new(|key| {
            if key.0 == 3 {
                crate::storage_failure(StorageError::other("injected membership failure"));
            }
            key.0 == 2
        }),
    );
    let result = catch_unwind(AssertUnwindSafe(|| {
        plan.eval_order_with(&[pat], &[0], input(), &mut plain(), &mut Some(fail), None)
    }));
    assert!(result.unwrap_err().is::<crate::StorageFailure>());
    assert_eq!(budget.used(), 0);
    assert_eq!(budget.report().unwrap().unwound_bytes, capacity);
}

fn greedy_keeps_its_first_row_sample(enabled: bool) {
    // The first row favors predicate 11, but that root will fail the test.
    // Premature compaction would prefer predicate 12 and reorder witnesses.
    let mut data = vec![[1, 10, 9], [2, 10, 9]];
    for (predicate, counts) in [(11, [1, 5]), (12, [5, 2]), (13, [8, 8])] {
        for (i, degree) in counts.iter().enumerate() {
            for j in 0..*degree {
                data.push([i as u64 + 1, predicate, predicate * 100 + j]);
            }
        }
    }
    let snap = Triples::new(&data);
    let plan = Bgp {
        w: 4,
        ..bgp(&snap, None)
    };
    let pats = [
        [Var(0), p(10), p(9)],
        [Var(0), p(11), Var(1)],
        [Var(0), p(12), Var(2)],
        [Var(0), p(13), Var(3)],
    ];
    let mut seen = Vec::new();
    let mut choice: Option<Selection<'_>> = Some((
        0,
        Box::new(|x| {
            seen.push(x);
            x == TermId(2)
        }),
    ));
    let mut actual = plan.eval_greedy_with(
        &pats,
        &[],
        false,
        vec![UNBOUND; 4],
        &mut plain(),
        &mut choice,
        None,
    );
    assert_eq!(choice.is_none(), enabled);
    if let Some(filter) = choice.take() {
        crate::bgp::selection::retain_selected(&mut actual, 4, filter, || {});
    }
    let mut expected = Vec::new();
    for a in 1100..1105 {
        for b in 1200..1202 {
            for c in 1300..1308 {
                expected.extend([TermId(2), TermId(a), TermId(b), TermId(c)]);
            }
        }
    }
    assert_eq!(actual, expected);
    drop(choice);
    if enabled {
        assert_eq!(seen, [1, 2].map(TermId));
    } else {
        assert_eq!(seen.len(), 120);
    }
}

// Moving an all-accepting path test to the key producer can either
// multiply or reduce path work. Keep the join order and result fixed.
fn nonselective_preview(enabled: bool) {
    for expand in [false, true] {
        let mut data = Vec::new();
        for root in 1..=97 {
            data.push([root, 10, 9]);
            let joint = if expand || root == 1 {
                root
            } else {
                root + 200
            };
            data.push([joint, 12, 500]);
            for witness in 0..if expand { 43 } else { 1 } {
                data.push([joint, 11, 600 + witness]);
            }
        }
        let snap = Triples::new(&data);
        let budget = MemoryBudget::new(1 << 20);
        let plan = bgp(&snap, Some(&budget));
        let pats = [
            [Var(0), p(10), p(9)],
            [Var(0), p(11), Var(1)],
            [Var(0), p(12), Var(2)],
        ];
        let mut calls = Vec::new();
        let mut test: Option<Selection<'_>> = Some((
            0,
            Box::new(|x| {
                calls.push(x.0);
                true
            }),
        ));
        let mut out = plan.eval_greedy_with(
            &pats,
            &[],
            false,
            vec![UNBOUND; 3],
            &mut plain(),
            &mut test,
            None,
        );
        if let Some(pending) = test.take() {
            crate::bgp::selection::retain_selected(&mut out, 3, pending, || {});
        }
        drop(test);
        let expected: Vec<_> = if expand {
            (1..=97)
                .flat_map(|s| (600..643).flat_map(move |v| [s, v, 500].map(TermId)))
                .collect()
        } else {
            vec![TermId(1), TermId(600), TermId(500)]
        };
        assert_eq!(out, expected);
        assert_eq!(calls.len(), if enabled { 97 } else { expected.len() / 3 });
        assert_eq!(budget.used(), 0);
    }
}

fn sparql(enabled: bool) {
    let mut data = Vec::new();
    for i in 0..4 {
        let s = iri(&format!("urn:s{i}"));
        data.push((s.clone(), iri("urn:kind"), iri("urn:tag")));
        for k in 0..2 {
            data.push((s.clone(), iri("urn:first"), int(k)));
        }
        for k in 0..3 {
            data.push((s.clone(), iri("urn:second"), int(k)));
        }
    }
    for (a, b) in [(0, 1), (1, 2), (0, 2)] {
        data.push((
            iri(&format!("urn:s{a}")),
            iri("urn:edge"),
            iri(&format!("urn:s{b}")),
        ));
    }
    let snap = MemSnap::new(&data);
    let base = "?s <urn:kind> <urn:tag> . ?s <urn:first> ?w . ?s <urn:second> ?b .";
    let QueryResult::Solutions { rows: full, .. } =
        query(&snap, &format!("SELECT ?s ?b WHERE {{ {base} }}")).unwrap()
    else {
        unreachable!()
    };
    assert_eq!(full.len(), 24);
    for (path, roots) in [
        ("?s <urn:edge>+ <urn:s2>", &[0, 1][..]),
        ("?s <urn:edge>* <urn:s2>", &[0, 1, 2]),
        ("<urn:s0> <urn:edge>+ ?s", &[1, 2]),
        ("<urn:s0> <urn:edge>* ?s", &[0, 1, 2]),
        ("?s <urn:edge>+ <urn:s3>", &[]),
        ("?s <urn:absent>* <urn:s3>", &[3]),
    ] {
        let keep: Vec<_> = roots
            .iter()
            .map(|i| Some(iri(&format!("urn:s{i}"))))
            .collect();
        let survivors: Vec<_> = full
            .iter()
            .filter(|r| keep.contains(&r[0]))
            .cloned()
            .collect();
        assert_eq!(survivors.len(), 6 * roots.len());
        for (suffix, expected) in [
            ("", survivors.clone()),
            (
                "OFFSET 1 LIMIT 7",
                survivors.iter().skip(1).take(7).cloned().collect(),
            ),
        ] {
            let text = format!("SELECT ?s ?b WHERE {{ {base} {path} }} {suffix}");
            let budget = MemoryBudget::new(1 << 20).with_accounting();
            let options = Options {
                memory_budget: Some(&budget),
                ..Options::default()
            };
            let (out, trace) = plan_trace::capture(|| query_with(&snap, &text, &options).unwrap());
            let QueryResult::Solutions { rows, .. } = out else {
                unreachable!()
            };
            assert_eq!(rows, expected, "{text}");
            assert_eq!(budget.used(), 0);
            let marker = if enabled {
                "path_selection=lookahead"
            } else {
                "path_selection=late"
            };
            assert!(
                trace.iter().any(|t| t.contains(marker)),
                "{text} {trace:#?}"
            );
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
            assert_eq!(ids.len(), expected.len());
            let encoded: Vec<_> = expected
                .iter()
                .flatten()
                .map(|t| snap.lookup(t.as_ref().unwrap()).unwrap().unwrap())
                .collect();
            assert_eq!(ids.ids, encoded);
            assert_eq!(budget.used(), 0);
        }
    }
}

#[test]
fn bound_path_membership() {
    const CHILD: &str = "TL_TEST_GROUNDED_CHILD";
    if let Ok(mode) = std::env::var(CHILD) {
        let enabled = mode == "bound";
        pair::exercise(enabled);
        repeated_keys(enabled);
        greedy_keeps_its_first_row_sample(enabled);
        nonselective_preview(enabled);
        sparql(enabled);
        if enabled {
            budget_and_cancellation();
        }
        return;
    }
    let name = "bgp::flat::flat_select_tests::grounded::bound_path_membership";
    for mode in ["unset", "unknown", "bound"] {
        let mut child = std::process::Command::new(std::env::current_exe().unwrap());
        child
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, mode);
        for (key, _) in std::env::vars_os() {
            if key.to_string_lossy().starts_with("TL_CRJ") {
                child.env_remove(key);
            }
        }
        if mode != "unset" {
            child.env("TL_CRJ_SELECT", mode);
        }
        let outcome = child.output().unwrap();
        let stdout = String::from_utf8_lossy(&outcome.stdout);
        assert!(
            outcome.status.success() && stdout.contains("1 passed"),
            "mode={mode} {stdout} {}",
            String::from_utf8_lossy(&outcome.stderr)
        );
    }
}
