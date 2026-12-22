use super::*;
use crate::disk_index::packed::{Mode, Shape};
use std::sync::atomic::Ordering;

#[test]
fn only_legal_read_floors_are_active() {
    assert_eq!(parse("frame"), Some(TRIPLE_FRAME_BYTES));
    for legal in [TRIPLE_FRAME_BYTES, 64 << 10, READ_BYTES] {
        assert_eq!(parse(&legal.to_string()), Some(legal));
    }
    for invalid in ["", "off", "0", "6170", "-1", "262145", "1GiB"] {
        assert_eq!(parse(invalid), None);
    }
}

#[test]
fn every_debit_covers_fixed_work_and_the_exact_returned_span() {
    const FIXED: usize = 348_160;
    for ceiling in [130, TRIPLE_FRAME_BYTES, 16 << 10, READ_BYTES] {
        for floor in [
            TRIPLE_FRAME_BYTES,
            8192,
            16384,
            32768,
            65536,
            131072,
            196608,
            229376,
            245760,
            READ_BYTES,
        ] {
            let want = FIXED + ceiling;
            let need = FIXED + floor.min(ceiling);
            let pool = Pool::new(Mode::Stream, Shape::Adaptive, want + 246);
            let free = || pool.available.load(Ordering::Relaxed);
            for budget in [0, FIXED, need - 1, need, need + 1, want - 1, want, want + 1] {
                let other = pool
                    .reserve(free() - budget, Reservation::Scratch)
                    .unwrap()
                    .unwrap();
                let span = TailRange::All(19..2048, ceiling);
                let active = grant(&pool, span, want, floor).unwrap();
                assert_eq!(active.is_some(), budget >= need);
                if let Some((guard, span)) = active {
                    let TailRange::All(rows, cap) = span else {
                        panic!("a source must be contiguous")
                    };
                    assert_eq!(rows, 19..2048);
                    assert_eq!(cap, (budget - FIXED).min(ceiling));
                    assert_eq!(free(), budget - FIXED - cap);
                    pool.clear().unwrap();
                    assert_eq!(free(), budget - FIXED - cap);
                    drop(guard);
                }
                assert_eq!(free(), budget);
                drop(other);
                assert_eq!(free(), want + 246);
            }
        }
    }
}

#[test]
fn invalid_minimum_never_debits_or_invents_credit() {
    let pool = Pool::new(Mode::Stream, Shape::Adaptive, 8192);
    for n in [0, 8193, usize::MAX] {
        assert!(
            pool.reserve(8192, Reservation::SourceScratch(n))
                .unwrap()
                .is_none()
        );
        assert_eq!(pool.available.load(Ordering::Relaxed), 8192);
    }
}
