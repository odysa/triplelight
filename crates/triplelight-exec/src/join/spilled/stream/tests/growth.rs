//! Deterministic partition ordering for both growth tests. The same
//! positions, file sizes and key assignments are possible under hashing.
use super::super::{Spill, charge, probe_pairs};
use super::{OverBudgetStop, Scratch, TermId, catch_unwind};
use crate::{UNBOUND, limits::SpillGrowth};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
mod certified;

const CAP: u64 = 64089;
const LONG: TermId = TermId(0xf767666564636261);
type Triplet = [TermId; 3];

fn id(n: u64) -> TermId {
    TermId((1 << 60) | n)
}

fn invoke(
    budget: &crate::MemoryBudget,
    first: &str,
    left: &[Triplet],
    right: &[Triplet],
    protect: bool,
    check: impl Fn(),
) -> Vec<crate::Row> {
    let _metadata = charge(budget, 40);
    let (a, b) = {
        let buffer = (CAP / 8) as usize;
        let _writer = charge(budget, Spill::write_workspace(budget, 3, 2, buffer));
        let write = |rows: &[Triplet]| {
            let records = rows.iter().enumerate().map(|(i, row)| {
                let second = match first {
                    "narrow" => row[0] == id(6),
                    "wide" => row[0] == id(1),
                    "together" => false,
                    _ => panic!("unknown partition order"),
                };
                (usize::from(second), i as u64, row.as_slice())
            });
            Spill::write_join(budget, 3, (2, buffer), records, || {}).unwrap()
        };
        (write(left), write(right))
    };
    probe_pairs(budget, 3, &[0], &a, &b, protect, check)
}

