use super::*;

fn test_subjects(first: u64, jumps: &[(usize, u64)]) -> [u64; 256] {
    std::array::from_fn(|i| {
        first
            + i as u64
            + jumps
                .iter()
                .filter(|(pos, _)| *pos <= i)
                .map(|(_, n)| n)
                .sum::<u64>()
    })
}

fn check(sequence: [u64; 256]) {
    let table = Table::new().unwrap();
    assert!(table.publish(9, |i| TermId(sequence[i])));
    assert!(!table.publish(9, |i| TermId(sequence[i])));
    let interval = table.recover(9, TermId(sequence[255])).unwrap();
    assert!((0..256).map(|i| interval.id(i)).eq(sequence));
    let mut decoded = Vec::new();
    let mut previous = None;
    interval
        .words(|word, mut bits| {
            assert!(previous.is_none_or(|n| n < word));
            previous = Some(word);
            assert_ne!(bits, 0);
            while bits != 0 {
                decoded.push((word << 6) + u64::from(bits.trailing_zeros()));
                bits &= bits - 1;
            }
            Ok(())
        })
        .unwrap();
    assert_eq!(sequence.as_slice(), decoded);
    let mut calls = 0;
    let result = interval.words(|_, _| {
        calls += 1;
        Err(io::Error::other("cancel"))
    });
    assert!(result.is_err());
    assert_eq!(calls, 1);
}

#[test]
fn every_position_and_terminal_id() {
    for pos in 1..256 {
        for width in [1, 63, 64, 65, 65535] {
            check(test_subjects(u64::MAX - 255 - width, &[(pos, width)]));
            check(test_subjects(pos as u64, &[(pos, width)]));
        }
    }
    check(test_subjects(1, &[]));
    let gaps = [
        (1, 1),
        (2, 3),
        (3, 7),
        (60, 65535),
        (127, 1),
        (128, 8),
        (254, 7),
        (255, 9),
    ];
    for first in 1..=64 {
        check(test_subjects(first, &gaps));
    }
}

#[test]
fn refuse_overflow_duplicates_and_excess_exceptions() {
    let table = Table::new().unwrap();
    for ids in [
        test_subjects(1, &[(17, 65536)]),
        test_subjects(
            1,
            &[
                (1, 1),
                (2, 1),
                (3, 1),
                (4, 1),
                (5, 1),
                (6, 1),
                (7, 1),
                (8, 1),
                (9, 1),
            ],
        ),
        [18; 256],
    ] {
        assert!(!table.publish(17, |i| TermId(ids[i])));
        assert!(table.recover(17, TermId(ids[255])).is_none());
    }
}

#[test]
fn collisions_never_replace_a_proof() {
    let table = Table::new().unwrap();
    let ranks: Vec<usize> = (0..10000)
        .filter(|i| (*i as u32).wrapping_mul(0x9e37_79b9) >> 24 == 0)
        .take(PROBES + 1)
        .collect();
    assert_eq!(ranks.len(), PROBES + 1);
    for (i, &rank) in ranks.iter().enumerate() {
        let ids = test_subjects(rank as u64 + 1, &[(i + 1, 9)]);
        assert_eq!(table.publish(rank, |j| TermId(ids[j])), i < PROBES);
    }
    for (i, &rank) in ranks.iter().enumerate() {
        let ids = test_subjects(rank as u64 + 1, &[(i + 1, 9)]);
        let proof = table.recover(rank, TermId(ids[255]));
        if i == PROBES {
            assert!(proof.is_none());
        } else {
            assert!((0..256).map(|j| proof.unwrap().id(j)).eq(ids));
        }
    }
}
