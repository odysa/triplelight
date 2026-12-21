use super::super::{DiskIndex, IndexVersion, encode_index_body, index_header};
use super::*;
use crate::block_codec::Policy;
use std::{fs, path::PathBuf};

fn path(label: &str) -> PathBuf {
    std::env::temp_dir().join(format!("tl-fence-{label}-{}", std::process::id()))
}

const V5: IndexVersion = IndexVersion::V5(Packing::Standard);
const V6: IndexVersion = IndexVersion::V6(Policy::All);

fn image(version: IndexVersion, rows: &[[TermId; 3]], packed: bool) -> (Vec<u8>, usize) {
    let mut header = index_header::<3>(rows.len() as u64, version);
    header[..8].copy_from_slice(version.magic::<3>());
    let header = select(header, packed);
    let mut bytes = header.to_vec();
    let (_, meta) = encode_index_body(&mut bytes, rows.iter().copied().map(Ok), version).unwrap();
    let start = bytes.len();
    write(&mut bytes, header, &meta).unwrap();
    (bytes, start)
}

fn keys(n: u64) -> Vec<[TermId; 3]> {
    (1..=n)
        .map(|i| [i, 1 + (i % 3), (i << 11) | ((i % 4) << 60)].map(TermId))
        .collect()
}

#[test]
fn versions_tails_and_physical_offsets() {
    let file = path("roundtrip");
    for n in [
        0,
        1,
        31 * 256,
        31 * 256 + 1,
        32 * 256,
        256 * 256,
        256 * 256 + 1,
        257 * 256 + 99,
    ] {
        let rows = keys(n);
        for version in [IndexVersion::V3, IndexVersion::V4, V5, V6] {
            let (plain, end) = image(version, &rows, false);
            let (compact, offset) = image(version, &rows, true);
            assert_eq!(end, offset);
            assert_eq!(&plain[8..end], &compact[8..end]);
            if n.div_ceil(BLOCK_ROWS) >= MIN_FRAMES && version.crc32c() {
                assert!(compact.len() < plain.len());
                assert_ne!(&plain[..8], &compact[..8]);
            } else {
                assert_eq!(plain, compact);
            }
            fs::write(&file, &compact).unwrap();
            let idx = DiskIndex::<3>::open(&file).unwrap();
            idx.validate().unwrap();
            assert_eq!(idx.len(), n);
            if n > 0 {
                for p in [0, n / 2, n - 1] {
                    assert_eq!(idx.get(p).unwrap(), rows[p as usize]);
                }
            }
        }
    }
    for v in [IndexVersion::V3, IndexVersion::V4, V5] {
        let header = index_header::<4>(1_000_000, v);
        assert_eq!(select(header, true), header);
    }
    fs::remove_file(file).unwrap();
}

