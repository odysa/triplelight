mod growth;
use super::{Index, join};
use crate::limits::{Interrupted, OverBudgetStop};
use crate::model::TermId;
use crate::{Interrupt, MemoryBudget, QueryErrorKind, Row, StorageFailure, UNBOUND};
use std::{
    cell::Cell,
    fs,
    panic::{AssertUnwindSafe, catch_unwind},
    path::PathBuf,
};

struct Scratch(PathBuf);

impl Scratch {
    fn new(label: &str) -> Self {
        let dir = std::env::temp_dir().join(format!("tl-probe-{}-{label}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        Self(dir)
    }

    fn budget(&self, limit: u64) -> MemoryBudget {
        MemoryBudget::new(limit)
            .with_scratch_dir(&self.0)
            .with_streaming_join_spill()
            .with_accounting()
    }

    fn clean(&self, budget: &MemoryBudget) {
        let report = budget.report().unwrap();
        assert_eq!(report.reserved_bytes, 0);
        assert_eq!(report.live_spill_bytes, 0);
        assert_eq!(report.cleanup_failures, 0);
        assert!(report.peak_reserved_bytes <= budget.limit());
        assert!(!report.saturated);
        assert_eq!(fs::read_dir(&self.0).unwrap().count(), 0);
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn product(left: &[Row], right: &[Row]) -> Vec<Row> {
    let mut result = Vec::new();
    for a in left {
        for b in right {
            let mut row = a.clone();
            if row.iter_mut().zip(b).all(|(x, &y)| {
                if *x == UNBOUND {
                    *x = y
                }
                y == UNBOUND || *x == y
            }) {
                result.push(row);
            }
        }
    }
    result
}

fn pair(k: u64, value: u64) -> Row {
    vec![TermId(k), TermId(value)]
}

fn recover(budget: &MemoryBudget) {
    let rows = join(budget, 2, &[0], vec![pair(1, 0)], vec![pair(1, 2)], || {});
    assert_eq!(rows, vec![pair(1, 2)]);
}

#[test]
fn two_keys_partial_mappings_and_duplicates_keep_their_input_order() {
    let scratch = Scratch::new("order");
    let budget = scratch.budget(4 << 20);
    let rows = |n| {
        (0..n)
            .map(|i| {
                vec![
                    TermId(1 + i % 7),
                    TermId(i % 4),
                    TermId(1 + i % 5),
                    TermId(i % 11),
                ]
            })
            .collect::<Vec<_>>()
    };
    for (a, b) in [(310, 113), (97, 500), (144, 144)] {
        let left = rows(a);
        let mut right = rows(b);
        right.extend_from_within(..20);
        let expected = product(&left, &right);
        assert!(expected.len() > 100);
        let answer = join(&budget, 4, &[0, 2], left, right, || {});
        assert_eq!(answer, expected);
        scratch.clean(&budget);
    }
}

#[test]
fn either_skewed_side_can_stream_without_both_partitions_resident() {
    let scratch = Scratch::new("skew");
    let mut many = vec![pair(1, 2); 20_000];
    many.push(pair(1, 0));
    let few = vec![pair(1, 4), pair(1, 3), pair(1, 4)];
    let mut peaks = Vec::new();
    for (left, right) in [(many.clone(), few.clone()), (few, many)] {
        let budget = scratch.budget(840_000);
        let expected = product(&left, &right);
        let answer = join(&budget, 2, &[0], left, right, || {});
        assert_eq!(answer, expected);
        assert_eq!(answer.len(), 3);
        let report = budget.report().unwrap();
        assert_eq!(report.spill_bytes, 20_004 * 24);
        assert_eq!(report.aborted_spill_bytes, 0);
        assert_eq!(report.refusals, 0);
        assert!(report.peak_reserved_bytes < 220_000);
        peaks.push(report.peak_reserved_bytes);
        scratch.clean(&budget);
    }
    assert_eq!(peaks[0], peaks[1]);
}

#[test]
fn cancellation_during_the_first_long_chain_unwinds_both_runs() {
    let scratch = Scratch::new("stop");
    let budget = scratch.budget(4 << 20);
    let interrupt = Interrupt::new();
    let polls = Cell::new(0);
    let result = catch_unwind(AssertUnwindSafe(|| {
        let left = vec![pair(1, 2); 8193];
        let right = vec![pair(1, 3); 8193];
        join(&budget, 2, &[0], left, right, || {
            // The build index is larger than a single set of writer
            // buffers. Three checks during build and one entering probe,
            // then two checks in the first bucket, despite zero matches.
            if budget.used() > 300_000 {
                polls.set(polls.get() + 1);
                if polls.get() == 6 {
                    interrupt.cancel()
                }
            }
            interrupt.check();
        })
    }));
    let stop = result.unwrap_err().downcast::<Interrupted>().unwrap();
    assert!(matches!(stop.0, QueryErrorKind::Cancelled));
    let report = budget.report().unwrap();
    assert_eq!(polls.get(), 6);
    assert_eq!(report.spill_bytes, 2 * 8193 * 24);
    assert_eq!(report.aborted_spill_bytes, report.spill_bytes);
    assert!(report.unwound_bytes > 300_000);
    scratch.clean(&budget);
    recover(&budget);
    scratch.clean(&budget);
}

#[test]
fn a_large_output_is_refused_before_growth_and_the_worker_is_reusable() {
    let scratch = Scratch::new("out");
    let budget = scratch.budget(128 << 10);
    let result = catch_unwind(|| {
        join(
            &budget,
            2,
            &[0],
            vec![pair(1, 0); 100],
            vec![pair(1, 2); 100],
            || {},
        )
    });
    assert!(result.unwrap_err().is::<OverBudgetStop>());
    let report = budget.report().unwrap();
    assert_eq!(report.refusals, 1);
    assert!(report.refused_bytes > 0);
    assert_eq!(report.aborted_spill_bytes, 200 * 24);
    scratch.clean(&budget);
    recover(&budget);
    scratch.clean(&budget);
}

#[test]
fn a_short_run_aborts_with_a_storage_error_even_after_a_complete_write() {
    let scratch = Scratch::new("short");
    let budget = scratch.budget(1 << 20);
    let broken = Cell::new(false);
    let result = catch_unwind(AssertUnwindSafe(|| {
        join(
            &budget,
            2,
            &[0],
            vec![pair(1, 0); 17],
            vec![pair(1, 3); 19],
            || {
                if !broken.get() && budget.report().unwrap().spill_bytes == 36 * 24 {
                    for entry in fs::read_dir(&scratch.0).unwrap() {
                        for file in fs::read_dir(entry.unwrap().path()).unwrap() {
                            let path = file.unwrap().path();
                            if fs::metadata(&path).unwrap().len() > 0 {
                                fs::write(path, []).unwrap();
                                broken.set(true);
                            }
                        }
                    }
                }
            },
        )
    }));
    assert!(result.unwrap_err().is::<StorageFailure>());
    assert!(broken.get());
    assert_eq!(budget.report().unwrap().aborted_spill_bytes, 36 * 24);
    scratch.clean(&budget);
    recover(&budget);
    scratch.clean(&budget);
}

#[test]
fn impossible_capacity_cannot_wrap_even_under_a_maximum_budget() {
    for (rows, width) in [(u64::MAX, 1), (2, usize::MAX), (1, usize::MAX / 4)] {
        let budget = MemoryBudget::new(u64::MAX).with_accounting();
        let result = catch_unwind(|| {
            let _index = Index::new(&budget, &[0], rows, width);
        });
        assert!(result.unwrap_err().is::<OverBudgetStop>());
        let report = budget.report().unwrap();
        assert_eq!(report.admitted_bytes, 0);
        assert_eq!(report.refused_bytes, u64::MAX);
        assert_eq!(report.refusals, 1);
    }
}

#[test]
fn one_partition_walks_build_chains_in_order_including_duplicate_bindings() {
    let scratch = Scratch::new("ring");
    let budget = scratch.budget(128 << 10);
    let left = vec![pair(1, 0); 48];
    let right = (0..48).map(|i| pair(1, 1 + i % 31)).collect::<Vec<_>>();
    let expected = product(&left, &right);
    let got = join(&budget, 2, &[0], left, right, || {});
    assert_eq!(got, expected);
    assert_eq!(budget.report().unwrap().refusals, 0);
    scratch.clean(&budget);
}

#[test]
fn a_fitting_direct_bound_survives_every_growth_including_exact_capacity() {
    for width in [1, 3, 11] {
        let per = size_of::<Row>() + width * size_of::<TermId>();
        for maximum in 1..=96 {
            for extra in [0, 1, maximum / 2] {
                let budget = MemoryBudget::new(((maximum + extra) * per) as u64).with_accounting();
                let mut out = super::Ordered::new(&budget, Some(maximum as u128));
                for i in 0..maximum {
                    out.push(i as u64, 0, vec![TermId(i as u64); width], None);
                }
                assert_eq!(out.finish(|| {}).len(), maximum);
                let report = budget.report().unwrap();
                assert_eq!(report.reserved_bytes, 0);
                assert!(report.peak_reserved_bytes <= budget.limit());
                assert_eq!(report.refusals, 0);
            }
        }
    }
}

#[test]
fn a_conflict_discards_partial_bindings_before_transferring_storage() {
    let mut candidate = super::Candidate::new(true);
    let base = [TermId(1), UNBOUND, TermId(3)];
    let second = [TermId(1), TermId(7), TermId(8)];
    assert_eq!(candidate.merge(&base, &second), None);
    let slot = candidate.scratch.as_ref().unwrap().as_ptr();
    for _ in 0..1000 {
        assert_eq!(candidate.merge(&base, &second), None);
        assert_eq!(candidate.scratch.as_ref().unwrap().as_ptr(), slot);
    }
    let valid = [TermId(1), UNBOUND, TermId(3)];
    let accepted = candidate.merge(&base, &valid).unwrap();
    assert_eq!(accepted, base);
    assert_eq!(accepted.as_ptr(), slot);
    assert_eq!(candidate.scratch.as_ref().unwrap().capacity(), 0);
}

#[test]
fn scratch_controls_match_the_ordered_product_across_shape_and_encoding() {
    let scratch = Scratch::new("reuse-order");
    let rows = |n: u64| {
        (0..n)
            .map(|i| {
                vec![
                    TermId(1 + i % 13),
                    TermId(i % 5),
                    TermId(1 + i % 3),
                    if i % 4 == 0 {
                        UNBOUND
                    } else {
                        TermId((1 << (i % 63)) | 1)
                    },
                ]
            })
            .collect::<Vec<_>>()
    };
    for (left, right) in [(rows(84), rows(211)), (rows(211), rows(84))] {
        let expected = product(&left, &right);
        assert!(!expected.is_empty());
        for (reader, merge) in [(false, false), (true, false), (false, true), (true, true)] {
            for packed in [false, true] {
                let budget = scratch
                    .budget(2 << 20)
                    .with_streaming_join_scratch(reader, merge)
                    .with_streaming_join_spill();
                let budget = if packed {
                    budget.with_inline_packed_spills()
                } else {
                    budget
                };
                assert_eq!(budget.join_scratch(), (reader, merge));
                let rows = join(&budget, 4, &[0, 2], left.clone(), right.clone(), || {});
                assert_eq!(rows, expected);
                scratch.clean(&budget);
            }
        }
    }
}

#[test]
fn cancelled_packed_reader_and_rejected_output_release_scratch_before_retry() {
    let scratch = Scratch::new("reuse-stop");
    let budget = scratch
        .budget(4 << 20)
        .with_inline_packed_spills()
        .with_streaming_join_scratch(true, true);
    let interrupt = Interrupt::new();
    let checks = Cell::new(0);
    let failed = catch_unwind(AssertUnwindSafe(|| {
        join(
            &budget,
            2,
            &[0],
            vec![pair(1, 2); 8193],
            vec![pair(1, 3); 8193],
            || {
                if budget.used() > 300_000 {
                    checks.set(checks.get() + 1);
                    if checks.get() == 6 {
                        interrupt.cancel();
                    }
                }
                interrupt.check()
            },
        )
    }));
    assert!(failed.unwrap_err().is::<Interrupted>());
    assert_eq!(checks.get(), 6);
    assert_eq!(
        budget.report().unwrap().aborted_spill_bytes,
        2 * (32 * 3 + 8160 * 6 + 9)
    );
    scratch.clean(&budget);
    recover(&budget);
    scratch.clean(&budget);

    let budget = scratch
        .budget(128 << 10)
        .with_inline_packed_spills()
        .with_streaming_join_scratch(true, true);
    let failed = catch_unwind(|| {
        join(
            &budget,
            2,
            &[0],
            vec![pair(1, 0); 100],
            vec![pair(1, 2); 100],
            || {},
        )
    });
    assert!(failed.unwrap_err().is::<OverBudgetStop>());
    let report = budget.report().unwrap();
    assert_eq!(report.refusals, 1);
    assert_eq!(report.aborted_spill_bytes, 2 * (32 * 3 + 68 * 6));
    scratch.clean(&budget);
    recover(&budget);
    scratch.clean(&budget);
}

#[test]
fn retained_payloads_preserve_multiple_keys_slots_and_duplicate_occurrences() {
    let scratch = Scratch::new("retained-product");
    let rows = |n: u64| {
        (0..n)
            .map(|i| {
                vec![
                    TermId(i % 13 + 1),
                    if i % 5 == 0 {
                        UNBOUND
                    } else {
                        TermId(0xf100000000000078)
                    },
                    TermId(i % 3 + 1),
                    if i % 7 == 0 {
                        UNBOUND
                    } else {
                        TermId(i % 3 + 15)
                    },
                ]
            })
            .collect::<Vec<_>>()
    };
    for (left, right) in [(rows(84), rows(211)), (rows(211), rows(84))] {
        let expected = product(&left, &right);
        assert!(!expected.is_empty());
        for reuse in [false, true] {
            for codec in 0..3 {
                let budget = scratch
                    .budget(1 << 20)
                    .with_streaming_join_scratch(reuse, reuse)
                    .with_packed_join_index();
                let budget = match codec {
                    1 => budget.with_packed_spills(),
                    2 => budget.with_inline_packed_spills(),
                    _ => budget,
                };
                let got = join(&budget, 4, &[0, 2], left.clone(), right.clone(), || {});
                assert_eq!(got, expected);
                let r = budget.report().unwrap();
                assert!(r.packed_index_selections + r.packed_index_fallbacks > 0);
                if codec == 0 {
                    assert_eq!(r.packed_index_selections, 0);
                }
                if codec == 2 {
                    assert!(r.packed_index_selections > 0);
                }
                assert_eq!(r.packed_index_selections > 0, r.packed_index_bytes > 0);
                scratch.clean(&budget);
            }
        }
    }
}

#[test]
fn interruption_and_short_reads_abandon_the_packed_index_and_allow_retry() {
    let scratch = Scratch::new("retained-stop");
    for stop in [0, 1, 6] {
        let budget = scratch
            .budget(4 << 20)
            .with_inline_packed_spills()
            .with_packed_join_index();
        let interrupt = Interrupt::new();
        let checks = Cell::new(0);
        let stopped = catch_unwind(AssertUnwindSafe(|| {
            join(
                &budget,
                2,
                &[0],
                vec![pair(1, 2); 8193],
                vec![pair(1, 3); 8193],
                || {
                    if budget.used() > 300_000 {
                        checks.set(checks.get() + 1);
                        if stop == 0 && checks.get() == 1 {
                            // After file measurement, before the first byte of the build is read.
                            for dir in fs::read_dir(&scratch.0).unwrap() {
                                for entry in fs::read_dir(dir.unwrap().path()).unwrap() {
                                    let path = entry.unwrap().path();
                                    if fs::metadata(&path).unwrap().len() > 0 {
                                        fs::write(path, []).unwrap();
                                    }
                                }
                            }
                        } else if checks.get() == stop {
                            interrupt.cancel();
                        }
                    }
                    interrupt.check()
                },
            )
        }));
        let error = stopped.unwrap_err();
        if stop == 0 {
            assert!(error.is::<StorageFailure>());
        } else {
            assert!(error.is::<Interrupted>());
        }
        let report = budget.report().unwrap();
        let file = 32 * 3 + 8160 * 6 + 9;
        assert_eq!(report.packed_index_selections, 1);
        assert_eq!(report.packed_index_fallbacks, 0);
        assert_eq!(report.packed_index_bytes, if stop == 6 { file } else { 0 });
        assert_eq!(report.aborted_spill_bytes, 2 * file);
        assert!(report.unwound_bytes > 300_000);
        scratch.clean(&budget);
        recover(&budget);
        scratch.clean(&budget);
    }
}

#[test]
fn truncated_or_enlarged_build_is_rejected_before_the_length_gate_and_worker_recovers() {
    let scratch = Scratch::new("length-mismatch");
    for dense in [false, true] {
        for size in [0, 4000] {
            let budget = scratch
                .budget(1 << 20)
                .with_inline_packed_spills()
                .with_packed_join_index()
                .with_spill_length_growth(dense);
            let touched = Cell::new(false);
            let error = catch_unwind(AssertUnwindSafe(|| {
                join(
                    &budget,
                    2,
                    &[0],
                    vec![pair(1, 0); 17],
                    vec![pair(1, 2); 19],
                    || {
                        if !touched.get() && budget.report().unwrap().spill_bytes == 108 {
                            for dir in fs::read_dir(&scratch.0).unwrap() {
                                for file in fs::read_dir(dir.unwrap().path()).unwrap() {
                                    let path = file.unwrap().path();
                                    if fs::metadata(&path).unwrap().len() > 0 {
                                        fs::write(path, vec![0; size]).unwrap();
                                    }
                                }
                            }
                            touched.set(true);
                        }
                    },
                )
            }))
            .unwrap_err();
            assert!(touched.get() && error.is::<StorageFailure>());
            let r = budget.report().unwrap();
            assert_eq!(
                (r.packed_index_selections, r.packed_index_fallbacks),
                (0, 0)
            );
            assert_eq!(r.aborted_spill_bytes, 108);
            scratch.clean(&budget);
            recover(&budget);
            scratch.clean(&budget);
        }
    }
}

#[test]
fn cancelled_length_writer_drops_every_run_and_retries() {
    let scratch = Scratch::new("length-abort");
    for dense in [false, true] {
        let budget = scratch
            .budget(1 << 20)
            .with_inline_packed_spills()
            .with_packed_join_index()
            .with_spill_length_growth(dense);
        let interrupt = Interrupt::new();
        let error = catch_unwind(AssertUnwindSafe(|| {
            join(
                &budget,
                2,
                &[0],
                vec![pair(1, 0); 8193],
                vec![pair(1, 2); 3],
                || {
                    if budget.report().unwrap().spill_bytes > 0 {
                        interrupt.cancel();
                    }
                    interrupt.check()
                },
            )
        }))
        .unwrap_err();
        assert!(error.is::<Interrupted>());
        let r = budget.report().unwrap();
        assert!(r.aborted_spill_bytes > 0);
        assert_eq!(r.aborted_spill_bytes, r.spill_bytes);
        scratch.clean(&budget);
        recover(&budget);
        scratch.clean(&budget);
    }
}
