//! A failed trial must leave an untouched prefix and no live table.
//! Every attempted result is checked against a separate nested product.
use super::super::super::{CAP, invoke};
use super::{
    Scratch, Triplet, UNBOUND, attempt,
    contraction::{controls, multiplicity},
    id, product,
    repacking::fresh,
};
use crate::{Interrupt, MemoryBudget, StorageFailure, limits::Interrupted};
use std::{
    cell::Cell,
    fs,
    panic::{AssertUnwindSafe, catch_unwind},
};

const CORE: &[&str] = &["dispatch", "tentative", "price1", "price4"];
const FAULTS: &[&str] = &[
    "trial_fail_rows_first",
    "trial_fail_tags_first",
    "trial_fail_rows_second",
    "trial_fail_tags_second",
];

pub(super) fn cases(mut run: impl FnMut(&str, usize, usize, usize, &str)) {
    controls(|profile, n, early, late| run(profile, n, early, late, "front"));
    fresh(|profile, n, early, late| run(profile, n, early, late, "front"));
    for (profile, n, early, late, front) in [
        ("via", 185, 399, 114, true),
        ("via", 185, 399, 117, true),
        ("via", 185, 399, 300, false),
        ("via", 185, 399, 303, false),
        ("risk", 256, 513, 15, false),
        ("risk", 256, 513, 16, false),
        ("risk", 256, 513, 36, false),
        ("risk", 256, 513, 37, false),
        ("shifted", 256, 513, 0, true),
        ("shifted", 256, 513, 1, true),
        ("shifted", 256, 513, 2, false),
        ("shifted", 256, 513, 16, false),
    ] {
        if front {
            run(profile, n, early, late, "front");
        }
        if late != 0 {
            run(profile, n, early, late, "back");
        }
    }
}

#[test]
fn a_fixed_prefix_can_skip_the_entire_replacement_or_repeat_both_files() {
    let scratch = Scratch::new("paired-replay");
    let mut failures = Vec::new();
    let mut attempts = 0;
    let run = |profile: &str, n, early, late, order: &str| {
        let (mut left, right) = multiplicity(profile, n, early, late);
        if order == "back" {
            left[513..].reverse();
        }
        let expected = product(&left, &right);
        assert_eq!(expected.len(), early + late);
        let faults = profile == "via"
            && ((order == "front" && late != 114) || (order == "back" && late == 117));
        let mut ordinary = None;
        for &mode in CORE.iter().chain(if faults { FAULTS } else { &[] }) {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{profile} {n} {early} {late} {order} {body}");
            eprintln!("trial-check {line}");
            let same = mode.starts_with("trial_fail") || ok == *ordinary.get_or_insert(ok);
            if !valid || !same {
                failures.push(line);
            }
            attempts += 1;
        }
    };
    cases(run);
    assert_eq!(attempts, 424);
    assert!(failures.is_empty(), "{failures:?}");
}

// Post-registration minimax check. The inputs agree through the
// penultimate probe. A single compatible mapping has fanout 36.
#[test]
fn the_last_probe_alone_can_force_the_full_replay_price() {
    let scratch = Scratch::new("replay-regret");
    let (mut low, mut right) = multiplicity("risk", 256, 513, 0);
    let end = right.len();
    for row in &mut right[end - 36..] {
        row[2] = id(3);
    }
    for tail in [0, 36] {
        if tail == 36 {
            *low.last_mut().unwrap() = [id(6), UNBOUND, id(3)];
        }
        let expected = product(&low, &right);
        assert_eq!(expected.len(), 513 + tail);
        for &mode in CORE {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &low, &right, &expected);
            eprintln!("trial-last {tail} {body}");
            assert!(ok && valid);
        }
    }
}

fn setup(scratch: &Scratch) -> MemoryBudget {
    scratch
        .budget(CAP)
        .with_inline_packed_spills()
        .with_packed_join_index()
        .with_tentative_spill_growth(0)
}

fn last_record() -> (Vec<Triplet>, Vec<Triplet>) {
    let (mut left, right) = multiplicity("via", 185, 399, 117);
    left[513..].reverse();
    (left, right)
}

fn clean(scratch: &Scratch, budget: &MemoryBudget) {
    scratch.clean(budget);
    super::super::super::super::recover(budget);
    scratch.clean(budget);
}

