use super::super::{Orientation, Shape};
use super::*;
use crate::contract::{Index, Triple, Work, ORDERS};
use std::io::Read;

struct Broken<'a> {
    bytes: &'a [u8],
    calls: usize,
    bad_eof: bool,
}
impl Read for Broken<'_> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        self.calls += 1;
        if self.calls.is_multiple_of(4) {
            return Err(io::ErrorKind::Interrupted.into());
        }
        if self.bad_eof && self.bytes.is_empty() {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        let n = out.len().min(1 + self.calls % 127);
        self.bytes.read(&mut out[..n])
    }
}

fn encoded(rows: &[Triple], axis: Orientation) -> Vec<u8> {
    let original = Relation::residual::<u32>(
        rows,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { forest: None, axis },
    );
    let mut data = vec![];
    original.write(&mut data).unwrap();
    data
}

fn reopen(rows: &[Triple], axis: Orientation) {
    let data = encoded(rows, axis);
    let exact = data.len() as u64 + OPEN_SLACK;
    let mut input = Broken {
        bytes: &data,
        calls: 0,
        bad_eof: false,
    };
    let index = Relation::open_reader(&mut input, data.len(), exact).unwrap();
    assert!(input.bytes.is_empty());
    let mut same = vec![];
    index.write(&mut same).unwrap();
    assert_eq!(data, same);
    assert_eq!(
        index.count([0, 1, 2], &[], &mut Work::default()),
        rows.len() as u64
    );
    if rows.len() < 5000 {
        let mut reference = rows.to_vec();
        for order in ORDERS {
            reference.sort_unstable_by_key(|row| order.map(|j| row[j]));
            let mut at = 0;
            index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
                assert_eq!(row, reference[at]);
                at += 1;
                true
            });
            assert_eq!(at, reference.len());
        }
    }
}

#[test]
fn single_pass_close_over_short_reads_and_large_multi_chunk_planes() {
    reopen(&[], Orientation::Ternary(None));
    reopen(&[[0; 3], [u64::MAX; 3]], Orientation::Ternary(None));
    let rows: Vec<_> = (0..64)
        .flat_map(|i| (0..63).map(move |j| [i, j / 32, j]))
        .collect();
    reopen(&rows, Orientation::Ternary(Some(0)));
    reopen(&rows, Orientation::Ternary(Some(3)));
    reopen(&rows, Orientation::Ternary(None));
    let sparse: Vec<_> = (0..68_321)
        .map(|i: u64| {
            [
                i * 165_921 + i / 19,
                i % 257,
                i.wrapping_mul(0x92ab_1907_c99b_0099),
            ]
        })
        .collect();
    reopen(&sparse, Orientation::Ternary(None));
}

#[test]
fn reject_unsupported_dimensions_and_grant_before_first_read() {
    let mut input = Broken {
        bytes: &[],
        calls: 0,
        bad_eof: false,
    };
    for bytes in [0, 7, 24, 31, 43, usize::MAX - 7, usize::MAX] {
        assert!(Relation::open_reader(&mut input, bytes, u64::MAX).is_err());
    }
    for grant in [0, OPEN_SLACK - 1, OPEN_SLACK, OPEN_SLACK + 31] {
        assert_eq!(
            Relation::open_reader(&mut input, 32, grant)
                .err()
                .unwrap()
                .kind(),
            io::ErrorKind::OutOfMemory
        );
    }
    assert_eq!(input.calls, 0);
}

fn load(data: &[u8], n: usize) -> io::Result<Relation> {
    Relation::open_reader(&mut &data[..], n, n as u64 + OPEN_SLACK)
}

