use super::*;
use crate::external_build::permutation::TripleLayout;

#[test]
fn many_overlapping_runs_merge_once_without_losing_duplicate_keys() {
    let path = std::env::temp_dir().join(format!("triplelight-many-runs-{}", std::process::id()));
    let mut file = OpenOptions::new()
        .create_new(true)
        .read(true)
        .write(true)
        .open(&path)
        .unwrap();
    let mut builder = Builder::new(257 * 12, true);
    let mut expected = Vec::new();
    for i in 0..113u32 * 257 {
        let n = i % 257;
        let key: Key = [256 - n, n / 8, i % 3]
            .map(u32::to_be_bytes)
            .as_flattened()
            .try_into()
            .unwrap();
        builder.push(&mut file, key).unwrap();
        expected.push(key);
    }
    let tape = builder.finish(&mut file, expected.len() as u64).unwrap();
    let chains = ranges::chains(&tape.runs, |r| (&r.first, &r.last));
    assert_eq!(chains.len(), 113);
    let merged = Merge::new(&file, chains)
        .unwrap()
        .collect::<io::Result<Vec<_>>>()
        .unwrap();
    expected.sort_unstable();
    assert_eq!(merged, expected);
    drop(file);
    fs::remove_file(path).unwrap();
}

#[test]
fn spilled_and_reordered_compact_pages_match_every_reference_byte() {
    let dir = std::env::temp_dir().join(format!("triplelight-stitch-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let flat = dir.join("flat");
    let staged = dir.join("staged");
    let count = 112_001;
    let mut layout = TripleLayout::for_terms(1 << 29);
    let mut rows = Vec::new();
    for i in 0..count {
        // Two overlapping runs of four disjoint chunks each, a second
        // reference for every triple, and a one-row chunk at the end.
        let j = i % 56_000;
        let ids = [
            (1u64 << 60) | (j / 14),
            (1u64 << 60) | (13 - j % 14),
            ((1 + j % 4) << 60) | (j * 99_997 % (1 << 29)),
        ];
        layout.write(&mut rows, ids).unwrap();
    }
    fs::write(&flat, &rows).unwrap();
    let mut packed_bytes = 0;
    for packed in [true, false] {
        let mut builder = Builder::new(14_000 * 12, packed);
        let mut writer = BufWriter::new(File::create(&staged).unwrap());
        for &key in rows.as_chunks::<12>().0 {
            builder.push(&mut writer, key).unwrap();
        }
        let tape = builder.finish(&mut writer, count).unwrap();
        writer.flush().unwrap();
        assert_eq!(tape.runs.len(), 9);
        let width = |runs: &[Run]| ranges::chains(runs, |r| (&r.first, &r.last)).len();
        assert_eq!(width(&tape.runs[..8]), 2);
        // The very first input had the greatest predicate of subject 0.
        // Repeating it as a point lies inside both first chunks.
        let point = tape.runs[8].first;
        for i in [0, 4] {
            assert!(tape.runs[i].first < point && point < tape.runs[i].last);
        }
        assert_eq!(width(&tape.runs), 3);
        if packed {
            packed_bytes = tape.bytes;
        } else {
            assert!(packed_bytes < tape.bytes);
        }
        for perm in Perm::ALL {
            let expected = layout
                .build(&dir, &flat, count, "expected", perm, 1 << 20)
                .unwrap();
            let actual = tape
                .build(&staged, &dir.join("actual"), perm, 1 << 20)
                .unwrap();
            assert_eq!(actual, expected);
            assert_eq!(
                fs::read(dir.join("expected")).unwrap(),
                fs::read(dir.join("actual")).unwrap()
            );
            fs::remove_file(dir.join("expected")).unwrap();
            fs::remove_file(dir.join("actual")).unwrap();
            // Only one buffered chain fits. Replay via the bounded sorter.
            if perm == Perm::Spo {
                let id = tape
                    .build(&staged, &dir.join("fallback"), perm, 192 << 10)
                    .unwrap();
                assert_eq!(id, expected);
                fs::remove_file(dir.join("fallback")).unwrap();
            }
        }
        assert_eq!(fs::read_dir(&dir).unwrap().count(), 2);
    }
    fs::remove_dir_all(dir).unwrap();
}

#[test]
fn length_order_and_crc_errors_precede_successful_index_creation() {
    let dir = std::env::temp_dir().join(format!("triplelight-bad-tape-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let path = dir.join("tape");
    let mut bytes = Vec::new();
    let mut builder = Builder::new(600 * 12, true);
    for i in 0u32..600 {
        let mut row = [0u8; 12];
        row[..4].copy_from_slice(&(1 << 29 | i).to_be_bytes());
        builder.push(&mut bytes, row).unwrap();
    }
    let mut tape = builder.finish(&mut bytes, 600).unwrap();
    assert!(Builder::new(12, true).finish(&mut io::sink(), 1).is_err());
    for i in 0..5 {
        let mut changed = bytes.clone();
        match i {
            0 => changed.push(0),
            1 => {
                changed.pop();
            }
            2 => changed[6] ^= 1,
            3 => tape.runs[0].last[11] += 1,
            _ => {
                tape.runs[0].last[11] -= 1;
                tape.runs[0].first[1] += 1;
            }
        }
        fs::write(&path, changed).unwrap();
        let dest = dir.join(format!("failure-{i}"));
        assert!(tape.build(&path, &dest, Perm::Spo, 1 << 20).is_err());
    }
    fs::remove_dir_all(dir).unwrap();
}
