use super::*;
use crate::block_codec::{Format, encode};

type Row = [TermId; 3];

fn decode(frame: &[u8], count: usize) -> io::Result<Vec<Row>> {
    let mut out = vec![[TermId(123); 3]];
    let result = Format::Adaptive.decode_into(frame, count, &mut out);
    if result.is_err() {
        assert!(out.is_empty());
    }
    result.map(|_| out)
}

#[test]
fn bounded_deterministic_round_trip_for_all_block_lengths() {
    let mut x = 0x32e5_1a4a_26be_7609_u64;
    for n in 1..=256 {
        for family in 0..4 {
            let rows: Vec<_> = (0..n as u64)
                .map(|i| {
                    x ^= x << 13;
                    x ^= x >> 7;
                    x ^= x << 17;
                    let a = if i < 7 { i + 1 } else { (1 << 56) + i };
                    match family {
                        0 => [a, (x & 3) * 999_991 + 1, x | 1],
                        1 => [1, 1, a],
                        2 => [a, 1 + (i % 61), 1 + (i % 29) * 0x08ff_ffff_ffff_ffff],
                        _ => [a, x | 1, x.rotate_left(13) | 1],
                    }
                    .map(TermId)
                })
                .collect();
            let plain = encode(&rows, true).unwrap();
            assert_eq!(decode(&plain, n).unwrap(), rows);
            let [gap, dict, all] = [Policy::Gap, Policy::Dictionary, Policy::All].map(|codec| {
                let frame = codec.encode(&rows).unwrap();
                assert_eq!(frame, codec.encode(&rows).unwrap());
                assert!(frame.len() <= plain.len());
                assert_eq!(decode(&frame, n).unwrap(), rows);
                if frame.len() == plain.len() {
                    assert_eq!(frame, plain);
                }
                frame.len()
            });
            assert!(all <= gap.min(dict));
        }
    }
    assert!(Policy::All.encode::<3>(&[]).is_err());
    assert!(Policy::All.encode(&[[TermId(1); 3]; 257]).is_err());
    assert!(
        Policy::All
            .encode(&[[TermId(2); 3], [TermId(1); 3]])
            .is_err()
    );
    assert!(Policy::All.encode(&[[TermId(2); 4]]).is_err());
}

#[test]
fn mixed_rotated_dictionary_large_jump_and_prefix_restart() {
    let rows: Vec<_> = (0..256u64)
        .map(|i| {
            [
                i + 1 + ((i >= 233) as u64) * (1 << 55),
                ((1 + (i % 3)) << 60) + (i % 3) * 555 + 1,
                (i % 161) + 1 + (1 << 44),
            ]
            .map(TermId)
        })
        .collect();
    let frame = Policy::All.encode(&rows).unwrap();
    assert_eq!(frame[24], GAP + 1);
    assert_eq!(frame[25], DICTIONARY);
    assert_eq!(frame[26], GAP + 1);
    assert_eq!(frame[27], 1);
    assert_eq!(frame[28], 233);
    let dictionary = 27 + 1 + RESTART + 32;
    assert_eq!(frame[dictionary], 3);
    assert_ne!(frame[dictionary + 1] & ROTATED, 0);
    assert_eq!(decode(&frame, 256).unwrap(), rows);
    assert!(
        Format::Rotated
            .decode_into::<3>(&frame, 256, &mut Vec::new())
            .is_err()
    );
    for end in 0..frame.len() {
        assert!(decode(&frame[..end], 256).is_err());
    }
    let mut extra = frame;
    extra.push(0);
    assert!(decode(&extra, 256).is_err());
}

fn lane(flag: u8, base: u64, payload: &[u8]) -> Vec<u8> {
    let mut data = vec![0; 27];
    data[16..24].copy_from_slice(&base.to_le_bytes());
    data[26] = flag;
    data.extend_from_slice(payload);
    data
}

#[test]
fn malformed_adaptive_lanes_are_rejected_before_returning_any_rows() {
    for flag in 194..=255 {
        assert!(decode(&lane(flag, 1, &[]), 4).is_err());
    }
    let d = |data: &[u8]| decode(&lane(DICTIONARY, 1, data), 4);
    // Three 2-bit values, then four 2-bit ordinals.
    assert!(d(&[3, 2, 0x24, 0x24]).is_ok());
    for data in [
        [0, 2, 0, 0],
        [1, 2, 0, 0],
        [129, 2, 0, 0],
        [3, 0, 0, 0],
        [3, 65, 0, 0],
        [3, 2, 0xe4, 0x24],
        [3, 2, 0x24, 0x34],
    ] {
        assert!(d(&data).is_err());
    }
    assert!(decode(&lane(DICTIONARY, u64::MAX, &[3, 2, 0x24, 0x24]), 4).is_err());
    let mut first = lane(0, 1, &[3, 2, 0x24, 0x24]);
    first[24] = DICTIONARY;
    assert!(decode(&first, 4).is_err());
    let g = |data: &[u8]| decode(&lane(GAP + 1, 1, data), 4);
    assert!(g(&[0, 0b1110]).is_ok());
    assert!(g(&[0, 0b1111]).is_err());
    assert!(g(&[0, 0b1_1110]).is_err());
    assert!(decode(&lane(GAP + 1, u64::MAX, &[0, 0b1110]), 4).is_err());
    let mut payload = vec![2, 1];
    payload.extend_from_slice(&33u64.to_le_bytes());
    payload.push(2);
    payload.extend_from_slice(&44u64.to_le_bytes());
    payload.push(0b1000);
    assert_eq!(
        g(&payload)
            .unwrap()
            .iter()
            .map(|r| r[2].0)
            .collect::<Vec<_>>(),
        [1, 33, 44, 45]
    );
    for (idx, value) in [(1, 0), (1, 4), (10, 1), (10, 4), (19, 0b1010), (19, 0b1001)] {
        let mut bad = payload.clone();
        bad[idx] = value;
        assert!(g(&bad).is_err());
    }
    payload[11..19].copy_from_slice(&u64::MAX.to_le_bytes());
    assert!(g(&payload).is_err());
}

