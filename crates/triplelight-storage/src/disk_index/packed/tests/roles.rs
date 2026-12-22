//! Compare fixed and role-specific charges in isolated processes. Compute the
//! expected debits from physical lengths, independently of admission code.
use super::*;
use crate::disk_index::{shared, transpose_pos};
use std::process::Command;

const CHILD: &str = "TL_TEST_FILTER_ROLES";
const CAP: usize = 589_184;

#[test]
fn role_bounds_cover_nested_readers_and_mixed_charges() {
    if let Ok(mode) = std::env::var(CHILD) {
        exercise(&mode);
        return;
    }
    let path = concat!(
        module_path!(),
        "::role_bounds_cover_nested_readers_and_mixed_charges"
    );
    let name = path.split_once("::").unwrap().1;
    for mode in [
        "fixed",
        "roles",
        "fetch",
        "shared",
        "split",
        "span",
        "span-fetch",
        "span-shared",
        "single-ordinary",
        "single-span",
        "single-fetch",
        "single-shared",
        "single-split",
    ] {
        let base = mode.strip_prefix("single-").unwrap_or(mode);
        let reader = base.strip_prefix("span-").unwrap_or(base);
        let child = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name, "--nocapture"])
            .env(CHILD, mode)
            .env(
                "TL_PACKED_SCRATCH",
                if mode == "fixed" {
                    "fixed"
                } else if base != mode {
                    "single"
                } else {
                    "roles"
                },
            )
            .env(
                "TL_PACKED_BORROW",
                if reader == "split" { "split" } else { "0" },
            )
            .env(
                "TL_PACKED_FETCH",
                if reader == "fetch" { "quad" } else { "off" },
            )
            .env(
                "TL_PACKED_TARGET_LIMIT",
                if base.starts_with("span") {
                    "span"
                } else {
                    "off"
                },
            )
            .env_remove("TL_PACKED_FETCH_FRONTIER")
            .env_remove("TL_PACKED_CERTIFICATE")
            .env_remove("TL_PACKED_DEDUP")
            .env("TL_PACKED_SOURCE", "all")
            .env("TL_PACKED_REUSE", "immediate")
            .env("TL_PACKED_DONOR", "run")
            .env("TL_PACKED_TRACE", "1")
            .output()
            .unwrap();
        let log = String::from_utf8(child.stderr).unwrap();
        assert!(child.status.success(), "{mode} {log}");
        assert_eq!(log.contains("packed_roles "), mode != "fixed", "{log}");
        assert_eq!(
            log.contains("packed_batch words=257 "),
            base != mode,
            "{log}"
        );
        assert_eq!(log.contains("packed_split "), reader == "split", "{log}");
        if reader == "fetch" {
            assert!(log.contains("packed_fetch multiple=4"), "{log}");
            assert!(
                log.contains("packed_progressive targets=1 reused=257"),
                "{log}"
            );
        }
    }
}

