use super::super::super::{Orientation, Relation, Shape};
use super::*;
use crate::contract::{Index, Triple, ORDERS};

fn proof(n: usize, pattern: usize) {
    let positions = (0..n).filter(|i| match pattern {
        0 => false,
        1 => true,
        2 => i % 2 == 0,
        3 => i / 512 % 3 == 1,
        4 => i % 1025 == 0,
        _ => (i * 73 + i / 39) % 127 < 18,
    });
    let dense = Bits::starts(n, positions);
    let mut compact = Bits::from_words(n, dense.words.clone());
    compact.sparsify();
    assert_eq!(compact.words, dense.words);
    assert_eq!(compact.samples.len(), n.div_ceil(2048));
    let bytes: Vec<_> = compact
        .words
        .iter()
        .chain(&compact.samples)
        .flat_map(|v| v.to_le_bytes())
        .collect();
    let mut decoder = Decoder::Slice(&bytes);
    let restored = Bits::read_sparse(&mut decoder, n).unwrap();
    assert_eq!(restored.samples, compact.samples);
    assert_eq!(restored.ones, dense.ones);
    assert!(restored.sparse);
    assert!(matches!(decoder, Decoder::Slice([])));
    let mut scalar = Work::default();
    let mut owner = restored.strict_owners(&mut Work::default());
    for i in 0..=n {
        let mut w = Work::default();
        assert_eq!(restored.rank(i, &mut w), dense.rank(i, &mut scalar));
        assert!(w.read_bytes <= 72);
        if i < n {
            if pattern != 0 && pattern != 3 && restored.valid_starts(restored.ones) {
                let mut used = Work::default();
                let mut base = Work::default();
                assert_eq!(owner(i, &mut used), restored.owner(i, &mut base));
                assert!(used.read_bytes <= base.read_bytes);
            }
            let mut used = Work::default();
            assert_eq!(
                restored.forward(i, &mut used),
                dense.forward(i, &mut scalar)
            );
            assert!(used.read_bytes <= 72);
        }
    }
    for one in [true, false] {
        let count = if one { dense.ones } else { n - dense.ones };
        for i in 0..count {
            let mut w = Work::default();
            assert_eq!(
                restored.selected(one, i, &mut w),
                dense.selected(one, i, &mut scalar)
            );
            assert!(w.read_bytes <= 256);
        }
    }
}

#[test]
fn all_membership_shapes_and_tail_alignments_preserve_select_and_rank() {
    for n in [
        0, 1, 63, 64, 65, 511, 512, 513, 1024, 1025, 1535, 1536, 1537, 2047, 2048, 2049, 4095,
        4096, 4097, 16_391,
    ] {
        for pattern in 0..6 {
            proof(n, pattern);
        }
    }
}

#[test]
fn reject_each_malformed_sample_or_dirty_padding() {
    let n = 5_195;
    let mut compact = Bits::starts(n, (0..n).step_by(37));
    compact.sparsify();
    let mut bytes: Vec<_> = compact
        .words
        .iter()
        .chain(&compact.samples)
        .flat_map(|v| v.to_le_bytes())
        .collect();
    let base = compact.words.len() * 64;
    for bit in n..bytes.len() * 8 {
        bytes[bit / 8] ^= 1 << (bit % 8);
        assert!(
            Bits::read_sparse(&mut Decoder::Slice(&bytes), n).is_err(),
            "accepted corruption at {bit}, sample start {base}"
        );
        bytes[bit / 8] ^= 1 << (bit % 8);
    }
    for cut in 0..bytes.len() {
        assert!(Bits::read_sparse(&mut Decoder::Slice(&bytes[..cut]), n).is_err());
    }
    assert!(Bits::read_sparse(&mut Decoder::Slice(&[]), u32::MAX as usize + 1).is_err());
}

