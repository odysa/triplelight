use super::*;
use crate::{
    block_codec::{Packing, Policy},
    disk_index::{IndexVersion, write_index_format},
};

fn encode(rows: &[Row], version: IndexVersion) -> Vec<u8> {
    let mut bytes = Vec::new();
    write_index_format(
        &mut bytes,
        rows.len() as u64,
        rows.iter().copied().map(Ok),
        version,
    )
    .unwrap();
    bytes
}

fn rows() -> Vec<Row> {
    let mut rows = Vec::new();
    for key in 1..=400 {
        for n in 1..=5 {
            rows.push([TermId(9), TermId(key), TermId(3 * n)]);
        }
    }
    for n in 1..=1024 {
        rows.push([TermId(9), TermId(777), TermId(3 * n)]);
    }
    rows.push([TermId(9), TermId(777), TermId(u64::MAX)]);
    rows
}

#[test]
fn mixed_and_uniform_frames_match_every_access_order() {
    let path = std::env::temp_dir().join(format!("rdf-path-frame-{}", std::process::id()));
    let rows = rows();
    let bytes = encode(&rows, IndexVersion::V5(Packing::Standard));
    std::fs::write(&path, bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    for (allow, mode) in [
        (true, FrameAccess::Predicate),
        (true, FrameAccess::Continuation),
        (false, FrameAccess::Predicate),
        (true, FrameAccess::Projected),
        (true, FrameAccess::ProjectedContinuation),
    ] {
        let mut charge = 0;
        let mut probe = frame_probe(&index, mode, &mut |extra| {
            charge = extra;
            allow
        });
        assert!(charge > 0 && charge < 4096);
        assert!(probe.projection_work().is_none());
        for key in [777, 67, 301, 401, 51, 52, 2, 999, 306, 1, 189, 777] {
            let prefix = [TermId(9), TermId(key)];
            let expected: Vec<_> = rows
                .iter()
                .filter(|r| r[..2] == prefix)
                .map(|r| r[2])
                .collect();
            for from in [3, u64::MAX, 15, 14, 16, 2, 1, 0] {
                let y = expected.iter().copied().find(|v| v.0 >= from);
                assert_eq!(probe.seek(&prefix, TermId(from)).unwrap(), y);
                if let Some(found) = probe.in_frame(&prefix, TermId(from)) {
                    assert_eq!(found, expected.contains(&TermId(from)));
                }
            }
            let mut next = probe.seek(&prefix, TermId(0)).unwrap();
            for value in &expected {
                assert_eq!(next, Some(*value));
                assert_eq!(probe.in_frame(&prefix, *value), Some(true));
                next = probe.next_in_frame(&prefix, *value).unwrap_or_else(|| {
                    value
                        .0
                        .checked_add(1)
                        .and_then(|n| probe.seek(&prefix, TermId(n)).unwrap())
                });
            }
            assert_eq!(next, None);
            assert_eq!(probe.count(&prefix).unwrap(), expected.len() as u64);
        }
        let work = probe.frame_work();
        for counter in [work.seeks, work.advances, work.reads, work.members] {
            assert_eq!(counter > 0, allow);
        }
    }
    std::fs::remove_file(path).unwrap();
}

#[test]
fn all_packed_rows_are_validated_before_exposing_a_position() {
    let rows = rows();
    let raw = block_codec::encode(&rows[ROWS..2 * ROWS], true, Packing::Standard).unwrap();
    let mut bytes = [0; CAP + 8];
    let prior = rows[ROWS - 1];
    let last = rows[2 * ROWS - 1];
    bytes[..raw.len()].copy_from_slice(&raw);
    assert!(
        Lane::checked(&bytes, raw.len(), prior, last)
            .unwrap()
            .is_some()
    );
    assert!(Lane::checked(&bytes, raw.len(), rows[ROWS], last).is_err());
    assert!(Lane::checked(&bytes, raw.len() - 1, prior, last).is_err());
    bytes[0] = 0;
    assert!(Lane::checked(&bytes, raw.len(), prior, last).is_err());
    bytes[..raw.len()].copy_from_slice(&raw);
    bytes[HEADER..raw.len()].fill(0);
    assert!(Lane::checked(&bytes, raw.len(), prior, last).is_err());
}

#[test]
fn rotated_columns_are_compared_in_logical_id_order() {
    let mut rows = rows()[..ROWS].to_vec();
    for (i, row) in rows.iter_mut().enumerate() {
        row[2].0 |= (i as u64 % 5) << 60;
    }
    let raw = block_codec::encode(&rows, true, Packing::Standard).unwrap();
    assert_ne!(raw[26] & block_codec::ROTATED, 0);
    let mut bytes = [0; CAP + 8];
    bytes[..raw.len()].copy_from_slice(&raw);
    let prior = [TermId(9), TermId(0), TermId(77)];
    let lane = Lane::checked(&bytes, raw.len(), prior, *rows.last().unwrap())
        .unwrap()
        .unwrap();
    for (i, &row) in rows.iter().enumerate() {
        assert_eq!(lane.row(&bytes, i), row);
        assert_eq!(lane.locate(&bytes, row), i);
    }
}

#[test]
fn corrupted_fresh_frame_cannot_republish_the_previous_lane() {
    use std::io::{Seek, SeekFrom, Write};
    let path = std::env::temp_dir().join(format!("rdf-path-frame-bad-{}", std::process::id()));
    let rows = rows();
    let bytes = encode(&rows, IndexVersion::V5(Packing::Standard));
    std::fs::write(&path, &bytes).unwrap();
    let index = DiskIndex::<3>::open(&path).unwrap();
    let mut probe = frame_probe(&index, FrameAccess::Predicate, &mut |_| true);
    let [p, root, y] = rows[ROWS + 3];
    assert_eq!(probe.seek(&[p, root], y).unwrap(), Some(y));
    assert_eq!(probe.in_frame(&[p, root], y), Some(true));
    // Inject a single-byte error after opening. The descriptor remains
    // readable, but the payload and the checked directory no longer agree.
    let at = index.blocks[2].offset;
    let mut file = std::fs::OpenOptions::new().write(true).open(&path).unwrap();
    file.seek(SeekFrom::Start(at)).unwrap();
    file.write_all(&[bytes[at as usize] ^ 1]).unwrap();
    let [p, other, z] = rows[ROWS * 2 + 3];
    assert_eq!(
        probe.seek(&[p, other], z).unwrap_err().kind(),
        io::ErrorKind::InvalidData
    );
    assert_eq!(probe.in_frame(&[p, root], y), None);
    assert_eq!(probe.next_in_frame(&[p, root], y), None);
    assert_eq!(probe.frame_work().reads, 2);
    assert_eq!(probe.frame_work().seeks, 1);
    std::fs::remove_file(path).unwrap();
}

#[test]
fn only_retained_v5_frames_request_lane_space() {
    let path = std::env::temp_dir().join(format!("rdf-path-formats-{}", std::process::id()));
    let rows = rows();
    for (version, eligible) in [
        (IndexVersion::V3, false),
        (IndexVersion::V4, false),
        (IndexVersion::V5(Packing::Standard), true),
        (IndexVersion::V5(Packing::Fast), true),
        (IndexVersion::V6(Policy::All), false),
    ] {
        std::fs::write(&path, encode(&rows, version)).unwrap();
        let index = DiskIndex::<3>::open(&path).unwrap();
        for access in [FrameAccess::Predicate, FrameAccess::Continuation] {
            let mut requested = false;
            let mut probe = frame_probe(&index, access, &mut |_| {
                requested = true;
                true
            });
            assert_eq!(requested, eligible);
            for [p, root, target] in rows.iter().copied().step_by(11) {
                let prefix = [p, root];
                assert_eq!(probe.seek(&prefix, target).unwrap(), Some(target));
                assert_eq!(probe.in_frame(&prefix, target), Some(true));
            }
            assert_eq!(
                probe.frame_work().reads > 0,
                eligible && matches!(access, FrameAccess::Predicate)
            );
        }
    }
    std::fs::remove_file(path).unwrap();
}

mod projection;
