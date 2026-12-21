use super::{Row, Tag, TermId, grow};
use crate::{
    Interrupt, MemoryBudget,
    limits::{Interrupted, OverBudgetStop},
};
use std::{
    cell::Cell,
    panic::{AssertUnwindSafe, catch_unwind},
};

/// Enumerate the move orders independently of the planner and, for each
/// candidate final capacity, keep the cheaper of the two safe peaks.
fn peak(n: usize, j: usize, width: usize) -> u64 {
    let d = width * size_of::<TermId>();
    let r = size_of::<Row>();
    let t = size_of::<Tag>();
    let order = |a: usize, b: usize| {
        let start = n * (d + r + t);
        let first = start + j * a;
        let second = n * d + n * b + j * a + j * b;
        let full = j * (d + r + t);
        first.max(second).max(full)
    };
    order(r, t).min(order(t, r)) as u64
}

#[test]
fn exact_and_short_caps_choose_the_largest_safe_step_before_either_move() {
    let mut checked = 0;
    let mut success = 0;
    let mut refusals = 0;
    let mut widenings = 0;
    let mut max_excess = 0;
    for width in [1, 2, 3, 7, 12] {
        let slot = (width * size_of::<TermId>() + size_of::<Row>() + size_of::<Tag>()) as u64;
        for n in 0usize..=32 {
            let steps = n + 1..=n + n.max(1);
            for j in steps.clone() {
                let bound = peak(n, j, width);
                for limit in [bound - 1, bound] {
                    checked += 1;
                    let best = steps.clone().rfind(|&k| peak(n, k, width) <= limit);
                    let budget = MemoryBudget::new(limit).with_accounting();
                    let old = n as u64 * slot;
                    let mut held = budget.try_charge(old).unwrap();
                    let mut rows = vec![vec![TermId(1); width]; n];
                    let mut tags = vec![(0, 0, 0); n];
                    let before = (rows.capacity(), tags.capacity());
                    let got = catch_unwind(AssertUnwindSafe(|| {
                        grow(
                            &budget,
                            &mut held,
                            &mut rows,
                            &mut tags,
                            width,
                            None,
                            super::Future::Keep,
                        )
                    }));
                    let r = budget.report().unwrap();
                    if let Some(k) = best {
                        success += 1;
                        assert_eq!(got.unwrap(), k);
                        assert!(rows.capacity() >= k && tags.capacity() >= k);
                        let excess = (rows.capacity() - k) * size_of::<Row>()
                            + (tags.capacity() - k) * size_of::<Tag>();
                        widenings += usize::from(excess > 0);
                        max_excess = max_excess.max(excess);
                        assert_eq!(held.bytes(), k as u64 * slot);
                        assert_eq!(r.peak_reserved_bytes, peak(n, k, width));
                        assert_eq!(r.refusals, 0);
                    } else {
                        refusals += 1;
                        assert!(got.unwrap_err().is::<OverBudgetStop>());
                        assert_eq!((rows.capacity(), tags.capacity()), before);
                        assert_eq!(held.bytes(), old);
                        assert_eq!(r.peak_reserved_bytes, old);
                        assert_eq!(r.refusals, 1);
                        assert_eq!(r.refused_bytes, peak(n, n + 1, width) - old);
                    }
                    assert_eq!(tags, vec![(0, 0, 0); n]);
                    assert_eq!(rows, vec![vec![TermId(1); width]; n]);
                    drop((rows, tags, held));
                    assert_eq!(budget.report().unwrap().reserved_bytes, 0);
                }
            }
        }
    }
    eprintln!("stage-capacities {checked} {success} {refusals} {widenings} {max_excess}");
}

#[test]
fn cancellation_during_reordering_releases_both_arrays_and_all_payloads() {
    let budget = MemoryBudget::new(1 << 20)
        .with_staged_spill_growth()
        .with_accounting();
    let interrupt = Interrupt::new();
    let polls = Cell::new(0);
    let stopped = catch_unwind(AssertUnwindSafe(|| {
        let mut out = super::super::Ordered::new(&budget, None);
        for i in (0..8192).rev() {
            out.push(i, 0, vec![TermId(i); 3], Some(0));
        }
        out.finish(|| {
            polls.set(polls.get() + 1);
            if polls.get() == 3 {
                interrupt.cancel();
            }
            interrupt.check()
        })
    }));
    assert!(stopped.unwrap_err().is::<Interrupted>());
    assert_eq!(polls.get(), 3);
    let r = budget.report().unwrap();
    assert_eq!(r.reserved_bytes, 0);
    assert!(r.unwound_bytes > 0);
    assert_eq!(r.refusals, 0);
    let all = budget.try_charge(budget.limit()).unwrap();
    assert_eq!(all.bytes(), budget.limit());
}

#[test]
fn impossible_width_refuses_before_allocating_either_array() {
    let budget = MemoryBudget::new(u64::MAX).with_accounting();
    let mut held = budget.try_charge(0).unwrap();
    let (mut rows, mut tags) = (Vec::new(), Vec::new());
    let got = catch_unwind(AssertUnwindSafe(|| {
        grow(
            &budget,
            &mut held,
            &mut rows,
            &mut tags,
            usize::MAX,
            None,
            super::Future::Keep,
        )
    }));
    assert!(got.unwrap_err().is::<OverBudgetStop>());
    assert_eq!(rows.capacity() + tags.capacity(), 0);
    let r = budget.report().unwrap();
    assert_eq!(r.refused_bytes, u64::MAX);
    assert_eq!(r.reserved_bytes, 0);
    assert_eq!(r.refusals, 1);
}
