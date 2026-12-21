use super::{Interrupt, Interrupted, MemoryBudget, OverBudget, spill::Spill};
use crate::model::TermId;
use std::sync::Barrier;

#[test]
fn a_maximum_budget_never_wraps_and_failed_growth_is_transactional() {
    for measured in [false, true] {
        let budget = MemoryBudget::new(u64::MAX);
        let budget = if measured {
            budget.with_accounting()
        } else {
            budget
        };
        let mut hold = budget.try_charge(u64::MAX - 2).unwrap();
        let end = budget.try_charge(2).unwrap();
        let error = OverBudget {
            requested: 1,
            available: 0,
        };
        assert_eq!(budget.try_charge(1).unwrap_err(), error);
        assert_eq!(hold.try_resize(u64::MAX - 1), Err(error));
        assert_eq!(hold.bytes(), u64::MAX - 2);
        assert_eq!(budget.used(), u64::MAX);
        hold.try_resize(0).unwrap();
        assert_eq!(budget.used(), 2);
        drop(end);
        assert_eq!(budget.used(), 0);
        assert_eq!(budget.report().is_some(), measured);
        if let Some(snapshot) = budget.report() {
            assert_eq!(snapshot.refusals, 2);
            assert_eq!(snapshot.refused_bytes, 2);
            assert_eq!(snapshot.peak_reserved_bytes, u64::MAX);
            assert!(!snapshot.saturated);
            drop(budget.try_charge(1).unwrap());
            assert!(budget.report().unwrap().saturated);
            assert_eq!(budget.report().unwrap().admitted_bytes, u64::MAX);
        }
    }
}

#[test]
fn concurrent_peaks_record_only_successful_reservations() {
    let budget = MemoryBudget::new(28).with_accounting();
    let ready = Barrier::new(5);
    std::thread::scope(|scope| {
        for _ in 0..4 {
            scope.spawn(|| {
                let mut hold = budget.try_charge(4).unwrap();
                hold.try_resize(7).unwrap();
                ready.wait();
                ready.wait();
            });
        }
        ready.wait();
        assert_eq!(budget.try_charge(8).unwrap_err().available, 0);
        assert_eq!(budget.report().unwrap().reserved_bytes, 28);
        ready.wait();
    });
    let snapshot = budget.report().unwrap();
    assert_eq!(snapshot.admitted_bytes, 28);
    assert_eq!(snapshot.peak_reserved_bytes, 28);
    assert_eq!(snapshot.reserved_bytes, 0);
    assert_eq!(snapshot.refused_bytes, 8);
    assert_eq!(snapshot.unwound_bytes, 0);
}

#[test]
fn cancellation_accounts_partial_spill_next_to_a_live_run() {
    let dir = std::env::temp_dir().join(format!("tl-run-bytes-{}", std::process::id()));
    let budget = MemoryBudget::new(1024)
        .with_accounting()
        .with_scratch_dir(&dir);
    let row = [TermId(1), TermId(2)];
    let records = |n| (0..n).map(|i| (0, i, row.as_slice()));
    let earlier = Spill::write(&budget, 2, (1, 500), records(3), || {}).unwrap();
    let interrupt = Interrupt::new();
    let error = std::panic::catch_unwind(|| {
        let _buffer = budget.try_charge(500).unwrap();
        let mut polls = 0;
        let _run = Spill::write(&budget, 2, (1, 500), records(4097), || {
            polls += 1;
            if polls == 2 {
                interrupt.cancel();
            }
            interrupt.check()
        })
        .unwrap();
    })
    .unwrap_err();
    assert!(error.is::<Interrupted>());
    let r = budget.report().unwrap();
    assert_eq!(r.reserved_bytes, 0);
    assert_eq!(r.unwound_bytes, 500);
    assert_eq!(r.live_spill_bytes, 3 * 24);
    assert_eq!(r.aborted_spill_bytes, 4096 * 24);
    assert_eq!(r.peak_spill_bytes, (4096 + 3) * 24);
    assert_eq!(r.spill_bytes, r.peak_spill_bytes);
    drop(earlier);
    let r = budget.report().unwrap();
    assert_eq!(r.live_spill_bytes, 0);
    assert_eq!(r.cleanup_failures, 0);
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn origin_is_opt_in_and_keeps_the_first_crossing_after_release() {
    let mut budget = MemoryBudget::new(256);
    assert!(!budget.trace_reservations_at(120));
    budget = budget.with_accounting();
    assert!(!budget.trace_reservations_at(0));
    assert!(budget.trace_reservations_at(120));
    assert!(!budget.trace_reservations_at(100));
    {
        let mut held = budget.try_charge(100).unwrap();
        let guard = budget.try_charge(19).unwrap();
        assert!(held.try_resize(238).is_err());
        assert!(budget.reservation_trace().is_none());
        held.try_resize(101).unwrap();
        drop(guard);
        held.try_resize(240).unwrap();
    }
    let (before, after, _) = budget.reservation_trace().unwrap();
    assert_eq!((before, after), (119, 120));
    let report = budget.report().unwrap();
    assert_eq!(
        (
            report.peak_reserved_bytes,
            report.reserved_bytes,
            report.refusals
        ),
        (240, 0, 1)
    );
    let mut late = MemoryBudget::new(256).with_accounting();
    drop(late.try_charge(1).unwrap());
    assert!(!late.trace_reservations_at(3));
}

#[test]
fn concurrent_equal_increments_keep_one_threshold_crossing() {
    let mut budget = MemoryBudget::new(512).with_accounting();
    assert!(budget.trace_reservations_at(64));
    let ready = Barrier::new(4);
    std::thread::scope(|scope| {
        for _ in 0..4 {
            scope.spawn(|| {
                let _live = budget.try_charge(64).unwrap();
                ready.wait();
            });
        }
    });
    let (before, after, _) = budget.reservation_trace().unwrap();
    assert_eq!(after - before, 64);
    assert!(after >= 64);
    assert_eq!(budget.report().unwrap().peak_reserved_bytes, 256);
    assert_eq!(budget.used(), 0);
}
