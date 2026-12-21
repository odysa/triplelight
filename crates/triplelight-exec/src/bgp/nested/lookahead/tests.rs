//! Explicit degree tables determine the unfiltered first-root sequence.
//! This oracle does not call the executor's picker or any storage statistic.
use super::*;
use crate::{Interrupt, Interrupted, MemoryBudget, bgp::sorted_probe_tests::Triples};
use Slot::{Const, Var};
use std::panic::{AssertUnwindSafe, catch_unwind};

fn p(id: u64) -> Slot {
    Const(Some(TermId(id)))
}

fn planner<'a>(snap: &'a Triples, budget: &'a MemoryBudget) -> Bgp<'a, Triples> {
    Bgp {
        snap,
        w: 4,
        ranges: None,
        sorted_probe: true,
        interrupt: None,
        budget: Some(budget),
    }
}

fn fixture(degrees: &[[u64; 3]], flags: u8) -> (Triples, [[Slot; 3]; 4]) {
    let mut pats = [[Var(0), p(10), p(20)]; 4];
    let mut triples = Vec::new();
    for (i, pat) in pats.iter_mut().enumerate() {
        if i != 0 {
            *pat = [Var(0), p(10 + i as u64), Var(i)];
        }
        let reverse = (flags & (1 << i)) != 0;
        if reverse {
            pat.swap(0, 2);
        }
        for (j, d) in degrees.iter().enumerate() {
            let count = if i == 0 { 1 } else { d[i - 1] };
            for k in 0..count {
                let mut edge = [
                    1 + j as u64,
                    10 + i as u64,
                    if i == 0 { 20 } else { 100 + k },
                ];
                if reverse {
                    edge.swap(0, 2);
                }
                triples.push(edge);
            }
        }
    }
    (Triples::new(&triples), pats)
}

fn oracle(degrees: &[[u64; 3]], mut remaining: Vec<usize>) -> Option<Vec<usize>> {
    let mut live: Vec<_> = degrees.iter().collect();
    let mut order = Vec::new();
    while remaining.len() > 1 {
        let sample = live.first()?;
        let index = (0..remaining.len()).min_by_key(|i| sample[remaining[*i] - 1])?;
        let choice = remaining.remove(index);
        order.push(choice);
        live.retain(|d| d[choice - 1] != 0);
    }
    order.extend(remaining);
    Some(order)
}

#[test]
fn every_small_support_and_orientation_preserves_tie_order() {
    let budget = MemoryBudget::new(65536);
    let input = vec![UNBOUND; 4];
    let mut accepted = 0;
    let mut backtracked = 0;
    for mask in 0..512 {
        let mut degrees = [[0; 3]; 3];
        for (r, d) in degrees.iter_mut().enumerate() {
            for (j, n) in d.iter_mut().enumerate() {
                if mask & (1 << (3 * r + j)) != 0 {
                    *n = 1 + ((r + j) % 2) as u64;
                }
            }
        }
        for flags in 0..16 {
            let (snap, pats) = fixture(&degrees, flags);
            let plan = planner(&snap, &budget);
            let original = [2, 3, 1];
            let mut pending = original;
            let result =
                plan.pin_selection(&pats, 0, &mut pending, &input, &HashSet::new(), 0, None);
            if let Some(expected) = oracle(&degrees, original.to_vec()) {
                accepted += 1;
                if degrees[0][expected[0] - 1] == 0 {
                    backtracked += 1;
                }
                assert!(result.is_some(), "{mask} {flags}");
                assert_eq!(pending.as_slice(), expected, "{mask} {flags}");
            } else {
                assert!(result.is_none());
                assert_eq!(pending, original);
            }
            drop(result);
            assert_eq!(budget.used(), 0);
        }
    }
    assert!(accepted > backtracked && backtracked > 0);
}

#[test]
fn input_capacity_refusals_and_interrupts_leave_no_plan_state() {
    let (snap, pats) = fixture(&[[1, 3, 2], [1, 1, 1]], 0);
    let mut input = Vec::with_capacity(32);
    input.resize(4, UNBOUND);
    let bytes = input.capacity() as u64 * 8;
    let original = [3, 2, 1];
    for limit in [bytes + SCRATCH - 1, bytes + SCRATCH] {
        let budget = MemoryBudget::new(limit).with_accounting();
        let plan = planner(&snap, &budget);
        let mut pending = original;
        let result = plan.pin_selection(&pats, 0, &mut pending, &input, &HashSet::new(), 0, None);
        if limit < bytes + SCRATCH {
            assert!(result.is_none());
            assert_eq!(pending, original);
            assert_eq!(budget.report().unwrap().refusals, 1);
        } else {
            assert!(result.is_some());
            assert_eq!(pending, [1, 3, 2]);
            assert_eq!(budget.used(), bytes - 32);
            assert_eq!(budget.report().unwrap().peak_reserved_bytes, limit);
        }
        drop(result);
        assert_eq!(budget.used(), 0);
    }
    let budget = MemoryBudget::new(65536).with_accounting();
    let stop = Interrupt::new();
    stop.cancel();
    let plan = Bgp {
        interrupt: Some(&stop),
        ..planner(&snap, &budget)
    };
    let mut pending = original;
    let result = catch_unwind(AssertUnwindSafe(|| {
        plan.pin_selection(&pats, 0, &mut pending, &input, &HashSet::new(), 0, None)
    }));
    assert!(result.unwrap_err().is::<Interrupted>());
    assert_eq!(pending, original);
    assert_eq!(budget.report().unwrap().unwound_bytes, bytes + SCRATCH);
    assert_eq!(budget.used(), 0);
}

