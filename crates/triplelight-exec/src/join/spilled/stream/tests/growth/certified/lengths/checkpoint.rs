//! Preserve the whole ordered bag when a probe restarts partway
//! through a variable-width file and partway through one chain.
use super::super::super::{CAP, invoke};
use super::{
    Scratch, Triplet, UNBOUND, attempt, contraction::multiplicity, id, product, tentative,
};
use crate::{
    Interrupt, MemoryBudget,
    limits::{Interrupted, OverBudgetStop},
};
use std::{
    cell::RefCell,
    panic::{AssertUnwindSafe, catch_unwind},
};

const ARMS: &[&str] = &["restart", "seek", "hold"];
const FAULTS: &[&str] = &[
    "hold_fail_rows_first",
    "hold_fail_tags_first",
    "hold_fail_rows_second",
    "hold_fail_tags_second",
];

pub(super) fn fixture(
    profile: &str,
    n: usize,
    m: usize,
    late: usize,
    order: &str,
) -> (Vec<Triplet>, Vec<Triplet>) {
    let (mut left, right) = match profile {
        "terminal" => {
            let (a, mut b) = multiplicity("risk", 256, 513, 1);
            for row in b.iter_mut().rev().take(36) {
                row[2] = id(3);
            }
            (a, b)
        }
        "compressed" => {
            let (mut a, mut b) = multiplicity("fan", n, m, late);
            let lane = |bytes: u32| 1_u64 << (8 * (bytes - 1) - 4);
            for (i, row) in b[513..].iter_mut().enumerate() {
                // Keep the final three partners visibly distinct while
                // preserving exactly 120 lane-3 and 136 lane-4 records.
                row[1] = id(lane(if i < 120 { 3 } else { 4 }) + i as u64);
            }
            for (i, row) in a[513 + late / 3..].iter_mut().enumerate() {
                row[1] = id(lane(if i % 2 == 0 { 6 } else { 7 }));
            }
            (a, b)
        }
        _ => multiplicity(profile, n, m, late),
    };
    match order {
        "front" => {}
        "back" => left[513..].reverse(),
        "inside" => {
            assert_eq!(profile, "compressed");
            let hits = late / 3;
            let mid = (n - hits) / 2;
            left[513..513 + hits + mid].rotate_left(hits);
        }
        _ => unreachable!(),
    }
    (left, right)
}

#[test]
fn seek_and_retention_match_full_restarts_on_every_registered_bag() {
    let scratch = Scratch::new("checkpoint");
    let mut count = 0;
    let mut failures = Vec::new();
    let mut run = |profile: &str, n, m, late, order: &str| {
        let (left, right) = fixture(profile, n, m, late, order);
        let expected = product(&left, &right);
        assert_eq!(expected.len(), m + late);
        let extra = match (profile, n, m, late, order) {
            ("single", 440, 270, 259, "back") | ("compressed", 256, 258, 258, "back") => {
                &FAULTS[..2]
            }
            ("via", 185, 399, 300, "back") => FAULTS,
            _ => &[],
        };
        let mut baseline = None;
        for &mode in ARMS.iter().chain(extra) {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{profile} {n} {m} {late} {order} {body}");
            eprintln!("checkpoint-check {line}");
            if !valid || (!mode.starts_with("hold_fail") && ok != *baseline.get_or_insert(ok)) {
                failures.push(line)
            }
            count += 1;
        }
    };
    tentative::cases(&mut run);
    run("terminal", 256, 513, 36, "back");
    for late in [258, 259, 260] {
        run("single", 440, 270, late, "back");
    }
    for late in [109, 125, 126] {
        run("single", 412, 420, late, "back");
    }
    for order in ["front", "back"] {
        run("single", 120, 170, 87, order);
    }
    for late in [258, 435, 438] {
        for order in ["front", "inside", "back"] {
            run("compressed", 256, 258, late, order);
        }
    }
    for late in [219, 399, 402] {
        run("compressed", 256, 296, late, "back");
    }
    run("compressed", 256, 295, 222, "back");
    assert_eq!(count, 371);
    assert!(failures.is_empty(), "{failures:?}");
}

