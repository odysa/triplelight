mod clipped;
mod overlap;
mod roles;
mod single;
mod spare;
mod split;
mod target_charge;
mod window;

use super::*;
use crate::{
    block_codec,
    disk_index::{IndexVersion, write_index_format, write_index_v2},
};
use std::{
    cell::Cell,
    fs,
    io::ErrorKind,
    os::unix::fs::FileExt,
    panic::{AssertUnwindSafe, catch_unwind},
};

fn key(i: u64) -> Key {
    [TermId(1), TermId(i)]
}
type Row = [TermId; 3];
const V5: IndexVersion = IndexVersion::V5(block_codec::Packing::Standard);

fn rows(i: u64, ids: impl Iterator<Item = u64>) -> impl Iterator<Item = Row> {
    ids.map(move |x| [TermId(1), TermId(i), TermId(x)])
}

fn index(
    data: &[Row],
    version: Option<IndexVersion>,
    mode: Mode,
    limit: usize,
) -> (DiskIndex, fs::File) {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "packed-tail-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let mut file = fs::OpenOptions::new()
        .write(true)
        .read(true)
        .create_new(true)
        .open(&path)
        .unwrap();
    match version {
        Some(v) => write_index_format(
            &mut file,
            data.len() as u64,
            data.iter().copied().map(Ok),
            v,
        ),
        None => write_index_v2(&mut file, data.iter().copied()),
    }
    .unwrap();
    let mut result = DiskIndex::<3>::open(&path).unwrap();
    fs::remove_file(path).unwrap();
    result.packed = Some(Box::new(Pool::new(mode, Shape::Dense, limit)));
    (result, file)
}

fn pair(index: &DiskIndex) -> impl ExactSizeIterator<Item = (&DiskIndex, Key)> {
    [(index, key(1)), (index, key(2))].into_iter()
}

#[test]
fn all_widths_and_extreme_ids_roundtrip_and_reject_corruption() {
    for width in 8..=32 {
        let step = 1u64 << (width - 8);
        for start in [1, 64, 113, u64::MAX - 255 * step] {
            let data: Vec<_> = rows(1, (0..256).map(|i| start + i * step)).collect();
            let bytes = block_codec::encode(&data, false, block_codec::Packing::Standard).unwrap();
            assert!(block_codec::plain_tail(&bytes, data[255][2]));
            assert_eq!(bytes[26], width);
            let mut actual = vec![];
            let last = data[255];
            block_codec::tail_words(&bytes, None, last, &mut |word, mut bits| {
                while bits != 0 {
                    actual.push(TermId((word << 6) + u64::from(bits.trailing_zeros())));
                    bits &= bits - 1;
                }
                Ok(())
            })
            .unwrap();
            assert_eq!(actual, data.iter().map(|r| r[2]).collect::<Vec<_>>());
            let fails = |buf: &[u8], prev, end| {
                let e = block_codec::tail_words(buf, prev, end, &mut |_, _| Ok(())).unwrap_err();
                assert_eq!(e.kind(), ErrorKind::InvalidData);
            };
            fails(&bytes, Some(data[0]), last);
            fails(&bytes, Some([TermId(2), TermId(1), TermId(1)]), last);
            fails(&bytes, None, data[254]);
            fails(&bytes[..bytes.len() - 1], None, last);
            fails(&bytes[..26], None, last);
            let mut bad = bytes.clone();
            bad[27..35].fill(0);
            fails(&bad, None, last);
            let mut bad = bytes.clone();
            bad[16..24].fill(0xff);
            fails(&bad, None, last);
            let mut bad = bytes.clone();
            bad[8..16].fill(0);
            fails(&bad, None, last);
            let mut bad = bytes.clone();
            bad[26] |= 0x80;
            fails(&bad, None, last);
        }
    }
}

#[test]
fn ordered_projection_checks_each_version_and_both_fences() {
    use crate::disk_index::reader::TailSource;
    let data = rows(1, (0..580u64).map(|i| 1 + 2 * i + (i / 43) * 20_000_000))
        .chain(rows(2, 1..16))
        .collect::<Vec<_>>();
    for (version, want) in [
        (None, None),
        (Some(IndexVersion::V3), None),
        (Some(IndexVersion::V4), None),
        (Some(V5), None),
        (
            Some(IndexVersion::V6(block_codec::Policy::Gap)),
            Some(TailSource::Gap),
        ),
        (
            Some(IndexVersion::V6(block_codec::Policy::Dictionary)),
            Some(TailSource::Plain),
        ),
        (
            Some(IndexVersion::V6(block_codec::Policy::All)),
            Some(TailSource::Gap),
        ),
    ] {
        let (mut idx, file) = index(&data, version, Mode::Full, 1 << 20);
        assert_eq!(idx.supports_projected_tail(), want.is_some());
        let mut tail = [TermId(0); 256];
        for i in [0, 1, 2] {
            let meta = idx.blocks[i];
            let mut bytes = vec![0; meta.length as usize];
            file.read_exact_at(&mut bytes, meta.offset).unwrap();
            let result = idx.project_tail(i, &bytes, key(1), &mut tail).unwrap();
            assert_eq!(result, if i == 2 { None } else { want });
            if result.is_some() {
                assert!(
                    tail.iter()
                        .eq(data[i * 256..(i + 1) * 256].iter().map(|row| &row[2]))
                );
                assert_eq!(
                    idx.project_tail(i, &bytes, key(3), &mut tail).unwrap(),
                    None
                );
                assert!(
                    idx.project_tail(i, &bytes[..bytes.len() - 1], key(1), &mut tail)
                        .is_err()
                );
                let last = idx.last_keys[i][2];
                idx.last_keys[i][2].0 += 1;
                assert!(idx.project_tail(i, &bytes, key(1), &mut tail).is_err());
                idx.last_keys[i][2] = last;
                if i == 1 {
                    idx.last_keys[0] = data[256];
                    assert!(idx.project_tail(1, &bytes, key(1), &mut tail).is_err());
                    idx.last_keys[0] = data[255];
                }
                bytes[0] ^= 1;
                assert!(idx.project_tail(i, &bytes, key(1), &mut tail).is_err());
            }
        }
    }
}

#[test]
fn ordered_lanes_preserve_rotation_nonminimal_width_and_final_padding_checks() {
    use crate::block_codec::{Format, Packing, Policy};
    for n in [1, 2, 17, 57, 63, 64, 97, 199, 255, 256] {
        let mut data = rows(1, (0..n as u64).map(|i| i + 1 + ((i / 19) << 60))).collect::<Vec<_>>();
        for order in [2, 1] {
            if order == 1 {
                for [a, b, c] in &mut data {
                    (*a, *b, *c) = (*b, *c, *a);
                }
            }
            let key = if order == 1 {
                [data[0][2], data[0][0]]
            } else {
                [data[0][0], data[0][1]]
            };
            for (codec, bytes) in [
                (Format::Adaptive, Policy::All.encode(&data).unwrap()),
                (Format::Adaptive, Policy::Gap.encode(&data).unwrap()),
                (
                    Format::Rotated(Packing::Fast),
                    block_codec::encode(&data, true, Packing::Fast).unwrap(),
                ),
                (
                    Format::Rotated(Packing::Standard),
                    block_codec::encode(&data, true, Packing::Standard).unwrap(),
                ),
            ] {
                let mut ids = vec![TermId(0); n];
                let mut project = |bytes: &[u8]| {
                    if order == 1 {
                        codec.ordered_lane::<1>(bytes, key, &mut ids)
                    } else {
                        codec.ordered_lane::<2>(bytes, key, &mut ids)
                    }
                };
                assert!(project(&bytes[..bytes.len() - 1]).is_err());
                let mut long = bytes.clone();
                long.push(0);
                assert!(project(&long).is_err());
                assert!(project(&bytes).unwrap().is_some());
                assert!(ids.iter().eq(data.iter().map(|row| &row[order])));
            }
        }
    }
    let codec = Format::Adaptive;
    let mut out = [TermId(0); 3];
    let mut bytes = block_codec::encode(
        &rows(1, 5..=7).collect::<Vec<_>>(),
        false,
        Packing::Standard,
    )
    .unwrap();
    // Same values relative to a smaller base with a wider valid lane.
    bytes[16] = 1;
    bytes[26] = 3;
    bytes[27] = 4 | 5 << 3 | 2 << 6;
    bytes.push(1);
    assert_eq!(
        codec.ordered_lane::<2>(&bytes, key(1), &mut out).unwrap(),
        Some(false)
    );
    assert_eq!(out, [TermId(5), TermId(6), TermId(7)]);
    bytes[28] |= 2;
    assert!(codec.ordered_lane::<2>(&bytes, key(1), &mut out).is_err());
}