#[test]
fn gap_histogram_agrees_with_direct_width_search() {
    for n in 1..=ROWS {
        for values in [
            vec![42; n],
            (0..n as u64).collect(),
            (0..n as u64).rev().collect(),
            (0..n as u64)
                .map(|i| (i % 17).wrapping_mul(1 << (i % 64)))
                .collect(),
        ] {
            let best = 8 * n;
            let direct = (0..=62)
                .map(|width| {
                    let resets = values
                        .array_windows()
                        .filter(|&&[a, b]| b < a || b - a >= 1 << width)
                        .count();
                    (width, 1 + packed_len(n, width) + RESTART * resets)
                })
                .filter(|&(_, size)| size < best)
                .min_by_key(|&(_, size)| size);
            assert_eq!(gap_plan(&values, best), direct);
        }
    }
}

#[test]
fn equal_endpoints_do_not_hide_intermediate_values_or_order_errors() {
    for col in 0..3 {
        let mut rows = [[TermId(1); 3]; 256];
        rows[128][col] = TermId(u64::MAX);
        let encoded = Policy::All.encode(&rows);
        if col == 0 {
            assert!(encoded.is_err());
        } else {
            assert_eq!(decode(&encoded.unwrap(), rows.len()).unwrap(), rows);
        }
    }
}

#[test]
fn collisions_preserve_first_occurrence_ordinals_up_to_the_symbol_limit() {
    let mut symbols = [0; MAX_SYMBOLS];
    let mut codes = [0; ROWS];
    let values: Vec<_> = (1..)
        .filter(|&v: &u64| v.wrapping_mul(0x9e37_79b9_7f4a_7c15) >> 55 == 0)
        .take(MAX_SYMBOLS + 1)
        .collect();
    let repeated: Vec<_> = values[..MAX_SYMBOLS]
        .iter()
        .copied()
        .cycle()
        .take(ROWS)
        .collect();
    assert_eq!(
        symbolize(&repeated, &mut symbols, &mut codes),
        Some(MAX_SYMBOLS)
    );
    assert_eq!(symbols, values[..MAX_SYMBOLS]);
    assert_eq!(codes, std::array::from_fn(|i| (i % MAX_SYMBOLS) as u64));
    assert_eq!(symbolize(&values, &mut symbols, &mut codes), None);
}

#[test]
fn dictionary_ordinals_span_bytes_and_reject_nonzero_padding() {
    for alphabet in [2usize, 3, 5, 9, 17, 33, 65, 128] {
        let bits = bit_width((alphabet - 1) as u64);
        let symbols: Vec<_> = (0..alphabet as u64).collect();
        for n in [alphabet + 1, 251, 255, 256] {
            let codes: Vec<_> = symbols.iter().copied().cycle().take(n).collect();
            let mut payload = vec![alphabet as u8, bits];
            pack(&symbols, bits as usize, &mut payload);
            pack(&codes, bits as usize, &mut payload);
            let mut frame = lane(DICTIONARY, 1, &payload);
            let rows = decode(&frame, n).unwrap();
            assert!(rows.iter().zip(codes).all(|(row, c)| row[2].0 == c + 1));
            if !(n * bits as usize).is_multiple_of(8) {
                *frame.last_mut().unwrap() |= 0x80;
                assert!(decode(&frame, n).is_err());
            }
            frame.pop();
            assert!(decode(&frame, n).is_err());
        }
    }
}

#[test]
fn measured_pos_lengths_match_every_packed_length_and_codec() {
    let mut seed = 0x0123_4567_89ab_cdef_u64;
    let policies = [
        None,
        Some(Policy::Gap),
        Some(Policy::Dictionary),
        Some(Policy::All),
    ];
    for n in 1..=256u64 {
        for family in 0..5 {
            let rows: Vec<_> = (0..n)
                .map(|i| {
                    seed ^= seed << 7;
                    seed ^= seed >> 9;
                    seed ^= seed << 8;
                    match family {
                        0 => [1, 1, 1 + i * 173],
                        1 => [1, 1 + i, 1 + (i % 4) * 0x1000_0000_0000_0001],
                        2 => [1, 1 + i / 9, 1 + (i % 9) * 1007],
                        3 => [1, 1 + i + u64::from(i > 86) * (1 << 61), seed | 1],
                        _ => [1, 1 + i / 15, 1 + i % 15],
                    }
                    .map(TermId)
                })
                .collect();
            for policy in policies {
                let bytes = policy
                    .map_or_else(|| encode(&rows, true), |p| p.encode(&rows))
                    .unwrap();
                let (cost, _) = projected_size(&rows, policy).unwrap();
                assert_eq!(cost, bytes.len(), "n={n} family={family}");
            }
        }
    }
}