fn setup(scratch: &Scratch) -> MemoryBudget {
    scratch
        .budget(CAP)
        .with_inline_packed_spills()
        .with_packed_join_index()
        .with_checkpoint_spill_growth(0, true)
}

fn recovered(scratch: &Scratch, budget: &MemoryBudget) {
    scratch.clean(budget);
    super::super::super::super::recover(budget);
    scratch.clean(budget);
}

#[test]
fn a_shift_in_available_memory_invalidates_both_saved_positions() {
    let scratch = Scratch::new("checkpoint-quota");
    let (left, right) = fixture("single", 440, 270, 259, "back");
    let expected = product(&left, &right);
    for extra in [1, 500] {
        let budget = setup(&scratch);
        let other = RefCell::new(None);
        let result = catch_unwind(AssertUnwindSafe(|| {
            invoke(&budget, "narrow", &left, &right, true, || {
                if budget.report().unwrap().spill_rewinds == 1 && other.borrow().is_none() {
                    *other.borrow_mut() = Some(budget.try_charge(extra).unwrap());
                }
            })
        }));
        let r = budget.report().unwrap();
        assert_eq!(r.reserved_bytes, extra);
        assert_eq!(r.spill_checkpoint_invalidations, 1);
        assert_eq!(r.spill_discarded_rows, 258);
        assert_eq!(r.spill_checkpoint_rows, 0);
        assert_eq!(r.spill_skipped_probe_bytes, 0);
        if extra == 1 {
            assert_eq!(result.unwrap(), expected);
            assert_eq!(r.spill_replay_records, 880);
            assert_eq!(r.aborted_spill_bytes, 0);
        } else {
            assert!(result.unwrap_err().is::<OverBudgetStop>());
            assert_eq!(r.aborted_spill_bytes, 25552);
        }
        eprintln!(
            "checkpoint-quota {extra} {} {} {} {} {} {} {} {}",
            r.spill_checkpoint_invalidations,
            r.spill_discarded_rows,
            r.spill_skipped_probe_bytes,
            r.spill_replay_records,
            r.spill_replay_consumed_bytes,
            r.peak_reserved_bytes,
            r.unwound_bytes,
            r.aborted_spill_bytes
        );
        drop(other);
        recovered(&scratch, &budget);
    }
}

#[test]
fn no_partial_output_when_interrupted_before_or_after_the_seek() {
    let scratch = Scratch::new("checkpoint-cancel");
    let (left, right) = fixture("single", 440, 270, 259, "back");
    for after in [false, true] {
        let budget = setup(&scratch);
        let interrupt = Interrupt::new();
        let result = catch_unwind(AssertUnwindSafe(|| {
            invoke(&budget, "narrow", &left, &right, true, || {
                let r = budget.report().unwrap();
                let stop = if after {
                    r.spill_checkpoint_rows > 0
                } else {
                    r.spill_rewinds > 0
                };
                if stop {
                    interrupt.cancel();
                }
                interrupt.check();
            })
        }));
        assert!(result.unwrap_err().is::<Interrupted>());
        let r = budget.report().unwrap();
        assert_eq!(r.spill_rewinds, 1);
        assert_eq!(r.spill_discarded_rows, 0);
        assert_eq!(r.spill_checkpoint_rows, 258 * u64::from(after));
        assert_eq!(r.spill_skipped_probe_bytes, 439 * 8 * u64::from(after));
        assert_eq!(r.spill_replay_records, 440 * u64::from(after));
        assert_eq!(r.unwound_bytes, if after { 64048 } else { 38056 });
        assert_eq!(r.aborted_spill_bytes, 25552);
        eprintln!(
            "checkpoint-interrupt {after} {} {} {} {} {} {}",
            r.spill_checkpoint_rows,
            r.spill_skipped_probe_bytes,
            r.spill_replay_records,
            r.spill_replay_fetched_bytes,
            r.unwound_bytes,
            r.aborted_spill_bytes
        );
        recovered(&scratch, &budget);
    }
}