#[test]
fn direct_masks_require_unshared_v5_even_when_the_lane_bytes_would_fit() {
    // Include a V6 frame whose fallback encoding is also a plain FOR
    // lane. A width check alone cannot establish the file version.
    let data = rows(1, 1..=256).collect::<Vec<_>>();
    for v in [
        None,
        Some(IndexVersion::V3),
        Some(IndexVersion::V4),
        Some(V5),
        Some(IndexVersion::V5(block_codec::Packing::Fast)),
        Some(IndexVersion::V6(block_codec::Policy::All)),
        Some(IndexVersion::V6(block_codec::Policy::Dictionary)),
    ] {
        let (idx, file) = index(&data, v, Mode::Full, 1 << 18);
        if v == Some(IndexVersion::V6(block_codec::Policy::Dictionary)) {
            let mut bytes = vec![0; idx.blocks[0].length as usize];
            file.read_exact_at(&mut bytes, idx.blocks[0].offset)
                .unwrap();
            assert!(block_codec::plain_tail(&bytes, data[255][2]));
        }
        let mut actual = vec![];
        let frames = idx
            .fold_tail(key(1), 0..256, true, &|| {}, |frame| {
                frame.words(|word, mut bits| {
                    while bits != 0 {
                        actual.push((word << 6) + u64::from(bits.trailing_zeros()));
                        bits &= bits - 1;
                    }
                    Ok(())
                })
            })
            .unwrap();
        assert_eq!(frames, usize::from(matches!(v, Some(IndexVersion::V5(_)))));
        assert_eq!(actual, (1..=256).collect::<Vec<_>>());
    }
}

#[test]
fn legal_wider_lanes_are_repacked_within_the_directory_bound() {
    let data = rows(1, 1..=2048)
        .chain(rows(2, 1..=2048))
        .collect::<Vec<_>>();
    let (mut idx, file) = index(&data, Some(V5), Mode::Full, 1 << 18);
    idx.packed.as_mut().unwrap().shape = Shape::Sparse;
    // V5 only requires a decodable lane. Rewrite all interior frames of
    // the first posting with exact minima but unnecessarily wide offsets.
    // Copying these bodies would overrun the sparse reservation.
    for i in 1..7 {
        let block = &mut idx.blocks[i];
        let mut bytes = vec![0; 27];
        file.read_exact_at(&mut bytes, block.offset).unwrap();
        assert_eq!(bytes[26], 8);
        bytes[26] = 32;
        bytes.extend((0..256u32).flat_map(u32::to_le_bytes));
        block.offset = file.metadata().unwrap().len();
        block.length = bytes.len() as u32;
        block.checksum = block_codec::crc32c(&bytes);
        file.write_all_at(&bytes, block.offset).unwrap();
        assert_eq!(
            idx.read_block(i as u64).unwrap(),
            data[i * 256..(i + 1) * 256]
        );
    }
    let mut ids = vec![];
    let count = intersect_postings(pair(&idx), &|| {}, Some(&mut |x| ids.push(x))).unwrap();
    assert_eq!(count, Some(2048));
    assert_eq!(ids, (1..=2048).map(TermId).collect::<Vec<_>>());
}

#[test]
fn overlap_across_unaligned_blocks_all_versions_and_modes() {
    for shape in [Shape::Dense, Shape::Sparse] {
        let data: Vec<_> = rows(1, 15..2280)
            .chain(rows(2, (117..2510).step_by(2)))
            .chain(rows(3, (80..2487).step_by(3)))
            .collect();
        for mode in [Mode::Decoded, Mode::Stream, Mode::Reuse, Mode::Full] {
            for v in [
                None,
                Some(IndexVersion::V3),
                Some(IndexVersion::V4),
                Some(V5),
                Some(IndexVersion::V5(block_codec::Packing::Fast)),
                Some(IndexVersion::V6(block_codec::Policy::All)),
            ] {
                let (mut idx, _) = index(&data, v, mode, 1 << 19);
                idx.packed.as_mut().unwrap().shape = shape;
                for n in 2u32..=8 {
                    let lists = || (0..n).map(|i| (&idx, key(u64::from(i % 3 + 1))));
                    let expected = (117..2280)
                        .step_by(2)
                        .filter(|x| n == 2 || (x - 80) % 3 == 0)
                        .map(TermId)
                        .collect::<Vec<_>>();
                    let mut seen = vec![];
                    let count =
                        intersect_tails(&[], lists(), &|| {}, Some(&mut |x| seen.push(x))).unwrap();
                    assert_eq!(seen, expected);
                    assert_eq!(count, Some(expected.len() as u64));
                    assert_eq!(intersect_tails(&[], lists(), &|| {}, None).unwrap(), count);
                }
                let pool = idx.packed.as_ref().unwrap();
                assert_eq!(
                    pool.lookup(key(1)).unwrap().is_some(),
                    matches!(mode, Mode::Reuse | Mode::Full)
                );
                idx.clear_cache().unwrap();
                assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
            }
        }
    }
}

#[test]
fn singleton_emits_exactly_the_prefix_across_frames_and_with_cache_hits() {
    let data = rows(1, 1..=113)
        .chain(rows(2, (0..10_001u64).map(|i| 29 + 3 * i)))
        .chain(rows(3, 1..=2))
        .collect::<Vec<_>>();
    for version in [
        None,
        Some(IndexVersion::V3),
        Some(IndexVersion::V4),
        Some(V5),
        Some(IndexVersion::V6(block_codec::Policy::All)),
    ] {
        let (mut idx, _) = index(&data, version, Mode::Full, 1 << 20);
        for shape in [Shape::Dense, Shape::Sparse] {
            idx.packed = Some(Box::new(Pool::new(Mode::Full, shape, 2 << 20)));
            for resident in [false, true] {
                if resident {
                    assert_eq!(
                        intersect_tails(&[], [(&idx, key(2)); 2].into_iter(), &|| {}, None)
                            .unwrap(),
                        Some(10_001)
                    );
                }
                let calls = Cell::new(0usize);
                let check = || calls.set(calls.get() + 1);
                for (prefix, n) in [(1, 113), (2, 10_001), (3, 2), (4, 0)] {
                    let run = |emit| {
                        intersect_tails(&[], [(&idx, key(prefix))].into_iter(), &check, emit)
                    };
                    let want = data
                        .iter()
                        .filter_map(|r| (r[1] == TermId(prefix)).then_some(r[2]));
                    let mut values = vec![];
                    assert_eq!(run(None).unwrap(), Some(n));
                    assert_eq!(run(Some(&mut |id| values.push(id))).unwrap(), Some(n));
                    assert!(values.iter().copied().eq(want));
                }
                assert!(calls.get() >= 10);
                let pool = idx.packed.as_ref().unwrap();
                assert_eq!(pool.lookup(key(2)).unwrap().is_some(), resident);
                calls.set(0);
                let cancel = || {
                    check();
                    assert!(calls.get() < 3);
                };
                let stopped = catch_unwind(AssertUnwindSafe(|| {
                    let _ = intersect_tails(
                        &[],
                        [(&idx, key(2))].into_iter(),
                        &cancel,
                        Some(&mut |_| {}),
                    );
                }));
                assert!(stopped.is_err());
                assert!(pool.resident().is_ok());
                if !resident {
                    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
                }
            }
        }
        idx.packed = None;
        assert_eq!(
            intersect_tails(
                &[],
                [(&idx, key(2))].into_iter(),
                &|| {},
                Some(&mut |_| panic!())
            )
            .unwrap(),
            None
        );
    }
}

#[test]
fn invalid_late_frame_fails_even_after_singleton_output() {
    let data = rows(1, 1..=2048).collect::<Vec<_>>();
    let (idx, file) = index(&data, Some(V5), Mode::Full, 1 << 20);
    let mut byte = [0];
    let at = idx.blocks[3].offset + 27;
    file.read_exact_at(&mut byte, at).unwrap();
    file.write_all_at(&[byte[0] ^ 1], at).unwrap();
    let mut output = vec![];
    let error = intersect_tails(
        &[],
        [(&idx, key(1))].into_iter(),
        &|| {},
        Some(&mut |id| output.push(id)),
    )
    .unwrap_err();
    assert_eq!(error.kind(), ErrorKind::InvalidData);
    assert_eq!(output.len(), 3 * 256);
    assert!(
        idx.packed
            .as_ref()
            .unwrap()
            .lookup(key(1))
            .unwrap()
            .is_none()
    );
}

