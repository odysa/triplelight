use super::*;
use crate::{
    block_codec::Packing,
    disk_index::{DiskIndex, IndexVersion, write_index_seekable_format},
};
use sha2::{Digest, Sha256};
use std::{fs, io::Cursor};

type Row = [TermId; 3];

fn iri(id: usize) -> TermId {
    TermId((1 << 60) | id as u64)
}

fn fixture(sizes: &[usize]) -> Vec<Row> {
    sizes
        .iter()
        .enumerate()
        .flat_map(|(i, &n)| (0..n).map(move |j| [iri(0), iri(2 * i + 2), iri(1024 + j)]))
        .collect()
}

fn encode(rows: &[Row], layout: Option<Layout>, packing: Packing) -> io::Result<Vec<u8>> {
    let mut out = Cursor::new(Vec::new());
    write_index_seekable_format(
        &mut out,
        rows.iter().copied().map(Ok),
        IndexVersion::V5(packing),
        layout,
    )?;
    Ok(out.into_inner())
}

// Unlink immediately after opening. The disk reader owns the descriptor.
fn open(image: &[u8]) -> io::Result<DiskIndex> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let path = std::env::temp_dir().join(format!(
        "triplelight-slim-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    fs::write(&path, image)?;
    let index = DiskIndex::open(&path);
    fs::remove_file(path)?;
    index
}

fn directory_start(image: &[u8]) -> usize {
    image.len() - 32 - u64::from_le_bytes(image[16..24].try_into().unwrap()) as usize
}

fn forged(image: &[u8], at: usize, byte: u8) -> Vec<u8> {
    let mut result = image.to_vec();
    let start = directory_start(&result);
    result[start + at] = byte;
    let end = result.len() - 32;
    let mut hash = Sha256::new();
    hash.update(&result[..24]);
    hash.update(&result[start..end]);
    result[end..].copy_from_slice(&hash.finalize());
    result
}

fn permit(index: &mut DiskIndex) {
    index.run_offsets.as_mut().unwrap().checked = (0..index.last_keys.len().div_ceil(32))
        .map(|_| AtomicU64::default())
        .collect();
}

fn shortcut(index: &DiskIndex, key: &[TermId]) -> Option<Range<u64>> {
    let first = index.last_keys.partition_point(|m| &m[..2] < key);
    index.run_offsets.as_ref().unwrap().range(
        first,
        key,
        &index.last_keys,
        index.rows,
        index.epoch.load(Ordering::Acquire),
    )
}

#[test]
fn sizes_payloads_and_ranks_include_partial_and_adjacent_runs() {
    for sizes in [
        &[][..],
        &[1],
        &[255],
        &[256],
        &[257],
        &[511],
        &[512],
        &[513],
        &[1, 511, 255, 769, 3072, 13],
        &[511, 512, 512, 256, 1],
        &[767, 1],
        &[255, 257, 1],
    ] {
        let rows = fixture(sizes);
        let old = encode(&rows, None, Packing::Standard).unwrap();
        let fences: Vec<_> = rows.chunks(256).map(|b| pair(b.last().unwrap())).collect();
        let repeats = fences.windows(2).filter(|w| w[0] == w[1]).count();
        let runs = fences
            .windows(2)
            .enumerate()
            .filter(|&(i, w)| w[0] == w[1] && (i == 0 || fences[i - 1] != w[0]))
            .count();
        let payload_end = old.len() - 32 - 36 * fences.len();
        for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
            let image = encode(&rows, Some(layout), Packing::Fast).unwrap();
            assert_eq!(
                image,
                encode(&rows, Some(layout), Packing::Standard).unwrap()
            );
            let mut dir = 17 * fences.len() + 2 * usize::from(!rows.len().is_multiple_of(256));
            if layout != Layout::Literal {
                dir -= 8 * repeats;
            }
            if layout == Layout::Offsets {
                dir += 2 * runs;
            }
            assert_eq!(image.len(), payload_end + dir + 32);
            assert_eq!(&image[24..directory_start(&image)], &old[24..payload_end]);
            let mut index = open(&image).unwrap();
            if layout == Layout::Offsets {
                permit(&mut index);
            }
            index.validate().unwrap();
            assert_eq!(index.last_keys.len(), fences.len());
            assert_eq!(index.range(&[]).unwrap(), 0..rows.len() as u64);
            assert_eq!(index.range(&[iri(0)]).unwrap(), 0..rows.len() as u64);
            let mut cursor = index.cursor();
            let probes = 0..2 * sizes.len() + 4;
            for i in probes.clone().chain(probes.rev()) {
                let key = [iri(0), iri(i)];
                let lo = rows.partition_point(|r| pair(r) < key);
                let hi = rows.partition_point(|r| pair(r) <= key);
                assert_eq!(index.range(&key).unwrap(), lo as u64..hi as u64);
                assert_eq!(cursor.count(&key).unwrap(), (hi - lo) as u64);
                assert_eq!(
                    cursor.seek_value(&key, TermId(0)).unwrap(),
                    rows[lo..hi].first().map(|r| r[2])
                );
            }
            let past = rows.len() as u64;
            assert_eq!(
                index.range(&[iri(0), TermId(u64::MAX)]).unwrap(),
                past..past
            );
        }
    }
}

