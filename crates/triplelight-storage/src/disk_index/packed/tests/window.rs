//! Pin a competing charge, vary the source allowance by one byte and keep
//! targets and result order fixed. Every configuration uses a fresh process.
use super::*;
use crate::disk_index::reader::{READ_BYTES, TRIPLE_FRAME_BYTES};
use std::{process::Command, sync::mpsc::channel, thread, time::Duration};

const CHILD: &str = "TL_TEST_SOURCE_WINDOW";
const LIMIT: usize = 589_048;
const N: u64 = 4096;
const STEP: u64 = 1 << 19;
const FIXED: usize = READ_BYTES + 2 * (12 << 10) + 1024 * (4 * size_of::<usize>() + 24) + 4096;

fn execute(
    a: &DiskIndex,
    b: &DiskIndex,
    check: &dyn Fn(),
    emit: &mut dyn FnMut(TermId),
) -> io::Result<Option<u64>> {
    filter::pair(
        &[],
        filter::Mode::Fence,
        [(a, key(1)), (b, key(2))],
        check,
        &mut Some(emit),
    )
}

fn pool(index: &DiskIndex) -> &Pool {
    index.packed.as_deref().unwrap()
}

fn free(index: &DiskIndex) -> usize {
    pool(index).available.load(Ordering::Relaxed)
}

fn leave(index: &DiskIndex, remaining: usize) -> Charge {
    pool(index)
        .reserve(free(index) - remaining, Reservation::Scratch)
        .unwrap()
        .unwrap()
        .0
}

fn verify(a: &DiskIndex, b: &DiskIndex, expected: Option<u64>) {
    let mut seen = 0;
    let count = execute(a, b, &|| {}, &mut |id| {
        assert_eq!(id, TermId(1 + seen * 16 * STEP));
        seen += 1;
    })
    .unwrap();
    assert_eq!(count, expected);
    assert_eq!(seen, expected.unwrap_or(0));
}

fn pause(a: &DiskIndex, b: &DiskIndex) {
    let (announce, waiting) = channel();
    let (release, resume) = channel();
    thread::scope(|scope| {
        let work = scope.spawn(move || {
            let mut first = true;
            execute(a, b, &|| {}, &mut |_| {
                if first {
                    first = false;
                    announce.send(()).unwrap();
                    resume.recv_timeout(Duration::from_secs(15)).unwrap();
                }
            })
            .unwrap()
        });
        waiting.recv_timeout(Duration::from_secs(15)).unwrap();
        assert_eq!(free(b), 0);
        verify(a, b, None);
        release.send(()).unwrap();
        assert_eq!(work.join().unwrap(), Some(N));
    });
}

fn idle_source(a: &DiskIndex, b: &DiskIndex) {
    // Temporarily reverse source and target ownership. An independent
    // 512-row dense source creates a revocable entry in b.
    let (other, _) = index(
        &rows(4, 1..=8193).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        LIMIT,
    );
    let n = filter::pair(
        &[],
        filter::Mode::Progressive,
        [(b, key(3)), (&other, key(4))],
        &|| {},
        &mut None,
    )
    .unwrap();
    assert_eq!(n, Some(512));
    let retained = LIMIT - free(b);
    assert!(retained > 0);
    let minimum = FIXED + TRIPLE_FRAME_BYTES;
    let impossible = leave(b, minimum - retained - 1);
    verify(a, b, None);
    drop(impossible);
    assert_eq!(free(b), LIMIT - retained);
    let full_minimum = leave(b, minimum);
    verify(a, b, Some(N));
    drop(full_minimum);
    assert_eq!(free(b), LIMIT - retained);
    let short = leave(b, minimum - 1);
    let pin = pool(b)
        .resident()
        .unwrap()
        .partial
        .iter()
        .flatten()
        .next()
        .unwrap()
        .clone();
    verify(a, b, None);
    assert_eq!(free(b), minimum - 1);
    drop(pin);
    verify(a, b, Some(N));
    assert_eq!(free(b), minimum + retained - 1);
    drop(short);
    assert_eq!(free(b), LIMIT);
}

fn failures(a: &DiskIndex, file: fs::File, b: &DiskIndex) {
    let first = Cell::new(0);
    let failed = catch_unwind(AssertUnwindSafe(|| {
        let _ = execute(
            a,
            b,
            &|| {
                if free(b) == 0 {
                    panic!("cancel before first delivery");
                }
            },
            &mut |_| first.set(first.get() + 1),
        );
    }));
    assert!(failed.is_err());
    assert_eq!(first.get(), 0);
    assert_eq!(free(b), FIXED + TRIPLE_FRAME_BYTES);
    // A corrupted interior frame after an earlier delivered batch is an
    // error. A late refusal could incorrectly replay already emitted rows.
    let offset = a.blocks[9].offset + 27;
    let mut raw = [0];
    file.read_exact_at(&mut raw, offset).unwrap();
    raw[0] ^= 1;
    file.write_all_at(&raw, offset).unwrap();
    let error = execute(a, b, &|| {}, &mut |_| first.set(first.get() + 1)).unwrap_err();
    assert_eq!(error.kind(), ErrorKind::InvalidData);
    assert!(first.get() > 0);
    assert_eq!(free(b), FIXED + TRIPLE_FRAME_BYTES);
}

