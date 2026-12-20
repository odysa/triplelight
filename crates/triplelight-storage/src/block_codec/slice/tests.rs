use super::*;
use crate::block_codec::{Policy, encode};

fn make(rows: &[Key], codec: Format) -> Vec<u8> {
    match codec {
        Format::Adaptive => Policy::All.encode(rows).unwrap(),
        _ => encode(rows, true).unwrap(),
    }
}

#[test]
fn borrowed_bits_cross_boundaries_preserve_resets_and_check_selection() {
    for codec in [Format::Rotated, Format::Adaptive] {
        let source: Vec<_> = (0..512u64)
            .map(|i| [10 + 997 * (i / 97), 1 + 1021 * (i % 97), 1 + i % 2].map(TermId))
            .collect();
        let mut file = vec![0; 24];
        let mut window = Window::default();
        let mut seen_reset = false;
        let mut seen_shift = false;
        for (frame, rows) in source.chunks(ROWS).enumerate() {
            let bytes = make(rows, codec);
            window.advance(file.len() as u64, &bytes, rows);
            file.extend_from_slice(&bytes);
            for skip in 0..ROWS {
                let stop = (frame + 1) * ROWS;
                let span = stop - skip - (stop - 1 - skip) % 2;
                let expected: Vec<_> = source[skip..skip + span]
                    .iter()
                    .step_by(2)
                    .map(|&[o, s, p]| [p, o, s])
                    .collect();
                let local = make(&expected, codec);
                let (data, charge) = window
                    .interval(skip, span)
                    .encode(&local, &expected)
                    .unwrap();
                let policy = (codec == Format::Adaptive).then_some(Policy::All);
                let (size, objects) =
                    crate::block_codec::projected_size(&expected, policy).unwrap();
                assert_eq!(size, local.len());
                let expected_cost = window
                    .interval(skip, span)
                    .measure(expected.len(), objects.unwrap());
                let (bytes, calls, merged_size) = requests(&data);
                assert_eq!(expected_cost, Some((data.len(), bytes, calls, merged_size)));
                seen_reset |= data[23] > 0;
                seen_shift |= !(skip * width(data[21]).unwrap()).is_multiple_of(8);
                let read = |data: &[u8], source: &[u8]| -> io::Result<Vec<Key>> {
                    let mut out = Vec::new();
                    let mut requested = 0;
                    project(
                        codec,
                        data,
                        expected.len(),
                        *expected.last().unwrap(),
                        &mut out,
                        0,
                        |offset, bytes| {
                            let start = offset as usize;
                            let piece = source
                                .get(start..)
                                .and_then(|v| v.get(..bytes.len()))
                                .ok_or_else(|| invalid("bad fixture offset"))?;
                            bytes.copy_from_slice(piece);
                            requested += piece.len();
                            Ok(())
                        },
                    )?;
                    assert_eq!(requested, charge);
                    Ok(out)
                };
                assert_eq!(read(&data, &file).unwrap(), expected);
                if skip == 3 && frame == 1 {
                    let mut stale = file.clone();
                    let offset = u64::from_le_bytes(data[..8].try_into().unwrap()) as usize;
                    stale[offset] ^= 1;
                    assert!(read(&data, &stale).is_err());
                    let gap = combined(&data, &data[HEADER..], u16::MAX).unwrap();
                    let extra = (gap.end - gap.start) as usize - charge;
                    assert!(extra > 0);
                    assert_eq!(requests(&data), (charge, 2, Some(charge + extra)));
                    let mut fixed = data.clone();
                    require_merge(&mut fixed).unwrap();
                    assert!(merged(&fixed) && !encoded(&fixed));
                    for (payload, limit, joined) in [
                        (&data, extra - 1, false),
                        (&data, extra, true),
                        (&data, extra + 1, true),
                        (&fixed, 0, true),
                    ] {
                        let mut calls = Vec::new();
                        let mut decoded = Vec::new();
                        let mut run = |source: &[u8]| {
                            calls.clear();
                            project(
                                codec,
                                payload,
                                expected.len(),
                                *expected.last().unwrap(),
                                &mut decoded,
                                limit as u16,
                                |offset, dst| {
                                    calls.push(dst.len());
                                    let offset = offset as usize;
                                    dst.copy_from_slice(&source[offset..offset + dst.len()]);
                                    Ok(())
                                },
                            )?;
                            assert_eq!(decoded, expected);
                            assert_eq!(calls.len(), if joined { 1 } else { 2 });
                            assert_eq!(
                                calls.iter().sum::<usize>(),
                                charge + if joined { extra } else { 0 }
                            );
                            Ok::<_, io::Error>(())
                        };
                        run(&file).unwrap();
                        assert!(run(&stale).is_err());
                    }
                    fixed[HEADER..HEADER + 8].copy_from_slice(&data[..8]);
                    assert!(read(&fixed, &file).is_err());
                    for end in 0..data.len() {
                        assert!(read(&data[..end], &file).is_err());
                    }
                    let mask = HEADER
                        + PIECE
                        + RESTART * (usize::from(data[23]) + usize::from(data[HEADER + 23]));
                    for (idx, bad) in [
                        (20, 0),
                        (21, 193),
                        (22, 255),
                        (23, 255),
                        (24, 0),
                        (25, 194),
                        (26, 3),
                        (HEADER + 22, 1),
                        (mask, data[mask] ^ 1),
                        (mask + 1, data[mask + 1] ^ 1), // one missing subject
                        (mask + 1, data[mask + 1] ^ 2), // one extra subject
                    ] {
                        let mut invalid = data.clone();
                        invalid[idx] = bad;
                        assert!(read(&invalid, &file).is_err());
                    }
                }
            }
        }
        assert!(seen_shift);
        assert_eq!(seen_reset, codec == Format::Adaptive);
    }
}