pub(super) fn shared_target() -> DiskIndex {
    let dir = std::env::temp_dir().join(format!("packed-role-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend((1..=8192).map(|i| [TermId(2), TermId(i), TermId(1)]));
    let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
    pso.sort_unstable();
    for (name, data) in [("osp", &osp), ("pso", &pso)] {
        write_index_format(
            fs::File::create(dir.join(name)).unwrap(),
            data.len() as u64,
            data.iter().copied().map(Ok),
            IndexVersion::V6(block_codec::Policy::All),
        )
        .unwrap();
    }
    transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
    let mut idx = DiskIndex::<3>::open(dir.join("pos")).unwrap();
    fs::remove_dir_all(dir).unwrap();
    assert_eq!(idx.blocks[3].length as usize, shared::REFERENCE);
    idx.packed = Some(Box::new(Pool::new(Mode::Stream, Shape::Dense, CAP)));
    idx
}

fn exercise(mode: &str) {
    let single = mode.starts_with("single-");
    let mode = mode.strip_prefix("single-").unwrap_or(mode);
    let mode = mode.strip_prefix("span-").unwrap_or(mode);
    if mode == "span" {
        check_span_limits();
    }
    let split = mode == "split";
    let cap = if split { 192 << 10 } else { CAP };
    let fetch = mode == "fetch";
    let ids = (0..257).map(|i| 1 + if fetch { 512 } else { 31 } * i);
    let (source, _) = index(
        &rows(1, ids.clone()).collect::<Vec<_>>(),
        Some(V5),
        Mode::Stream,
        cap,
    );
    let target = if mode == "shared" {
        shared_target()
    } else {
        index(
            &rows(2, 1..=if fetch { 131_328 } else { 8192 }).collect::<Vec<_>>(),
            Some(V5),
            if fetch { Mode::Full } else { Mode::Stream },
            cap,
        )
        .0
    };
    let indexes = [Some(source), None, Some(target)];
    let a = indexes[0].as_ref().unwrap();
    let b = indexes[2].as_ref().unwrap();
    let left = a.packed.as_deref().unwrap();
    let right = b.packed.as_deref().unwrap();
    let balances = || {
        (
            left.available.load(Ordering::Relaxed),
            right.available.load(Ordering::Relaxed),
        )
    };
    let lenders = scratch::lenders(&indexes);
    let source_bytes = (12 << 10) + a.blocks.iter().map(|d| d.length as usize).sum::<usize>();
    let target_bytes = match mode {
        "fetch" => (268 << 10) + 513 * 3 * size_of::<usize>(),
        "shared" => 290 << 10,
        "span" => (12 << 10) + b.blocks.iter().map(|d| d.length as usize).sum::<usize>(),
        _ => 268 << 10,
    };
    let ranges = 2048 * size_of::<usize>();
    let nested = source_bytes + target_bytes + ranges + (24 << 10);
    let staged = source_bytes.max(target_bytes) + 257 * (4 * size_of::<usize>() + 24) + (4 << 10);
    let pair_bytes = if single {
        staged
    } else {
        nested + ranges + (4 << 10)
    };
    let many_bytes = if single { staged } else { nested + (28 << 10) };
    for (arity, bytes) in [(1, source_bytes), (2, pair_bytes), (8, many_bytes)] {
        let mut all = [(b, key(2)); 8];
        all[0] = (a, key(1));
        let run = |emit: &mut dyn FnMut(TermId)| match arity {
            1 => filter::one(lenders, a, key(1), &|| {}, Some(emit)),
            2 => filter::pair(
                lenders,
                filter::Mode::Fence,
                [all[0], all[1]],
                &|| {},
                &mut Some(emit),
            ),
            _ => filter::many(lenders, filter::Multi::Carry, &all, &|| {}, &mut Some(emit)),
        };
        if mode == "fixed" {
            assert_eq!(run(&mut |_| panic!()).unwrap(), None);
            assert_eq!(balances(), (CAP, CAP));
            continue;
        }
        let owner = if arity == 2 { right } else { left };
        let total = if split && arity != 1 { 2 * cap } else { cap };
        let peer = (split && arity == 1)
            .then(|| right.reserve(cap, Reservation::Scratch).unwrap().unwrap());
        let held = owner
            .reserve(total - bytes, Reservation::Scratch)
            .unwrap()
            .unwrap();
        let before = balances();
        let mut seen = Vec::new();
        let count = run(&mut |id| {
            let (x, y) = balances();
            assert_eq!(before.0 + before.1 - x - y, bytes);
            if seen.is_empty() {
                assert_eq!(run(&mut |_| panic!("reused live credits")).unwrap(), None);
                assert_eq!(balances(), (x, y));
            }
            seen.push(id.0);
        })
        .unwrap();
        assert_eq!(count, Some(257));
        assert_eq!(seen, ids.clone().collect::<Vec<_>>());
        assert_eq!(balances(), before);
        let cancelled = catch_unwind(AssertUnwindSafe(|| {
            let _ = run(&mut |_| panic!("cancel while holding workspace"));
        }));
        assert!(cancelled.is_err());
        assert_eq!(balances(), before);
        {
            let short = owner.reserve(1, Reservation::Coverage).unwrap().unwrap();
            let low = balances();
            assert_eq!(run(&mut |_| panic!("short workspace")).unwrap(), None);
            assert_eq!(balances(), low);
            drop(short);
        }
        drop(peer);
        drop(held);
        assert_eq!(balances(), (cap, cap));
    }
    if fetch {
        // The first request builds partial coverage in a separate
        // reservation. The second serves every rank from that coverage.
        let pair = [(a, key(1)), (b, key(2))];
        for _ in 0..2 {
            let mut remaining = CAP;
            let n = filter::pair(
                &[],
                filter::Mode::Progressive,
                pair,
                &|| {},
                &mut Some(&mut |_| {
                    remaining = balances().1;
                }),
            )
            .unwrap();
            assert_eq!(n, Some(257));
            assert!(balances().1 < CAP);
            assert_eq!(balances().1 - remaining, pair_bytes);
        }
        right.clear().unwrap();
        assert_eq!(balances(), (CAP, CAP));
    }
    if mode == "shared" {
        let bytes = (34 << 10)
            + 12342
            + b.blocks[..32]
                .iter()
                .map(|d| d.length as usize)
                .sum::<usize>();
        let n = filter::one(
            lenders,
            b,
            key(2),
            &|| {},
            Some(&mut |_| {
                assert_eq!(balances(), (CAP, CAP - bytes));
            }),
        )
        .unwrap();
        assert_eq!(n, Some(8192));
        assert_eq!(balances(), (CAP, CAP));
    }
}

fn check_span_limits() {
    let data: Vec<_> = rows(2, 1..=17_003).collect();
    for version in [
        Some(V5),
        Some(IndexVersion::V6(block_codec::Policy::All)),
        None,
    ] {
        let (idx, _) = index(&data, version, Mode::Stream, CAP);
        for interval in [
            256..257,
            1023..1025,
            1024..1536,
            257..16_999,
            16_895..17_003,
        ] {
            let first = interval.start as usize / 256;
            let past = (interval.end as usize).div_ceil(256);
            let bytes: usize = idx.blocks[first..past]
                .iter()
                .map(|d| d.length as usize)
                .sum();
            assert_eq!(
                idx.filtered_workspace(&interval),
                (12 << 10) + bytes.min(256 << 10)
            );
        }
    }
}
