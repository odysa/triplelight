//! Deterministic partition ordering for both growth tests. The same
//! positions, file sizes and key assignments are possible under hashing.
use super::super::{Spill, charge, probe_pairs};
use super::{OverBudgetStop, Scratch, TermId, catch_unwind};
use crate::UNBOUND;

const CAP: u64 = 64089;
const LONG: TermId = TermId(0xf767666564636261);
type Triplet = [TermId; 3];

fn id(n: u64) -> TermId {
    TermId((1 << 60) | n)
}

fn attempt(
    scratch: &Scratch,
    first: &str,
    mode: &str,
    left: &[Triplet],
    right: &[Triplet],
    expected: &[Triplet],
) -> (bool, bool, String) {
    let (retain, staged, protect) = match mode {
        "flat" => (false, false, false),
        "packed" => (true, false, false),
        "guarded" => (true, false, true),
        "staged_flat" => (false, true, true),
        "staged_flat_open" => (false, true, false),
        "staged_packed" => (true, true, true),
        "staged_packed_open" => (true, true, false),
        _ => panic!("unknown layout"),
    };
    let mut budget = scratch
        .budget(CAP)
        .with_inline_packed_spills()
        .with_streaming_join_scratch(true, true);
    if retain {
        budget = budget.with_packed_join_index()
    }
    if staged {
        budget = budget.with_staged_spill_growth()
    }
    let result = catch_unwind(|| {
        let _metadata = charge(&budget, 40);
        let (a, b) = {
            let buffer = (CAP / 8) as usize;
            let _writer = charge(&budget, Spill::write_workspace(3, 2, buffer));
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
                Spill::write(&budget, 3, (2, buffer), records, || {}).unwrap()
            };
            (write(left), write(right))
        };
        probe_pairs(&budget, 3, &[0], &a, &b, protect, || {})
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
        "{mode} {status} {rows} {} {} {} {} {} {} {} {} {} {}",
        r.peak_reserved_bytes,
        r.spill_bytes,
        r.aborted_spill_bytes,
        r.refusals,
        r.refused_bytes,
        r.unwound_bytes,
        r.packed_index_selections,
        r.packed_index_fallbacks,
        r.packed_index_bytes,
        u8::from(valid)
    );
    scratch.clean(&budget);
    (status == "ok", valid, line)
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

fn probe(early: usize, late: usize) -> Vec<Triplet> {
    let mut rows = Vec::new();
    for (k, n, hits) in [(id(1), 513, early), (id(6), 412, late)] {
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
    assert_eq!(probe(257, 102)[..257], probe(358, 0)[..257]);
    let mut failures = Vec::new();
    for (early, late) in [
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
    ] {
        let left = probe(early, late);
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