fn attempt(
    scratch: &Scratch,
    first: &str,
    mode: &str,
    left: &[Triplet],
    right: &[Triplet],
    expected: &[Triplet],
) -> (bool, bool, String) {
    let flat = || {
        scratch
            .budget(CAP)
            .with_inline_packed_spills()
            .with_streaming_join_scratch(true, true)
    };
    let packed = || flat().with_packed_join_index();
    let (budget, protect) = match mode {
        "flat" => (flat(), false),
        "packed" => (packed(), false),
        "guarded" => (packed(), true),
        "staged_flat" => (flat().with_staged_spill_growth(), true),
        "staged_flat_open" => (flat().with_staged_spill_growth(), false),
        "staged_packed" => (packed().with_staged_spill_growth(), true),
        "staged_packed_open" => (packed().with_staged_spill_growth(), false),
        "terminal" => (packed().with_certified_spill_growth(false), true),
        "bits" | "fixed" => (packed().with_spill_length_growth(false), true),
        "contract" | "prior" => (packed().with_contracting_spill_growth(), true),
        "single" | "single_credit" | "double" | "double_credit" => (
            packed()
                .with_repacking_spill_growth(mode.starts_with("double"), mode.ends_with("_credit")),
            true,
        ),
        "fail_rows_first" | "fail_tags_first" | "fail_rows_second" | "fail_tags_second" => (
            packed().test_spill_growth(SpillGrowth::RepackFault {
                step: usize::from(mode.ends_with("_second")),
                tags: mode.starts_with("fail_tags"),
                trial: false,
                checkpoint: false,
            }),
            true,
        ),
        "unguarded" | "unguarded_fail" => (
            packed().test_spill_growth(SpillGrowth::Unguarded {
                fail: mode == "unguarded_fail",
            }),
            true,
        ),
        "dispatch" => (packed().with_repacking_spill_growth(true, true), true),
        "tentative" | "restart" => (packed().with_tentative_spill_growth(0), true),
        "seek" | "hold" => (
            packed().with_checkpoint_spill_growth(0, mode == "hold"),
            true,
        ),
        "hold_fail_rows_first"
        | "hold_fail_tags_first"
        | "hold_fail_rows_second"
        | "hold_fail_tags_second" => (
            packed().test_spill_growth(SpillGrowth::RepackFault {
                step: usize::from(mode.ends_with("_second")),
                tags: mode.starts_with("hold_fail_tags"),
                trial: true,
                checkpoint: true,
            }),
            true,
        ),
        name if name.starts_with("value") => (
            packed().with_observed_checkpoint_spill_growth(0, u16::MAX, name[5..].parse().unwrap()),
            true,
        ),
        "bounded1" => (
            packed().with_observed_checkpoint_spill_growth(0, 672, 1),
            true,
        ),
        "all1" | "all128" => (
            packed().test_spill_growth(SpillGrowth::EveryPrice {
                value: mode[3..].parse().unwrap(),
            }),
            true,
        ),
        name if name.starts_with("pay65535_fail_") || name.starts_with("weak") => (
            packed().test_spill_growth(SpillGrowth::PriceFault {
                weak: name.starts_with("weak"),
                step: name
                    .contains("_fail_")
                    .then_some(usize::from(name.ends_with("_second"))),
                tags: name.contains("_tags_"),
            }),
            true,
        ),
        name if name.starts_with("pay") => (
            packed().with_priced_checkpoint_spill_growth(0, name[3..].parse().unwrap()),
            true,
        ),
        "price1" => (packed().with_tentative_spill_growth(1), true),
        "price4" => (packed().with_tentative_spill_growth(4), true),
        "trial_fail_rows_first"
        | "trial_fail_tags_first"
        | "trial_fail_rows_second"
        | "trial_fail_tags_second" => (
            packed().test_spill_growth(SpillGrowth::RepackFault {
                step: usize::from(mode.ends_with("_second")),
                tags: mode.starts_with("trial_fail_tags"),
                trial: true,
                checkpoint: false,
            }),
            true,
        ),
        "uncapped" => (packed().test_spill_growth(SpillGrowth::Uncapped), true),
        "shrink" => (packed().test_spill_growth(SpillGrowth::Shrink), true),
        "deny_rows" => (packed().test_spill_growth(SpillGrowth::DenyRows), true),
        "deny_tags" => (packed().test_spill_growth(SpillGrowth::DenyTags), true),
        "dense" => (packed().with_spill_length_growth(true), true),
        "smaller" => (packed().test_spill_growth(SpillGrowth::Smaller), true),
        "certified" => (packed().with_certified_spill_growth(true), true),
        "eager" => (packed().test_spill_growth(SpillGrowth::Eager), true),
        "fits" => (packed().test_spill_growth(SpillGrowth::FitsOnly), true),
        "covers" => (packed().test_spill_growth(SpillGrowth::CoverageOnly), true),
        "ring" => (packed().test_spill_growth(SpillGrowth::RingOnly), true),
        "strict" => (packed().test_spill_growth(SpillGrowth::NoGrowth), true),
        _ => panic!("unknown layout"),
    };
    let repack = mode == "prior" || budget.spill_growth().repack().is_some();
    let first_request = AtomicU64::new(0);
    let result = catch_unwind(|| {
        invoke(&budget, first, left, right, protect, || {
            // Each transfer polls before moving its first element.
            // The first cumulative request thus identifies the first
            // candidate independently of the final outcome.
            if repack && first_request.load(Relaxed) == 0 {
                first_request.store(
                    budget.report().unwrap().spill_replacement_requested_bytes,
                    Relaxed,
                );
            }
        })
    });
    let (status, rows, valid) = match result {
        Ok(rows) => (
            "ok",
            rows.len(),
            rows.iter()
                .map(Vec::as_slice)
                .eq(expected.iter().map(|r| r.as_slice())),
        ),
        Err(stop) if stop.is::<OverBudgetStop>() => ("limit", 0, true),
        Err(stop) => std::panic::resume_unwind(stop),
    };
    let r = budget.report().unwrap();
    let line = format!(
        "{mode} {status} {rows} {} {} {} {} {} {} {} {} {}",
        r.peak_reserved_bytes,
        r.spill_bytes,
        r.aborted_spill_bytes,
        r.refusals,
        r.refused_bytes,
        r.unwound_bytes,
        r.packed_index_selections,
        r.packed_index_fallbacks,
        r.packed_index_bytes,
    );
    let transaction = mode == "fixed" || budget.spill_growth().replaces_headers();
    let line = if transaction {
        format!(
            "{line} {} {} {} {}",
            r.spill_replacement_requested_bytes,
            r.spill_replacement_committed_bytes,
            r.spill_replacement_denied_bytes,
            r.spill_replacement_failed_bytes,
        )
    } else {
        line
    };
    let line = if repack {
        let first = first_request.load(Relaxed);
        let first = if first == 0 {
            r.spill_replacement_requested_bytes
        } else {
            first
        };
        format!("{line} {} {first}", r.admitted_bytes)
    } else {
        line
    };
    let line = if mode == "dispatch" || budget.spill_growth().trial_weight().is_some() {
        format!(
            "{line} {} {} {} {} {} {} {} {} {}",
            r.spill_trials,
            r.spill_rewinds,
            r.spill_discarded_rows,
            r.spill_trial_records,
            r.spill_trial_consumed_bytes,
            r.spill_trial_fetched_bytes,
            r.spill_replay_records,
            r.spill_replay_consumed_bytes,
            r.spill_replay_fetched_bytes,
        )
    } else {
        line
    };
    let line = if mode == "restart" || budget.spill_growth().checkpoint().is_some() {
        assert_eq!(r.spill_checkpoint_invalidations, 0);
        format!(
            "{line} {} {} {} {}",
            r.spill_checkpoint_rows,
            r.spill_skipped_probe_records,
            r.spill_skipped_probe_bytes,
            r.spill_checkpoint_matches
        )
    } else {
        line
    };
    let line = if budget.spill_growth().observation().is_some() {
        format!(
            "{line} {} {} {} {}",
            r.spill_price_positions,
            r.spill_price_evaluations,
            r.spill_price_selections,
            r.spill_price_certificates
        )
    } else {
        line
    };
    scratch.clean(&budget);
    if status == "limit"
        && (transaction
            || matches!(
                mode,
                "certified" | "terminal" | "bits" | "dense" | "smaller"
            ))
    {
        super::recover(&budget);
        scratch.clean(&budget);
    }
    (status == "ok", valid, format!("{line} {}", u8::from(valid)))
}