#[test]
fn offsets_require_validated_endpoints_in_the_same_epoch() {
    let rows = fixture(&[767, 513, 257]);
    let image = encode(&rows, Some(Layout::Offsets), Packing::Standard).unwrap();
    let mut index = open(&image).unwrap();
    permit(&mut index);
    let key = pair(&rows[0]);
    assert_eq!(shortcut(&index, &key), None);
    index.block(0).unwrap();
    assert_eq!(shortcut(&index, &key), None);
    index.block(2).unwrap();
    assert_eq!(shortcut(&index, &key), Some(0..767));
    assert_eq!(index.cursor().count(&key).unwrap(), 767);
    index.clear_cache().unwrap();
    assert_eq!(shortcut(&index, &key), None);
    assert_eq!(index.range(&key).unwrap(), 0..767);
    assert_eq!(shortcut(&index, &key), Some(0..767));
    let marks = index.run_offsets.as_ref().unwrap();
    marks.mark(1, 0); // stale load cannot overwrite the current generation
    assert_eq!(shortcut(&index, &key), Some(0..767));
    assert!(!marks.valid(0, 1u64 << 32));
    assert_eq!(shortcut(&index, &[iri(0), iri(3)]), None);
}

#[test]
fn malformed_metadata_and_false_counters_fail_closed() {
    let rows = fixture(&[767, 1]);
    let image = encode(&rows, Some(Layout::Offsets), Packing::Standard).unwrap();
    // Three fences. The first repeats once. Both legal offsets are 255.
    let start = directory_start(&image);
    assert_eq!(&image[start + 26..start + 28], &[255, 255]);
    for (at, bad) in [(0, 128 | 1), (0, 96), (0, 0), (17, 0), (16, 0)] {
        assert!(open(&forged(&image, at, bad)).is_err());
    }
    for offset in [26, 27] {
        let mut index = open(&forged(&image, offset, 254)).unwrap();
        permit(&mut index);
        let key = pair(&rows[0]);
        assert!(index.range(&key).is_err());
        assert_eq!(shortcut(&index, &key), None);
        assert!(index.validate().is_err());
    }
    let mut corrupted = image.clone();
    corrupted[start + 26] ^= 1;
    assert!(open(&corrupted).is_err());
    let mut payload = image.clone();
    payload[24] ^= 1;
    let mut index = open(&payload).unwrap();
    permit(&mut index);
    assert!(index.range(&pair(&rows[0])).is_err());
    let tail = encode(&fixture(&[257]), Some(Layout::Offsets), Packing::Fast).unwrap();
    assert!(open(&forged(&tail, 27, 1)).is_err());
}

#[test]
fn long_runs_cross_bitmap_words_and_count_without_an_end_frame() {
    for count in [2, 3, 4, 5, 6, 7, 8, 19, 31, 32, 33, 63, 64, 65, 128, 129] {
        for extra in [0, 1] {
            let n = count * 256;
            let rows = fixture(&[n, extra]);
            let bytes = encode(&rows, Some(Layout::Offsets), Packing::Fast).unwrap();
            let mut index = open(&bytes).unwrap();
            permit(&mut index);
            let key = pair(&rows[0]);
            assert_eq!(index.range(&key).unwrap(), 0..n as u64);
            assert_eq!(shortcut(&index, &key), Some(0..n as u64));
        }
    }
}