#[test]
fn reject_all_truncations_bad_checksums_and_trailing_bytes() {
    let rows: Vec<_> = (0..292).map(|i| [0, i / 41, i % 41]).collect();
    let data = encoded(&rows, Orientation::Ternary(None));
    let n = data.len();
    assert!(load(&data, n).is_ok());
    for i in 0..n {
        assert!(load(&data[..i], n).is_err());
        assert!(load(&data, i).is_err());
    }
    let mut bad = data.clone();
    for i in 0..n {
        bad[i] ^= 0x80;
        assert!(load(&bad, n).is_err());
        bad[i] ^= 0x80;
    }
    bad.extend_from_slice(&[0; 8]);
    for i in 1..=8 {
        assert!(load(&bad[..n + i], n).is_err());
        assert!(load(&bad[..n + i], n + i).is_err());
    }
    let mut input = Broken {
        bytes: &data,
        calls: 0,
        bad_eof: true,
    };
    assert_eq!(
        Relation::open_reader(&mut input, n, u64::MAX)
            .err()
            .unwrap()
            .kind(),
        io::ErrorKind::BrokenPipe
    );
}

fn framed(words: &[u64]) -> io::Result<Relation> {
    let check = words.iter().copied().fold(SEED, update);
    let data: Vec<_> = words
        .iter()
        .copied()
        .chain([check])
        .flat_map(u64::to_le_bytes)
        .collect();
    load(&data, data.len())
}

#[test]
fn validate_malformed_headers_and_samples_with_recomputed_checksum() {
    let flat = u64::from_le_bytes(*MAGIC);
    let projected = u64::from_le_bytes(*FORKS);
    // All three 128-bit subprefixes see the only set bit.
    let sample = 1 | (1 << 10) | (1 << 20);
    let good = [flat, 1, 1, 1, 1, 0, 1, 1, 0, 1, 1, 0, 1, sample, 1, sample];
    assert!(framed(&good).is_ok());
    for (slot, value) in [
        (0, projected),
        (0, u64::from_le_bytes(*FOREST)),
        (1, u64::MAX),
        (2, 2),
        (3, 5),
        (4, 0),
        (6, u64::MAX),
        (7, 2),
        (10, 0),
        (12, 3),
        (13, 0),
        (13, 1),
        (14, 0),
        (15, 2),
    ] {
        let mut bad = good;
        bad[slot] = value;
        assert!(framed(&bad).is_err(), "{slot} {value}");
    }
    let max = 1u64 << 31;
    for tail in [
        vec![max + 1, 1],
        vec![max, max, 0, max],
        vec![max, max, 5, max, 63, max, 0],
        vec![max, max, 3, max, max * 4, 0],
        vec![max, max, 1, max, 0, 1, 32769, 0],
        vec![max, max, 1, max, 0, 1, 32768, 0, 1, max, 0],
        vec![max, max, 1, max, 0, 1, 1, 0, 5, max, 64, max, 0],
    ] {
        let mut corrupt = vec![projected, flat];
        corrupt.extend(tail);
        assert!(framed(&corrupt).is_err());
    }
    for tag in [FOREST, LEAVES, PAIRED, OBJECTS, LOCAL, CHAIN, SHIFT, SIGNED] {
        assert!(framed(&[projected, u64::from_le_bytes(*tag), 1, 1]).is_err());
    }
}

#[test]
fn sparse_support_masks_are_exact_in_both_unsigned_envelopes() {
    let input: Vec<_> = (0..4139).map(|s| [s, s % 3, s % 509]).collect();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(4))] {
        let mut index = Relation::residual::<u32>(
            &input,
            None,
            vec![],
            None,
            "off",
            None,
            Shape { axis, forest: None },
        );
        let sparse = SupportRanks::choose(input.len(), 3, "support");
        sparse.apply(&mut index.subjects, &mut index.predicates);
        let mut bytes = vec![];
        index.write(&mut bytes).unwrap();
        let mut words = bytes[..bytes.len() - 8]
            .as_chunks::<8>()
            .0
            .iter()
            .map(|w| u64::from_le_bytes(*w))
            .collect::<Vec<_>>();
        let start = usize::from(index.bands.is_forked());
        assert_eq!(words[start], u64::from_le_bytes(*SPARSE));
        assert_eq!(words[start + 1], 7);
        assert!(framed(&words).is_ok());
        for mask in [0, 1, 2, 4, 8, u64::MAX] {
            words[start + 1] = mask;
            assert!(framed(&words).is_err());
        }
        words[start + 1] = 7;
        for (slot, bad) in [(start + 2, u64::MAX), (start + 3, usize::MAX as u64)] {
            let mut malformed = words.clone();
            malformed[slot] = bad;
            assert!(framed(&malformed).is_err());
        }
        for tag in [MAGIC, FOREST, DETACHED, CHAIN] {
            let mut malformed = words.clone();
            malformed[start] = u64::from_le_bytes(*tag);
            assert!(framed(&malformed).is_err());
        }
        let mut extra = words.clone();
        extra.push(0);
        assert!(framed(&extra).is_err());
        for end in [1, 2, 3, 4, 7, words.len() - 1] {
            assert!(framed(&words[..end]).is_err());
        }
    }
}

