use super::*;
use crate::disk_index::transpose::{immediate, shared, tests::prepare};
use std::{fs, path::PathBuf};

fn directory(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("tl-pos-{name}-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    dir
}

fn sources(dir: &Path) -> (DiskIndex<3>, Buckets) {
    let pso = DiskIndex::open(dir.join("pso")).unwrap();
    let ranges = pso.buckets(1000).unwrap().unwrap();
    let osp = DiskIndex::projection_source(&dir.join("osp"))
        .unwrap()
        .unwrap();
    (osp, ranges)
}

pub(in crate::disk_index::transpose) fn build(
    dir: &Path,
    share: bool,
    ordered: bool,
    capacity: usize,
    weight: Option<u32>,
) -> Option<[u8; 32]> {
    let (osp, ranges) = sources(dir);
    let policy = Policy {
        ordered,
        stage_limit: capacity,
        price: Price::new(weight, 256),
        trace: true,
    };
    policy.build(dir, osp, ranges, share, 8 << 20).unwrap()
}

fn check(
    dir: &Path,
    expected: &[Key],
    identity: [u8; 32],
    ordered: bool,
) -> (Vec<u8>, Vec<Vec<u8>>) {
    let path = dir.join("pos");
    let index = DiskIndex::<3>::open(&path).unwrap();
    index.validate().unwrap();
    let mut rows = Vec::new();
    index
        .visit_uncached(0..index.block_count(), |frame| {
            rows.extend_from_slice(frame);
            Ok(())
        })
        .unwrap();
    assert_eq!(index.identity(), identity);
    assert_eq!(rows, expected);
    let bytes = fs::read(&path).unwrap();
    let mut offset = HEADER;
    let frames = index
        .blocks
        .iter()
        .map(|meta| {
            if ordered {
                assert_eq!(meta.offset, offset);
            }
            let end = meta.offset + u64::from(meta.length);
            offset = end;
            bytes[meta.offset as usize..end as usize].to_vec()
        })
        .collect();
    fs::remove_file(path).unwrap();
    (bytes, frames)
}

#[test]
fn staging_and_two_pass_replay_preserve_every_payload_and_control_byte() {
    let dir = directory("replay");
    for n in [0, 1, 255, 256, 257, 775, 33_701] {
        let keys: Vec<_> = (0..n)
            .map(|i| {
                let p = if i < 6559 { 1 } else { 1 + (i * 5) % 39 };
                [p, 1 + (i / 1000), i + 1]
            })
            .collect();
        let rows = prepare(&dir, &keys);
        for share in [false, true] {
            let (osp, ranges) = sources(&dir);
            let id = immediate(&dir, osp, ranges, share).unwrap().unwrap();
            let (original, payloads) = check(&dir, &rows, id, false);
            for ordered in [false, true] {
                let id = build(&dir, share, ordered, usize::MAX, None).unwrap();
                let (staged, frames) = check(&dir, &rows, id, ordered);
                assert_eq!(payloads, frames);
                if !ordered {
                    assert_eq!(original, staged);
                }
                for cap in [0, 100] {
                    let replay = build(&dir, share, ordered, cap, None).unwrap();
                    assert_eq!(replay, id);
                    assert_eq!(check(&dir, &rows, replay, ordered).0, staged);
                }
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn fragmented_scatter_loses_while_ordered_keeps_the_same_borrow() {
    let dir = directory("weighted");
    let keys: Vec<_> = (1..=64 * 256)
        .flat_map(|s| [[1, 1, s], [2, 1, s]])
        // Distinct steps keep the final donor worth borrowing, even
        // with a lag palette in the local frame.
        .chain((1..=256).map(|s| [3, 2, (s * s) << 32]))
        .collect();
    let rows = prepare(&dir, &keys);
    assert_eq!(build(&dir, true, false, 0, Some(100)), None);
    assert!(!dir.join("pos").exists());
    let id = build(&dir, true, true, 0, Some(100)).unwrap();
    let (_, frames) = check(&dir, &rows, id, true);
    assert_eq!(
        frames
            .iter()
            .filter(|f| f.len() == shared::REFERENCE)
            .count(),
        1
    );
    let id = build(&dir, true, false, usize::MAX, None).unwrap();
    assert_eq!(check(&dir, &rows, id, false).1, frames);
    assert_eq!(build(&dir, false, true, usize::MAX, Some(0)), None);
    assert!(!dir.join("pos").exists());
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn one_delta_can_make_a_local_frame_cheaper_than_one_more_read() {
    use crate::disk_index::write_index_format;
    let dir = directory("lag-price");
    let pos: Vec<_> = (1..=256u64).map(|s| [3, 2, s << 40].map(TermId)).collect();
    for version in [IndexVersion::V17, IndexVersion::V18] {
        for (name, order) in [("pso", [0, 2, 1]), ("osp", [1, 2, 0])] {
            write_index_format(
                File::create(dir.join(name)).unwrap(),
                pos.len() as u64,
                pos.iter().map(|row| Ok(order.map(|i: usize| row[i]))),
                version,
            ).unwrap();
        }
        let weighted = build(&dir, true, true, 0, Some(100));
        if version == IndexVersion::V18 {
            assert_eq!(version.encode(&pos).unwrap().len(), 27 + 11);
            assert_eq!(weighted, None);
            assert!(!dir.join("pos").exists());
        } else {
            let (_, frames) = check(&dir, &pos, weighted.unwrap(), true);
            assert_eq!(frames[0].len(), shared::REFERENCE);
        }
        // The unpriced reader must still be able to use the donor.
        let id = build(&dir, true, true, 0, None).unwrap();
        let (_, frames) = check(&dir, &pos, id, true);
        assert_eq!(frames[0].len(), shared::REFERENCE);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn refusal_and_changed_source_do_not_publish_a_completed_output() {
    let dir = directory("refuse");
    let keys: Vec<_> = (1..=800).map(|s| [2, 1, s]).collect();
    prepare(&dir, &keys);
    let policy = Policy {
        ordered: true,
        stage_limit: 0,
        price: Price::new(None, 0),
        trace: true,
    };
    let (osp, ranges) = sources(&dir);
    assert_eq!(policy.build(&dir, osp, ranges, true, 4096).unwrap(), None);
    assert!(!dir.join("pos").exists());
    let (osp, ranges) = sources(&dir);
    let (_, version) = encoding(&osp).unwrap();
    let mut plan = Plan::new(osp.block_count(), 0).unwrap();
    plan.collect(&osp, ranges.clone(), true, version, policy.price)
        .unwrap();
    let path = dir.join("osp");
    let mut bytes = fs::read(&path).unwrap();
    bytes[HEADER as usize + 1] ^= 1;
    fs::write(path, bytes).unwrap();
    let out = File::create(dir.join("partial")).unwrap();
    assert!(plan.replay(&osp, ranges, version, true, &out).is_err());
    fs::remove_dir_all(dir).unwrap();
}
