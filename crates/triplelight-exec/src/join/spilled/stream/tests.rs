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
                    out.push(i as u64, 0, vec![TermId(i as u64); width]);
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
