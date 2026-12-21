use super::*;
use crate::contract::Index;
use std::fs::OpenOptions;

fn scratch(name: &str) -> File {
    let path = std::env::temp_dir().join(format!("expiry-page-{name}-{}", std::process::id()));
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(&path)
        .unwrap();
    std::fs::remove_file(path).unwrap();
    file
}

fn bytes(db: &Relation) -> Vec<u8> {
    let mut output = Vec::new();
    db.write(&mut output).unwrap();
    output
}

#[test]
fn one_giant_can_fill_many_runs_and_the_same_key_can_reappear_in_every_run() {
    let mut rows = Vec::new();
    for s in 0..37 {
        for j in 0..if s == 12 { 8195 } else { 18 } {
            let p = if j < 13 { 0 } else { u64::MAX };
            let o = if j % 3 == 0 {
                j
            } else if j % 2 == s % 2 {
                u64::MAX - j
            } else {
                30_000 + s * 20 + j
            };
            rows.extend([[s, p, o]; 2]);
        }
    }
    rows.sort_unstable();
    let mut file = scratch("giant");
    let (base, b) = Relation::streamed(rows.iter().copied().map(Ok), &mut file, 32, true).unwrap();
    let expected = bytes(&base);
    for limit in [1, 2, 3, 17, 127, 128, 129, 270, 4096, RUN] {
        file.set_len(0).unwrap();
        let (db, work) =
            Relation::paged_runs(rows.iter().copied().map(Ok), &mut file, 32, limit).unwrap();
        assert_eq!(work.counts.giant_stars, 1);
        assert_eq!(work.counts.sorted_runs, b.tokens.div_ceil(limit));
        assert_eq!(work.counts.spill_bytes, file.metadata().unwrap().len());
        assert_eq!(work.counts.tokens, b.tokens);
        assert!(work.refills >= work.counts.sorted_runs);
        assert_eq!(bytes(&db), expected, "limit {limit}");
        #[cfg(feature = "footprint")]
        {
            assert_eq!(work.lookups[0].references as usize, b.tokens);
            assert_eq!(work.lookups[1].references as usize, work.indirect);
        }
    }
}

#[test]
fn empty_protected_decreasing_and_interrupted_streams() {
    let mut f = scratch("errors");
    let (empty, w) = Relation::paged([], &mut f, 1).unwrap();
    assert_eq!(
        bytes(&empty),
        bytes(&Relation::journaled([], &mut f, 1, 0).unwrap().0)
    );
    assert_eq!(
        (w.pages, w.counts.tokens, w.blocks, w.refills),
        (0, 0, 0, 0)
    );
    assert!(Relation::paged([], &mut f, 0).is_err());
    assert!(Relation::paged([Ok([2, 0, 0]), Ok([0, 0, 0])], &mut f, 2).is_err());
    let rows = [Ok([2, 0, 0]), Err(io::Error::other("injected"))];
    assert!(Relation::paged(rows, &mut f, 2).is_err());
    f.set_len(3).unwrap();
    assert!(Relation::paged([], &mut f, 1).is_err());
    assert_eq!(f.metadata().unwrap().len(), 3);
}

#[test]
fn every_width_and_both_u64_boundaries_round_trip() {
    for width in 0..=128 {
        let gap = u128::MAX.checked_shr(128 - width).unwrap_or(0);
        for n in [1, 2, 3, 11, 31, 64, 127, 128] {
            for run in [n, RUN - 3, u32::MAX as usize] {
                let rows = (0..n)
                    .map(|i| {
                        let key = if i < n / 2 { 0 } else { gap };
                        ([(key >> 64) as u64, key as u64], (run - n + i) as u32)
                    })
                    .collect::<Vec<_>>();
                let mut src = Vec::new();
                let count = wire::write(&mut src, &rows, run).unwrap();
                let bits = width as usize * (n - 1)
                    + n * (usize::BITS - (run - 1).leading_zeros()) as usize;
                assert_eq!(count, 17 + bits.div_ceil(8));
                let mut out = vec![([0; 2], 0); n];
                let mut stream = &src[..];
                wire::read(&mut stream, &mut out, run).unwrap();
                assert!(stream.is_empty());
                assert_eq!(out, rows);
            }
        }
    }
}

#[test]
fn invalid_page_lengths_widths_overflow_and_nonexistent_positions_are_rejected() {
    let mut bytes = Vec::new();
    let mut rows = [([0; 2], 0), ([u64::MAX; 2], 1)];
    wire::write(&mut bytes, &rows, 3).unwrap();
    for end in 0..bytes.len() {
        assert!(wire::read(&mut &bytes[..end], &mut rows, 3).is_err());
    }
    for (index, x) in [(16, 129), (0, 1), (17, 255)] {
        let mut bad = bytes.clone();
        bad[index] = x;
        assert!(wire::read(&mut &bad[..], &mut rows, 3).is_err());
    }
}