#[test]
fn bounded_probe_exhaustion_and_unsupported_patterns_never_reorder() {
    let mut degrees = vec![[0, 2, 1]; MAX_PROBES + 1];
    degrees.push([2, 1, 1]);
    let (snap, pats) = fixture(&degrees, 0);
    let budget = MemoryBudget::new(65536);
    let plan = planner(&snap, &budget);
    let input = vec![UNBOUND; 4];
    let original = [3, 2, 1];
    let mut pending = original;
    assert!(oracle(&degrees, original.to_vec()).is_some());
    assert!(
        plan.pin_selection(&pats, 0, &mut pending, &input, &HashSet::new(), 0, None)
            .is_none()
    );
    assert_eq!(pending, original);
    for replacement in [
        [Var(0), Var(3), Var(1)],
        [Var(0), p(11), Var(0)],
        [Var(1), p(999), Var(2)],
    ] {
        let mut bad = pats;
        bad[1] = replacement;
        assert!(
            plan.pin_selection(&bad, 0, &mut pending, &input, &HashSet::new(), 0, None)
                .is_none()
        );
        assert_eq!(pending, original);
        assert_eq!(budget.used(), 0);
    }
}

#[test]
fn a_midplan_producer_keeps_hidden_witnesses_and_charges_both_buffers() {
    // Root 10 fixes the choice of p12 (degree zero), then dies. Starting
    // with surviving root 11 instead would put p14 ahead of p12 on a tie.
    let snap = Triples::new(&[
        [1, 10, 10],
        [1, 10, 11],
        [2, 10, 20],
        [10, 11, 100],
        [11, 11, 110],
        [20, 11, 200],
        [110, 12, 31],
        [200, 12, 32],
        [100, 13, 40],
        [110, 13, 41],
        [110, 13, 42],
        [200, 13, 43],
        [10, 14, 9],
        [11, 14, 9],
        [20, 14, 9],
    ]);
    let pats = [
        [Var(0), p(10), Var(1)],
        [Var(1), p(11), Var(2)],
        [Var(2), p(12), Var(3)],
        [Var(2), p(13), Var(4)],
        [Var(1), p(14), p(9)],
    ];
    let budget = MemoryBudget::new(65_536);
    let plan = Bgp {
        w: 6,
        ..planner(&snap, &budget)
    };
    let mut input = Vec::with_capacity(80);
    for (root, witness) in [(1, 51), (1, 52), (2, 53)] {
        input.extend([
            TermId(root),
            UNBOUND,
            UNBOUND,
            UNBOUND,
            UNBOUND,
            TermId(witness),
        ]);
    }
    let capacity = input.capacity() as u64 * 8;
    let bound = HashSet::from([0, 5]);
    let mut tail = [1, 3, 4, 2];
    let slack = plan
        .pin_selection(&pats, 0, &mut tail, &input, &bound, 1, None)
        .unwrap();
    assert_eq!(tail, [1, 2, 4, 3]);
    assert_eq!(budget.used(), capacity - 18 * 8);
    let mut seen = Vec::new();
    let mut selection: Option<crate::bgp::Selection<'_>> = Some((
        1,
        Box::new(|x| {
            // The membership test runs before inserting the current survivor.
            let output_slots = [0, 0, 6, 6, 12][seen.len()];
            assert_eq!(budget.used(), capacity + 8 * output_slots);
            seen.push(x.0);
            x != TermId(10)
        }),
    ));
    let mut out = plan
        .extend_selected(&pats[0], &input, &bound, &mut selection)
        .unwrap();
    assert!(selection.is_none());
    drop(selection);
    drop(input);
    drop(slack);
    assert_eq!(seen, [10, 11, 10, 11, 20]);
    assert_eq!(budget.used(), 0);
    for pi in tail {
        out = plan.extend(&pats[pi], &out);
    }
    let expected = [
        [1, 11, 110, 31, 41, 51],
        [1, 11, 110, 31, 42, 51],
        [1, 11, 110, 31, 41, 52],
        [1, 11, 110, 31, 42, 52],
        [2, 20, 200, 32, 43, 53],
    ];
    assert_eq!(
        out,
        expected
            .into_iter()
            .flatten()
            .map(TermId)
            .collect::<Vec<_>>()
    );
    assert_eq!(budget.used(), 0);
}
