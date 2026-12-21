//! Exact prefix facts across cold discovery, eviction, split endpoint words,
//! projected targets and first-error paths. Isolate the policy in each child.
use super::*;
use std::process::Command;

const CHILD: &str = "TL_TEST_PACKED_OVERLAP";
const ROOM: usize = 1 << 20;

fn run(
    a: &DiskIndex,
    b: &DiskIndex,
    mode: filter::Mode,
    check: &dyn Fn(),
    mut emit: Option<&mut dyn FnMut(TermId)>,
) -> io::Result<Option<u64>> {
    filter::pair(&[], mode, [(a, key(1)), (b, key(2))], check, &mut emit)
}

fn disjoint(enabled: bool) {
    let build = |data: Vec<_>| index(&data, Some(V5), Mode::Stream, 1024).0;
    let a = build(rows(1, 1..=32).collect());
    let b = build(rows(2, 41..553).collect());
    let probe = |check: &dyn Fn()| {
        run(
            &a,
            &b,
            filter::Mode::Fence,
            check,
            Some(&mut |_| panic!("disjoint output")),
        )
        .unwrap()
    };
    assert_eq!(probe(&|| {}), enabled.then_some(0));
    // Evict after range discovery but before the first endpoint is read.
    // A miss must not load it again to save the reservation.
    let visited = Cell::new(0);
    assert_eq!(
        probe(&|| {
            visited.set(visited.get() + 1);
            if visited.get() == 2 {
                a.clear_cache().unwrap();
            }
        }),
        None
    );
    if enabled {
        let visited = Cell::new(0);
        let stop = catch_unwind(AssertUnwindSafe(|| {
            probe(&|| {
                visited.set(visited.get() + 1);
                if visited.get() == 4 {
                    panic!("cancel before empty result")
                }
            })
        }));
        assert!(stop.is_err());
    }
    assert_eq!(probe(&|| {}), enabled.then_some(0));
}

fn exact_credit(words: bool) {
    // 1,025 source IDs but only 17 words. Both inputs have the same
    // closed owner interval 0..=4, even though the target has 256 frames.
    let (a, _) = index(
        &rows(1, 1..=1025).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        ROOM,
    );
    let (b, _) = index(
        &rows(2, 1..=65536).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        ROOM,
    );
    let size = |idx: &DiskIndex| {
        idx.blocks[..5]
            .iter()
            .map(|x| x.length as usize)
            .sum::<usize>()
    };
    let amount = (16 << 10) + 17 * (4 * size_of::<usize>() + 24) + size(&a).max(size(&b));
    let pool = b.packed.as_deref().unwrap();
    let balance = || pool.available.load(Ordering::Relaxed);
    let hold = pool
        .reserve(ROOM - amount, Reservation::Scratch)
        .unwrap()
        .unwrap();
    let mut next = 0;
    let got = run(
        &a,
        &b,
        filter::Mode::Fence,
        &|| {},
        Some(&mut |id| {
            assert_eq!(id, TermId(next + 1));
            assert_eq!(balance(), 0);
            next += 1;
        }),
    )
    .unwrap();
    assert_eq!(got, words.then_some(1025));
    assert_eq!(next, got.unwrap_or_default());
    assert_eq!(balance(), amount);
    let short = pool.reserve(1, Reservation::Scratch).unwrap().unwrap();
    assert_eq!(
        run(
            &a,
            &b,
            filter::Mode::Fence,
            &|| {},
            Some(&mut |_| panic!("late decline"))
        )
        .unwrap(),
        None
    );
    assert_eq!(balance(), amount - 1);
    drop(short);
    // Coverage entries always keep the original prefix geometry.
    assert_eq!(
        run(&a, &b, filter::Mode::Progressive, &|| {}, None).unwrap(),
        None
    );
    drop(hold);
    assert_eq!(balance(), ROOM);
    let shifted = Cell::new(0);
    assert_eq!(
        run(
            &a,
            &b,
            filter::Mode::Fence,
            &|| {
                shifted.set(shifted.get() + 1);
                if shifted.get() == 2 {
                    a.clear_cache().unwrap();
                }
            },
            None
        )
        .unwrap(),
        Some(1025)
    );
    assert_eq!(balance(), ROOM);
}