#[test]
fn deterministic_partition_order_and_growth_boundaries() {
    let scratch = Scratch::new("output-handoff");
    let mut failures = Vec::new();
    for first in ["narrow", "wide", "together"] {
        for hits in [255, 256, 257, 258, 357, 358, 359] {
            let mut left = vec![[id(1), id(2), UNBOUND]; 512];
            left.push([id(1), UNBOUND, id(3)]);
            let mut right = vec![[id(1), id(4), id(5)]; 513 - hits];
            let expected: Vec<_> = (0..hits)
                .map(|i| [id(1), id(4 + i as u64 % 2), id(3)])
                .collect();
            right.extend_from_slice(&expected);
            left.extend([[id(6), id(2), id(3)]; 666]);
            right.extend([[id(6), LONG, id(5)]; 666]);
            for mode in ["flat", "packed", "guarded"] {
                let (ok, valid, body) = attempt(&scratch, first, mode, &left, &right, &expected);
                let line = format!("{first} {hits} {body}");
                eprintln!("growth-check {line}");
                let maximum = match (first, mode) {
                    ("together", _) => 0,
                    ("narrow", "packed") => 256,
                    ("wide", "packed" | "guarded") => 358,
                    _ => 257,
                };
                if !valid || ok != (hits <= maximum) {
                    failures.push(line);
                }
            }
        }
    }
    assert!(failures.is_empty(), "{failures:?}");
}

const DEMANDS: [(usize, usize); 20] = [
    (257, 102),
    (358, 0),
    (420, 0),
    (256, 103),
    (357, 0),
    (359, 0),
    (384, 0),
    (385, 0),
    (513, 0),
    (513, 1),
    (513, 2),
    (257, 116),
    (257, 117),
    (257, 101),
    (258, 102),
    (257, 257),
    (257, 258),
    (257, 0),
    (257, 290),
    (258, 0),
];

fn probe(early: usize, late: usize, count: usize) -> Vec<Triplet> {
    let mut rows = Vec::new();
    for (k, n, hits) in [(id(1), 513, early), (id(6), count, late)] {
        rows.extend(std::iter::repeat_n([k, UNBOUND, id(3)], hits));
        rows.extend(std::iter::repeat_n([k, id(2), UNBOUND], n - hits));
    }
    rows
}

#[test]
fn identical_build_files_and_probe_prefixes_have_incompatible_suffixes() {
    let scratch = Scratch::new("matched-suffix");
    let mut right = vec![[id(1), id(4), id(5)]; 512];
    right.push([id(1), id(4), id(3)]);
    right.extend([[id(6), LONG, id(5)]; 411]);
    right.push([id(6), LONG, id(3)]);
    assert_eq!(probe(257, 102, 412)[..257], probe(358, 0, 412)[..257]);
    let mut failures = Vec::new();
    for (early, late) in DEMANDS {
        let left = probe(early, late, 412);
        let mut expected = vec![[id(1), id(4), id(3)]; early];
        expected.extend(std::iter::repeat_n([id(6), LONG, id(3)], late));
        for (mode, first_capacity, final_capacity) in [
            ("flat", 257, 373),
            ("packed", 358, 358),
            ("guarded", 357, if early == 257 { 373 } else { 357 }),
            ("staged_flat", 384, if early == 257 { 514 } else { 433 }),
            ("staged_flat_open", 385, 432),
            ("staged_packed", 514, 514),
            ("staged_packed_open", 512, 512),
        ] {
            let (ok, valid, body) = attempt(&scratch, "narrow", mode, &left, &right, &expected);
            let line = format!("{early} {late} {body}");
            eprintln!("stage-check {line}");
            // The 256-hit branch reaches file two before the disputed
            // growth. At 257+ the two analytic thresholds apply.
            let fits = early == 256 || (early <= first_capacity && early + late <= final_capacity);
            if !valid || ok != fits {
                failures.push(line);
            }
        }
    }
    assert!(failures.is_empty(), "{failures:?}");
}
