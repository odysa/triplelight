use super::*;
use crate::disk_index::{shared, transpose_pos};
use std::{
    fs,
    io::{Seek, SeekFrom, Write},
};

fn walk(index: &DiskIndex<3>, prefix: [TermId; 2], expected: &[TermId], carry: bool, allow: bool) {
    let access = if carry {
        FrameAccess::ProjectedContinuation
    } else {
        FrameAccess::Projected
    };
    let mut requested = 0;
    let mut probe = frame_probe(index, access, &mut |bytes| {
        requested += bytes;
        allow
    });
    let shared = index.osp.is_some();
    let bound = if shared { 18_000..24_576 } else { 4096..8192 };
    assert!(bound.contains(&requested), "{requested}");
    assert_eq!(probe.projection_work().is_some(), allow);

    let mut next = probe.seek(&prefix, TermId(0)).unwrap();
    for (i, &id) in expected.iter().enumerate() {
        assert_eq!(next, Some(id), "row {i}");
        assert_eq!(probe.in_frame(&prefix, id), Some(true));
        let miss = TermId(id.0 - 1);
        if let Some(found) = probe.in_frame(&prefix, miss) {
            assert_eq!(found, expected.binary_search(&miss).is_ok());
        }
        assert_eq!(probe.next_in_frame(&prefix, miss), None);
        assert_eq!(probe.next_in_frame(&[TermId(555), prefix[1]], id), None);
        next = probe.next_in_frame(&prefix, id).unwrap_or_else(|| {
            id.0.checked_add(1)
                .and_then(|v| probe.seek(&prefix, TermId(v)).unwrap())
        });
    }
    assert!(next.is_none());

    // Interleaved count, unrelated seeks and non-monotone resumes.
    for id in [0, 1, u64::MAX - 1, u64::MAX, 1536, 1535, 3075, 770, 8, 3] {
        assert_eq!(probe.count(&prefix).unwrap(), expected.len() as u64);
        assert_eq!(
            probe.seek(&[TermId(555), prefix[1]], TermId(id)).unwrap(),
            None
        );
        let value = expected
            .get(expected.partition_point(|k| k.0 < id))
            .copied();
        assert_eq!(probe.seek(&prefix, TermId(id)).unwrap(), value);
        if let Some(found) = probe.in_frame(&prefix, TermId(id)) {
            assert_eq!(found, value == Some(TermId(id)));
        }
    }
    let work = probe.frame_work();
    for count in [work.reads, work.advances, work.members, work.seeks] {
        assert_eq!(count > 0, allow);
    }
    if let Some(p) = probe.projection_work() {
        assert_eq!(p.shared > 0, shared);
        assert_eq!(p.plain + p.gap > 0, !shared);
        assert_eq!(p.plain + p.gap + p.shared + p.fallback, work.reads);
    }
}

#[test]
fn adaptive_tails_keep_gaps_short_frames_and_extreme_ids_exact() {
    let path = std::env::temp_dir().join(format!("rdf-projected-{}", std::process::id()));
    let data = rows();
    let prefix = [TermId(9), TermId(777)];
    let expected: Vec<_> = data
        .iter()
        .filter(|r| r[..2] == prefix)
        .map(|r| r[2])
        .collect();
    for policy in [Policy::All, Policy::Gap, Policy::Dictionary] {
        fs::write(&path, encode(&data, IndexVersion::V6(policy))).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        for carry in [false, true] {
            for allow in [false, true] {
                walk(&index, prefix, &expected, carry, allow)
            }
        }
        let mut probe = frame_probe(&index, FrameAccess::Projected, &mut |_| true);
        // A checked mixed frame can decline once and retain its fallback.
        for i in [1, 2, 3, 0] {
            assert_eq!(
                probe.seek(&[TermId(9), TermId(52)], TermId(i)).unwrap(),
                Some(TermId(3))
            );
        }
        assert_eq!(probe.projection_work().unwrap().fallback, 1);
        assert_eq!(
            probe.seek(&prefix, TermId(1500)).unwrap(),
            Some(TermId(1500))
        );
        let work = probe.projection_work().unwrap();
        assert_eq!(work.gap != 0, !matches!(policy, Policy::Dictionary));
    }
    fs::remove_file(path).unwrap();
}

#[test]
fn two_donor_projection_resumes_in_pos_order_and_never_exposes_corrupt_scratch() {
    let dir = std::env::temp_dir().join(format!("rdf-projected-osp-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let prefix = [TermId(1), TermId(2)];
    let expected: Vec<_> = (1..=4096).map(|i| TermId(3 * i)).collect();
    // One physical row appears last in logical order. Every full
    // logical block joins the last 255 and first 1 rows of two donors.
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend(expected.iter().map(|&id| [TermId(2), id, TermId(1)]));
    let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
    pso.sort_unstable();
    for version in [
        IndexVersion::V5(Packing::Standard),
        IndexVersion::V6(Policy::All),
    ] {
        fs::write(dir.join("osp"), encode(&osp, version)).unwrap();
        fs::write(dir.join("pso"), encode(&pso, version)).unwrap();
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
        let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert_eq!(index.blocks[3].length as usize, shared::REFERENCE);
        for carry in [false, true] {
            for allow in [false, true] {
                walk(&index, prefix, &expected, carry, allow)
            }
        }
        let mut probe = frame_probe(&index, FrameAccess::Projected, &mut |_| true);
        let id = expected[3 * ROWS];
        assert_eq!(probe.seek(&prefix, id).unwrap(), Some(id));
        assert_eq!(probe.projection_work().unwrap().shared, 1);
        let physical = DiskIndex::<3>::open(dir.join("osp")).unwrap();
        let mut donor = fs::OpenOptions::new()
            .write(true)
            .open(dir.join("osp"))
            .unwrap();
        let offset = physical.blocks[8].offset + 18;
        let byte = fs::read(dir.join("osp")).unwrap()[offset as usize];
        donor.seek(SeekFrom::Start(offset)).unwrap();
        donor.write_all(&[byte ^ 1]).unwrap();
        // Only the last row uses this donor. No row from the first
        // donor and no stale prior lane may be observed after failure.
        let next = expected[7 * ROWS];
        let error = probe.seek(&prefix, next).unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
        assert!(error.to_string().contains("checksum"));
        assert_eq!(probe.in_frame(&prefix, id), None);
        assert_eq!(probe.next_in_frame(&prefix, next), None);
        assert_eq!(probe.frame_work().seeks, 1);
        fs::remove_file(dir.join("pos")).unwrap();
    }
    fs::remove_dir_all(dir).unwrap();
}
