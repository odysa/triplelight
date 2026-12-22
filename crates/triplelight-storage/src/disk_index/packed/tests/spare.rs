//! Check the voluntary source charge separately from target persistence.
mod commit;
use super::*;
use std::{process::Command, sync::mpsc::channel, thread, time::Duration};

const CHILD: &str = "TL_TEST_SPARE_SOURCE";
const LIMIT: usize = 1 << 20;

fn child(test: &str, mode: &str) -> String {
    let name = format!("{}::{test}", module_path!());
    let output = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
        .env(CHILD, mode)
        .env("TL_PACKED_RETAIN_SOURCE", mode)
        .env("TL_PACKED_REUSE", "immediate")
        .env("TL_PACKED_SCRATCH", "single")
        .env("TL_PACKED_OVERLAP", "coverage")
        .env("TL_PACKED_BOUNDARY", "edges")
        .env("TL_PACKED_TARGET_LIMIT", "span")
        .env("TL_PACKED_BORROW", "0")
        .env("TL_PACKED_FETCH", "off")
        .env("TL_PACKED_DONOR", "run")
        .env("TL_PACKED_SOURCE", "all")
        .env("TL_PACKED_TRACE", "1")
        .env_remove("TL_PACKED_CERTIFICATE")
        .output()
        .unwrap();
    let log = String::from_utf8(output.stderr).unwrap();
    assert!(output.status.success(), "{log}");
    assert!(
        String::from_utf8(output.stdout)
            .unwrap()
            .contains("1 passed;")
    );
    log
}

fn pool(index: &DiskIndex) -> &Pool {
    index.packed.as_deref().unwrap()
}

fn free(index: &DiskIndex) -> usize {
    pool(index).available.load(Ordering::Relaxed)
}

fn run(
    (a, x): (&DiskIndex, u64),
    (b, y): (&DiskIndex, u64),
    check: &dyn Fn(),
    mut emit: Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    filter::pair(
        &[],
        filter::Mode::Progressive,
        [(a, key(x)), (b, key(y))],
        check,
        &mut emit,
    )
}

