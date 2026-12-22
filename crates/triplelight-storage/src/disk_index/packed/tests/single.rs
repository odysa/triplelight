//! Isolate the opt-in policy and compare memory boundaries across a final
//! one-word source frame, the exact batch limit and the next larger request.
use super::*;
use std::{process::Command, sync::mpsc::channel, thread, time::Duration};

const CHILD: &str = "TL_TEST_FILTER_SINGLE";
const LIMIT: usize = 1 << 20;

fn fixture(n: u64) -> (DiskIndex, fs::File, DiskIndex) {
    // 255 preceding rows make the fourth source frame end on word 769.
    // Each source ID needs a different candidate word.
    let first: Vec<_> = rows(1, 1..=255)
        .chain(rows(2, (0..n).map(|i| 1 + i * 64)))
        .collect();
    let rest: Vec<_> = rows(3, 1..=n * 64).collect();
    let (a, file) = index(&first, Some(V5), Mode::Stream, LIMIT);
    let (b, _) = index(&rest, Some(V5), Mode::Stream, LIMIT);
    (a, file, b)
}

fn run(
    a: &DiskIndex,
    b: &DiskIndex,
    check: &dyn Fn(),
    mut emit: Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    filter::pair(
        &[],
        filter::Mode::Fence,
        [(a, key(2)), (b, key(3))],
        check,
        &mut emit,
    )
}

fn scratch(a: &DiskIndex, b: &DiskIndex, n: usize) -> usize {
    let reader =
        |idx: &DiskIndex| (12 << 10) + idx.blocks.iter().map(|d| d.length as usize).sum::<usize>();
    let fixed = n.min(1024) * (4 * size_of::<usize>() + 24) + (4 << 10);
    let readers = if n <= 1024 {
        reader(a).max(reader(b))
    } else {
        reader(a) + reader(b)
    };
    fixed + readers
}

fn exercise(n: u64) {
    let (a, file, b) = fixture(n);
    let pool = b.packed.as_deref().unwrap();
    let balance = || pool.available.load(Ordering::Relaxed);
    let available = scratch(&a, &b, n as usize);
    let hold = pool
        .reserve(LIMIT - available, Reservation::Scratch)
        .unwrap()
        .unwrap();
    let mut next = 1;
    let count = run(
        &a,
        &b,
        &|| {},
        Some(&mut |id| {
            assert_eq!(id.0, next);
            assert_eq!(balance(), 0);
            next += 64;
        }),
    )
    .unwrap();
    assert_eq!(count, Some(n));
    assert_eq!(next, 1 + 64 * n);
    assert_eq!(balance(), available);
    assert_eq!(run(&a, &b, &|| {}, None).unwrap(), Some(n));
    let short = pool.reserve(1, Reservation::Scratch).unwrap().unwrap();
    assert_eq!(
        run(&a, &b, &|| {}, Some(&mut |_| panic!("late refusal"))).unwrap(),
        None
    );
    assert_eq!(balance(), available - 1);
    drop(short);
    if n == 1024 {
        blocked_consumer(&a, &b);
        assert_eq!(balance(), available);
        let observed = Cell::new(0);
        let checks = Cell::new(0);
        let cancellation = catch_unwind(AssertUnwindSafe(|| {
            let _ = run(
                &a,
                &b,
                &|| {
                    if balance() == 0 {
                        checks.set(checks.get() + 1);
                        if checks.get() == 2 {
                            panic!("cancel at source handoff")
                        }
                    }
                },
                Some(&mut |_| observed.set(observed.get() + 1)),
            );
        }));
        assert!(cancellation.is_err());
        assert_eq!(observed.get(), 0);
        assert_eq!(balance(), available);

        // The last source frame fails after the old rolling flush point.
        // The delayed target must see no earlier partial batch.
        let end = a.blocks.last().unwrap();
        let mut byte = [0];
        file.read_exact_at(&mut byte, end.offset).unwrap();
        byte[0] ^= 1;
        file.write_all_at(&byte, end.offset).unwrap();
        let error = run(
            &a,
            &b,
            &|| {},
            Some(&mut |_| observed.set(observed.get() + 1)),
        )
        .unwrap_err();
        assert_eq!(error.kind(), ErrorKind::InvalidData);
        assert_eq!(observed.get(), 0);
        assert_eq!(balance(), available);
    }
    drop(hold);
    assert_eq!(balance(), LIMIT);
}

fn blocked_consumer(a: &DiskIndex, b: &DiskIndex) {
    let (announce, wait) = channel();
    let (resume, paused) = channel();
    thread::scope(|scope| {
        let work = scope.spawn(move || {
            let mut first = true;
            run(
                a,
                b,
                &|| {},
                Some(&mut |_| {
                    if first {
                        first = false;
                        announce.send(()).unwrap();
                        paused.recv_timeout(Duration::from_secs(15)).unwrap();
                    }
                }),
            )
            .unwrap()
        });
        wait.recv_timeout(Duration::from_secs(15)).unwrap();
        // No lock can survive a callback. The other caller may observe
        // refusal but cannot spend a blocked consumer's live reservation.
        let rival = run(a, b, &|| {}, Some(&mut |_| panic!("double grant"))).unwrap();
        resume.send(()).unwrap();
        assert_eq!(rival, None);
        assert_eq!(work.join().unwrap(), Some(1024));
    });
}

#[test]
fn deferred_batch_owns_credits_through_backpressure_and_failure() {
    if std::env::var_os(CHILD).is_some() {
        for n in [32, 768, 769, 1023, 1024, 1025] {
            exercise(n);
        }
        return;
    }
    let path = concat!(
        module_path!(),
        "::deferred_batch_owns_credits_through_backpressure_and_failure"
    );
    let result = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", path.split_once("::").unwrap().1, "--nocapture"])
        .env(CHILD, "1")
        .env("TL_PACKED_SCRATCH", "single")
        .env("TL_PACKED_BORROW", "0")
        .env("TL_PACKED_TRACE", "1")
        .env("TL_PACKED_BOUNDARY", "off")
        .env("TL_PACKED_FETCH", "off")
        .env("TL_PACKED_TARGET_LIMIT", "span")
        .output()
        .unwrap();
    let log = String::from_utf8(result.stderr).unwrap();
    assert!(result.status.success(), "{log}");
    assert!(log.contains("packed_batch words=1024 "), "{log}");
    assert!(log.contains("packed_roles "), "{log}");
    assert!(!log.contains("packed_batch words=1025 "), "{log}");
}