#[test]
fn reject_shifted_gaps_crossing_group_cuts_even_with_a_valid_checksum() {
    let input: Vec<_> = (0..4169).map(|s| [s, s % 9, s % 333]).collect();
    for axis in [Orientation::Rows, Orientation::Ternary(Some(3))] {
        let mut index = Relation::place::<u32>(
            &input,
            None,
            vec![],
            None,
            "off",
            None,
            (Shape { axis, forest: None }, Some("adaptive")),
        );
        let sparse = SupportRanks::choose(input.len(), 8, "support");
        sparse.apply(&mut index.subjects, &mut index.predicates);
        let mut bytes = vec![];
        index.write(&mut bytes).unwrap();
        let mut words = bytes[..bytes.len() - 8]
            .as_chunks::<8>()
            .0
            .iter()
            .map(|w| u64::from_le_bytes(*w))
            .collect::<Vec<_>>();
        let start = usize::from(index.bands.is_forked());
        assert_eq!(words[start], u64::from_le_bytes(*FOLDED));
        assert!(framed(&words).is_ok());
        let profile = words[start + 1];
        let cuts = words[start + 2];
        for mask in [
            profile | (1 << 4),
            profile | (1 << 31),
            profile | (1 << 35),
            profile ^ (1 << 32),
            u64::MAX,
        ] {
            words[start + 1] = mask;
            assert!(framed(&words).is_err(), "{mask:x}");
        }
        words[start + 1] = profile;
        for metadata in [
            0,
            1,
            u64::MAX,
            cuts + 1,
            cuts - 1,
            cuts ^ (1 << 32),
            cuts & u64::from(u32::MAX),
        ] {
            words[start + 2] = metadata;
            assert!(framed(&words).is_err(), "{metadata:x}");
        }
        words[start + 2] = cuts;
        for index in [start + 3, start + 4] {
            let mut bad = words.clone();
            bad[index] = u64::MAX;
            assert!(framed(&bad).is_err());
        }
        for end in (start + 5..words.len()).step_by(19) {
            assert!(framed(&words[..end]).is_err());
        }
        for magic in [CHAIN, PAIRED, OBJECTS, FOREST, SHIFT] {
            let mut bad = vec![u64::from_le_bytes(*magic)];
            bad.extend_from_slice(&words[start..]);
            assert!(framed(&bad).is_err());
        }
    }
}

#[test]
fn clipped_prefix_recovers_its_interval_and_rejects_malformed_metadata() {
    let clipped = u64::from_le_bytes(*CLIPPED);
    let flat = u64::from_le_bytes(*MAGIC);
    let sample = 1 | (1 << 10) | (1 << 20);
    // A single row with labels 0,1,2. q is 0,0,1. The first two
    // labels alone supply the final digit.
    let good = [
        clipped, flat, 3, 1, 1, 1, 0, 1, 1, 0, 1, 3, 0, 1, sample, 0, 1, sample, 4, sample, 2,
        sample,
    ];
    let index = framed(&good).unwrap();
    assert_eq!(index.count([0, 1, 2], &[], &mut Work::default()), 3);
    for (at, value) in [
        (1, clipped),
        (1, u64::from_le_bytes(*FOREST)),
        (1, u64::from_le_bytes(*FORKS)),
        (2, u64::MAX),
        (3, 4),
        (11, 2),
        (11, 4),
        (15, u64::MAX),
        (15, 2),
        (15, 1),
        (16, 2),
        (17, 0),
        (18, 8),
        (19, 0),
        (20, 4),
        (21, 0),
    ] {
        let mut changed = good;
        changed[at] = value;
        assert!(framed(&changed).is_err(), "slot {at}: {value}");
    }
    for n in 0..good.len() {
        assert!(framed(&good[..n]).is_err());
    }
    let mut extra = good.to_vec();
    extra.push(0);
    assert!(framed(&extra).is_err());
}