#[test]
fn rotated_and_constant_subject_lanes_round_trip() {
    for shuffled in [false, true] {
        let source: Vec<_> = (1..=256u64)
            .map(|i| [i, if shuffled { i | ((i % 2) << 60) } else { 5 }, 4].map(TermId))
            .collect();
        let bytes = make(&source, Format::Rotated);
        let mut window = Window::default();
        window.advance(24, &bytes, &source);
        let rows: Vec<_> = source[15..].iter().map(|&[o, s, p]| [p, o, s]).collect();
        let (data, charge) = window
            .interval(15, rows.len())
            .encode(&make(&rows, Format::Rotated), &rows)
            .unwrap();
        assert_eq!(charge > 0, shuffled);
        assert!(require_merge(&mut data.clone()).is_err());
        let mut invalid = data.clone();
        invalid[24] = MERGED;
        let mut out = Vec::new();
        project(
            Format::Rotated,
            &data,
            rows.len(),
            *rows.last().unwrap(),
            &mut out,
            0,
            |offset, buf| {
                let start = (offset - 24) as usize;
                buf.copy_from_slice(&bytes[start..start + buf.len()]);
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(out, rows);
        assert!(
            project(
                Format::Rotated,
                &invalid,
                rows.len(),
                *rows.last().unwrap(),
                &mut out,
                0,
                |_, _| panic!("no read before rejecting missing second interval"),
            )
            .is_err()
        );
    }
}

#[test]
fn direct_output_handles_full_width_and_restart_only_subjects() {
    for codec in [Format::Rotated, Format::Adaptive] {
        let source: Vec<_> = (1..=256_u64)
            .map(|i| {
                let subject = if codec == Format::Adaptive {
                    if i <= 128 { 1 } else { 1 << 40 }
                } else if i == 256 {
                    u64::MAX
                } else {
                    i
                };
                [i, subject, 7].map(TermId)
            })
            .collect();
        let encoded = make(&source, codec);
        let mut window = Window::default();
        window.advance(24, &encoded, &source);
        let rows: Vec<_> = source.iter().map(|&[o, s, p]| [p, o, s]).collect();
        let (data, charge) = window
            .interval(0, ROWS)
            .encode(&make(&rows, codec), &rows)
            .unwrap();
        if codec == Format::Adaptive {
            assert_eq!((data[21], data[23], charge), (65, 1, 0));
        } else {
            assert_eq!((data[21], charge), (64, 8 * ROWS));
        }
        let mut output = vec![[TermId(0); 3]; ROWS];
        let mut bytes_read = 0;
        project(
            codec,
            &data,
            ROWS,
            *rows.last().unwrap(),
            &mut output,
            128,
            |offset, buf| {
                let start = (offset - 24) as usize;
                buf.copy_from_slice(&encoded[start..start + buf.len()]);
                bytes_read += buf.len();
                Ok(())
            },
        )
        .unwrap();
        assert_eq!(bytes_read, charge);
        assert_eq!(output, rows);
    }
}

#[test]
fn one_packed_endpoint_preserves_both_orientations_and_fails_closed() {
    for codec in [Format::Rotated, Format::Adaptive] {
        let source: Vec<_> = (0..512u64)
            .map(|i| [10 + 997 * (i / 97), 1 + 1021 * (i % 97), 1 + i % 2].map(TermId))
            .collect();
        let expected: Vec<_> = source
            .iter()
            .step_by(2)
            .map(|&[o, s, p]| [p, o, s])
            .collect();
        let local = make(&expected, codec);
        let mut window = Window::default();
        for (index, rows) in source.chunks(ROWS).enumerate() {
            let first = index == 0;
            let cut = if first { 0 } else { 254 };
            let residual = if first {
                &expected[128..]
            } else {
                &expected[..128]
            };
            let file = make(rows, codec);
            window.advance(24, &file, rows);
            let policy = (codec == Format::Adaptive).then_some(Policy::All);
            let (flag, object, _) = crate::block_codec::projected_lanes(&expected, policy).unwrap();
            let (_, _, subject) = crate::block_codec::projected_lanes(residual, policy).unwrap();
            let object = if flag != 0 { object + 8 } else { 0 };
            let charge = window
                .endpoint(cut, first, false)
                .unwrap()
                .measure(128, object, subject);
            let data = window
                .endpoint(cut, first, true)
                .unwrap()
                .encode(256, 128, &local, &make(residual, codec))
                .unwrap();
            let replay = |bytes: &[u8], damage| {
                let mut out = Vec::new();
                let mut fetched = 0;
                project(codec, bytes, 256, expected[255], &mut out, 0, |at, buf| {
                    let start = at as usize - 24;
                    buf.copy_from_slice(&file[start..start + buf.len()]);
                    if damage {
                        buf[0] ^= 1;
                    }
                    fetched += buf.len();
                    Ok(())
                })?;
                Ok::<_, io::Error>((out, fetched))
            };
            let (actual, fetched) = replay(&data, false).unwrap();
            assert_eq!(actual, expected);
            assert_eq!(charge, (data.len(), fetched));
            assert!(replay(&data, true).is_err());
            for at in [0, 24, 27, 35, 36, data.len() - 1] {
                assert!(replay(&data[..at], false).is_err());
            }
            for (at, value) in [(21, 193), (22, 1), (27, 0), (26, 255)] {
                let mut changed = data.clone();
                changed[at] = value;
                assert!(replay(&changed, false).is_err());
            }
            let mut changed = data.clone();
            changed[36 + usize::from(data[23]) * RESTART] ^= 1;
            assert!(replay(&changed, false).is_err());
        }
    }
}