#[test]
fn mixed_projected_pages_preserve_physical_slots_and_donor_offsets() {
    let dir = path("shared");
    fs::create_dir(&dir).unwrap();
    let n = 256 * 34 + 61;
    let osp: Vec<_> = (1..=n).map(|s| [TermId(1), TermId(s), TermId(2)]).collect();
    let pos: Vec<_> = osp.iter().map(|&[o, s, p]| [p, o, s]).collect();
    for version in [V5, V6] {
        for packed_source in [false, true] {
            let (donor, _) = image(version, &osp, packed_source);
            fs::write(dir.join("osp"), donor).unwrap();
            let source = DiskIndex::<3>::open(dir.join("osp")).unwrap();
            for packed_pos in [false, true] {
                let mut header = index_header::<3>(n, version);
                header[..8].copy_from_slice(if version == V5 {
                    shared::MAGIC
                } else {
                    shared::ADAPTIVE
                });
                let header = select(header, packed_pos);
                let mut bytes = header.to_vec();
                let mut meta = vec![];
                for (i, frame) in pos.chunks(256).enumerate().rev() {
                    let payload = if i % 2 == 0 {
                        source
                            .reference(i as u64 * BLOCK_ROWS, frame, None)
                            .unwrap()
                            .unwrap()
                            .to_vec()
                    } else {
                        version.encode(frame).unwrap()
                    };
                    bytes.extend_from_slice(&payload);
                    for term in frame.last().unwrap() {
                        meta.extend_from_slice(&term.0.to_le_bytes());
                    }
                    meta.extend_from_slice(&block_codec::crc32c(&payload).to_le_bytes());
                    meta.extend_from_slice(&(payload.len() as u32).to_le_bytes());
                    meta.extend_from_slice(&(i as u32).to_le_bytes());
                }
                write(&mut bytes, header, &meta).unwrap();
                fs::write(dir.join("pos"), &bytes).unwrap();
                let index = DiskIndex::<3>::open(dir.join("pos")).unwrap();
                index.validate().unwrap();
                for (i, frame) in pos.chunks(256).enumerate() {
                    assert_eq!(
                        index
                            .block_slice_uncached(i as u64 * BLOCK_ROWS, n)
                            .unwrap(),
                        frame
                    );
                }
                assert_eq!(
                    index
                        .seek_value(&[TermId(2), TermId(1)], TermId(266))
                        .unwrap(),
                    Some(TermId(266))
                );
                // The directory checksum can be valid while two physical frames point at one logical slot.
                meta[32..36].copy_from_slice(&0u32.to_le_bytes());
                let mut invalid = header.to_vec();
                let dir_len = if packed_pos {
                    u64::from_le_bytes(
                        bytes[bytes.len() - 40..bytes.len() - 32]
                            .try_into()
                            .unwrap(),
                    ) as usize
                } else {
                    meta.len()
                };
                invalid.extend_from_slice(&bytes[24..bytes.len() - 32 - dir_len]);
                write(&mut invalid, header, &meta).unwrap();
                fs::write(dir.join("bad"), invalid).unwrap();
                assert!(DiskIndex::<3>::open(dir.join("bad")).is_err());
            }
        }
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn malformed_headers_cumulative_offsets_slots_and_trailing_data_fail_closed() {
    let file = path("damaged");
    let (valid, start) = image(V6, &keys(33 * 256), true);
    let tail = valid.len() - 40;
    let reject = |mut bytes: Vec<u8>, seal: bool| {
        if seal {
            let at = bytes.len() - 32;
            let digest = Sha256::new()
                .chain_update(&bytes[..24])
                .chain_update(&bytes[start..at])
                .finalize();
            bytes[at..].copy_from_slice(&digest);
        }
        fs::write(&file, bytes).unwrap();
        assert!(DiskIndex::<3>::open(&file).is_err());
    };
    let mut corrupt = valid.clone();
    corrupt[start + 3] ^= 1;
    reject(corrupt, false);
    for (at, data) in [
        (0, *b"RDFIDX99"),
        (0, *b"RDFPOS11"),
        (0, *b"RDFPOS12"),
        (0, *MAGIC_V6),
        (8, u64::MAX.to_le_bytes()),
        (16, 8u64.to_le_bytes()),
        (8, 1u64.to_le_bytes()),
        (tail, u64::MAX.to_le_bytes()),
        (tail, 0u64.to_le_bytes()),
        (start + 2, u64::MAX.to_le_bytes()),
        (start + 2, 0u64.to_le_bytes()),
        (start + 34, 0u64.to_le_bytes()),
        (start + 34, 2u64.to_le_bytes()),
        (start + 34, u64::MAX.to_le_bytes()),
    ] {
        let mut broken = valid.clone();
        broken[at..at + 8].copy_from_slice(&data);
        reject(broken, true);
    }
    for length in [0u16, 44, u16::MAX] {
        let mut broken = valid.clone();
        broken[start..start + 2].copy_from_slice(&length.to_le_bytes());
        reject(broken, true);
    }
    let mut disguised = valid.clone();
    let first_length = u64::from_le_bytes(disguised[start + 2..start + 10].try_into().unwrap());
    disguised[start + 2..start + 10].copy_from_slice(&(first_length - 1).to_le_bytes());
    disguised[start + 2 + 45] |= 1;
    reject(disguised, true);
    let mut trailing = valid.clone();
    trailing.insert(tail, 255);
    let new_length = (tail + 1 + 8 - start) as u64;
    trailing[tail + 1..tail + 9].copy_from_slice(&new_length.to_le_bytes());
    reject(trailing, true);
    let mut short = valid.clone();
    short.remove(tail - 1);
    short[tail - 1..tail + 7].copy_from_slice(&(new_length - 2).to_le_bytes());
    reject(short, true);
    // CRC validation of the physical payload remains on demand.
    let mut broken = valid;
    broken[24] ^= 1;
    fs::write(&file, broken).unwrap();
    let index = DiskIndex::<3>::open(&file).unwrap();
    assert!(index.get(0).is_err());
    fs::remove_file(file).unwrap();
}

#[test]
fn maximal_lane_widths_keep_the_storage_bound() {
    for n in [32, 33, 255, 256, 257, 513] {
        let mut bytes = vec![];
        for i in 0..n {
            let v = if i % 2 == 0 { 1 } else { u64::MAX };
            for _ in 0..3 {
                bytes.extend_from_slice(&v.to_le_bytes());
            }
            bytes.extend_from_slice(&[1; 4]);
            bytes.extend_from_slice(&(MAX_FRAME as u32).to_le_bytes());
            let slot = if i % 2 == 0 { 0 } else { u32::MAX };
            bytes.extend_from_slice(&slot.to_le_bytes());
        }
        let mut len = 0;
        encode_pages(&bytes, |chunk| {
            len += chunk.len();
            Ok(())
        })
        .unwrap();
        assert!(len < bytes.len());
    }
}