#[test]
fn out_of_domain_ids_never_truncate() {
    for id in [
        TermId(7),
        TermId(1 << 60 | 1 << 29),
        TermId(5 << 60),
        TermId(u64::MAX),
    ] {
        let rows = [[iri(0), iri(2), id], [iri(0), iri(4), iri(3)]];
        assert!(encode(&rows, Some(Layout::Literal), Packing::Fast).is_err());
        assert!(encode(&rows, None, Packing::Fast).is_ok());
    }
    for tag in 1..=4 {
        let id = TermId(tag << 60 | PAYLOAD);
        assert_eq!(unpack(compact(id)).unwrap(), id);
    }
}

#[test]
fn mixed_tags_and_wide_payloads_roundtrip() {
    // One 62-bit leading delta and two 33-bit rotated lanes need a width
    // sum of 128. The high bit is data on a literal-only directory.
    let mut rows: Vec<Row> = (0u64..256)
        .map(|i| {
            [
                TermId(if i < 128 { 1 << 60 } else { 3 << 60 }),
                TermId(if i.is_multiple_of(2) {
                    1 << 60
                } else {
                    2 << 60 | PAYLOAD
                }),
                TermId(if i % 4 < 2 {
                    1 << 60 | i
                } else {
                    3 << 60 | (PAYLOAD - i)
                }),
            ]
        })
        .collect();
    rows.sort_unstable();
    let image = encode(&rows, Some(Layout::Literal), Packing::Standard).unwrap();
    assert_eq!(image[directory_start(&image)], 128);
    assert!(encode(&rows, Some(Layout::Repeated), Packing::Standard).is_err());
    let index = open(&image).unwrap();
    index.validate().unwrap();
    for (i, &row) in rows.iter().enumerate() {
        assert_eq!(index.get(i as u64).unwrap(), row);
    }
}

#[test]
fn retained_cursor_checks_the_first_endpoint_after_cache_clear_at_eof() {
    let rows = fixture(&[512]);
    let image = encode(&rows, Some(Layout::Offsets), Packing::Standard).unwrap();
    let mut index = open(&image).unwrap();
    permit(&mut index);
    let mut cursor = index.cursor();
    let key = pair(&rows[0]);
    for _ in 0..3 {
        assert_eq!(shortcut(&index, &key), None);
        assert_eq!(cursor.count(&key).unwrap(), 512);
        assert_eq!(shortcut(&index, &key), Some(0..512));
        index.clear_cache().unwrap();
    }
}

#[test]
fn admitted_and_ordinary_cursors_observe_cache_clear() {
    use crate::Probe;

    let rows = fixture(&[512]);
    for layout in [None, Some(Layout::Literal), Some(Layout::Offsets)] {
        let image = encode(&rows, layout, Packing::Standard).unwrap();
        let index = open(&image).unwrap();
        let key = pair(&rows[0]);
        let first = rows[0][2];
        let check = |cursor: &mut dyn Probe| {
            assert_eq!(cursor.seek(&key, first).unwrap(), Some(first));
            assert_eq!(cursor.in_frame(&key, first), Some(true));
            index.clear_cache().unwrap();
            assert_eq!(cursor.in_frame(&key, first), None);
            assert_eq!(cursor.next_in_frame(&key, first), None);
            assert_eq!(cursor.seek(&key, first).unwrap(), Some(first));
            assert_eq!(cursor.next_in_frame(&key, first), Some(Some(rows[1][2])));
        };
        check(&mut index.cursor());
        let mut admitted = index.try_query_probe(|_| true).unwrap();
        check(&mut *admitted);
    }
}

#[test]
fn a_valid_fence_cannot_hide_an_out_of_domain_row() {
    // The legacy payload, its CRC and the compact directory commitment
    // are all valid. Only the interior ID violates the compact domain.
    let rows = [[iri(0), iri(2), iri(1 << 29)], [iri(0), iri(4), iri(2)]];
    let legacy = encode(&rows, None, Packing::Standard).unwrap();
    let payload = &legacy[24..legacy.len() - 32 - 36];
    let valid = [[iri(0), iri(2), iri(1)], rows[1]];
    for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
        let original = encode(&valid, Some(layout), Packing::Standard).unwrap();
        let mut image = original[..24].to_vec();
        image.extend_from_slice(payload);
        let at = image.len();
        image.extend_from_slice(&original[directory_start(&original)..]);
        image[at + 1..at + 5].copy_from_slice(&crate::block_codec::crc32c(payload).to_le_bytes());
        image[at + 17..at + 19].copy_from_slice(&(payload.len() as u16).to_le_bytes());
        let image = forged(&image, 0, 0);
        assert!(open(&image).unwrap().validate().is_err());
    }
}