#[test]
fn transposed_partial_matches_keep_distinct_ordinal_pairs_and_prior_rows() {
    let scratch = Scratch::new("checkpoint-flip");
    let (mut right, left) = fixture("compressed", 256, 296, 219, "back");
    right.push([id(6), id(2), UNBOUND]);
    let expected = product(&left, &right);
    assert_eq!(expected.len(), 515);
    assert_ne!(expected[296], expected[369]);
    assert_ne!(expected[369], expected[442]);
    let budget = setup(&scratch);
    let rows = invoke(&budget, "narrow", &left, &right, true, || {});
    assert_eq!(rows, expected);
    let log = budget.report().unwrap();
    assert_eq!(log.spill_checkpoint_rows, 1);
    assert_eq!(log.spill_checkpoint_matches, 1);
    assert_eq!(log.spill_skipped_probe_records, 183);
    assert_eq!(log.spill_replay_records, 256 + 74);
    assert_eq!(log.packed_index_selections, 3);
    scratch.clean(&budget);
}

#[test]
fn keeping_a_prefix_does_not_enlarge_the_cartesian_bound() {
    // 40 prior outputs, 64 slots, 27 x 27 pairs. Recounting 24
    // surviving outputs would buy 126 slots instead of the original 70.
    let scratch = Scratch::new("checkpoint-clip");
    let (left, right) = fixture("single", 27, 40, 25, "back");
    let expected = product(&left, &right);
    for &mode in ARMS {
        let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
        eprintln!("checkpoint-clip {body}");
        assert!(ok && valid);
    }
    let budget = setup(&scratch);
    let rows = invoke(&budget, "narrow", &left, &right, true, || {});
    assert_eq!(rows, expected);
    let r = budget.report().unwrap();
    assert_eq!(r.spill_checkpoint_rows, 24);
    assert_eq!(r.spill_skipped_probe_records, 26);
    assert_eq!(r.spill_replacement_committed_bytes, 70 * 48);
    scratch.clean(&budget);
}

#[test]
fn checkpoint_ordinal_bytes_follow_the_actual_codec_and_not_the_retention_gate() {
    let scratch = Scratch::new("checkpoint-codec");
    let (left, right) = fixture("single", 440, 270, 259, "back");
    let expected = product(&left, &right);
    for codec in [0, 1, 2] {
        for gate in [false, true] {
            let base = scratch.budget(CAP).with_checkpoint_spill_growth(0, true);
            let base = if gate {
                base.with_packed_join_index()
            } else {
                base
            };
            let budget = match codec {
                1 => base.with_packed_spills(),
                2 => base.with_inline_packed_spills(),
                _ => base,
            };
            let rows = invoke(&budget, "narrow", &left, &right, true, || {});
            assert_eq!(rows, expected);
            let r = budget.report().unwrap();
            eprintln!(
                "checkpoint-codec {codec} {gate} {} {} {} {} {} {} {} {} {}",
                rows.len(),
                r.spill_rewinds,
                r.spill_checkpoint_rows,
                r.spill_skipped_probe_records,
                r.spill_skipped_probe_bytes,
                r.spill_trial_records,
                r.spill_replay_records,
                r.peak_reserved_bytes,
                r.spill_bytes
            );
            assert_eq!(r.spill_rewinds, 1);
            let lane = if codec == 0 { 32 } else { 8 };
            assert_eq!(
                r.spill_skipped_probe_bytes,
                r.spill_skipped_probe_records * lane
            );
            assert_eq!(r.spill_skipped_probe_records + r.spill_replay_records, 880);
            scratch.clean(&budget);
        }
    }
    let plain = MemoryBudget::new(CAP)
        .with_scratch_dir(&scratch.0)
        .with_streaming_join_scratch(false, false)
        .with_checkpoint_spill_growth(0, true);
    let rows = invoke(&plain, "narrow", &left, &right, true, || {});
    assert_eq!(rows, expected);
    assert_eq!(plain.used(), 0);
    assert_eq!(std::fs::read_dir(&scratch.0).unwrap().count(), 0);
    let priced = setup(&scratch).with_checkpoint_spill_growth(2, true);
    assert_eq!(
        invoke(&priced, "narrow", &left, &right, true, || {}),
        expected
    );
    assert_eq!(priced.report().unwrap().spill_trials, 0);
    scratch.clean(&priced);
}
