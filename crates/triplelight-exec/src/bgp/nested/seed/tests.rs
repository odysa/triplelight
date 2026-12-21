use super::*;
use crate::{
    Interrupt, MemoryBudget, OverBudgetStop, bgp::sorted_probe_tests::Triples, limits::Interrupted,
};
use std::panic::{AssertUnwindSafe, catch_unwind};

pub(super) fn fixture(mask: usize) -> (Triples, [[Slot; 3]; 3]) {
    fn orient<T>(mut t: [T; 3], reverse: bool) -> [T; 3] {
        if reverse {
            t.swap(0, 2)
        }
        t
    }
    let mut triples = Vec::new();
    for key in 1..=550 {
        if key % 2 == 0 {
            triples.push(orient([key, 801, 800], mask & 1 != 0));
        }
        if key % 3 == 0 {
            triples.push(orient([key, 802, 800], mask & 2 != 0));
        }
        if key > 2 {
            triples.push([key, 803, 901]);
            if key % 4 == 0 {
                triples.push([key, 803, 902])
            }
        }
    }
    let c = |x| Slot::Const(Some(TermId(x)));
    let x = Slot::Var(2);
    let pats = [
        orient([x, c(801), c(800)], mask & 1 != 0),
        orient([x, c(802), c(800)], mask & 2 != 0),
        [x, c(803), Slot::Var(0)],
    ];
    (Triples::new(&triples), pats)
}

pub(super) fn plan(snap: &Triples) -> Bgp<'_, Triples> {
    Bgp {
        snap,
        w: 4,
        ranges: None,
        sorted_probe: true,
        interrupt: None,
        budget: None,
    }
}

#[test]
fn fusion_preserves_direction_order_multiplicity_hidden_and_repeated_slots() {
    for mask in 0..4 {
        let (snap, pats) = fixture(mask);
        let bgp = plan(&snap);
        for order in [[0, 1], [1, 0], [0, 0]] {
            let first = bgp.extend_seq(&pats[order[0]], &[UNBOUND; 4]);
            let expected = bgp.extend_seq(&pats[order[1]], &first);
            // An ordinary store declines the compressed variant.
            assert!(bgp.seed_pair(Mode::Packed, &pats, order, None).is_none());
            for mode in [Mode::Plain, Mode::Adaptive] {
                let (v, rows) = bgp.seed_pair(mode, &pats, order, None).unwrap();
                assert_eq!(v, 2);
                assert_eq!(rows, expected);
                let result = bgp.extend_seq(&pats[2], &rows);
                assert_eq!(result, bgp.extend_seq(&pats[2], &expected));
                if order[0] != order[1] {
                    assert_eq!(result.len() / 4, 550 / 6 + 550 / 12);
                }
            }
        }
    }
}

#[test]
fn second_choice_uses_real_first_id_and_original_tie_break() {
    let (snap, pats) = fixture(0);
    let bgp = plan(&snap);
    // With the even list first, its first key (2) has no edge and is
    // absent from the other list. Both estimates are 0, so the order
    // must decide. The third list starts at 3, which does have an edge.
    assert_eq!(bgp.seed_next(&pats, 0, &[2, 1], &[]), Some(0));
    assert_eq!(bgp.seed_next(&pats, 0, &[2, 1], &[2]), Some(1));
    assert_eq!(bgp.seed_next(&pats, 1, &[2, 0], &[]), Some(1));
    assert!(bgp.seed_pair(Mode::Plain, &pats, [0, 2], None).is_none());
    assert!(bgp.seed_next(&pats, 2, &[0, 1], &[]).is_none());
    let mut other = pats;
    other[1][0] = Slot::Var(1);
    assert!(bgp.seed_next(&other, 0, &[1, 2], &[]).is_none());
    assert!(bgp.seed_pair(Mode::Plain, &other, [0, 1], None).is_none());
}

#[test]
fn exact_output_budget_and_cancellation_never_produce_partial_rows() {
    let (snap, pats) = fixture(1);
    let bytes = (1 + 550 / 6) * 4 * 8;
    let limit = MemoryBudget::new(bytes);
    let bgp = Bgp {
        budget: Some(&limit),
        ..plan(&snap)
    };
    let (_, rows) = bgp.seed_pair(Mode::Plain, &pats, [0, 1], None).unwrap();
    assert_eq!(rows.len() / 4, 550 / 6);
    assert_eq!(rows.capacity(), rows.len());
    let tight = MemoryBudget::new(bytes - 1);
    let narrow = Bgp {
        budget: Some(&tight),
        ..bgp
    };
    let fail = catch_unwind(AssertUnwindSafe(|| {
        narrow.seed_pair(Mode::Plain, &pats, [0, 1], None)
    }));
    assert!(fail.unwrap_err().is::<OverBudgetStop>());
    assert_eq!(tight.used(), 0);
    let stop = Interrupt::new();
    stop.cancel();
    let cancelled = Bgp {
        interrupt: Some(&stop),
        ..bgp
    };
    let fail = catch_unwind(AssertUnwindSafe(|| {
        cancelled.seed_pair(Mode::Plain, &pats, [0, 1], None)
    }));
    assert!(fail.unwrap_err().is::<Interrupted>());
}
