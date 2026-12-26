use super::*;
use crate::block_codec::{Format, Policy};
type Row = [TermId; 3];

fn read(frame: &[u8], len: usize) -> io::Result<Vec<Row>> {
    let mut dest = vec![[TermId(1); 3]; 27];
    let status = Format::Lagged.decode_into(frame, len, &mut dest);
    if status.is_err() {
        assert!(dest.is_empty());
    }
    status.map(|_| dest)
}

#[test]
fn compared_against_v17_for_every_length_and_structural_breaks() {
    let mut seen = 0;
    for period in [1, 3, 8, 11, 19, 32] {
        let mut rows = Vec::new();
        for i in 0..256_u64 {
            let offset = (i + u64::from(i > 103)) % period;
            let mut word = (offset + 1).wrapping_mul(FACTOR).wrapping_sub(i / period);
            if i.is_multiple_of(77) {
                word ^= u64::MAX;
            }
            rows.push([i + 1, offset + 2, word].map(TermId));
            let v17 = Policy::encode_stratified(&rows).unwrap();
            let v18 = Policy::encode_lagged(&rows).unwrap();
            assert!(v18.len() <= v17.len());
            assert_eq!(read(&v17, rows.len()).unwrap(), rows);
            assert_eq!(read(&v18, rows.len()).unwrap(), rows);
            if v18 != v17 {
                assert!(v18.len() < v17.len());
                assert!(v18[25..27].contains(&FLAG));
                let mut out = Vec::<Row>::new();
                assert!(
                    Format::Stratified
                        .decode_into(&v18, rows.len(), &mut out)
                        .is_err()
                );
                assert!(out.is_empty());
                seen += 1;
            }
        }
    }
    assert!(seen > 500, "{seen}");
}

fn literal_frame(base: u64, tail: &[u8]) -> Vec<u8> {
    let mut frame = vec![0_u8; 27];
    frame[0] = 1;
    frame[8] = 2;
    frame[16..24].copy_from_slice(&base.to_le_bytes());
    frame[26] = FLAG;
    frame.extend_from_slice(tail);
    frame
}

#[test]
fn an_escape_cannot_repeat_a_palette_difference() {
    let mut body = vec![1, 1, 2];
    body.extend_from_slice(&1u64.to_le_bytes());
    body.push(0b110);
    body.extend_from_slice(&3u64.to_le_bytes());
    body.extend_from_slice(&6u64.to_le_bytes());
    assert!(read(&literal_frame(1, &body), 4).is_err());
    body[12] = 4;
    let rows = read(&literal_frame(1, &body), 4).unwrap();
    assert_eq!(
        rows.iter().map(|r| r[2].0).collect::<Vec<_>>(),
        [1, 2, 4, 6]
    );
}

#[test]
fn wrapping_anchors_and_absolute_restart_have_independent_chains() {
    // Lag 2. Differences -2 and +4, then an absolute reset of chain zero.
    // Selectors are 0, 1, 2, 1, 0 from the least-significant bit.
    let mut body = vec![2, 2, 1];
    for word in [u64::MAX - 2, u64::MAX - 1, 4] {
        body.extend_from_slice(&word.to_le_bytes());
    }
    body.extend_from_slice(&[0b01_10_01_00, 0]);
    body.extend_from_slice(&17_u64.to_le_bytes());
    let frame = literal_frame(1, &body);
    let output: Vec<_> = read(&frame, 7).unwrap().iter().map(|r| r[2].0).collect();
    assert_eq!(output, [1, u64::MAX - 2, u64::MAX, 1, 17, 5, 15]);
    for n in 0..frame.len() {
        assert!(read(&frame[..n], 7).is_err());
    }
    for (pos, value) in [
        (27, 0),
        (27, 33),
        (28, 0),
        (28, 16),
        (29, 0),
        (29, 3),
        (54, 3),
        (55, 4),
    ] {
        let mut bad = frame.clone();
        bad[pos] = value;
        assert!(read(&bad, 7).is_err(), "accepted at {pos}, {value}");
    }
    let mut bad = frame.clone();
    bad.copy_within(38..46, 46);
    assert!(read(&bad, 7).is_err());
    bad = frame;
    bad.swap(24, 26);
    assert!(read(&bad, 7).is_err());
}

#[test]
fn projected_strictly_increasing_lane_handles_width_zero_and_rejects_duplicates() {
    let mut body = vec![1, 1, 0];
    body.extend_from_slice(&19_u64.to_le_bytes());
    let frame = literal_frame(99, &body);
    let mut out = [TermId(0); ROWS];
    let key = [TermId(1), TermId(2)];
    assert_eq!(
        Format::Lagged
            .ordered_lane::<2>(&frame, key, &mut out)
            .unwrap(),
        Some(false)
    );
    for (i, id) in out.iter().enumerate() {
        assert_eq!(id.0, 99 + 19 * i as u64);
    }
    body[3] = 0;
    let duplicate = literal_frame(99, &body);
    assert!(
        Format::Lagged
            .ordered_lane::<2>(&duplicate, key, &mut out)
            .is_err()
    );
}

#[test]
fn high_entropy_lane_retains_previous_bytes_and_ties_do_not_replace() {
    let mut x = 0x81c1_7258_45c1_0a42_u64;
    let mut ids = [0; ROWS];
    for word in &mut ids {
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        *word = x;
    }
    let original = vec![37; 2048];
    let mut bytes = original.clone();
    assert!(!encode(&ids, 2048, 0, &mut bytes));
    assert_eq!(bytes, original);
    let repeated = std::array::from_fn::<_, ROWS, _>(|i| {
        ((i % 8) as u64)
            .wrapping_mul(FACTOR)
            .wrapping_add((i as u64 / 8) % 23)
    });
    assert!(encode(&repeated, 2048, 0, &mut bytes));
    let mut unchanged = vec![19; bytes.len() + 20];
    assert!(!encode(&repeated, bytes.len(), 20, &mut unchanged));
    assert_eq!(unchanged, vec![19; bytes.len() + 20]);
}
