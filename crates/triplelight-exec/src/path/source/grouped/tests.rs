use super::*;
use crate::{
    Interrupt, MemoryBudget,
    bgp::sorted_probe_tests::Triples,
    path::{Links, Membership, P},
};

const EMPTY: [TermId; 4] = [UNBOUND; 4];
const UNIT: u64 = (size_of::<Row>() + size_of::<[TermId; 4]>()) as u64;
const P_EDGE: [Slot; 3] = [Slot::Var(2), Slot::Const(Some(TermId(50))), Slot::Var(0)];
const Q_EDGE: [Slot; 3] = [Slot::Var(0), Slot::Const(Some(TermId(51))), Slot::Var(3)];

fn chain() -> Chain {
    Chain::recognize([P_EDGE, Q_EDGE], 3).unwrap().1
}

#[test]
fn only_a_fresh_terminal_on_a_forward_chain_can_filter_the_join() {
    use Slot::{Const, Var};
    assert_eq!(Chain::recognize([P_EDGE, Q_EDGE], 3).unwrap().0, 0);
    assert_eq!(Chain::recognize([Q_EDGE, P_EDGE], 3).unwrap().0, 1);
    for key in [0, 1, 2] {
        assert!(Chain::recognize([P_EDGE, Q_EDGE], key).is_none());
    }
    let [x, p, y] = P_EDGE;
    let [_, q, z] = Q_EDGE;
    for (edges, key) in [
        ([[x, p, x], [x, q, z]], 3),
        ([P_EDGE, [y, q, y]], 0),
        ([P_EDGE, [y, q, x]], 2),
        ([P_EDGE, [Var(1), q, z]], 3),
        ([P_EDGE, [z, q, y]], 3),
        ([P_EDGE, [x, q, z]], 3),
        ([P_EDGE, [y, Var(1), z]], 3),
        ([[x, Const(None), y], Q_EDGE], 3),
        ([[Const(Some(TermId(1))), p, y], Q_EDGE], 3),
    ] {
        assert!(Chain::recognize(edges, key).is_none());
    }
}

#[test]
fn preserve_hidden_witnesses_and_slice_order_but_count_each_reachable_pair_once() {
    let graph = Triples::new(&[
        [1, 50, 12],
        [2, 50, 11],
        [1, 50, 11],
        [3, 50, 13],
        [4, 50, 13],
        [11, 51, 20],
        [11, 51, 21],
        [11, 51, 22],
        [11, 51, 29],
        [12, 51, 21],
        [13, 51, 20],
        // 21 has two paths to 29. The 20-25 cycle has none.
        [21, 52, 23],
        [21, 52, 24],
        [23, 52, 29],
        [24, 52, 29],
        [22, 52, 29],
        [20, 52, 25],
        [25, 52, 20],
    ]);
    let budget = MemoryBudget::new(32 << 10).with_accounting();
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    for zero in [false, true] {
        let links = Links::compile(&P::Link(Some(TermId(52))), false).unwrap();
        let held = budget.try_charge(4 * Membership::NODE_BYTES).unwrap();
        let mut search = Membership::new(&graph, links, TermId(29), zero, Some(held));
        let mut work = Work::default();
        let rows = chain()
            .select(
                &scope,
                &EMPTY,
                UNIT,
                |z| search.reaches(z, || {}),
                &mut work,
            )
            .unwrap();
        drop(search);
        let expected: Vec<Row> = [
            [11, 0, 1, 21],
            [11, 0, 1, 22],
            [11, 0, 1, 29],
            [12, 0, 1, 21],
            [11, 0, 2, 21],
            [11, 0, 2, 22],
            [11, 0, 2, 29],
        ]
        .into_iter()
        .filter(|row| zero || row[3] != 29)
        .map(|row| row.map(TermId).to_vec())
        .collect();
        assert_eq!(rows, expected);
        let slice: Vec<_> = rows[1..3].iter().map(|row| row[2]).collect();
        assert_eq!(slice, [TermId(1), TermId(1)]);
        assert_eq!((work.prefixes, work.groups, work.tests), (9, 3, 6));
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn a_refusal_during_replay_discards_every_row_and_cancellation_escapes() {
    let graph = Triples::new(&[
        [1, 50, 11],
        [2, 50, 11],
        [11, 51, 20],
        [11, 51, 21],
        [11, 51, 22],
    ]);
    let budget = MemoryBudget::new(4 * UNIT).with_accounting();
    let interrupt = Interrupt::new();
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: Some(&interrupt),
    };
    let mut work = Work::default();
    assert!(
        chain()
            .select(&scope, &EMPTY, UNIT, |_| true, &mut work)
            .is_none()
    );
    assert_eq!((work.prefixes, work.groups, work.tests), (3, 1, 3));
    assert_eq!(budget.used(), 0);
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        chain().select(
            &scope,
            &EMPTY,
            UNIT,
            |_| {
                interrupt.cancel();
                true
            },
            &mut work,
        )
    }));
    assert!(result.unwrap_err().is::<crate::Interrupted>());
    assert_eq!(budget.used(), 0);
}

