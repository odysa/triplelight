//! Deterministic routing for the two-file growth counterexample. The
//! same records, positions and ordering are possible under random routing.
use super::super::{Spill, charge, probe_pairs};
use super::{OverBudgetStop, Scratch, TermId, catch_unwind};
use crate::UNBOUND;

const CAP: u64 = 64089;
const LONG: TermId = TermId(0xf767666564636261);

fn id(n: u64) -> TermId {
    TermId((1 << 60) | n)
}

fn files(hits: usize) -> (Vec<[TermId; 3]>, Vec<[TermId; 3]>) {
    let k = id(1);
    let mut left = vec![[k, id(2), UNBOUND]; 512];
    left.push([k, UNBOUND, id(3)]);
    let mut right = vec![[k, id(4), id(5)]; 513 - hits];
    for i in 0..hits {
        right.push([k, id(4 + i as u64 % 2), id(3)]);
    }
    left.extend([[id(6), id(2), id(3)]; 666]);
    right.extend([[id(6), LONG, id(5)]; 666]);
    (left, right)
}

#[test]
fn deterministic_partition_order_and_growth_boundaries() {
    let scratch = Scratch::new("output-handoff");
    let mut failures = Vec::new();
    for first in ["narrow", "wide", "together"] {
        for hits in [255, 256, 257, 258, 357, 358, 359] {
            let (left, right) = files(hits);
            for mode in ["flat", "packed", "guarded"] {
                let budget = scratch
                    .budget(CAP)
                    .with_inline_packed_spills()
                    .with_streaming_join_scratch(true, true);
                let budget = if mode == "flat" {
                    budget
                } else {
                    budget.with_packed_join_index()
                };
                let result = catch_unwind(|| {
                    let _metadata = charge(&budget, 40);
                    let (a, b) = {
                        let buffer = (CAP / 8) as usize;
                        let _writer = charge(&budget, Spill::write_workspace(3, 2, buffer));
                        let write = |rows: &[[TermId; 3]]| {
                            let records = rows.iter().enumerate().map(|(i, row)| {
                                let second = match first {
                                    "narrow" => row[0] == id(6),
                                    "wide" => row[0] == id(1),
                                    _ => false,
                                };
                                (usize::from(second), i as u64, row.as_slice())
                            });
                            Spill::write(&budget, 3, (2, buffer), records, || {}).unwrap()
                        };
                        (write(&left), write(&right))
                    };
                    probe_pairs(&budget, 3, &[0], &a, &b, mode == "guarded", || {})
                });
                let (status, rows, valid) = match result {
                    Ok(rows) => {
                        let exact = rows.len() == hits
                            && rows.iter().enumerate().all(|(i, row)| {
                                row.as_slice() == [id(1), id(4 + i as u64 % 2), id(3)]
                            });
                        ("ok", rows.len(), exact)
                    }
                    Err(stop) if stop.is::<OverBudgetStop>() => ("limit", 0, true),
                    Err(stop) => std::panic::resume_unwind(stop),
                };
                let r = budget.report().unwrap();
                let line = format!(
                    "{first} {hits} {mode} {status} {rows} {} {} {} {} {} {} {} {} {} {}",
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
                eprintln!("growth-check {line}");
                let maximum = match (first, mode) {
                    ("together", _) => 0,
                    ("narrow", "packed") => 256,
                    ("wide", "packed" | "guarded") => 358,
                    _ => 257,
                };
                if !valid || (status == "ok") != (hits <= maximum) {
                    failures.push(line)
                }
                scratch.clean(&budget);
            }
        }
    }
    assert!(failures.is_empty(), "{failures:?}");
}
