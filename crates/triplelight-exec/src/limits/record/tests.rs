use super::Encoding;
use crate::model::TermId;
use std::io::{self, ErrorKind};

fn roundtrip(codec: Encoding, seq: u64, row: &[TermId]) -> Vec<u8> {
    let raw = 8 * (row.len() + 1);
    let mut wire = Vec::with_capacity(raw);
    let base = wire.as_ptr();
    codec.encode(&mut wire, seq, row).unwrap();
    assert_eq!(wire.as_ptr(), base);
    assert!(wire.len() <= raw);
    let mut scratch = vec![0; raw];
    let mut reader = wire.as_slice();
    let (position, decoded) = codec.decode(&mut reader, &mut scratch, true).unwrap();
    assert_eq!(position, seq);
    assert_eq!(decoded, row);
    assert!(reader.is_empty());
    wire
}

#[test]
fn every_tag_and_high_payload_nibble_preserves_the_full_term() {
    let mut patterns = vec![0, 1, (1u64 << 56) - 1];
    for bit in 0..56 {
        patterns.extend([1 << bit, (1 << bit) - 1]);
    }
    for tag in 0..256 {
        for &payload in &patterns {
            let id = TermId(tag << 56 | payload);
            for codec in [Encoding::Tagged, Encoding::Inline] {
                assert_eq!(codec.unfold(codec.fold(id)), id);
                roundtrip(codec, 0, &[id, TermId(0)]);
            }
        }
    }
}

#[test]
fn every_width_and_ordinal_transition_including_zero_columns() {
    for codec in [Encoding::Tagged, Encoding::Inline] {
        for lane in 1..=8 {
            let end = (1u64 << (8 * lane - 3)) - 1;
            for row in [&[][..], &[TermId(0)], &[TermId(1), TermId(2), TermId(3)]] {
                let wire = roundtrip(codec, end, row);
                assert_eq!(wire.len(), lane * (row.len() + 1));
                assert_eq!(usize::from(wire[0] & 7), lane - 1);
                if lane < 8 {
                    assert_eq!(
                        roundtrip(codec, end + 1, row).len(),
                        (lane + 1) * (row.len() + 1)
                    );
                }
            }
        }
        let error = codec.encode(&mut Vec::new(), 1 << 61, &[]).unwrap_err();
        assert_eq!(error.kind(), ErrorKind::InvalidInput);
    }
    assert_eq!(
        roundtrip(Encoding::Raw, u64::MAX, &[TermId(u64::MAX)]).len(),
        16
    );
}

#[test]
fn tiny_inline_literal_and_maximal_payload_have_different_widths() {
    let small = TermId(0xf100000000000078);
    let full = TermId(0xf767666564636261);
    assert_eq!(roundtrip(Encoding::Tagged, 0, &[small]).len(), 16);
    assert_eq!(roundtrip(Encoding::Inline, 0, &[small]).len(), 4);
    assert_eq!(roundtrip(Encoding::Inline, 0, &[full]).len(), 16);
    assert_eq!(roundtrip(Encoding::Inline, 0, &[small, full]).len(), 24);
}

#[test]
fn short_overlong_and_noncanonical_records_fail_without_returning_an_answer() {
    for codec in [Encoding::Tagged, Encoding::Inline] {
        let wire = roundtrip(codec, 510, &[TermId(0xe000000000000011)]);
        let decode =
            |mut input: &[u8]| -> io::Result<_> { codec.decode(&mut input, &mut [0; 16], true) };
        for i in 0..wire.len() {
            assert_eq!(
                decode(&wire[..i]).unwrap_err().kind(),
                ErrorKind::UnexpectedEof
            );
        }
        let mut extra = wire.clone();
        extra.push(0);
        assert_eq!(decode(&extra).unwrap_err().kind(), ErrorKind::InvalidData);
        assert_eq!(
            decode(&[1, 0, 0, 0]).unwrap_err().kind(),
            ErrorKind::InvalidData
        );
    }
}
