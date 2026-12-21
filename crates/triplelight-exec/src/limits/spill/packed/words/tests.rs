//! Reach theoretical counts without writing a multi-billion-record file.
//! Seed a realizable prefix, then run the real append and close operations.
use super::{Format, Rank, Residual, Tally, Word, dense, ordinal_minimum};
use crate::{limits::record::Encoding, model::TermId};
use std::collections::BTreeSet;

const MAX: u64 = 1 << 61;

fn residual(n: u64, lanes: u128) -> Word {
    if n > Residual::MASK {
        return Word(Residual::PLAIN + (n - 1));
    }
    Word((((lanes - ordinal_minimum(n, 0)) as u64) << 31) | n)
}

fn pending(n: u64, lanes: u128) -> (Rank, Word) {
    if n > dense::LAST as u64 {
        (Rank(u32::MAX), Word(n))
    } else {
        (Rank(n as u32), Word(lanes as u64))
    }
}

fn append(format: Format, n: u64, lanes: u128, last: u8) -> std::io::Result<Word> {
    let record = [last - 1];
    if format == Format::Residual {
        let mut word = residual(n, lanes);
        Residual.record(&mut word, &record)?;
        Ok(word)
    } else {
        let (mut counter, mut word) = pending(n, lanes);
        counter.record(&mut word, &record)?;
        counter.finish(&mut word);
        Ok(word)
    }
}

#[test]
fn exact_count_limits_digit_boundaries_and_plain_fallbacks() {
    let mut counts = BTreeSet::from([0, 1, 2, MAX - 1, MAX]);
    for n in (1..8)
        .map(|k| 1u64 << (8 * k - 3))
        .chain([Residual::MASK, dense::LAST as u64])
    {
        counts.extend([n - 1, n, n + 1]);
    }
    for (format, name, limit) in [
        (Format::Residual, "bits", Residual::MASK),
        (Format::Rank, "dense", dense::LAST as u64),
    ] {
        for &n in &counts {
            let (lo, hi) = (ordinal_minimum(n, 0), 8 * n as u128);
            for (case, lanes) in [("low", lo), ("middle", (lo + hi) / 2), ("high", hi)] {
                let word = if n == 0 {
                    Word::default()
                } else {
                    let last = (lanes - ordinal_minimum(n - 1, 0)).min(8);
                    append(format, n - 1, lanes - last, last as u8).unwrap()
                };
                let (read, observed) = format.extent(word, 0);
                assert_eq!(read, n);
                assert_eq!(observed, (n <= limit).then_some(lanes as u64));
                let actual = observed
                    .map(|v| v.to_string())
                    .unwrap_or_else(|| "plain".to_string());
                let successor = match append(format, n, lanes, 8) {
                    Ok(next) => {
                        assert_eq!(format.count(next), n + 1);
                        next.0.to_string()
                    }
                    Err(e) => {
                        assert_eq!(n, MAX);
                        assert_eq!(e.kind(), std::io::ErrorKind::InvalidData);
                        "invalid".to_string()
                    }
                };
                eprintln!(
                    "length-word {name} {n} {case} {lanes} {} {read} {actual} {successor}",
                    word.0
                );
            }
        }
    }
}

#[test]
fn every_prefix_agrees_with_the_emitted_stream_across_three_position_widths() {
    assert_eq!(size_of::<Word>(), size_of::<u64>());
    assert_eq!(size_of::<Residual>(), 0);
    assert_eq!(size_of::<Rank>(), 4);
    for encoding in [Encoding::Tagged, Encoding::Inline] {
        let mut raw = Vec::new();
        let (mut bits, mut rank) = (Word::default(), Word::default());
        let mut counter = Rank::default();
        let mut total = 0;
        for i in 0u64..10_000 {
            let id = TermId((1 << 60) | (1 << ((i * 7) % 59)));
            let extra = if i % 13 == 0 {
                TermId(0xf767666564636261)
            } else {
                TermId(0)
            };
            encoding
                .encode(&mut raw, i, &[TermId(0), id, extra])
                .unwrap();
            total += raw.len() as u64;
            Residual.record(&mut bits, &raw).unwrap();
            counter.record(&mut rank, &raw).unwrap();
            let mut closed = rank;
            Rank(counter.0).finish(&mut closed);
            assert_eq!(Format::Residual.extent(bits, 3), (i + 1, Some(total)));
            assert_eq!(Format::Rank.extent(closed, 3), (i + 1, Some(total)));
        }
    }
}

#[test]
fn invalid_duplicate_position_prefix_loses_length_only() {
    // 33 positions cannot all fit in one byte under three framing bits.
    let mut bits = residual(32, 32);
    Residual.record(&mut bits, &[0]).unwrap();
    assert_eq!(Format::Residual.extent(bits, 2), (33, None));
    let mut rank = Word(33);
    Rank(33).finish(&mut rank);
    assert_eq!(Format::Rank.extent(rank, 2), (33, None));
    // A value that does not fit u64 when expanded into full row bytes
    // must also return to the count-only bound.
    for format in [Format::Residual, Format::Rank] {
        let word = append(format, 1, 8, 8).unwrap();
        #[cfg(target_pointer_width = "64")]
        assert_eq!(format.extent(word, usize::MAX), (2, None));
    }
}

#[test]
fn every_sampled_dense_label_recovers_a_realizable_pair() {
    let mut sample = 19u64;
    let first_plain = dense::plain(1);
    for _ in 0..65536 {
        sample = sample
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let label = sample % first_plain;
        let n = dense::count(label);
        let lanes = dense::lanes(label, n).unwrap();
        assert!(n <= dense::LAST as u64);
        assert!((ordinal_minimum(n, 0) as u64..=8 * n).contains(&lanes));
        assert_eq!(dense::pack(n, lanes), label);
    }
}
