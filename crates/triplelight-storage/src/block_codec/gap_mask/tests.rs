//! Independent bit writer and scalar oracles. Exercise every width,
//! trailing alignment and restart seam, including corrupt records with
//! a hypothetical correct CRC at the outer frame layer.
use super::*;
use crate::block_codec::Format;

const KEY: [TermId; 2] = [TermId(1), TermId(2)];

fn fixture(n: usize, width: usize, anchors: bool, base: u64) -> (Vec<u8>, Vec<TermId>) {
    let mut ids = vec![TermId(base)];
    let mut bytes = Vec::new();
    for x in [1u64, 2, base] {
        bytes.extend(x.to_le_bytes());
    }
    bytes.extend([0, 0, GAP + width as u8, 0]);
    let mut body = vec![0u8; (width * n).div_ceil(8)];
    let mut cursor = base;
    for row in 1..n {
        if anchors && (row <= 2 || row + 1 == n || row % 17 == 0 || row % 29 == 0) {
            cursor += if row % 2 == 0 { 1 } else { 100_000 };
            bytes[27] += 1;
            bytes.push(row as u8);
            bytes.extend(cursor.to_le_bytes());
        } else {
            let step = 1 + (row * 11 + row / 3) % ((1 << width) - 1);
            cursor += step as u64;
            for k in 0..width {
                let bit = width * row + k;
                body[bit / 8] |= (((step >> k) & 1) as u8) << (bit % 8);
            }
        }
        ids.push(TermId(cursor));
    }
    bytes.extend(body);
    (bytes, ids)
}

fn collect(
    data: &[u8],
    n: usize,
    previous: Option<[TermId; 3]>,
    last: TermId,
) -> io::Result<Vec<TermId>> {
    let lane = GapMask::open(data, n, KEY, previous, [KEY[0], KEY[1], last])?;
    let mut ids = vec![];
    let mut prev = None;
    lane.words(&mut |word, mut mask| {
        assert_ne!(mask, 0);
        assert!(prev.is_none_or(|p| p < word));
        prev = Some(word);
        while mask != 0 {
            ids.push(TermId((word << 6) | u64::from(mask.trailing_zeros())));
            mask &= mask - 1;
        }
        Ok(())
    })?;
    Ok(ids)
}

fn reference(data: &[u8], n: usize, last: TermId) -> Option<Vec<TermId>> {
    let mut rows = vec![];
    Format::Adaptive.decode_into::<3>(data, n, &mut rows).ok()?;
    if rows[n - 1][2] != last
        || rows.iter().any(|r| r[..2] != KEY || r[2].0 == 0)
        || rows.array_windows().any(|[x, y]| x >= y)
    {
        return None;
    }
    Some(rows.iter().map(|r| r[2]).collect())
}

#[test]
fn lookup_matches_scalar_prefix_sums_for_every_packed_group() {
    for (width, entries, table) in [
        (1, 8, ONE.as_slice()),
        (2, 4, &TWO),
        (3, 4, &THREE),
        (4, 2, &FOUR),
    ] {
        for (i, &actual) in table.iter().enumerate() {
            let mut position = 0;
            let mut expected = 0u32;
            for field in 0..entries {
                let value = (i >> (field * width)) & ((1 << width) - 1);
                if value == 0 {
                    expected = 0;
                    break;
                }
                position += value;
                expected |= 1 << position;
            }
            assert_eq!(actual, expected);
        }
    }
}

#[test]
fn every_width_count_and_word_offset_with_and_without_anchors() {
    for width in 1..=4 {
        for anchors in [false, true] {
            for n in 1..=256 {
                let base = 1 + (n as u64 * 17) % 64;
                let (data, ids) = fixture(n, width, anchors, base);
                assert!(GapMask::accepts(&data));
                let last = ids[n - 1];
                assert_eq!(reference(&data, n, last).unwrap(), ids);
                assert_eq!(collect(&data, n, None, last).unwrap(), ids);
                assert!(collect(&data, n, Some([KEY[0], KEY[1], ids[0]]), last).is_err());
                assert!(collect(&data, n, None, TermId(last.0 + 1)).is_err());
            }
            for offset in 0..64 {
                let (data, ids) = fixture(256, width, anchors, u64::MAX - 2_000_000 - offset);
                assert_eq!(collect(&data, 256, None, ids[255]).unwrap(), ids);
            }
        }
    }
}

#[test]
fn malformed_payloads_match_checked_row_decoder_on_every_single_bit_flip() {
    for width in 1..=4 {
        for anchors in [false, true] {
            let n = 127;
            let (mut data, ids) = fixture(n, width, anchors, 51);
            let last = ids[n - 1];
            for length in 0..data.len() {
                assert!(collect(&data[..length], n, None, last).is_err());
            }
            for byte in 27..data.len() {
                for bit in 0..8 {
                    data[byte] ^= 1 << bit;
                    assert_eq!(
                        collect(&data, n, None, last).ok(),
                        reference(&data, n, last),
                        "width {width} anchors {anchors} byte {byte} bit {bit}"
                    );
                    data[byte] ^= 1 << bit;
                }
            }
            data[16..24].copy_from_slice(&u64::MAX.to_le_bytes());
            assert!(collect(&data, n, None, last).is_err());
        }
    }
}

#[test]
fn maximal_id_and_failure_during_mask_emission() {
    let (data, ids) = fixture(256, 1, false, u64::MAX - 255);
    assert_eq!(collect(&data, 256, None, TermId(u64::MAX)).unwrap(), ids);
    let lane = GapMask::open(&data, 256, KEY, None, [KEY[0], KEY[1], TermId(u64::MAX)]).unwrap();
    let mut calls = 0;
    let err = lane
        .words(&mut |_, _| {
            calls += 1;
            Err(io::Error::other("cancel"))
        })
        .unwrap_err();
    assert_eq!(calls, 1);
    assert_eq!(err.to_string(), "cancel");
}