#[test]
fn disjoint_mixed_indexes_and_skew_are_safe() {
    let a: Vec<_> = rows(1, 1..1025)
        .chain(rows(2, 1..60000))
        .chain(rows(3, (1..45000).step_by(70)))
        .collect();
    let b: Vec<_> = rows(1, 2000..3200)
        .chain(rows(2, (1..1025).step_by(2)))
        .collect();
    let (idx, _) = index(&a, Some(V5), Mode::Full, 1 << 19);
    let (other, _) = index(&b, Some(V5), Mode::Full, 1 << 19);
    for k in [2, 3, 4] {
        let plans = [(&idx, key(1)), (&idx, key(k))];
        assert_eq!(
            intersect_tails(&[], plans.into_iter(), &|| {}, Some(&mut |_| panic!())).unwrap(),
            None
        );
        assert!(
            idx.packed
                .as_ref()
                .unwrap()
                .lookup(key(1))
                .unwrap()
                .is_none()
        );
    }
    for (k, n) in [(1, 0), (2, 512)] {
        let plans = [(&idx, key(1)), (&other, key(k))];
        assert_eq!(
            intersect_tails(&[], plans.into_iter(), &|| {}, None).unwrap(),
            Some(n)
        );
    }
    assert_eq!(
        intersect_tails(&[], [(&idx, key(1)); 9].into_iter(), &|| {}, None).unwrap(),
        None
    );
    assert_eq!(
        intersect_tails(&[], [(&idx, key(1))].into_iter(), &|| {}, None).unwrap(),
        Some(1024)
    );
    let (tiny, _) = index(&b, Some(V5), Mode::Full, 128);
    assert_eq!(
        intersect_tails(
            &[],
            [(&tiny, key(1))].into_iter(),
            &|| {},
            Some(&mut |_| panic!())
        )
        .unwrap(),
        None
    );
    assert_eq!(
        intersect_tails(&[], pair(&tiny), &|| {}, Some(&mut |_| panic!())).unwrap(),
        None
    );
}

#[test]
fn resident_successor_filter_and_collection_agree_with_cursor_across_long_gap() {
    for shape in [Shape::Dense, Shape::Sparse] {
        let origin = u64::MAX - 24575;
        let xs: Vec<u64> = (origin..origin + 1500)
            .chain((u64::MAX - 1024..=u64::MAX).step_by(4))
            .collect();
        let data: Vec<_> = rows(1, xs.iter().copied())
            .chain(rows(2, xs.iter().copied()))
            .collect();
        let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 18);
        idx.packed.as_mut().unwrap().shape = shape;
        let expected = xs.iter().copied().map(TermId).collect::<Vec<_>>();
        assert_eq!(
            intersect_tails(&[], pair(&idx), &|| {}, None).unwrap(),
            Some(xs.len() as u64)
        );
        let mut probe = idx.query_probe();
        let mut baseline = idx.cursor();
        let targets = std::iter::once(TermId(0))
            .chain((origin - 1..=u64::MAX).step_by(7).map(TermId))
            .collect::<Vec<_>>();
        for k in [1, 2, 3, 1] {
            let prefix = key(k);
            for &t in targets.iter().chain(targets.iter().rev()) {
                assert_eq!(
                    probe.seek(&prefix, t).unwrap(),
                    baseline.seek(&prefix, t).unwrap()
                );
            }
            assert_eq!(
                probe.count(&prefix).unwrap(),
                baseline.count(&prefix).unwrap()
            );
        }
        let mut out = vec![TermId(0)];
        assert!(!probe.collect_tail(&key(1), xs.len() - 1, &mut out).unwrap());
        assert!(out.is_empty());
        assert!(probe.collect_tail(&key(1), xs.len(), &mut out).unwrap());
        assert_eq!(out, expected);
        out.clear();
        assert!(
            probe
                .intersect_tail(&key(1), &targets, &mut |x| out.push(x))
                .unwrap()
        );
        assert_eq!(
            out,
            targets
                .into_iter()
                .filter(|x| expected.binary_search(x).is_ok())
                .collect::<Vec<_>>()
        );
        out.clear();
        probe
            .visit(&key(1), &mut |x| {
                if out.is_empty() {
                    idx.clear_cache().unwrap();
                }
                out.push(x)
            })
            .unwrap();
        assert_eq!(out, expected);
        let pool = idx.packed.as_ref().unwrap();
        assert!(pool.available.load(Ordering::Relaxed) < pool.limit);
        drop(probe);
        assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
    }
}

#[test]
fn malformed_frames_and_cancellation_never_publish_partial_masks() {
    for shape in [Shape::Dense, Shape::Sparse] {
        let data: Vec<_> = rows(1, 1..4097).chain(rows(2, 1..4097)).collect();
        let (mut idx, file) = index(&data, Some(V5), Mode::Full, 1 << 18);
        idx.packed.as_mut().unwrap().shape = shape;
        let pool = idx.packed.as_ref().unwrap();
        let calls = Cell::new(0);
        assert!(
            catch_unwind(AssertUnwindSafe(|| {
                let _ = intersect_tails(
                    &[],
                    pair(&idx),
                    &|| {
                        calls.set(calls.get() + 1);
                        assert!(calls.get() < 4);
                    },
                    None,
                );
            }))
            .is_err()
        );
        assert!(pool.lookup(key(1)).unwrap().is_none());
        assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);

        assert_eq!(
            intersect_tails(&[], pair(&idx), &|| {}, None).unwrap(),
            Some(4096)
        );
        let b = idx.blocks[3];
        let mut dirty = vec![0; b.length as usize];
        file.read_exact_at(&mut dirty, b.offset).unwrap();
        dirty[90] ^= 0x01;
        file.write_all_at(&dirty, b.offset).unwrap();
        idx.clear_cache().unwrap();
        let run = |index: &DiskIndex| {
            intersect_tails(&[], pair(index), &|| {}, Some(&mut |_| panic!())).unwrap_err()
        };
        let err = run(&idx);
        assert!(err.to_string().contains("checksum"));
        assert!(pool.lookup(key(1)).unwrap().is_none());
        idx.blocks[3].checksum = block_codec::crc32c(&dirty);
        assert_eq!(run(&idx).kind(), ErrorKind::InvalidData);
        assert!(pool.lookup(key(1)).unwrap().is_none());
    }
}

#[test]
fn eviction_and_clear_respect_pinned_charges_and_racing_readers() {
    let data: Vec<_> = (1..=48).flat_map(|k| rows(k, 1..1025)).collect();
    let (idx, _) = index(&data, Some(V5), Mode::Full, 1 << 15);
    let pool = idx.packed.as_ref().unwrap();
    let seed = idx
        .project(idx.plan(key(1), &|| {}).unwrap().unwrap(), &|| {})
        .unwrap()
        .unwrap();
    std::thread::scope(|s| {
        for start in [2, 13] {
            let index = &idx;
            s.spawn(move || {
                for k in start..48 {
                    let plans = [(index, key(k)), (index, key(k + 1))];
                    assert_eq!(
                        intersect_tails(&[], plans.into_iter(), &|| {}, None).unwrap(),
                        Some(1024)
                    );
                }
            });
        }
    });
    assert!(Arc::ptr_eq(&pool.lookup(key(1)).unwrap().unwrap(), &seed));
    idx.clear_cache().unwrap();
    assert_eq!(
        pool.available.load(Ordering::Relaxed),
        pool.limit - seed._charge.bytes
    );
    drop(seed);
    let plan = idx.plan(key(2), &|| {}).unwrap().unwrap();
    let pending = idx
        .project(plan, &|| idx.clear_cache().unwrap())
        .unwrap()
        .unwrap();
    assert!(pool.lookup(key(2)).unwrap().is_none());
    drop(pending);
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn mixed_sparse_and_dense_leapfrog_matches_independent_integer_intersection() {
    let stride = [4, 47, 59];
    let bound = 110_000;
    let data: Vec<_> = stride
        .iter()
        .enumerate()
        .flat_map(|(i, &step)| rows(i as u64 + 1, (1..bound).step_by(step)))
        .collect();
    let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 20);
    idx.packed.as_mut().unwrap().shape = Shape::Adaptive;
    for order in [[1, 2, 3], [3, 1, 2], [2, 3, 1]] {
        for n in 2..=3 {
            let mut out = vec![];
            let plans = || order[..n].iter().map(|&i| (&idx, key(i)));
            let expected: Vec<_> = (1..bound)
                .filter(|&x| {
                    order[..n]
                        .iter()
                        .all(|&i| (x - 1) % stride[i as usize - 1] as u64 == 0)
                })
                .map(TermId)
                .collect();
            let count = intersect_tails(&[], plans(), &|| {}, Some(&mut |x| out.push(x))).unwrap();
            assert_eq!(out, expected);
            assert_eq!(count, Some(expected.len() as u64));
            assert_eq!(intersect_tails(&[], plans(), &|| {}, None).unwrap(), count);
        }
    }
    let pool = idx.packed.as_ref().unwrap();
    assert!(matches!(
        pool.lookup(key(1)).unwrap().unwrap().tail,
        Tail::Dense(_)
    ));
    assert!(matches!(
        pool.lookup(key(3)).unwrap().unwrap().tail,
        Tail::Sparse(_)
    ));
}