#[test]
fn grouped_posting_stops_testing_after_the_first_refusal() {
    let mut edges = vec![[1, 50, 11]];
    edges.extend((20..120).map(|z| [11, 51, z]));
    let graph = Triples::new(&edges);
    let scope = Scope {
        graph: &graph,
        budget: None,
        interrupt: None,
    };
    // This conservative estimate places the growth ceiling at three.
    let mut work = Work::default();
    let mut calls = 0;
    let result = chain().select(
        &scope,
        &EMPTY,
        MAX_STAGED_BYTES / 3,
        |_| {
            calls += 1;
            true
        },
        &mut work,
    );
    assert!(result.is_none());
    assert_eq!((calls, work.tests), (4, 4));
}

#[test]
fn rejected_neighbors_in_later_groups_consume_the_same_allowance() {
    let graph = Triples::new(&[
        [1, 50, 11],
        [2, 50, 12],
        [11, 51, 21],
        [12, 51, 22],
        [12, 51, 23],
    ]);
    let scope = Scope {
        graph: &graph,
        budget: None,
        interrupt: None,
    };
    // Two group keys and their END, three inner values and two inner ENDs.
    for remaining in 0..=8 {
        let mut work = Work {
            remaining,
            ..Work::default()
        };
        let result = chain().select(&scope, &EMPTY, UNIT, |_| false, &mut work);
        assert_eq!(result.is_some(), remaining == 8);
        assert_eq!(work.remaining, 0);
        assert_eq!(work.tests, [0, 0, 1, 1, 1, 2, 3, 3, 3][remaining]);
    }
}

#[test]
fn inner_proof_limit_discards_a_previously_accepted_row() {
    use super::super::{attempt, proof_meter};

    // 20 passes by identity. From 21 the frontiers meet at 30 after
    // reverse(20), forward(21), reverse(20) END and forward(22).
    let graph = Triples::new(&[
        [1, 50, 11],
        [11, 51, 20],
        [11, 51, 21],
        [30, 52, 20],
        [21, 52, 22],
        [22, 52, 30],
    ]);
    let budget = MemoryBudget::new(32 << 10).with_accounting();
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    let run = |limit| {
        let mut work = Work::default();
        let result = attempt(|| {
            let links = Links::compile(&P::Link(Some(TermId(52))), false).unwrap();
            let held = budget.try_charge(4 * Membership::NODE_BYTES).unwrap();
            let mut search = Membership::new(&graph, links, TermId(20), true, Some(held));
            let mut debit = proof_meter(limit);
            chain().select(
                &scope,
                &EMPTY,
                UNIT,
                |z| search.reaches_metered(z, || {}, &mut debit),
                &mut work,
            )
        });
        assert_eq!(budget.used(), 0);
        assert_eq!(
            (work.prefixes, work.groups, work.tests),
            (if limit < 4 { 1 } else { 4 }, 1, 2)
        );
        result
    };
    for limit in 0..4 {
        assert!(run(limit).is_none());
    }
    let rows = run(4).unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!([rows[0][3], rows[1][3]], [TermId(20), TermId(21)]);
}