#[test]
fn cancellation_is_atomic_during_each_pass_and_at_the_rewind() {
    let scratch = Scratch::new("replay-cancel");
    let (left, right) = last_record();
    for (part, held) in [
        ("first", 40 + 72 * 514 + 9448 + 4224),
        ("rewound", 40 + 72 * 514),
        ("replacement", 40 + 53400),
        ("second", 40 + 72 * 699 + 9448 + 4224),
        ("after", 40 + 72 * 699),
    ] {
        let budget = setup(&scratch);
        let interruption = Interrupt::new();
        let result = catch_unwind(AssertUnwindSafe(|| {
            invoke(&budget, "narrow", &left, &right, true, || {
                let log = budget.report().unwrap();
                let stop = match part {
                    "first" => log.spill_trial_records == 185,
                    "rewound" => log.spill_rewinds > 0,
                    "replacement" => log.spill_replacement_requested_bytes > 0,
                    "second" => log.spill_replay_records == 185,
                    "after" => log.spill_replay_records == 370,
                    _ => unreachable!(),
                };
                if stop {
                    interruption.cancel();
                }
                interruption.check();
            })
        }));
        assert!(result.unwrap_err().is::<Interrupted>());
        let log = budget.report().unwrap();
        eprintln!(
            "trial-interrupt {part} {} {} {} {} {} {} {} {} {} {} {} {} {}",
            log.unwound_bytes,
            log.spill_bytes,
            log.aborted_spill_bytes,
            log.spill_trials,
            log.spill_rewinds,
            log.spill_discarded_rows,
            log.spill_trial_records,
            log.spill_trial_consumed_bytes,
            log.spill_replay_records,
            log.spill_replay_consumed_bytes,
            log.spill_replacement_requested_bytes,
            log.spill_replacement_committed_bytes,
            log.peak_reserved_bytes
        );
        assert_eq!(log.unwound_bytes, held);
        assert_eq!(log.spill_bytes, 15352);
        assert_eq!(log.aborted_spill_bytes, 15352);
        assert_eq!(log.spill_trials, 1);
        assert_eq!(log.spill_rewinds, u64::from(part != "first"));
        assert_eq!(log.spill_discarded_rows, 115 * log.spill_rewinds);
        if part == "rewound" {
            assert_eq!(log.spill_replacement_requested_bytes, 0);
            assert_eq!(log.spill_replay_fetched_bytes, 0);
        }
        clean(&scratch, &budget);
    }
}

#[test]
fn flipped_probes_and_each_scratch_combination_repeat_the_correct_input() {
    let scratch = Scratch::new("replay-flip");
    let (mut right, left) = last_record();
    right.push([id(6), id(2), UNBOUND]);
    let expected = product(&left, &right);
    assert_eq!(expected.len(), 516);
    for reader in [false, true] {
        for merge in [false, true] {
            let budget = setup(&scratch).with_streaming_join_scratch(reader, merge);
            let rows = invoke(&budget, "narrow", &left, &right, true, || {});
            assert_eq!(rows, expected);
            let log = budget.report().unwrap();
            assert_eq!(log.spill_rewinds, 1);
            assert_eq!(log.spill_trial_records, 370);
            assert_eq!(log.spill_replay_records, 371);
            scratch.clean(&budget);
        }
    }
}

#[test]
fn unavailable_or_changed_data_never_publishes_partial_answers() {
    let scratch = Scratch::new("replay-damage");
    let (left, right) = last_record();
    for kind in ["short", "time", "late_time"] {
        let budget = setup(&scratch);
        let changed = Cell::new(false);
        let result = catch_unwind(AssertUnwindSafe(|| {
            invoke(&budget, "narrow", &left, &right, true, || {
                let log = budget.report().unwrap();
                let ready = if kind == "late_time" {
                    log.spill_replay_records == 185
                } else {
                    log.spill_rewinds == 1
                };
                if ready && !changed.replace(true) {
                    for directory in fs::read_dir(&scratch.0).unwrap() {
                        let path = directory.unwrap().path().join("file-1");
                        let file = fs::OpenOptions::new().write(true).open(path).unwrap();
                        if kind == "short" {
                            file.set_len(0).unwrap();
                        } else {
                            file.set_modified(std::time::UNIX_EPOCH).unwrap();
                        }
                    }
                }
            })
        }));
        assert!(changed.get());
        assert!(result.unwrap_err().is::<StorageFailure>());
        let log = budget.report().unwrap();
        assert_eq!(log.aborted_spill_bytes, 15352);
        assert_eq!(log.spill_rewinds, 1);
        assert_eq!(
            log.spill_replay_records,
            if kind == "late_time" { 370 } else { 0 }
        );
        clean(&scratch, &budget);
    }
}

#[cfg(unix)]
#[test]
fn replacing_the_path_after_rollback_does_not_redirect_the_replay() {
    let scratch = Scratch::new("replay-path");
    let (left, right) = last_record();
    let expected = product(&left, &right);
    let budget = setup(&scratch);
    let replaced = Cell::new(false);
    let rows = invoke(&budget, "narrow", &left, &right, true, || {
        if budget.report().unwrap().spill_rewinds == 1 && !replaced.replace(true) {
            for directory in fs::read_dir(&scratch.0).unwrap() {
                let path = directory.unwrap().path().join("file-1");
                fs::rename(&path, path.with_extension("moved")).unwrap();
                fs::write(path, b"changed").unwrap();
            }
        }
    });
    assert!(replaced.get());
    assert_eq!(rows, expected);
    assert_eq!(budget.report().unwrap().spill_replay_consumed_bytes, 7400);
    scratch.clean(&budget);
}