fn compare_folds(rows: &[Row]) {
    for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
        let valid = layout.check_rows(rows).is_ok() && rows.array_windows().all(|[a, b]| a < b);
        for mode in [Mode::Fold, Mode::Group, Mode::Both] {
            let check = Validation {
                layout: Some(layout),
                mode,
            };
            assert_eq!(check.folded(rows), valid, "rows {rows:?}");
        }
    }
}

#[test]
fn folds_match_scalar_order_and_domain_for_mixed_and_fixed_prefixes() {
    compare_folds(&[]);
    compare_folds(&[[iri(1), iri(0), iri(0)]]);
    compare_folds(&fixture(&[256]));
    let controls = [
        // A fixed pair, a fixed leading key and an unrestricted prefix.
        [
            [iri(0), iri(3), iri(2)],
            [iri(0), iri(3), iri(4)],
            [iri(0), iri(3), iri(7)],
        ],
        [
            [iri(0), iri(1), iri(8)],
            [iri(0), iri(3), iri(4)],
            [iri(0), iri(3), iri(7)],
        ],
        [
            [iri(0), iri(9), iri(8)],
            [iri(2), iri(3), iri(4)],
            [iri(4), iri(1), iri(0)],
        ],
    ];
    for base in controls {
        compare_folds(&base);
        for (i, row) in base.iter().enumerate() {
            let mut duplicate = base;
            duplicate[(i + 1) % base.len()] = *row;
            compare_folds(&duplicate);
            for lane in 0..row.len() {
                for tag in 0u64..16 {
                    for payload in [0, 1, PAYLOAD, PAYLOAD + 1, 1 << 59, (1 << 60) - 1] {
                        let mut trial = base;
                        trial[i][lane] = TermId((tag << 60) | payload);
                        compare_folds(&trial);
                    }
                }
            }
        }
    }
    let grouped = Validation {
        layout: Some(Layout::Offsets),
        mode: Mode::Group,
    };
    assert!(!grouped.folded(&[[iri(0); 4]]));
    assert!(!Validation::new(None).folded(&controls[0]));
}

#[test]
fn claimed_cuts_match_exact_search_for_both_sides_and_short_final_frame() {
    // Frame two both finishes a repeated posting and starts another.
    // The last frame has eight rows, seven carried over from posting two.
    let rows = fixture(&[585, 446, 1]);
    let fences: Vec<_> = rows
        .chunks(256)
        .map(|frame| *frame.last().unwrap())
        .collect();
    let expected = [[255, 0], [0, 0], [182, 73], [0, 0], [0, 7]];
    for (i, frame) in rows.chunks(256).enumerate() {
        for (side, &stored) in expected[i].iter().enumerate() {
            for claim in 0..=u8::MAX {
                let mut cells = expected;
                cells[i][side] = claim;
                let offsets = Offsets::new(cells.to_vec()).unwrap();
                for mode in [Mode::Scalar, Mode::Cuts, Mode::Both] {
                    let validation = Validation {
                        layout: Some(Layout::Offsets),
                        mode,
                    };
                    assert_eq!(
                        offsets.verify(i, &fences, frame, validation).is_ok(),
                        claim == stored,
                        "frame {i}, side {side}, claim {claim}"
                    );
                }
            }
        }
    }
}

fn must_reject<T>(result: io::Result<T>, cause: &str) {
    let error = result.err().expect("invalid compact frame accepted");
    assert_eq!(error.kind(), io::ErrorKind::InvalidData);
    assert_eq!(error.to_string(), cause);
}

fn crossing(layout: Layout) -> (Vec<u8>, Vec<u8>) {
    let rows: Vec<Row> = (0u64..768)
        .map(|j| {
            let id = if j < 256 {
                iri(j as usize)
            } else {
                TermId((2 << 60) + (j - 256))
            };
            [iri(0), iri(2), id]
        })
        .collect();
    let valid = encode(&rows, Some(layout), Packing::Standard).unwrap();
    let mut bad = valid.clone();
    let second = 24 + 283;
    let directory = directory_start(&bad);
    assert_eq!(directory, 24 + 3 * 283);
    assert_eq!(&bad[second + 24..second + 27], &[0, 0, 8]);

    // Move just the middle frame back by one. Its first ID becomes tag
    // one with ordinal 2^60 - 1. All fences and both run counts are legal.
    let base = (2u64 << 60) - 1;
    bad[second + 16..second + 24].copy_from_slice(&base.to_le_bytes());
    let crc = crate::block_codec::crc32c(&bad[second..second + 283]);
    bad[directory + 18..directory + 22].copy_from_slice(&crc.to_le_bytes());
    bad[directory + 22..directory + 26].copy_from_slice(&compact(TermId(base + 255)).to_le_bytes());
    (valid, forged(&bad, 0, 8))
}