#[test]
fn pay_for_a_rejected_group_once_even_if_its_subject_list_is_long() {
    let mut edges: Vec<_> = (1..=9000).map(|x| [x, 50, 11]).collect();
    edges.extend([[11, 51, 21], [9, 50, 12], [12, 51, 22]]);
    let graph = Triples::new(&edges);
    let budget = MemoryBudget::new(4 * UNIT).with_accounting();
    let scope = Scope {
        graph: &graph,
        budget: Some(&budget),
        interrupt: None,
    };
    // Two group keys, two object probes with ends, the one live
    // subject with its end and a final end on the group cursor.
    for available in 0..=9 {
        let mut work = Work {
            remaining: available,
            ..Work::default()
        };
        let answer = chain().select(&scope, &EMPTY, UNIT, |z| z.0 == 22, &mut work);
        if available < 9 {
            assert!(answer.is_none());
        } else {
            assert_eq!(answer.unwrap(), vec![[12, 0, 9, 22].map(TermId).to_vec()]);
            assert_eq!((work.prefixes, work.groups, work.tests), (5, 2, 2));
        }
        assert_eq!(work.remaining, 0);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn maximal_ids_end_all_three_cursors_without_wrapping() {
    let graph = Triples::new(&[[u64::MAX, 50, u64::MAX], [u64::MAX, 51, u64::MAX]]);
    let scope = Scope {
        graph: &graph,
        budget: None,
        interrupt: None,
    };
    let mut work = Work {
        remaining: 3,
        ..Work::default()
    };
    let rows = chain()
        .select(&scope, &EMPTY, UNIT, |_| true, &mut work)
        .unwrap();
    assert_eq!(
        rows,
        vec![[u64::MAX, 0, u64::MAX, u64::MAX].map(TermId).to_vec()]
    );
    assert_eq!(
        (work.remaining, work.prefixes, work.groups, work.tests),
        (0, 2, 1, 1)
    );
}

#[test]
fn ordered_bags_match_the_nested_join_on_all_two_by_two_relations() {
    let edges = [
        [1, 50, 11],
        [1, 50, 12],
        [2, 50, 11],
        [2, 50, 12],
        [11, 51, 21],
        [11, 51, 22],
        [12, 51, 21],
        [12, 51, 22],
    ];
    let template = [UNBOUND, TermId(99), UNBOUND, UNBOUND];
    for mask in 0..256 {
        let selected: Vec<_> = edges
            .iter()
            .enumerate()
            .filter(|(i, _)| mask & (1 << i) != 0)
            .map(|(_, edge)| *edge)
            .collect();
        let graph = Triples::new(&selected);
        let scope = Scope {
            graph: &graph,
            budget: None,
            interrupt: None,
        };
        for filter in 0..4 {
            let keep = |z: TermId| filter & (1 << (z.0 - 21)) != 0;
            let mut expected = Vec::new();
            for &[x, p, y] in &selected {
                if p != 50 {
                    continue;
                }
                for &[b, q, z] in &selected {
                    if q == 51 && b == y && keep(TermId(z)) {
                        expected.push([y, 99, x, z].map(TermId).to_vec());
                    }
                }
            }
            let mut work = Work::default();
            let got = chain()
                .select(&scope, &template, UNIT, keep, &mut work)
                .unwrap();
            assert_eq!(got, expected, "mask={mask} filter={filter}");
            let pairs = selected.iter().filter(|r| r[1] == 50).count();
            assert!(work.prefixes <= 1 + pairs + 2 * got.len());
        }
    }
}