#[test]
fn sparse_edges_singletons_wide_holes_and_overwide_fallback() {
    let hi = u64::MAX;
    let lo = hi - u64::from(u32::MAX);
    for n in [512usize, 513, 514, 768, 769, 770] {
        let mut xs = (0..n).map(|i| lo + (i as u64 * 11)).collect::<Vec<_>>();
        xs[n - 1] = hi;
        let data: Vec<_> = rows(1, 1..256)
            .chain(rows(2, xs.iter().copied()))
            .chain(rows(3, xs.iter().copied()))
            .collect();
        let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 17);
        idx.packed.as_mut().unwrap().shape = Shape::Sparse;
        let mut output = vec![];
        let plans = [(&idx, key(2)), (&idx, key(3))];
        assert_eq!(
            intersect_tails(
                &[],
                plans.into_iter(),
                &|| {},
                Some(&mut |x| output.push(x.0))
            )
            .unwrap(),
            Some(n as u64)
        );
        assert_eq!(output, xs);
        let mut probe = idx.query_probe();
        for x in [0, lo, lo + 12, lo + 553, lo + 11111, hi - 1, hi] {
            assert_eq!(
                probe.seek(&key(2), TermId(x)).unwrap(),
                xs.iter().find(|&&id| id >= x).copied().map(TermId)
            );
        }
    }
    let data: Vec<_> = rows(1, 1..1025)
        .chain(rows(2, (1..1025).chain([hi])))
        .collect();
    let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 17);
    idx.packed.as_mut().unwrap().shape = Shape::Sparse;
    assert_eq!(
        intersect_tails(&[], pair(&idx), &|| {}, Some(&mut |_| panic!())).unwrap(),
        None
    );
}