const BAD_DOMAIN: &str = "unsupported compact directory IDs";

#[test]
fn packed_predicate_and_continuation_check_the_compact_domain() {
    use triplelight_core::storage::FrameAccess;

    let key = [iri(0), iri(2)];
    for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
        let (good, bad) = crossing(layout);
        for access in [FrameAccess::Predicate, FrameAccess::Continuation] {
            let control = open(&good).unwrap();
            let mut probe = crate::disk_index::frame_probe(&control, access, &mut |_| true);
            assert_eq!(probe.seek(&key, iri(255)).unwrap(), Some(iri(255)));
            assert_eq!(probe.seek(&key, iri(256)).unwrap(), Some(TermId(2 << 60)));

            let index = open(&bad).unwrap();
            must_reject(index.get(256), BAD_DOMAIN);
            let mut probe = crate::disk_index::frame_probe(&index, access, &mut |_| true);
            assert_eq!(probe.seek(&key, iri(255)).unwrap(), Some(iri(255)));
            must_reject(probe.seek(&key, iri(256)), BAD_DOMAIN);
        }
    }
}

#[test]
fn direct_word_stream_checks_the_compact_domain() {
    let key = [iri(0), iri(2)];
    let stream = |index: &DiskIndex, direct| {
        let range = index.range(&key).unwrap();
        assert_eq!(range, 0..768);
        let mut count = 0;
        index.fold_frames(key, range, direct, None, &|| {}, |frame| {
            frame.words(|_, mask| {
                count += mask.count_ones();
                Ok(())
            })
        })?;
        Ok::<_, io::Error>(count)
    };
    for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
        let (good, bad) = crossing(layout);
        assert_eq!(stream(&open(&good).unwrap(), true).unwrap(), 768);
        must_reject(stream(&open(&bad).unwrap(), false), BAD_DOMAIN);
        must_reject(stream(&open(&bad).unwrap(), true), BAD_DOMAIN);
    }
}

#[test]
fn packed_predicate_checks_the_pos_run_suffix() {
    use triplelight_core::storage::FrameAccess;

    let rows = fixture(&[256, 512]);
    let good = encode(&rows, Some(Layout::Offsets), Packing::Standard).unwrap();
    let at = 17 * 2 + 9;
    assert_eq!(good[directory_start(&good) + at], 255);
    let bad = forged(&good, at, 254);
    let key = pair(&rows[256]);
    let seek = |index: &DiskIndex| {
        let mut probe =
            crate::disk_index::frame_probe(index, FrameAccess::Predicate, &mut |_| true);
        probe.seek(&key, TermId(0))
    };
    assert_eq!(seek(&open(&good).unwrap()).unwrap(), Some(rows[256][2]));
    let index = open(&bad).unwrap();
    let cause = "POS offsets disagree with payload";
    must_reject(index.get(256), cause);
    must_reject(seek(&index), cause);
}

#[test]
fn repeated_pairs_keep_packed_delivery_only_inside_a_single_tag() {
    use crate::disk_index::reader::TailFrame;
    use triplelight_core::storage::FrameAccess;
    let key = [iri(0), iri(2)];
    for layout in [Layout::Literal, Layout::Repeated, Layout::Offsets] {
        let (image, _) = crossing(layout);
        let index = open(&image).unwrap();
        let mut probe =
            crate::disk_index::frame_probe(&index, FrameAccess::Predicate, &mut |_| true);
        assert_eq!(probe.seek(&key, iri(256)).unwrap(), Some(TermId(2 << 60)));
        assert_eq!(probe.frame_work().seeks, 0);
        let x = TermId((2 << 60) + 256);
        assert_eq!(probe.seek(&key, x).unwrap(), Some(x));
        assert_eq!(probe.frame_work().seeks, 1);
        let mut direct = Vec::new();
        let mut count = 0;
        index
            .fold_frames(key, 0..768, true, None, &|| {}, |frame| {
                direct.push(matches!(frame, TailFrame::Packed { .. }));
                frame.words(|_, mask| {
                    count += mask.count_ones();
                    Ok(())
                })
            })
            .unwrap();
        assert_eq!(direct, [false, false, true]);
        assert_eq!(count, 768);
    }
}
