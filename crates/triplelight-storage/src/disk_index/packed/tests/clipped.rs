//! A cached owner must answer every later subset of that physical rank,
//! even when the original request demanded only its middle two bits.
use super::*;
use std::process::Command;

const ROOM: usize = 1 << 20;
const CHILD: &str = "TL_TEST_CLIPPED_COVERAGE";

fn intersection(
    idx: &DiskIndex,
    keys: impl Iterator<Item = u64>,
    mut out: impl FnMut(TermId),
) -> io::Result<Option<u64>> {
    let (a, _) = index(
        &rows(1, keys).collect::<Vec<_>>(),
        Some(V5),
        Mode::Reuse,
        ROOM,
    );
    filter::pair(
        &[],
        filter::Mode::Progressive,
        [(&a, key(1)), (idx, key(2))],
        &|| {},
        &mut Some(&mut out),
    )
}

fn different_requests(target: &DiskIndex) {
    let full = target.range(&key(2)).unwrap();
    assert_eq!(full.end - full.start, 8192);
    let pool = target.packed.as_deref().unwrap();
    let base = 256 - full.start + 1;
    let first = base + 80..base + 112;
    let mut hits = Vec::new();
    assert_eq!(
        intersection(target, first.clone(), |id| hits.push(id.0)).unwrap(),
        Some(32)
    );
    assert!(hits.into_iter().eq(first));
    let retained = pool.limit - pool.available.load(Ordering::Relaxed);
    assert!(retained >= 1024);
    let parts = progressive::Target::open(target, key(2), &full)
        .unwrap()
        .unwrap();
    // Bits outside the original mask, both from the same covered frame.
    let mut outside = [base + 17, base + 225]
        .map(|id| (id >> 6, 1 << (id % 64)))
        .to_vec();
    let request = outside.clone();
    assert_eq!(
        parts
            .restrict(
                &mut outside,
                &(256..512),
                std::slice::from_ref(&(1..2)),
                &|| {}
            )
            .unwrap(),
        (0, 0)
    );
    assert_eq!(outside, request);
    // A false identity with enough rows to pass the posting floor must
    // be rejected before attaching to an existing entry.
    assert!(progressive::Target::open(target, key(2), &(256..768)).is_err());
    drop(parts);

    let stopped = catch_unwind(AssertUnwindSafe(|| {
        let _ = intersection(target, 511..700, |_| panic!("blocked consumer cancelled"));
    }));
    assert!(stopped.is_err());
    assert_eq!(
        pool.limit - pool.available.load(Ordering::Relaxed),
        retained
    );
    for (low, high, step) in [
        (1, 8193, 31),
        (base + 1, base + 255, 2),
        (8017, 8230, 1),
        (700, 1212, 2),
        (1, 514, 3),
        (8193, 8230, 1),
    ] {
        let source = (low..high).step_by(step);
        let mut got = Vec::new();
        let result = intersection(target, source.clone(), |id| got.push(id.0)).unwrap();
        assert_eq!(result, Some(got.len() as u64));
        assert!(got.into_iter().eq(source.filter(|&id| id <= 8192)));
    }

    let (a, _) = index(
        &rows(1, (13..6701).step_by(23)).collect::<Vec<_>>(),
        Some(V5),
        Mode::Reuse,
        ROOM,
    );
    let (b, _) = index(
        &rows(3, (2..6803).step_by(3)).collect::<Vec<_>>(),
        Some(V5),
        Mode::Reuse,
        ROOM,
    );
    let mut seen = Vec::new();
    let n = filter::many(
        &[],
        filter::Multi::Progressive,
        &[(target, key(2)), (&a, key(1)), (&b, key(3))],
        &|| {},
        &mut Some(&mut |id| seen.push(id.0)),
    )
    .unwrap();
    assert_eq!(n, Some(seen.len() as u64));
    assert!(
        seen.into_iter()
            .eq((13..6701).step_by(23).filter(|id| id % 3 == 2))
    );
    assert!(pool.lookup(key(2)).unwrap().is_none());
    assert_eq!(
        pool.limit - pool.available.load(Ordering::Relaxed),
        retained
    );
    target.clear_cache().unwrap();
    assert_eq!(pool.limit, pool.available.load(Ordering::Relaxed));
}

#[test]
fn progressive_clipped_ranks_transfer_across_disjoint_and_broader_demands() {
    if std::env::var_os(CHILD).is_some() {
        for version in [V5, IndexVersion::V6(block_codec::Policy::All)] {
            let data = rows(1, 1..=70)
                .chain(rows(2, 1..=8192))
                .chain(rows(3, 1..=5))
                .collect::<Vec<_>>();
            let (target, _) = index(&data, Some(version), Mode::Full, ROOM);
            different_requests(&target);
        }
        let mut shared = roles::shared_target();
        shared.packed = Some(Box::new(Pool::new(Mode::Reuse, Shape::Adaptive, ROOM)));
        different_requests(&shared);
        return;
    }
    let name = concat!(
        module_path!(),
        "::progressive_clipped_ranks_transfer_across_disjoint_and_broader_demands"
    );
    let child = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
        .env(CHILD, "true")
        .env("TL_PACKED_OVERLAP", "coverage")
        .env("TL_PACKED_SCRATCH", "single")
        .env("TL_PACKED_REUSE", "immediate")
        .env("TL_PACKED_TRACE", "1")
        .env("TL_PACKED_FETCH", "off")
        .env("TL_PACKED_BORROW", "0")
        .env("TL_PACKED_BOUNDARY", "edges")
        .env("TL_PACKED_TARGET_LIMIT", "span")
        .env("TL_PACKED_SOURCE", "all")
        .env("TL_PACKED_DONOR", "run")
        .output()
        .unwrap();
    let log = String::from_utf8(child.stderr).unwrap();
    assert!(child.status.success(), "{log}");
    assert!(
        log.contains("packed_overlap state=selected scan_rows=32 source_blocks=1 target_blocks=1 "),
        "{log}"
    );
    assert!(
        log.contains("packed_progressive targets=1 reused=1"),
        "{log}"
    );
    assert!(log.contains("packed_overlap state=empty"), "{log}");
}

#[test]
fn progressive_forbids_publishing_a_partial_owner_or_reading_beyond_the_charged_span() {
    let data = rows(1, 1..=70).chain(rows(2, 1..=8192)).collect::<Vec<_>>();
    let (idx, _) = index(&data, Some(V5), Mode::Full, ROOM);
    let full = idx.range(&key(2)).unwrap();
    let target = progressive::Target::open(&idx, key(2), &full)
        .unwrap()
        .unwrap();
    let mut live = vec![(4, 1)];
    for (scope, ranks) in [
        (257..512, 1..2),
        (256..511, 1..2),
        (0..512, 1..2),
        (256..512, 0..2),
        (256..512, 1..3),
        (256..512, 1..1),
    ] {
        let bad = target.restrict(&mut live, &scope, std::slice::from_ref(&ranks), &|| {
            panic!("unpaid read")
        });
        assert_eq!(bad.unwrap_err().kind(), ErrorKind::InvalidData);
        assert_eq!(live, [(4, 1)]);
    }
    // Each rejected interval leaves rank one uncovered.
    assert_eq!(
        target
            .restrict(
                &mut live,
                &(256..512),
                std::slice::from_ref(&(1..2)),
                &|| {}
            )
            .unwrap()
            .0,
        1
    );
    assert_eq!(live, [(4, 1)]);
}