#[test]
fn packed_prefix_bounds_reject_a_malformed_directory_and_return_all_charges() {
    let data: Vec<_> = rows(1, (1..10000).step_by(7))
        .chain(rows(2, (1..10000).step_by(11)))
        .collect();
    let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 18);
    idx.packed.as_mut().unwrap().shape = Shape::Sparse;
    idx.last_keys[2][2].0 += 1;
    let err = intersect_tails(&[], pair(&idx), &|| {}, Some(&mut |_| panic!())).unwrap_err();
    assert_eq!(err.kind(), ErrorKind::InvalidData);
    let pool = idx.packed.as_ref().unwrap();
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn shared_pos_handles_mixed_and_constant_two_source_frames() {
    use crate::disk_index::{shared, transpose_pos};
    let dir = std::env::temp_dir().join(format!("packed-osp-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let n = 65536u64;
    // A single leading OSP row follows both prefixes in POS. Every
    // internal POS block therefore needs 255 + 1 source rows.
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    for (o, step) in [(2, 3), (3, 6)] {
        osp.extend((1..=n).map(|i| [TermId(o), TermId(i * step), TermId(1)]));
    }
    let mut pso = osp.iter().map(|&[o, s, p]| [p, s, o]).collect::<Vec<_>>();
    pso.sort_unstable();
    for version in [V5, IndexVersion::V6(block_codec::Policy::All)] {
        for (name, data) in [("osp", &osp), ("pso", &pso)] {
            write_index_format(
                fs::File::create(dir.join(name)).unwrap(),
                data.len() as u64,
                data.iter().copied().map(Ok),
                version,
            )
            .unwrap();
        }
        transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
        let mut idx = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        assert_eq!(idx.blocks[3].length as usize, shared::REFERENCE);
        let (_, scratch) = idx.posting_span(3 * 256..5 * 256, 1 << 20).unwrap();
        let run = std::env::var("TL_PACKED_DONOR").as_deref() == Ok("run")
            && matches!(
                std::env::var("TL_PACKED_SOURCE").as_deref(),
                Ok("shared" | "all")
            );
        let expected = (34 << 10) + 2 * shared::REFERENCE + if run { 12342 } else { 0 };
        assert_eq!(scratch, expected);
        let mut ids = [TermId(0); 256];
        let project = |block: usize, ids: &mut [TermId; 256]| {
            let mut raw = [0; shared::REFERENCE];
            idx.file.read_exact_at(&mut raw, idx.blocks[block].offset)?;
            idx.project_tail(block, &raw, key(2), ids)
        };
        assert_eq!(project(0, &mut ids).unwrap(), None);
        assert_eq!(
            project(3, &mut ids).unwrap(),
            Some(crate::disk_index::reader::TailSource::Shared)
        );
        assert!(ids.iter().copied().eq((769..=1024).map(|i| TermId(3 * i))));
        let direct = idx
            .fold_tail(key(2), 0..n, true, &|| {}, |frame| {
                frame.words(|_, _| Ok(()))
            })
            .unwrap();
        assert_eq!(direct, 0);
        fn arms(idx: &DiskIndex) -> [(&DiskIndex, Key); 2] {
            [(idx, key(2)), (idx, key(3))]
        }
        for shape in [Shape::Dense, Shape::Sparse] {
            let pool = Pool::new(Mode::Full, shape, 1 << 20);
            idx.packed = Some(Box::new(pool));
            let mut out = vec![];
            let result = intersect_tails(
                &[],
                arms(&idx).into_iter(),
                &|| {},
                Some(&mut |x| out.push(x.0)),
            )
            .unwrap();
            assert_eq!(result, Some(n / 2));
            assert!(out.into_iter().eq((1..=n / 2).map(|i| i * 6)));
        }
        idx.packed = Some(Box::new(Pool::new(Mode::Full, Shape::Dense, 1 << 20)));
        let interval = idx.range(&key(2)).unwrap();
        let selected = |live: &mut Vec<(u64, u64)>| {
            let target = progressive::Target::open(&idx, key(2), &interval)?.unwrap();
            target.restrict(live, &interval, std::slice::from_ref(&(20..22)), &|| {})
        };
        let term = 3 * (20 * 256 + 1);
        for expected in [2, 0] {
            let mut live = vec![(term / 64, 3 << (term % 64))];
            assert_eq!(selected(&mut live).unwrap().0, expected);
            assert_eq!(live, [(term / 64, 1 << (term % 64))]);
        }
        let source = DiskIndex::<3>::open(dir.join("osp")).unwrap();
        let file = fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(dir.join("osp"))
            .unwrap();
        let at = source.blocks[21].offset + 18;
        let mut b = [0];
        file.read_exact_at(&mut b, at).unwrap();
        file.write_all_at(&[b[0] ^ 1], at).unwrap();
        idx.clear_cache().unwrap();
        for _ in 0..2 {
            let mut live = vec![(term / 64, 3 << (term % 64))];
            assert_eq!(
                selected(&mut live).unwrap_err().kind(),
                ErrorKind::InvalidData
            );
        }
        // Rank 20 uses donor 21 only for its final row. An unused part
        // of that donor is still protected by the complete donor CRC.
        for block in [20, 21] {
            let mut raw = [0; shared::REFERENCE];
            idx.file
                .read_exact_at(&mut raw, idx.blocks[block].offset)
                .unwrap();
            assert!(
                idx.project_tail(block, &raw, key(2), &mut ids)
                    .unwrap_err()
                    .to_string()
                    .contains("checksum")
            );
        }
        let result = intersect_tails(&[], arms(&idx).into_iter(), &|| {}, Some(&mut |_| panic!()))
            .unwrap_err();
        assert_eq!(result.kind(), ErrorKind::InvalidData);
        assert!(result.to_string().contains("checksum"));
        fs::remove_file(dir.join("pos")).unwrap();
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn fence_filter_keeps_split_words_in_order_and_releases_its_transient_budget() {
    for origin in [1, u64::MAX - 180_000] {
        // The 1024th ID ends a full batch. For origin one, both it
        // and its successor are matches in the same 64-ID word.
        let candidates = (0..1024)
            .map(|i| origin + i * 97)
            .chain([origin + 1023 * 97 + 3])
            .chain((1024..1800).map(|i| origin + i * 97))
            .chain([origin + 180_000]);
        let expected = candidates
            .clone()
            .filter(|x| (x - origin) % 3 == 0)
            .map(TermId)
            .collect::<Vec<_>>();
        let data = rows(1, candidates)
            .chain(rows(2, (0..=180_000).step_by(3).map(|i| origin + i)))
            .chain(rows(3, 1..10))
            .collect::<Vec<_>>();
        for version in [
            None,
            Some(IndexVersion::V3),
            Some(IndexVersion::V4),
            Some(V5),
            Some(IndexVersion::V5(block_codec::Packing::Fast)),
            Some(IndexVersion::V6(block_codec::Policy::All)),
        ] {
            let (idx, _) = index(&data, version, Mode::Full, 2 << 20);
            for mode in [
                filter::Mode::Fence,
                filter::Mode::Carry,
                filter::Mode::Sweep,
            ] {
                for [first, second] in [[1, 2], [2, 1]] {
                    let mut seen = Vec::new();
                    let pair = [(&idx, key(first)), (&idx, key(second))];
                    let count =
                        filter::pair(&[], mode, pair, &|| {}, &mut Some(&mut |x| seen.push(x)))
                            .unwrap();
                    assert_eq!(seen, expected);
                    assert_eq!(count, Some(expected.len() as u64));
                    assert_eq!(
                        filter::pair(&[], mode, pair, &|| {}, &mut None).unwrap(),
                        count
                    );
                }
            }
            let pool = idx.packed.as_ref().unwrap();
            assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
            assert!(pool.lookup(key(1)).unwrap().is_none());
            assert!(pool.lookup(key(2)).unwrap().is_none());
        }
    }
}

#[test]
fn only_fence_excluded_blocks_are_skipped_and_referenced_corruption_fails() {
    let left = (1..=32).chain(32_001..=32_032);
    let data = rows(1, left.clone())
        .chain(rows(2, 1..=32_768))
        .collect::<Vec<_>>();
    let (idx, file) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let pair = [(&idx, key(1)), (&idx, key(2))];
    let damage = |i: usize| {
        let at = idx.blocks[i].offset;
        let mut byte = [0u8; 1];
        file.read_exact_at(&mut byte, at).unwrap();
        file.write_all_at(&[byte[0] ^ 1], at).unwrap();
    };
    // A checksum in a gap cannot affect the selective filter. The
    // contiguous sweep visits the same gap and must reject it.
    damage(51);
    let mut seen = Vec::new();
    assert_eq!(
        filter::pair(
            &[],
            filter::Mode::Fence,
            pair,
            &|| {},
            &mut Some(&mut |x| seen.push(x))
        )
        .unwrap(),
        Some(64)
    );
    assert_eq!(seen, left.map(TermId).collect::<Vec<_>>());
    assert_eq!(
        filter::pair(&[], filter::Mode::Sweep, pair, &|| {}, &mut None)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    damage(125);
    assert_eq!(
        filter::pair(&[], filter::Mode::Fence, pair, &|| {}, &mut None)
            .unwrap_err()
            .kind(),
        ErrorKind::InvalidData
    );
    let pool = idx.packed.as_ref().unwrap();
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn unequal_filter_declines_without_emission_or_eviction_and_releases_on_stop() {
    let data = rows(1, 1..65).chain(rows(2, 1..4000)).collect::<Vec<_>>();
    let (tiny, _) = index(&data, Some(V5), Mode::Full, 128);
    let lists = [(&tiny, key(1)), (&tiny, key(2))];
    assert_eq!(
        filter::pair(
            &[],
            filter::Mode::Fence,
            lists,
            &|| {},
            &mut Some(&mut |_| panic!())
        )
        .unwrap(),
        None
    );
    let (idx, _) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let pair = [(&idx, key(1)), (&idx, key(2))];
    let count = Cell::new(0);
    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let _ = filter::pair(
            &[],
            filter::Mode::Fence,
            pair,
            &|| {
                count.set(count.get() + 1);
                assert!(count.get() < 2)
            },
            &mut None,
        );
    }));
    assert!(cancelled.is_err());
    let pool = idx.packed.as_ref().unwrap();
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn one_verified_target_serves_different_sparse_inputs_even_across_a_clear() {
    for start in [1, u64::MAX - 65_534] {
        let scattered = (0..65).map(|i| start + i * 1001);
        let clustered = start..start + 65;
        let data = rows(1, scattered.clone())
            .chain(rows(2, clustered.clone()))
            .chain(rows(3, (0..=65_534).step_by(2).map(|i| start + i)))
            .collect::<Vec<_>>();
        let (idx, _) = index(&data, Some(V5), Mode::Full, 2 << 20);
        let pool = idx.packed.as_ref().unwrap();
        let pair = [(&idx, key(3)), (&idx, key(1))];
        let expected = scattered.step_by(2).map(TermId).collect::<Vec<_>>();
        let mut seen = Vec::new();
        let n = filter::pair(
            &[],
            filter::Mode::Adaptive,
            pair,
            &|| {},
            &mut Some(&mut |x| seen.push(x)),
        )
        .unwrap();
        assert_eq!(seen, expected);
        assert_eq!(n, Some(expected.len() as u64));
        assert!(pool.lookup(key(1)).unwrap().is_none());
        assert!(pool.lookup(key(3)).unwrap().is_some());
        let held = pool.available.load(Ordering::Relaxed);
        assert!(held < pool.limit);
        let other = [(&idx, key(2)), (&idx, key(3))];
        let (_, source) = idx
            .posting_span(idx.range(&key(2)).unwrap(), usize::MAX)
            .unwrap();
        let mut seen = Vec::new();
        let n = filter::pair(
            &[],
            filter::Mode::Adaptive,
            other,
            &|| {},
            &mut Some(&mut |x| {
                if seen.is_empty() {
                    pool.clear().unwrap();
                    assert_eq!(pool.available.load(Ordering::Relaxed), held - source);
                }
                seen.push(x);
            }),
        )
        .unwrap();
        assert_eq!(seen, clustered.step_by(2).map(TermId).collect::<Vec<_>>());
        assert_eq!(n, Some(seen.len() as u64));
        assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);

        // A local cluster does not justify converting the entire target.
        assert_eq!(
            filter::pair(&[], filter::Mode::Adaptive, other, &|| {}, &mut None).unwrap(),
            n
        );
        assert!(pool.lookup(key(3)).unwrap().is_none());
    }
}

#[test]
fn transient_gate_prefers_cursor_for_scattered_point_lookups_and_rejects_partial_targets() {
    let data = rows(1, (0..65).map(|i| i * 1001 + 1))
        .chain(rows(2, (1..65_536).step_by(2)))
        .collect::<Vec<_>>();
    let (idx, file) = index(&data, Some(V5), Mode::Stream, 2 << 20);
    let pair = [(&idx, key(1)), (&idx, key(2))];
    assert_eq!(
        filter::pair(
            &[],
            filter::Mode::Adaptive,
            pair,
            &|| {},
            &mut Some(&mut |_| panic!())
        )
        .unwrap(),
        None
    );
    assert_eq!(
        filter::pair(&[], filter::Mode::Target, pair, &|| {}, &mut None).unwrap(),
        Some(33)
    );
    let at = idx.blocks[60].offset + 1;
    let mut byte = [0; 1];
    file.read_exact_at(&mut byte, at).unwrap();
    file.write_all_at(&[byte[0] ^ 1], at).unwrap();
    assert_eq!(
        filter::pair(
            &[],
            filter::Mode::Target,
            pair,
            &|| {},
            &mut Some(&mut |_| panic!())
        )
        .unwrap_err()
        .kind(),
        ErrorKind::InvalidData
    );
    let pool = idx.packed.as_ref().unwrap();
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
    assert!(pool.lookup(key(2)).unwrap().is_none());
}

#[test]
fn hybrid_retries_rejected_bitmaps_only_with_enough_demand_for_fences() {
    // One target ID per four words, too sparse for a bitmap. The
    // candidate sets span similar frames but differ in their density.
    let data = rows(1, (0..1024).map(|i| i * 6400 + 1))
        .chain(rows(2, (0..65).map(|i| i * 102400 + 1)))
        .chain(rows(3, (0..32768).map(|i| i * 256 + 1)))
        .collect::<Vec<_>>();
    let (mut idx, _) = index(&data, Some(V5), Mode::Full, 2 << 20);
    idx.packed.as_mut().unwrap().shape = Shape::Adaptive;
    let pool = idx.packed.as_ref().unwrap();
    let pair = [(&idx, key(1)), (&idx, key(3))];
    assert_eq!(
        filter::pair(&[], filter::Mode::Adaptive, pair, &|| {}, &mut None).unwrap(),
        None
    );
    let mut seen = Vec::new();
    let n = filter::pair(
        &[],
        filter::Mode::Hybrid,
        pair,
        &|| {},
        &mut Some(&mut |x| seen.push(x)),
    )
    .unwrap();
    assert_eq!(n, Some(1024));
    assert_eq!(
        seen,
        (0..1024).map(|i| TermId(i * 6400 + 1)).collect::<Vec<_>>()
    );
    let thin = [(&idx, key(3)), (&idx, key(2))];
    assert_eq!(
        filter::pair(
            &[],
            filter::Mode::Hybrid,
            thin,
            &|| {},
            &mut Some(&mut |_| panic!())
        )
        .unwrap(),
        None
    );
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn multiway_shrinking_masks_preserve_order_duplicates_and_extreme_ids() {
    use super::filter::Multi as Strategy;
    let count = 131_026u64;
    for start in [45, u64::MAX - count + 1] {
        let series = |step| (0..count).step_by(step).map(|i| start + i);
        let data = rows(1, series(31))
            .chain(rows(2, series(2)))
            .chain(rows(3, series(1)))
            .chain(rows(4, series(3)))
            .chain(rows(5, (1..count).step_by(2).map(|i| start + i)))
            .collect::<Vec<_>>();
        let mut indexes = [
            index(&data, Some(V5), Mode::Full, 4 << 20).0,
            index(&data, Some(IndexVersion::V4), Mode::Full, 4 << 20).0,
        ];
        indexes[1].packed.as_mut().unwrap().shape = Shape::Sparse;
        for idx in &indexes {
            for prefix in [2, 3] {
                let plan = idx.plan(key(prefix), &|| {}).unwrap().unwrap();
                idx.project(plan, &|| {}).unwrap().unwrap();
            }
            assert!(
                idx.packed
                    .as_ref()
                    .unwrap()
                    .lookup(key(3))
                    .unwrap()
                    .is_some()
            );
        }
        let [a, b] = &indexes;
        for ids in [
            [4, 2, 3, 1, 2],
            [1, 3, 2, 4, 3],
            [5, 4, 1, 3, 2],
            [2, 4, 3, 4, 1],
        ] {
            let inputs: Vec<_> = ids
                .into_iter()
                .enumerate()
                .map(|(i, x)| (if i % 2 == 0 { a } else { b }, key(x)))
                .collect();
            let expected: Vec<_> = series(31 * 2 * 3)
                .filter(|_| !ids.contains(&5))
                .map(TermId)
                .collect();
            for policy in [
                Strategy::Window,
                Strategy::Feedback,
                Strategy::Carry,
                Strategy::Adaptive,
                Strategy::Progressive,
            ] {
                let mut got = Vec::new();
                let n = filter::many(
                    &[],
                    policy,
                    &inputs,
                    &|| {},
                    &mut Some(&mut |x| got.push(x)),
                )
                .unwrap();
                assert_eq!(got, expected);
                assert_eq!(n, Some(expected.len() as u64));
                assert_eq!(
                    filter::many(&[], policy, &inputs, &|| {}, &mut None).unwrap(),
                    n
                );
            }
        }
    }
}

#[test]
fn multiway_no_emission_on_decline_and_charges_return_on_cancel_or_corruption() {
    use super::filter::Multi as Strategy;
    let data = rows(1, (1..=8192).step_by(32))
        .chain(rows(2, 1..=8192))
        .chain(rows(3, 1..=8192))
        .collect::<Vec<_>>();
    let run = |idx: &DiskIndex, check: &dyn Fn()| {
        let inputs = [1, 2, 3].map(|i| (idx, key(i)));
        filter::many(
            &[],
            Strategy::Feedback,
            &inputs,
            check,
            &mut Some(&mut |_| panic!("early result")),
        )
    };
    let (small, _) = index(&data, Some(V5), Mode::Full, (1 << 20) - 1);
    assert_eq!(run(&small, &|| {}).unwrap(), None);
    let (idx, file) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let pool = idx.packed.as_ref().unwrap();
    let before = pool.available.load(Ordering::Relaxed);
    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let _ = run(&idx, &|| {
            if pool.available.load(Ordering::Relaxed) < before {
                panic!("cancel")
            }
        });
    }));
    assert!(cancelled.is_err());
    assert_eq!(pool.available.load(Ordering::Relaxed), before);
    let at = idx.blocks[44].offset + 1;
    let mut byte = [0; 1];
    file.read_exact_at(&mut byte, at).unwrap();
    file.write_all_at(&[byte[0] ^ 1], at).unwrap();
    assert_eq!(
        run(&idx, &|| {}).unwrap_err().kind(),
        ErrorKind::InvalidData
    );
    assert_eq!(pool.available.load(Ordering::Relaxed), before);
}

#[test]
fn one_idle_peer_charge_is_exclusive_and_returns_to_its_owner() {
    let data = rows(1, (1..=8192).step_by(32))
        .chain(rows(2, 1..=8192))
        .chain(rows(3, 1..=8192))
        .collect::<Vec<_>>();
    let (idx, _) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let (peer, _) = index(&data, Some(V5), Mode::Full, 1 << 20);
    let peers = [None, Some(peer), Some(idx)];
    let borrower = peers[2].as_ref().unwrap();
    let a = borrower.packed.as_ref().unwrap();
    let b = peers[1].as_ref().unwrap().packed.as_ref().unwrap();
    let _held = a
        .reserve(1 << 20, Reservation::Posting(0))
        .unwrap()
        .unwrap();
    let _more = a.reserve(1, Reservation::Posting(0)).unwrap().unwrap();
    let pair = [1, 2].map(|i| (borrower, key(i)));
    let triple = [1, 2, 3].map(|i| (borrower, key(i)));
    let check = || {};
    assert_eq!(
        filter::pair(&[], filter::Mode::Fence, pair, &check, &mut None).unwrap(),
        None
    );
    let mut visited = false;
    let n = filter::pair(
        &peers,
        filter::Mode::Fence,
        pair,
        &check,
        &mut Some(&mut |_| {
            if !visited {
                visited = true;
                assert_eq!(b.available.load(Ordering::Relaxed), 0);
                let nested =
                    filter::many(&peers, filter::Multi::Feedback, &triple, &check, &mut None)
                        .unwrap();
                assert_eq!(nested, None);
            }
        }),
    )
    .unwrap();
    assert!(visited);
    assert_eq!(n, Some(256));
    assert_eq!(a.available.load(Ordering::Relaxed), (1 << 20) - 1);
    assert_eq!(b.available.load(Ordering::Relaxed), 1 << 20);
    let interrupted = catch_unwind(AssertUnwindSafe(|| {
        let _ = filter::many(
            &peers,
            filter::Multi::Adaptive,
            &triple,
            &|| {
                if b.available.load(Ordering::Relaxed) == 0 {
                    panic!("cancel")
                }
            },
            &mut None,
        );
    }));
    assert!(interrupted.is_err());
    assert_eq!(b.available.load(Ordering::Relaxed), 1 << 20);
    assert_eq!(
        filter::many(&peers, filter::Multi::Window, &triple, &check, &mut None).unwrap(),
        Some(256)
    );
}

#[test]
fn progressive_checks_only_new_owners_and_splits_a_word_across_frames() {
    let data = rows(1, 1..=70)
        .chain(rows(2, (2..=65_536).step_by(2)))
        .collect::<Vec<_>>();
    let (idx, _) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let pool = idx.packed.as_ref().unwrap();
    let range = idx.range(&key(2)).unwrap();
    let coverage = progressive::Target::open(&idx, key(2), &range)
        .unwrap()
        .unwrap();
    let consumed = pool.limit - pool.available.load(Ordering::Relaxed);
    assert!(consumed >= 8192);
    assert!(pool.lookup(key(2)).unwrap().is_none());
    let second = progressive::Target::open(&idx, key(2), &range)
        .unwrap()
        .unwrap();
    assert_eq!(
        pool.limit - pool.available.load(Ordering::Relaxed),
        consumed
    );
    drop(second);

    // Rank 0 contains the first 186 even IDs. 372 and 374 share a word.
    assert_eq!(idx.last_keys[0][2], TermId(372));
    let bit = |id: u64| 1u64 << (id % 64);
    let mut left = vec![(5, bit(371) | bit(372))];
    let mut right = vec![(5, bit(373) | bit(374))];
    assert_eq!(
        coverage
            .restrict(&mut left, &range, std::slice::from_ref(&(0..1)), &|| {})
            .unwrap()
            .0,
        1
    );
    assert_eq!(left, [(5, bit(372))]);
    assert_eq!(
        coverage
            .restrict(&mut right, &range, std::slice::from_ref(&(1..2)), &|| {})
            .unwrap()
            .0,
        1
    );
    assert_eq!(right, [(5, bit(374))]);

    // Fill alternate ranks, including ranks in the next coverage word.
    let alternating: Vec<_> = (2..128).step_by(2).map(|i| i..i + 1).collect();
    let mut only = Vec::new();
    for i in (2..128).step_by(2) {
        let id = idx.last_keys[i][2].0;
        only.push((id >> 6, bit(id)));
    }
    assert_eq!(
        coverage
            .restrict(&mut only, &range, &alternating, &|| {})
            .unwrap()
            .0,
        63
    );
    assert_eq!(only.len(), 63);
    let mut all = (0..1024).map(|word| (word, u64::MAX)).collect::<Vec<_>>();
    let all_frames = 0..129;
    assert_eq!(
        coverage
            .restrict(&mut all, &range, std::slice::from_ref(&all_frames), &|| {})
            .unwrap()
            .0,
        64
    );
    assert_eq!(all.len(), 1024);
    assert_eq!(all[0], (0, 0x5555_5555_5555_5554));
    assert!(
        all[1..1024]
            .iter()
            .all(|&(_, bits)| bits == 0x5555_5555_5555_5555)
    );
    let mut final_word = vec![(1024, u64::MAX)];
    assert_eq!(
        coverage
            .restrict(
                &mut final_word,
                &range,
                std::slice::from_ref(&(128..129)),
                &|| {}
            )
            .unwrap(),
        (0, 0)
    );
    assert_eq!(final_word, [(1024, 1)]);
    let mut again = vec![(5, bit(372) | bit(373) | bit(374))];
    assert_eq!(
        coverage
            .restrict(&mut again, &range, std::slice::from_ref(&(0..2)), &|| {})
            .unwrap(),
        (0, 0)
    );
    assert_eq!(again, [(5, bit(372) | bit(374))]);

    // Coverage is never visible to unguarded probes, even when complete.
    assert!(pool.lookup(key(2)).unwrap().is_none());
    pool.clear().unwrap();
    assert_eq!(
        pool.limit - pool.available.load(Ordering::Relaxed),
        consumed
    );
    drop(coverage);
    assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
}

#[test]
fn progressive_damage_and_cancellation_do_not_publish_a_false_absence() {
    let data = rows(1, 1..=65_536).collect::<Vec<_>>();
    let (idx, file) = index(&data, Some(V5), Mode::Full, 2 << 20);
    let range = idx.range(&key(1)).unwrap();
    let parts = progressive::Target::open(&idx, key(1), &range)
        .unwrap()
        .unwrap();
    let at = idx.blocks[33].offset + 1;
    let mut byte = [0; 1];
    file.read_exact_at(&mut byte, at).unwrap();
    file.write_all_at(&[byte[0] ^ 1], at).unwrap();
    let mut request = vec![(132, 2)];
    let window = 33..34;
    for _ in 0..2 {
        assert_eq!(
            parts
                .restrict(&mut request, &range, std::slice::from_ref(&window), &|| {})
                .unwrap_err()
                .kind(),
            ErrorKind::InvalidData
        );
    }
    file.write_all_at(&byte, at).unwrap();
    assert_eq!(
        parts
            .restrict(&mut request, &range, std::slice::from_ref(&window), &|| {})
            .unwrap(),
        (1, 1)
    );
    assert_eq!(request, [(132, 2)]);

    let window = 64..128;
    let mut request = (64..128).map(|i| (i * 4, 2)).collect::<Vec<_>>();
    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let calls = Cell::new(0);
        let _ = parts.restrict(&mut request, &range, std::slice::from_ref(&window), &|| {
            if calls.replace(calls.get() + 1) != 0 {
                panic!("cancel")
            }
        });
    }));
    assert!(cancelled.is_err());
    let (read, _) = parts
        .restrict(&mut request, &range, std::slice::from_ref(&window), &|| {})
        .unwrap();
    assert!((1..64).contains(&read));
    assert_eq!(request.len(), 64);
    assert!(
        idx.packed
            .as_ref()
            .unwrap()
            .lookup(key(1))
            .unwrap()
            .is_none()
    );
}