fn many(a: &DiskIndex, b: &DiskIndex, target: &[Row]) {
    let (c, _) = index(target, Some(V5), Mode::Stream, LIMIT);
    let owner = leave(a, FIXED + TRIPLE_FRAME_BYTES);
    let mut seen = 0;
    let count = filter::many(
        &[],
        filter::Multi::Window,
        &[(b, key(2)), (a, key(1)), (&c, key(2))],
        &|| {},
        &mut Some(&mut |id| {
            assert_eq!(id, TermId(1 + seen * 16 * STEP));
            assert_eq!((free(a), free(b), free(&c)), (0, LIMIT, LIMIT));
            seen += 1;
        }),
    )
    .unwrap();
    assert_eq!((count, seen), (Some(N), N));
    drop(owner);
    assert_eq!(free(a), LIMIT);
}

fn run(label: &str) {
    let input = rows(1, (0..N).map(|i| 1 + 16 * i * STEP)).collect::<Vec<_>>();
    let target = rows(2, (0..=16 * N).map(|i| 1 + i * STEP))
        .chain(rows(3, 1..=512))
        .collect::<Vec<_>>();
    let (a, file) = index(&input, Some(V5), Mode::Stream, LIMIT);
    let (b, _) = index(&target, Some(V5), Mode::Reuse, LIMIT);
    let ceiling = a.blocks.iter().map(|d| d.length as usize).sum::<usize>();
    assert!(ceiling > 8192);
    let enabled = label == "frame" || label == "8192";
    let floor = if label == "8192" {
        8192
    } else {
        TRIPLE_FRAME_BYTES
    };
    for cap in [ceiling, ceiling - 1, floor, floor - 1] {
        let other = leave(&b, FIXED + cap);
        let accepted = cap == ceiling || enabled && cap >= floor;
        verify(&a, &b, accepted.then_some(N));
        assert_eq!(free(&b), FIXED + cap);
        drop(other);
        assert_eq!(free(&b), LIMIT);
    }
    if label == "frame" {
        // V6 retains the original exact charge even with the opt-in set.
        let version = IndexVersion::V6(block_codec::Policy::All);
        let (other, _) = index(&input, Some(version), Mode::Stream, LIMIT);
        let cap = other
            .blocks
            .iter()
            .map(|d| d.length as usize)
            .sum::<usize>();
        let excess = leave(&b, FIXED + cap - 1);
        verify(&other, &b, None);
        drop(excess);
        many(&a, &b, &target);
        idle_source(&a, &b);
        let other = leave(&b, FIXED + floor);
        pause(&a, &b);
        failures(&a, file, &b);
        drop(other);
        assert_eq!(free(&b), LIMIT);
    }
}

#[test]
fn rolling_source_fits_live_budget_without_overdrawing_or_purging_unnecessarily() {
    if let Ok(value) = std::env::var(CHILD) {
        return run(&value);
    }
    let name = "rolling_source_fits_live_budget_without_overdrawing_or_purging_unnecessarily";
    let path = format!("{}::{name}", module_path!());
    for mode in ["off", "frame", "8192", "262144", "invalid"] {
        let output = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", path.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode)
            .env("TL_PACKED_SOURCE_FLOOR", mode)
            .env("TL_PACKED_SCRATCH", "single")
            .env("TL_PACKED_REUSE", "immediate")
            .env("TL_PACKED_RETAIN_SOURCE", "spare")
            .env("TL_PACKED_OVERLAP", "coverage")
            .env("TL_PACKED_SOURCE", "all")
            .env("TL_PACKED_TRACE", "1")
            .env("TL_PACKED_BORROW", "0")
            .env("TL_PACKED_FETCH", "off")
            .env("TL_PACKED_TARGET_LIMIT", "off")
            .env("TL_PACKED_BOUNDARY", "off")
            .output()
            .unwrap();
        let trace = String::from_utf8(output.stderr).unwrap();
        assert!(output.status.success(), "{mode}: {trace}");
        assert!(
            String::from_utf8(output.stdout)
                .unwrap()
                .contains("1 passed;")
        );
        assert_eq!(
            trace.contains("packed_read_floor"),
            mode != "off" && mode != "invalid"
        );
        if mode == "frame" {
            assert!(trace.contains(" cap=6171"), "{trace}");
            assert_eq!(
                trace.matches("packed_source_cache state=released").count(),
                1
            );
        }
    }
}