#[test]
fn composed_image_validates_the_outer_domain_and_the_terminal_residue_interval() {
    use super::super::bands::Terminal;
    let rows: Vec<_> = (0..130).map(|x| [0, 0, x]).collect();
    let data = encoded(&rows, Orientation::Terminal(Terminal::Project));
    let mut words: Vec<_> = data
        .as_chunks::<8>()
        .0
        .iter()
        .copied()
        .map(u64::from_le_bytes)
        .collect();
    words.pop();
    assert_eq!(words[0], u64::from_le_bytes(*COMPOSED));
    assert_eq!(words[11], 130);
    assert_eq!(&words[15..18], &[1, 0, 0]);
    assert!(framed(&words).is_ok());
    // Adjacent alphabet sizes 129 and 130 have identical local radix 65.
    // A decoder looking only at complete low labels accepts the forbidden
    // highest ordinal in the second bucket.
    for (at, value) in [
        (0, u64::from_le_bytes(*FORKS)),
        (0, u64::from_le_bytes(*CLIPPED)),
        (1, u64::from_le_bytes(*COMPOSED)),
        (11, 129),
        (11, 128),
        (15, 0),
        (15, 2),
        (15, u64::MAX),
        (16, 8),
        (17, 64),
        (17, u64::MAX),
        (18, 0),
    ] {
        let mut changed = words.clone();
        changed[at] = value;
        assert!(framed(&changed).is_err(), "slot {at}: {value}");
    }
    for end in 0..words.len() {
        assert!(framed(&words[..end]).is_err());
    }
}

#[test]
fn singleton_images_require_complete_packet_coverage_even_with_a_valid_checksum() {
    use super::super::bands::Terminal;
    let rows: Vec<_> = (0..1025).map(|i| [i, 0, i]).collect();
    let bytes = encoded(&rows, Orientation::Terminal(Terminal::Singleton));
    let mut words: Vec<_> = bytes
        .as_chunks::<8>()
        .0
        .iter()
        .copied()
        .map(u64::from_le_bytes)
        .collect();
    words.pop();
    assert_eq!(words[0], u64::from_le_bytes(*SINGLETON));
    assert_eq!(words[1], u64::from_le_bytes(*MAGIC));
    assert!(framed(&words).is_ok());
    let cut = 13 + 17 + 3;
    assert_eq!(words[cut], 0);
    for (at, value) in [
        (0, u64::from_le_bytes(*COMPOSED)),
        (0, u64::from_le_bytes(*CLIPPED)),
        (0, u64::from_le_bytes(*FORKS)),
        (cut, 2),
        (cut, u64::MAX),
        (cut + 1, u64::MAX),
    ] {
        let mut changed = words.clone();
        changed[at] = value;
        assert!(framed(&changed).is_err(), "slot {at}: {value}");
    }
    let mixed: Vec<_> = (0..130).map(|x| [0, 0, x]).collect();
    let bytes = encoded(&mixed, Orientation::Terminal(Terminal::Project));
    let mut words: Vec<_> = bytes
        .as_chunks::<8>()
        .0
        .iter()
        .copied()
        .map(u64::from_le_bytes)
        .collect();
    words.pop();
    words[0] = u64::from_le_bytes(*SINGLETON);
    assert!(framed(&words).is_err());
}