#[test]
fn progressive_pair_is_exact_when_readers_race_and_when_admission_is_refused() {
    let projected = matches!(
        std::env::var("TL_PACKED_REUSE").as_deref(),
        Ok("immediate" | "second" | "rank")
    );
    let inputs = (1..=65_536).step_by(67);
    let expected = inputs
        .clone()
        .filter(|id| id % 3 == 0)
        .map(TermId)
        .collect::<Vec<_>>();
    let data = rows(1, inputs)
        .chain(rows(2, (3..=65_536).step_by(3)))
        .collect::<Vec<_>>();
    for (format, mode, limit, admitted) in [
        (V5, Mode::Full, 6 << 20, true),
        (V5, Mode::Reuse, 6 << 20, true),
        (V5, Mode::Full, 1 << 20, false),
        (V5, Mode::Stream, 2 << 20, false),
        (
            IndexVersion::V6(block_codec::Policy::All),
            Mode::Full,
            2 << 20,
            projected,
        ),
        (
            IndexVersion::V6(block_codec::Policy::All),
            Mode::Full,
            6 << 20,
            projected,
        ),
    ] {
        let (idx, _) = index(&data, Some(format), mode, limit);
        let run = || {
            let mut selected = Vec::new();
            let input = [(&idx, key(1)), (&idx, key(2))];
            let count = filter::pair(
                &[],
                filter::Mode::Progressive,
                input,
                &|| {},
                &mut Some(&mut |term| selected.push(term)),
            )
            .unwrap();
            assert_eq!(selected, expected);
            assert_eq!(count, Some(expected.len() as u64));
        };
        let pool = idx.packed.as_ref().unwrap();
        if admitted && limit >= 6 << 20 {
            std::thread::scope(|scope| {
                for _ in 0..4 {
                    scope.spawn(run);
                }
            });
        }
        if limit == 2 << 20 {
            // Four simultaneous 1 MiB workspaces cannot fit here.
            // Force refusal, ensuring no callback, then release and
            // run two serial demands to cover delayed admission too.
            let reservation = pool.reserve(limit, Reservation::Scratch).unwrap().unwrap();
            let decision = filter::pair(
                &[],
                filter::Mode::Progressive,
                [(&idx, key(1)), (&idx, key(2))],
                &|| {},
                &mut Some(&mut |_| panic!("emitted before refusal")),
            )
            .unwrap();
            assert_eq!(decision, None);
            drop(reservation);
            run();
        }
        run();
        assert_eq!(
            pool.available.load(Ordering::Relaxed) < pool.limit,
            admitted
        );
        assert!(pool.lookup(key(2)).unwrap().is_none());
        pool.clear().unwrap();
        assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
    }
}

