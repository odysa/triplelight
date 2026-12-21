//! Deliberate two-file order. Record every attempted join, including
//! failed optional reservations followed by successful answers.
use super::super::super::{CAP, LONG, Spill, charge, probe_pairs};
use super::{BOUNDARIES, DEMANDS, Scratch, Triplet, UNBOUND, attempt, exact, files, id, product};
use crate::{Interrupt, limits::Interrupted};
use std::panic::{AssertUnwindSafe, catch_unwind};

const CORE: &[&str] = &["fixed", "shrink", "contract"];
const FAULTS: &[&str] = &["fixed", "shrink", "contract", "deny_rows", "deny_tags"];

pub(super) fn multiplicity(
    profile: &str,
    count: usize,
    early: usize,
    late: usize,
) -> (Vec<Triplet>, Vec<Triplet>) {
    if profile == "exact" {
        let (left, right, _) = exact(early, late);
        return (left, right);
    }
    if !matches!(profile, "price" | "fan" | "via" | "small") {
        let (left, right, _) = files(profile == "shifted", count, early, late);
        return (left, right);
    }
    let mut left = Vec::new();
    let mut right = Vec::new();
    let (n, copies) = if profile == "price" {
        (300, 3)
    } else {
        (513, 1)
    };
    let fan = if profile == "small" { 4 } else { 3 };
    for (key, value, rows, fan, hits) in [
        (id(1), id(4), n, copies, early),
        (id(6), LONG, count, fan, late),
    ] {
        assert_eq!(hits % fan, 0);
        let probes = hits / fan;
        left.extend(std::iter::repeat_n([key, UNBOUND, id(3)], probes));
        left.extend(std::iter::repeat_n([key, id(2), UNBOUND], rows - probes));
        right.extend(std::iter::repeat_n([key, value, id(5)], rows - fan));
        right.extend(std::iter::repeat_n([key, value, id(3)], fan));
    }
    (left, right)
}

pub(super) fn controls(mut run: impl FnMut(&str, usize, usize, usize)) {
    for (early, late) in DEMANDS {
        run("wide", 412, early, late);
    }
    for (n, early, late) in BOUNDARIES {
        run("wide", n, early, late);
    }
    for late in [2, 16] {
        run("shifted", 256, 513, late);
    }
    for (early, late) in [(514, 0), (513, 23)] {
        run("exact", 185, early, late);
    }
    for (n, early, late) in [(469, 513, 0), (412, 258, 287), (412, 258, 288)] {
        run("edge", n, early, late);
    }
    for (early, late) in [
        (258, 435),
        (258, 438),
        (258, 441),
        (258, 444),
        (297, 402),
        (298, 402),
        (299, 399),
    ] {
        run("fan", 185, early, late);
    }
    for (early, late) in [
        (507, 120),
        (507, 168),
        (507, 171),
        (510, 120),
        (510, 123),
        (510, 162),
    ] {
        run("price", 64, early, late);
    }
}

#[test]
fn transactional_contraction_preserves_order_and_never_loses_a_completion() {
    let scratch = Scratch::new("contract");
    let mut failures = Vec::new();
    let mut trials = 0;
    let mut run = |profile: &str, n, early, late, modes: &[&str]| {
        let (left, right) = multiplicity(profile, n, early, late);
        let expected = product(&left, &right);
        assert_eq!(expected.len(), early + late);
        let mut baseline = false;
        for &mode in modes {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            trials += 1;
            let line = format!("{profile} {n} {early} {late} {body}");
            eprintln!("contract-check {line}");
            let correct = match mode {
                "fixed" => {
                    baseline = ok;
                    true
                }
                "contract" => !baseline || ok,
                "shrink" => true,
                _ => ok == baseline,
            };
            if !valid || !correct {
                failures.push(line);
            }
        }
    };
    controls(|profile, n, early, late| {
        let modes = if matches!(profile, "wide" | "shifted") {
            CORE
        } else {
            FAULTS
        };
        run(profile, n, early, late, modes);
    });
    assert_eq!(trials, 210);
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn cancellation_inside_the_transfer_drops_the_entire_join_and_its_runs() {
    let scratch = Scratch::new("contract-cancel");
    let budget = scratch
        .budget(CAP)
        .with_inline_packed_spills()
        .with_packed_join_index()
        .with_contracting_spill_growth();
    let interrupt = Interrupt::new();
    let (left, right, _) = exact(513, 23);
    let result = catch_unwind(AssertUnwindSafe(|| {
        let _metadata = charge(&budget, 40);
        let (l, r) = {
            let buffer = (CAP / 8) as usize;
            let _writer = charge(&budget, Spill::write_workspace(&budget, 3, 2, buffer));
            let write = |rows: &[Triplet]| {
                let records = rows
                    .iter()
                    .enumerate()
                    .map(|(i, row)| (usize::from(i >= 513), i as u64, row.as_slice()));
                Spill::write_join(&budget, 3, (2, buffer), records, || {}).unwrap()
            };
            (write(&left), write(&right))
        };
        probe_pairs(&budget, 3, &[0], &l, &r, true, || {
            if budget.report().unwrap().spill_replacement_requested_bytes > 0 {
                interrupt.cancel();
            }
            interrupt.check();
        })
    }));
    assert!(result.unwrap_err().is::<Interrupted>());
    let report = budget.report().unwrap();
    assert_eq!(report.spill_replacement_requested_bytes, 513 * 48);
    assert_eq!(report.spill_replacement_committed_bytes, 0);
    assert_eq!(report.spill_replacement_failed_bytes, 0);
    assert_eq!(report.spill_replacement_denied_bytes, 0);
    assert_eq!(report.unwound_bytes, 40 + 514 * 72 + 513 * 48);
    assert_eq!(report.aborted_spill_bytes, 15352);
    assert_eq!(report.spill_bytes, 15352);
    scratch.clean(&budget);
    super::super::super::super::recover(&budget);
    scratch.clean(&budget);
}