fn partial_and_shared() {
    let base = u64::MAX - 2300;
    let source = rows(1, (base + 1200)..=u64::MAX).collect::<Vec<_>>();
    let high = u64::MAX - 129;
    let target = rows(1, 1..=7)
        .chain(rows(2, (base - 20000)..=high))
        .chain(rows(3, 1..5))
        .collect::<Vec<_>>();
    let (a, file) = index(&source, Some(V5), Mode::Stream, ROOM);
    let (b, _) = index(
        &target,
        Some(IndexVersion::V6(block_codec::Policy::All)),
        Mode::Stream,
        ROOM,
    );
    let (c, _) = index(
        &rows(3, (base - 20000..=u64::MAX).step_by(3)).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        ROOM,
    );
    for mode in [
        filter::Mode::Fence,
        filter::Mode::Sweep,
        filter::Mode::Carry,
    ] {
        let mut seen = Vec::new();
        let got = run(&a, &b, mode, &|| {}, Some(&mut |id| seen.push(id))).unwrap();
        let expected = ((base + 1200)..=high).map(TermId).collect::<Vec<_>>();
        assert_eq!(got, Some(expected.len() as u64));
        assert_eq!(seen, expected);
    }
    for mode in [
        filter::Multi::Window,
        filter::Multi::Feedback,
        filter::Multi::Carry,
        filter::Multi::Progressive,
    ] {
        let mut seen = Vec::new();
        let got = filter::many(
            &[],
            mode,
            &[(&c, key(3)), (&a, key(1)), (&b, key(2))],
            &|| {},
            &mut Some(&mut |id| seen.push(id)),
        )
        .unwrap();
        let expected = ((base + 1200)..=high)
            .filter(|v| (v - (base - 20000)) % 3 == 0)
            .map(TermId)
            .collect::<Vec<_>>();
        assert_eq!(got, Some(expected.len() as u64));
        assert_eq!(seen, expected);
    }
    // Bounds do not authorize skipping CRC verification inside the retained span.
    let offset = a.blocks[2].offset;
    let mut byte = [0];
    file.read_exact_at(&mut byte, offset).unwrap();
    byte[0] ^= 1;
    file.write_all_at(&byte, offset).unwrap();
    a.clear_cache().unwrap();
    let err = run(
        &a,
        &b,
        filter::Mode::Fence,
        &|| {},
        Some(&mut |_| panic!("early output")),
    )
    .unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    assert_eq!(
        b.packed
            .as_deref()
            .unwrap()
            .available
            .load(Ordering::Relaxed),
        ROOM
    );

    let shared = roles::shared_target();
    let source = rows(1, (0..257).map(|i| 2000 + i * 31)).collect::<Vec<_>>();
    let (d, _) = index(&source, Some(V5), Mode::Stream, ROOM);
    let expected = source
        .iter()
        .map(|r| r[2])
        .filter(|id| id.0 <= 8192)
        .collect::<Vec<_>>();
    let mut seen = Vec::new();
    let got = run(
        &d,
        &shared,
        filter::Mode::Fence,
        &|| {},
        Some(&mut |id| seen.push(id)),
    )
    .unwrap();
    assert_eq!(got, Some(expected.len() as u64));
    assert_eq!(seen, expected);
}

#[test]
fn overlap_proofs_keep_ordinary_fallback_and_exact_credit() {
    if let Ok(choice) = std::env::var(CHILD) {
        disjoint(choice != "off");
        exact_credit(choice == "words");
        partial_and_shared();
        return;
    }
    let name = concat!(
        module_path!(),
        "::overlap_proofs_keep_ordinary_fallback_and_exact_credit"
    );
    for choice in ["off", "empty", "mask", "source", "all", "words"] {
        let child = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, choice)
            .env("TL_PACKED_OVERLAP", choice)
            .env("TL_PACKED_SCRATCH", "single")
            .env("TL_PACKED_TRACE", "1")
            .env("TL_PACKED_FETCH", "off")
            .env("TL_PACKED_BORROW", "0")
            .env("TL_PACKED_BOUNDARY", "off")
            .env("TL_PACKED_TARGET_LIMIT", "span")
            .env("TL_PACKED_SOURCE", "all")
            .env("TL_PACKED_DONOR", "run")
            .output()
            .unwrap();
        let log = String::from_utf8(child.stderr).unwrap();
        assert!(child.status.success(), "{choice} {log}");
        assert_eq!(
            log.contains("packed_overlap state=empty"),
            choice != "off",
            "{log}"
        );
        assert_eq!(
            log.contains("packed_overlap state=missing"),
            choice != "off",
            "{log}"
        );
        assert_eq!(
            log.contains("packed_batch words=17 "),
            choice == "words",
            "{log}"
        );
    }
}