#[test]
fn repeated_multi_inputs_keep_separate_indexes_and_preserve_order() {
    let ids = (1..=65_536).step_by(131);
    let data: Vec<_> = rows(1, ids.clone())
        .chain(rows(2, (2..=65_536).step_by(2)))
        .collect();
    let alternate: Vec<_> = rows(1, (3..=65_536).step_by(3)).collect();
    let expected = ids.filter(|x| x % 6 == 0).map(TermId).collect::<Vec<_>>();
    for format in [V5, IndexVersion::V6(block_codec::Policy::All)] {
        let (left, _) = index(&data, Some(format), Mode::Full, 3 << 20);
        let (right, _) = index(&alternate, Some(format), Mode::Full, 3 << 20);
        let inputs = [
            (&left, key(1)),
            (&right, key(1)),
            (&left, key(2)),
            (&left, key(1)),
        ];
        for _ in 0..3 {
            let mut found = Vec::new();
            let result = filter::many(
                &[],
                filter::Multi::Progressive,
                &inputs,
                &|| {},
                &mut Some(&mut |term| found.push(term)),
            )
            .unwrap();
            assert_eq!(result, Some(expected.len() as u64));
            assert_eq!(found, expected);
        }
    }
}

#[test]
fn posting_workspace_and_payload_are_one_atomic_reservation() {
    let data: Vec<_> = rows(1, 1..=1024).chain(rows(2, 1..=1024)).collect();
    for shape in [Shape::Dense, Shape::Sparse] {
        let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 18);
        idx.packed.as_mut().unwrap().shape = shape;
        let Some(Plan::Scan { cost, range, .. }) = idx.plan(key(1), &|| {}).unwrap() else {
            panic!()
        };
        let (span, scratch) = idx.posting_span(range, 1 << 18).unwrap();
        let crate::disk_index::reader::TailRange::All(_, cap) = span else {
            panic!()
        };
        let payload = idx.blocks[..4]
            .iter()
            .map(|b| b.length as usize)
            .sum::<usize>();
        assert_eq!(cap, payload);
        assert_eq!(scratch, payload + (12 << 10));
        for available in [scratch + cost - 1, scratch + cost, scratch + 2 * cost] {
            idx.packed = Some(Box::new(Pool::new(Mode::Full, shape, available)));
            let pool = idx.packed.as_ref().unwrap();
            let build = || idx.plan(key(1), &|| {}).unwrap().unwrap();
            let charge = || pool.limit - pool.available.load(Ordering::Relaxed);
            if available < scratch + cost {
                assert!(idx.project(build(), &|| panic!()).unwrap().is_none());
                assert_eq!(charge(), 0);
                continue;
            }
            let cancelled = catch_unwind(AssertUnwindSafe(|| {
                let _ = idx.project(build(), &|| {
                    assert_eq!(charge(), scratch + cost);
                    panic!("cancelled before first frame")
                });
            }));
            assert!(cancelled.is_err());
            assert_eq!(charge(), 0);
            assert!(pool.lookup(key(1)).unwrap().is_none());
            let held = idx
                .project(build(), &|| {
                    assert_eq!(charge(), scratch + cost);
                    assert!(
                        pool.reserve(cost, Reservation::Posting(scratch))
                            .unwrap()
                            .is_none()
                    );
                })
                .unwrap()
                .unwrap();
            assert_eq!(charge(), cost);
            let mut output = Vec::new();
            let result =
                intersect_postings(pair(&idx), &|| {}, Some(&mut |x| output.push(x.0))).unwrap();
            if available == scratch + cost {
                assert!(result.is_none());
                assert!(output.is_empty());
            } else {
                assert_eq!(result, Some(1024));
                assert!(output.into_iter().eq(1..=1024));
            }
            idx.clear_cache().unwrap();
            assert_eq!(charge(), cost);
            drop(held);
            assert_eq!(charge(), 0);
        }
    }
}

