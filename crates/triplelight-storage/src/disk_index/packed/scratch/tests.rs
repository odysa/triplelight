use super::*;
use crate::disk_index::packed::{Mode, Shape};
use std::{
    panic::{AssertUnwindSafe, catch_unwind},
    sync::{Barrier, atomic::Ordering},
};

const LARGE: usize = 589_824 - 640;
const SMALL: usize = 491_520 - 640;

fn pool(limit: usize) -> Pool {
    Pool::new(Mode::Full, Shape::Adaptive, limit)
}

fn free(pool: &Pool) -> usize {
    pool.available.load(Ordering::Relaxed)
}

fn hold(pool: &Pool, bytes: usize, purpose: Reservation) -> Charge {
    pool.reserve(bytes, purpose).unwrap().unwrap().0
}

#[test]
fn sequential_reader_allowance_covers_either_dominant_stage() {
    // Two range arrays, candidates, survivors and one frame of masks.
    let fixed = 32 * (4 * size_of::<usize>() + 24) + (4 << 10);
    let single = Batching::Single(32);
    assert_eq!(
        filter_bytes(single, 70_000, [21_000, 9_000].into_iter()),
        70_000 + fixed
    );
    assert_eq!(
        filter_bytes(single, 21_000, [9_000, 70_000].into_iter()),
        70_000 + fixed
    );
    assert_eq!(
        filter_bytes(Batching::Rolling, 18_000, [].into_iter()),
        18_000
    );
}

#[test]
fn whole_charges_win_and_short_peers_can_decline() {
    let (a, b, c) = (pool(BYTES), pool(LARGE), pool(SMALL));
    for (owner, peers) in [(&a, [&b, &c, &a]), (&b, [&b, &c, &a])] {
        let guard = acquire(owner, peers.into_iter(), true, BYTES)
            .unwrap()
            .unwrap();
        assert_eq!((free(&a), free(&b), free(&c)), (0, LARGE, SMALL));
        drop(guard);
    }
    assert!(
        acquire(&b, [&c, &b].into_iter(), false, BYTES)
            .unwrap()
            .is_none()
    );
    assert_eq!((free(&a), free(&b), free(&c)), (BYTES, LARGE, SMALL));
}

#[test]
fn fragmented_balances_restore_exactly_across_refusal_and_clear() {
    let (a, b, c) = (pool(LARGE), pool(SMALL), pool(LARGE));
    let _coverage = hold(&a, 100_000, Reservation::Coverage);
    let _posting = hold(&b, 200_000, Reservation::Posting(5_500));
    let _other = hold(&c, 130_000, Reservation::Scratch);
    let before = [free(&a), free(&b), free(&c)];
    let total: usize = before.iter().sum();
    let guard = acquire(&a, [&a, &b, &c].into_iter(), true, BYTES)
        .unwrap()
        .unwrap();
    assert_eq!([free(&a), free(&b), free(&c)], [0, 0, total - BYTES]);
    a.clear().unwrap();
    c.clear().unwrap();
    assert!(
        acquire(&c, [&a, &b, &c].into_iter(), true, BYTES)
            .unwrap()
            .is_none()
    );
    assert_eq!([free(&a), free(&b), free(&c)], [0, 0, total - BYTES]);
    drop(guard);
    assert_eq!([free(&a), free(&b), free(&c)], before);
    let one_short = hold(&c, total - BYTES + 1, Reservation::Scratch);
    let low = free(&c);
    assert!(
        acquire(&a, [&a, &b, &c].into_iter(), true, BYTES)
            .unwrap()
            .is_none()
    );
    assert_eq!([free(&a), free(&b), free(&c)], [before[0], before[1], low]);
    drop(one_short);
    assert_eq!([free(&a), free(&b), free(&c)], before);
}

#[test]
fn cancellation_and_late_mutex_error_refund_partial_debits() {
    let (a, b) = (pool(LARGE), pool(SMALL));
    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let _guard = acquire(&a, [&b].into_iter(), true, BYTES).unwrap().unwrap();
        assert_eq!(free(&a), 0);
        panic!("cancel")
    }));
    assert!(cancelled.is_err());
    assert_eq!((free(&a), free(&b)), (LARGE, SMALL));
    let poisoned = catch_unwind(AssertUnwindSafe(|| {
        let _guard = b.resident().unwrap();
        panic!("poison")
    }));
    assert!(poisoned.is_err());
    assert!(split([&a, &b].into_iter(), BYTES).is_err());
    assert_eq!((free(&a), free(&b)), (LARGE, SMALL));
}

#[test]
fn concurrent_opposite_owners_never_spend_the_same_credit() {
    let (a, b) = (pool(LARGE), pool(SMALL));
    let both = Barrier::new(3);
    std::thread::scope(|scope| {
        let contenders = [(&a, &b), (&b, &a)].map(|(owner, peer)| {
            let both = &both;
            scope.spawn(move || {
                let held = acquire(owner, [peer].into_iter(), true, BYTES).unwrap();
                both.wait();
                both.wait();
                held.is_some()
            })
        });
        both.wait();
        let balance = free(&a) + free(&b);
        both.wait();
        let successes = contenders
            .into_iter()
            .map(|t| usize::from(t.join().unwrap()))
            .sum::<usize>();
        assert!(successes <= 1);
        assert_eq!(balance + successes * BYTES, LARGE + SMALL);
    });
    assert_eq!((free(&a), free(&b)), (LARGE, SMALL));
}
