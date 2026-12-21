use super::{
    Interrupt, Interrupted, MemoryBudget, OverBudget,
    spill::{Spill, scan_rows},
};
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
fn cancelled_packed_writes_count_the_encoded_prefix_and_remove_both_files() {
    let dir = std::env::temp_dir().join(format!("tl-packed-stop-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let row = [TermId(0xf100000000000078)];
    for typed in [false, true] {
        let budget = MemoryBudget::new(1024)
            .with_scratch_dir(&dir)
            .with_accounting();
        let budget = if typed {
            budget.with_inline_packed_spills()
        } else {
            budget.with_packed_spills()
        };
        let interrupt = Interrupt::new();
        let stopped = std::panic::catch_unwind(|| {
            let _buffers = budget.try_charge(1000).unwrap();
            let mut polls = 0;
            let rows = (0..4097).map(|i| (i % 2, i as u64, row.as_slice()));
            let _run = Spill::write(&budget, 1, (2, 500), rows, || {
                polls += 1;
                if polls == 2 {
                    interrupt.cancel()
                }
                interrupt.check();
            })
            .unwrap();
        });
        assert!(stopped.unwrap_err().is::<Interrupted>());
        let r = budget.report().unwrap();
        assert_eq!(r.spill_bytes, 4096 * if typed { 4 } else { 16 });
        assert_eq!(r.aborted_spill_bytes, r.spill_bytes);
        assert_eq!(r.unwound_bytes, 1000);
        assert_eq!(r.reserved_bytes, 0);
        assert_eq!(r.live_spill_bytes, 0);
        assert_eq!(r.cleanup_failures, 0);
        assert_eq!(std::fs::read_dir(&dir).unwrap().count(), 0);
    }
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn packed_rejection_preserves_prior_writes_and_does_not_publish_a_short_record() {
    let dir = std::env::temp_dir().join(format!("tl-packed-bad-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let budget = MemoryBudget::new(4096)
        .with_scratch_dir(&dir)
        .with_packed_spills()
        .with_accounting();
    let row = [TermId(0xe000000000000001)];
    for (width, seq) in [(usize::MAX, 0), (2, 0), (1, 1 << 61)] {
        let entries = [(0, 0, row.as_slice()), (0, seq, row.as_slice())];
        let error = Spill::write(&budget, width, (1, 256), entries, || {})
            .err()
            .unwrap();
        assert_eq!(error.kind(), std::io::ErrorKind::InvalidInput);
    }
    let r = budget.report().unwrap();
    assert_eq!(r.spill_bytes, 2);
    assert_eq!(r.aborted_spill_bytes, 2);
    assert_eq!(r.live_spill_bytes, 0);
    assert_eq!(r.cleanup_failures, 0);
    std::fs::remove_dir(dir).unwrap();
}

#[test]
fn the_scan_keeps_one_row_and_never_publishes_a_truncated_record() {
    let dir = std::env::temp_dir().join(format!("tl-reuse-read-{}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let budget = MemoryBudget::new(4096)
        .with_scratch_dir(&dir)
        .with_inline_packed_spills()
        .with_accounting();
    let records = [
        [TermId(0), TermId(0)],
        [TermId(u64::MAX), TermId(3)],
        [TermId(7), TermId(5)],
    ];
    let rows = records
        .iter()
        .enumerate()
        .map(|(i, row)| (0, i as u64, row.as_slice()));
    let run = Spill::write(&budget, 2, (1, 8), rows, || {}).unwrap();
    let mut first = None;
    let mut count = 0;
    scan_rows(
        &run,
        0,
        1,
        true,
        None,
        || {},
        |i, row| {
            assert_eq!(i, count);
            assert_eq!(row, records[i as usize]);
            assert_eq!(*first.get_or_insert(row.as_ptr()), row.as_ptr());
            count += 1;
            true
        },
    )
    .unwrap();
    assert_eq!(count, 3);
    let directory = std::fs::read_dir(&dir)
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .path();
    let path = directory.join("file-0");
    let size = std::fs::metadata(&path).unwrap().len();
    std::fs::OpenOptions::new()
        .write(true)
        .open(path)
        .unwrap()
        .set_len(size - 1)
        .unwrap();
    let mut accepted = 0;
    let error = scan_rows(
        &run,
        0,
        1,
        true,
        None,
        || {},
        |_, _| {
            accepted += 1;
            true
        },
    )
    .unwrap_err();
    assert_eq!(error.kind(), std::io::ErrorKind::UnexpectedEof);
    assert_eq!(accepted, 2);
    drop(run);
    let report = budget.report().unwrap();
    assert_eq!(report.live_spill_bytes, 0);
    assert_eq!(report.cleanup_failures, 0);
    std::fs::remove_dir(dir).unwrap();
}