#[test]
fn posting_read_window_changes_io_grouping_only() {
    use crate::disk_index::reader::TailRange;
    let data: Vec<_> = rows(1, 1..=256 * 67).collect();
    for format in [
        None,
        Some(V5),
        Some(IndexVersion::V6(block_codec::Policy::All)),
    ] {
        let (idx, _) = index(&data, format, Mode::Stream, 1 << 20);
        let all = 0..data.len() as u64;
        for (limit, cap) in [(32 << 10, 6171), (256 << 10, 32768), (4 << 20, 256 << 10)] {
            let (span, scratch) = idx.posting_span(all.clone(), limit).unwrap();
            assert!(matches!(&span, TailRange::All(_, actual) if *actual == cap));
            assert_eq!(scratch, cap + (12 << 10));
            let mut next = 1;
            idx.fold_tail(key(1), span, true, &|| {}, |frame| {
                frame.words(|word, mut bits| {
                    while bits != 0 {
                        assert_eq!(word * 64 + u64::from(bits.trailing_zeros()), next);
                        next += 1;
                        bits &= bits - 1;
                    }
                    Ok(())
                })
            })
            .unwrap();
            assert_eq!(next, 1 + data.len() as u64);
        }
        let too_small = TailRange::All(all, idx.blocks[0].length as usize - 1);
        let err = idx
            .fold_tail(key(1), too_small, true, &|| {}, |_| panic!())
            .unwrap_err();
        assert_eq!(err.kind(), ErrorKind::InvalidData);
    }
}

#[test]
fn posting_floor_rejects_out_of_range_overrides() {
    for text in [
        None,
        Some(""),
        Some("0"),
        Some("31"),
        Some("513"),
        Some("-1"),
        Some("65568"),
    ] {
        assert_eq!(posting_floor(text), 512);
    }
    for n in 32..=512 {
        assert_eq!(posting_floor(Some(&n.to_string())), n);
    }
}

#[test]
fn short_three_way_postings_cover_partial_and_single_frame_prefixes() {
    // The system fixtures exercise 225-row lists with 161 common IDs,
    // a dense 257-row overlap, and a 129/129/65 sparse case with 17 hits.
    for (sizes, hits) in [
        ([225, 225, 225], 161),
        ([257; 3], 257),
        ([129, 129, 65], 17),
    ] {
        for step in [1, 10_003] {
            let mut data: Vec<_> = rows(1, 1..=17).collect();
            for (i, n) in sizes.into_iter().enumerate() {
                let k = i as u64 + 2;
                let ids = (1..=hits).chain((hits..n).map(|j| j + 1000 * k));
                data.extend(rows(k, ids.map(|id| id * step)));
            }
            for version in [Some(V5), Some(IndexVersion::V6(block_codec::Policy::All))] {
                let (mut idx, _) = index(&data, version, Mode::Full, 1 << 20);
                fn lists(idx: &DiskIndex) -> [(&DiskIndex, Key); 3] {
                    [2, 3, 4].map(|k| (idx, key(k)))
                }
                idx.packed.as_mut().unwrap().shape = Shape::Adaptive;
                assert_eq!(
                    intersect_postings(lists(&idx).into_iter(), &|| {}, Some(&mut |_| panic!()))
                        .unwrap(),
                    None
                );
                idx.packed.as_mut().unwrap().posting_floor = 32;
                let expected: Vec<_> = (1..=hits).map(|i| TermId(i * step)).collect();
                let mut ids = Vec::new();
                let count = intersect_tails(
                    &[],
                    lists(&idx).into_iter(),
                    &|| {},
                    Some(&mut |id| ids.push(id)),
                )
                .unwrap();
                assert_eq!(count, Some(hits));
                assert_eq!(ids, expected);
                assert_eq!(
                    intersect_postings(lists(&idx).into_iter(), &|| {}, None).unwrap(),
                    count
                );
                let pool = idx.packed.as_ref().unwrap();
                for k in 2..=4 {
                    let hit = pool.lookup(key(k)).unwrap().unwrap();
                    assert_eq!(hit.tail.len(), sizes[k as usize - 2]);
                    assert_eq!(
                        hit.tail.seek(TermId(step * hits)),
                        Some(TermId(step * hits))
                    );
                }
                idx.clear_cache().unwrap();
                assert_eq!(pool.available.load(Ordering::Relaxed), pool.limit);
            }
        }
    }
}

#[test]
fn short_sparse_postings_admit_exact_slice_and_check_the_final_u32_offset() {
    for n in [
        0, 1, 31, 32, 33, 63, 64, 65, 127, 128, 129, 255, 256, 257, 511, 512,
    ] {
        let origin = u64::MAX - u64::from(u32::MAX);
        let ids: Vec<_> = (0..n)
            .map(|i| if i + 1 == n { u64::MAX } else { origin + i })
            .collect();
        let data: Vec<_> = rows(1, ids.iter().copied())
            .chain(rows(2, ids.iter().copied()))
            .collect();
        let (mut idx, _) = index(&data, Some(V5), Mode::Full, 1 << 20);
        let pool = idx.packed.as_mut().unwrap();
        pool.shape = Shape::Sparse;
        pool.posting_floor = 32;
        let mut output = vec![];
        let result =
            intersect_postings(pair(&idx), &|| {}, Some(&mut |x| output.push(x.0))).unwrap();
        assert_eq!(result, (n >= 32).then_some(n));
        if n >= 32 {
            assert_eq!(output, ids);
            let mut probe = idx.query_probe();
            assert_eq!(
                probe.seek(&key(1), TermId(u64::MAX - 1)).unwrap(),
                Some(TermId(u64::MAX))
            );
        } else {
            assert!(output.is_empty());
        }
    }
}

#[test]
fn try_probe_keeps_the_chosen_layout_even_if_admission_changes_residency() {
    let data: Vec<_> = rows(1, 1..=1024).collect();
    let (idx, _) = index(&data, Some(V5), Mode::Full, 1 << 18);
    let mut calls = Vec::new();
    let plain = std::mem::size_of_val(&*idx.query_probe());
    let mut cursor = idx
        .try_query_probe(|bytes| {
            calls.push(bytes);
            let plan = idx.plan(key(1), &|| {}).unwrap().unwrap();
            idx.project(plan, &|| {}).unwrap().unwrap();
            true
        })
        .unwrap();
    assert_eq!(std::mem::size_of_val(&*cursor), plain);
    let packed = std::mem::size_of_val(&*idx.query_probe());
    assert!(packed > plain);
    assert!(
        idx.try_query_probe(|bytes| {
            calls.push(bytes);
            false
        })
        .is_none()
    );
    let mut resident = idx
        .try_query_probe(|bytes| {
            calls.push(bytes);
            idx.clear_cache().unwrap();
            true
        })
        .unwrap();
    assert_eq!(calls, [plain, packed, packed]);
    assert_eq!(std::mem::size_of_val(&*resident), packed);
    for from in [TermId(500), TermId(1025), TermId(0)] {
        assert_eq!(
            cursor.seek(&key(1), from).unwrap(),
            resident.seek(&key(1), from).unwrap()
        );
    }
}