#[test]
fn pinned_source_can_block_a_peer_until_the_consumer_takes_over() {
    let Ok(mode) = std::env::var(CHILD) else {
        let name = "pinned_source_can_block_a_peer_until_the_consumer_takes_over";
        let baseline = child(name, "off");
        assert!(!baseline.contains("packed_source_cache"), "{baseline}");
        let spare = child(name, "spare");
        assert!(
            spare.contains("packed_source_cache state=released"),
            "{spare}"
        );
        assert!(spare.contains("packed_scratch source=declined"), "{spare}");
        let commit = child(name, "commit");
        assert!(
            commit.contains("packed_source_cache state=released"),
            "{commit}"
        );
        assert!(
            !commit.contains("packed_scratch source=declined"),
            "{commit}"
        );
        for log in [baseline, spare, commit] {
            let witness = log
                .lines()
                .find(|s| s.starts_with("spare_contender "))
                .unwrap();
            eprintln!("{witness}");
        }
        return;
    };

    // The first query uses key 1 as source. Its scratch belongs to b.
    // A peer needs all remaining capacity on a to filter against key 2.
    let data = rows(1, 1..=512)
        .chain(rows(2, 1..=8193))
        .collect::<Vec<_>>();
    let (a, _) = index(&data, Some(V5), Mode::Reuse, LIMIT);
    let (b, _) = index(
        &rows(2, 1..=8193).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let (c, _) = index(
        &rows(3, 1..=32).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let fixed = 4 * size_of::<usize>() + 24 + 4096;
    let need = fixed + (12 << 10) + a.blocks[2].length.max(c.blocks[0].length) as usize;
    let hold = pool(&a)
        .reserve(LIMIT - need, Reservation::Scratch)
        .unwrap()
        .unwrap();
    let peer = || run((&c, 3), (&a, 2), &|| {}, None).unwrap();
    let (send, wait) = channel();
    let (resume, paused) = channel();
    let spare = mode == "spare";
    let debit = if spare {
        size_of::<progressive::Coverage>() + 64 + 80
    } else {
        0
    };
    thread::scope(|scope| {
        let (source, target) = (&a, &b);
        let outer = scope.spawn(move || {
            // Both boundary frames were already decoded. The spare entry
            // consumes credit without avoiding a first-pass read.
            source.get(0).unwrap();
            source.get(511).unwrap();
            let signaled = Cell::new(false);
            let check = || {
                if free(target) < LIMIT && !signaled.replace(true) {
                    send.send(()).unwrap();
                    paused.recv_timeout(Duration::from_secs(15)).unwrap();
                }
            };
            let mut seen = 0;
            let count = run(
                (source, 1),
                (target, 2),
                &check,
                Some(&mut |id| {
                    seen += 1;
                    assert_eq!(id.0, seen);
                    if seen == 1 {
                        // The original target still owns its full temporary
                        // debit. No source pin can survive into this callback.
                        assert!(free(target) < LIMIT);
                        assert_eq!(peer(), Some(32));
                        assert_eq!(free(source), need);
                    }
                }),
            )
            .unwrap();
            assert_eq!((count, seen), (Some(512), 512));
        });
        wait.recv_timeout(Duration::from_secs(15)).unwrap();
        assert_eq!(free(&a), need - debit);
        let attempt = peer();
        assert_eq!(free(&a), need - debit);
        resume.send(()).unwrap();
        outer.join().unwrap();
        assert_eq!(attempt, if spare { None } else { Some(32) });
        eprintln!(
            "spare_contender mode={mode} need={need} pinned={debit} declined={}",
            usize::from(attempt.is_none())
        );
    });
    drop(hold);
    assert_eq!((free(&a), free(&b)), (LIMIT, LIMIT));
}

fn checked(source: &DiskIndex, target: &DiskIndex, expected: impl Iterator<Item = u64>) {
    let mut answers = Vec::new();
    let n = run(
        (source, 2),
        (target, 3),
        &|| {},
        Some(&mut |id| answers.push(id.0)),
    )
    .unwrap();
    assert_eq!(n, Some(answers.len() as u64));
    assert!(answers.into_iter().eq(expected));
}

fn role_change(version: IndexVersion) {
    let all = 50_000..52_048;
    let data = rows(1, 1..=37)
        .chain(rows(2, all.clone()))
        .chain(rows(3, 1..=5))
        .collect::<Vec<_>>();
    let (source, _) = index(&data, Some(version), Mode::Reuse, LIMIT);
    let cached = pool(&source);
    let target = |ids: Range<u64>| {
        index(
            &rows(3, ids).collect::<Vec<_>>(),
            Some(V5),
            Mode::Stream,
            LIMIT,
        )
        .0
    };
    // A and B request owners 3..9. B needs extra bits discarded by A.
    checked(&source, &target(50812..84000), 50812..52048);
    let held = free(&source);
    assert!(held < LIMIT);
    checked(&source, &target(50755..84000), 50755..52048);
    // C adds owners 0..4. D reuses the union including both seam words.
    checked(&source, &target(18000..50841), 50000..50841);
    let broad = target(18000..84000);
    checked(&source, &broad, all.clone());
    assert_eq!(free(&source), held);
    assert!(cached.lookup(key(2)).unwrap().is_none());

    // A later target requires persistence and may claim the same mask.
    let (few, _) = index(
        &rows(1, 50200..50264).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    assert_eq!(
        run((&few, 1), (&source, 2), &|| {}, None).unwrap(),
        Some(64)
    );
    assert_eq!(free(&source), held);
    assert!(
        cached
            .reserve(LIMIT, Reservation::Scratch)
            .unwrap()
            .is_none()
    );
    checked(&source, &broad, all.clone());
    assert!(
        cached
            .reserve(LIMIT, Reservation::Scratch)
            .unwrap()
            .is_none()
    );
    source.clear_cache().unwrap();
    assert_eq!(free(&source), LIMIT);

    // Fill an initially empty target allocation through the source path.
    let full = source.range(&key(2)).unwrap();
    drop(
        progressive::Target::open(&source, key(2), &full)
            .unwrap()
            .unwrap(),
    );
    checked(&source, &broad, all.clone());
    assert_eq!(free(&source), held);
    assert!(
        cached
            .reserve(LIMIT, Reservation::Scratch)
            .unwrap()
            .is_none()
    );

    // The simultaneous intersection has the same source but two targets.
    let second = target(50812..84000);
    let mut hits = Vec::new();
    let n = filter::many(
        &[],
        filter::Multi::Progressive,
        &[(&second, key(3)), (&source, key(2)), (&broad, key(3))],
        &|| {},
        &mut Some(&mut |id| hits.push(id.0)),
    )
    .unwrap();
    assert_eq!(n, Some(1236));
    assert!(hits.into_iter().eq(50812..52048));
}

#[test]
fn broader_masks_recover_clipped_bits_and_promote_only_on_target_demand() {
    if std::env::var_os(CHILD).is_some() {
        role_change(V5);
        role_change(IndexVersion::V6(block_codec::Policy::All));
        let mut shared = roles::shared_target();
        shared.packed = Some(Box::new(Pool::new(Mode::Reuse, Shape::Adaptive, LIMIT)));
        let (large, _) = index(
            &rows(3, 1..=131073).collect::<Vec<_>>(),
            Some(V5),
            Mode::Stream,
            LIMIT,
        );
        for _ in 0..2 {
            checked(&shared, &large, 1..=8192);
        }
        return;
    }
    let name = "broader_masks_recover_clipped_bits_and_promote_only_on_target_demand";
    for mode in ["spare", "commit"] {
        verify_transfer(&child(name, mode));
    }
}

fn verify_transfer(log: &str) {
    assert_eq!(
        log.matches("packed_source_cache state=promoted").count(),
        2,
        "{log}"
    );
    let work = log
        .lines()
        .filter(|s| s.starts_with("packed_source_owners"))
        .collect::<Vec<_>>();
    let expected = [
        "packed_source_owners state=capture frames=6",
        "packed_source_owners state=replay frames=6",
        "packed_source_owners state=capture frames=4",
        "packed_source_owners state=replay frames=9",
        "packed_source_owners state=replay frames=9",
        "packed_source_owners state=capture frames=9",
        "packed_source_owners state=replay frames=6",
    ];
    assert_eq!(
        work,
        [
            expected.as_slice(),
            expected.as_slice(),
            &[
                "packed_source_owners state=capture frames=32",
                "packed_source_owners state=replay frames=32",
            ]
        ]
        .concat(),
        "{log}"
    );
}

#[test]
fn decoder_failure_cancellation_and_epoch_reset_never_publish_a_false_owner() {
    if std::env::var_os(CHILD).is_none() {
        let log = child(
            "decoder_failure_cancellation_and_epoch_reset_never_publish_a_false_owner",
            "spare",
        );
        assert!(log.contains("packed_source_owners state=replay"), "{log}");
        return;
    }
    let (a, file) = index(
        &rows(2, 1..=2048).collect::<Vec<_>>(),
        Some(V5),
        Mode::Reuse,
        LIMIT,
    );
    let (b, _) = index(
        &rows(3, 1..=32769).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let observed = Cell::new(0);
    let attempt = |check: &dyn Fn()| {
        run(
            (&a, 2),
            (&b, 3),
            check,
            Some(&mut |_| observed.set(observed.get() + 1)),
        )
    };
    let position = a.blocks[4].offset;
    let mut byte = [0];
    file.read_exact_at(&mut byte, position).unwrap();
    file.write_all_at(&[byte[0] ^ 1], position).unwrap();
    for _ in 0..2 {
        assert_eq!(attempt(&|| {}).unwrap_err().kind(), ErrorKind::InvalidData);
        assert_eq!(free(&b), LIMIT);
    }
    let held = free(&a);
    assert!(held < LIMIT);
    file.write_all_at(&byte, position).unwrap();
    for _ in 0..2 {
        let result = catch_unwind(AssertUnwindSafe(|| {
            let _ = attempt(&|| {
                if free(&b) < LIMIT {
                    panic!("stop while source is pinned")
                }
            });
        }));
        assert!(result.is_err());
        assert_eq!(observed.get(), 0);
        assert_eq!((free(&a), free(&b)), (held, LIMIT));
        checked(&a, &b, 1..=2048);
    }
    let cleared = Cell::new(false);
    let n = run(
        (&a, 2),
        (&b, 3),
        &|| {
            if free(&b) < LIMIT && !cleared.replace(true) {
                a.clear_cache().unwrap();
                // An outstanding pin owns the debit until the source returns.
                assert_eq!(free(&a), held);
            }
        },
        None,
    )
    .unwrap();
    assert!(cleared.get());
    assert_eq!(n, Some(2048));
    assert_eq!((free(&a), free(&b)), (LIMIT, LIMIT));
}

#[test]
fn retire_only_idle_sources_and_preserve_failed_requests() {
    if std::env::var_os(CHILD).is_none() {
        for mode in ["spare", "commit"] {
            let log = child(
                "retire_only_idle_sources_and_preserve_failed_requests",
                mode,
            );
            assert!(log.contains("packed_source_cache state=refused"), "{log}");
        }
        return;
    }
    let data = (1..=34).flat_map(|i| rows(i, 1..=512)).collect::<Vec<_>>();
    let (a, _) = index(&data, Some(V5), Mode::Full, LIMIT);
    let (b, _) = index(
        &rows(3, 1..=8193).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let p = pool(&a);
    checked(&a, &b, 1..=512);
    let debit = LIMIT - free(&a);
    assert!(debit > 0);
    assert!(
        p.reserve(LIMIT + 1, Reservation::Scratch)
            .unwrap()
            .is_none()
    );
    assert_eq!(free(&a), LIMIT - debit);

    let target = |k| progressive::Target::open(&a, key(k), &a.range(&key(k)).unwrap()).unwrap();
    for k in 3..=33 {
        assert!(target(k).is_some());
    }
    assert_eq!(free(&a), LIMIT - SLOTS * debit);
    // A full directory admits an actual target before an idle source,
    // even though its byte budget could fit both.
    assert!(target(34).is_some());
    assert_eq!(free(&a), LIMIT - SLOTS * debit);
    assert!(target(2).is_none());
    checked(&a, &b, 1..=512);
    assert!(target(34).is_some());
    a.clear_cache().unwrap();
    assert_eq!(free(&a), LIMIT);

    // An already named target and temporary credit leave a one-byte
    // deficit. Spare capture must leave both allocations untouched.
    let permanent = target(34).unwrap();
    let hold = p
        .reserve(LIMIT - 2 * debit + 1, Reservation::Scratch)
        .unwrap()
        .unwrap();
    checked(&a, &b, 1..=512);
    assert_eq!(free(&a), debit - 1);
    drop((hold, permanent));
    assert_eq!(free(&a), LIMIT - debit);
    checked(&a, &b, 1..=512);
    let scratch = p
        .reserve(LIMIT - debit, Reservation::Scratch)
        .unwrap()
        .unwrap();
    assert_eq!(free(&a), 0);
    drop(scratch);
    assert_eq!(free(&a), LIMIT - debit);
}

#[test]
fn density_width_and_unsigned_extremes_guard_the_replay_path() {
    if std::env::var_os(CHILD).is_none() {
        for mode in ["spare", "commit"] {
            let log = child(
                "density_width_and_unsigned_extremes_guard_the_replay_path",
                mode,
            );
            assert_eq!(
                log.matches("packed_source_owners state=replay").count(),
                2,
                "{log}"
            );
        }
        return;
    }
    let (wide, _) = index(
        &rows(3, 1..=65560).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    for (n, step, keep) in [
        (511, 1, false),
        (512, 128, false),
        (4096, 16, true),
        (4097, 16, false),
    ] {
        let ids = (0..n).map(|i| 1 + i * step);
        let (source, _) = index(
            &rows(2, ids.clone()).collect::<Vec<_>>(),
            Some(V5),
            Mode::Reuse,
            LIMIT,
        );
        for _ in 0..2 {
            checked(&source, &wide, ids.clone());
            assert_eq!(free(&source) < LIMIT, keep);
        }
    }

    let ids = (u64::MAX - 511)..=u64::MAX;
    let (a, _) = index(
        &rows(2, ids.clone()).collect::<Vec<_>>(),
        Some(V5),
        Mode::Full,
        LIMIT,
    );
    let (b, _) = index(
        &rows(3, (u64::MAX - 8192)..=u64::MAX).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    for _ in 0..2 {
        checked(&a, &b, ids.clone());
    }
    // Incomplete physical enclosures cannot use even a fully paid mask.
    let source = progressive::Source::selected(&(0..512), u64::MAX - 511, u64::MAX).unwrap();
    for span in [0..256, 256..512, 1..512] {
        let err = source
            .fill(
                &a,
                key(2),
                &span.into(),
                [TermId(u64::MAX - 511), TermId(u64::MAX)],
                &|| panic!("unexpected read"),
                &mut Forbidden,
            )
            .unwrap_err();
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

struct Forbidden;

impl progressive::SourceWords for Forbidden {
    fn include(&mut self, _: u64, _: u64) -> io::Result<u64> {
        panic!("unproved candidates")
    }
    fn selected(&self) -> &[(u64, u64)] {
        panic!("unproved publication")
    }
}