#[test]
fn only_profitable_masks_on_existing_source_layers_are_admissible() {
    for (m, sigma, mode, mask) in [
        (0, 0, "support", 0),
        (512, 17, "support", 0),
        (513, 1, "subject", 0),
        (513, 2, "support", 3),
        (1024, 1, "predicate", 0),
        (1025, 1, "subject", 1),
        (2049, 257, "predicate", 1022),
        (2049, 257, "front5", 62),
        (2049, 257, "support", 1023),
        (usize::MAX, 1, "subject", 0),
        (2049, usize::MAX, "support", 0),
    ] {
        assert_eq!(SupportRanks::choose(m, sigma, mode).mask(), mask);
    }
    assert!(SupportRanks::checked(3, 2048, 1).is_err());
    assert!(SupportRanks::checked(1, 1024, 4).is_err());
    assert!(SupportRanks::checked(u64::MAX, 4096, 65536).is_err());
    assert!(SupportRanks::checked(1, usize::MAX, 0).is_err());
    assert_eq!(
        SupportRanks::choose(2048, 65536, "support").end_bound(),
        1408
    );
}

fn fixture() -> Vec<Triple> {
    let mut rows = vec![];
    for i in 0..1537u64 {
        let s = if i == 1536 { u64::MAX } else { i * 11 };
        rows.push([s, 0, i % 17]);
        rows.push([s, 1 + i % 255, 12345 + i % 257]);
        if i % 3 == 0 {
            rows.extend([[s, u64::MAX, 0], [s, u64::MAX, u64::MAX]]);
        }
    }
    rows
}

#[test]
fn exact_support_savings_survive_both_readers_and_all_six_orders() {
    let input = fixture();
    for axis in [
        Orientation::Rows,
        Orientation::Ternary(Some(3)),
        Orientation::Binary,
    ] {
        for mode in ["off", "subject", "predicate", "front5", "support"] {
            let mut index = Relation::residual::<u32>(
                &input,
                None,
                vec![],
                None,
                "off",
                None,
                Shape { axis, forest: None },
            );
            let original = index.size();
            let m = index.subjects.len();
            let profile = SupportRanks::choose(m, index.domain[1].len(), mode);
            profile.apply(&mut index.subjects, &mut index.predicates);
            assert_eq!(
                SupportRanks::of(&index.subjects, &index.predicates),
                profile
            );
            let size = index.size();
            let saved =
                8 * (m.div_ceil(512) - m.div_ceil(2048)) * profile.mask().count_ones() as usize;
            assert_eq!(
                size.framing,
                original.framing + 8 * u64::from(mode != "off")
            );
            assert_eq!(size.payload, original.payload);
            assert_eq!(size.navigation + saved as u64, original.navigation);
            let mut bytes = vec![];
            index.write(&mut bytes).unwrap();
            let exact = bytes.len() as u64 + (1 << 20);
            assert!(Relation::open_reader(&mut bytes.as_slice(), bytes.len(), exact - 1).is_err());
            let loaded = Relation::open_reader(&mut bytes.as_slice(), bytes.len(), exact).unwrap();
            let regular = Relation::open(&bytes).unwrap();
            assert_eq!(loaded.size(), size);
            let mut restored = vec![];
            regular.write(&mut restored).unwrap();
            assert_eq!(bytes, restored);
            for order in ORDERS {
                let mut expected = input.clone();
                expected.sort_unstable_by_key(|row| order.map(|j| row[j]));
                let mut result = vec![];
                loaded.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
                    result.push(row);
                    true
                });
                assert_eq!(result, expected);
                for row in expected.iter().step_by(211) {
                    let prefix = [row[order[0]], row[order[1]]];
                    let q = loaded.seek(order, &prefix, row[order[2]], &mut Work::default());
                    assert_eq!(q, Some(*row));
                    let count = expected
                        .iter()
                        .filter(|x| [x[order[0]], x[order[1]]] == prefix)
                        .count();
                    assert_eq!(
                        loaded.count(order, &prefix, &mut Work::default()),
                        count as u64
                    );
                }
            }
        }
    }
}

#[test]
fn the_entire_mixed_directory_must_fit_before_any_payload_read() {
    let m = 4097usize;
    let ranks = SupportRanks::checked(0b101, m, 3).unwrap();
    let size = Bits::stream_bytes(m) as usize + 16 * (m.div_ceil(64) + m.div_ceil(STEP));
    let short = vec![0; size - 1];
    let mut decoder = Decoder::Slice(&short);
    assert!(ranks.restore(&mut decoder, m, [1, 3]).is_err());
    assert!(matches!(decoder, Decoder::Slice(remaining) if remaining.len() == short.len()));
}
