use super::*;
use crate::{
    block_codec::{Packing, Policy},
    disk_index::{
        DiskIndex, IndexVersion, reader::TailSource, shared::REFERENCE, write_index_format,
    },
};
use std::{
    fs,
    os::unix::fs::FileExt,
    sync::atomic::{AtomicUsize, Ordering},
};

const KEY: [TermId; 2] = [TermId(1), TermId(2)];
const VERSIONS: [IndexVersion; 4] = [
    IndexVersion::V5(Packing::Standard),
    IndexVersion::V6(Policy::All),
    IndexVersion::V17,
    IndexVersion::V18,
];

type Row = [TermId; 3];

fn index(data: &[Row], version: IndexVersion) -> (DiskIndex<3>, File) {
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "tl-packed-donor-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    let mut file = File::options()
        .create_new(true)
        .write(true)
        .read(true)
        .open(&path)
        .unwrap();
    write_index_format(
        &mut file,
        data.len() as u64,
        data.iter().copied().map(Ok),
        version,
    )
    .unwrap();
    let source = DiskIndex::<3>::open(&path).unwrap();
    fs::remove_file(path).unwrap();
    (source, file)
}

fn osp_rows() -> Vec<Row> {
    (1..=5 * ROWS)
        .map(|i| [KEY[1], TermId(3 * i as u64), KEY[0]])
        .collect()
}

fn lane(source: &DiskIndex<3>) -> Series<'_> {
    Series::new(&source.file, source.codec.unwrap(), KEY)
}

#[test]
fn one_donor_covers_two_adjacent_intervals_in_every_alignment() {
    for version in VERSIONS {
        let mut data = osp_rows();
        if version == IndexVersion::V18 {
            for row in &mut data {
                row[1].0 <<= 32;
            }
        }
        let (source, file) = index(&data, version);
        if version == IndexVersion::V18 {
            for frame in source.blocks.iter() {
                let mut flag = [0];
                file.read_exact_at(&mut flag, frame.offset + 25).unwrap();
                assert_eq!(flag[0], 195);
            }
        }
        let mut subject = lane(&source);
        assert!(!subject.matches(&source.file, source.codec.unwrap(), [KEY[0]; 2]));
        assert!(!subject.matches(
            &source.file.try_clone().unwrap(),
            source.codec.unwrap(),
            KEY
        ));
        assert!(!subject.matches(&source.file, block_codec::Format::Plain, KEY));
        let mut ids = [TermId(0); ROWS];
        for skip in 1..ROWS {
            for block in 0..4 {
                let start = skip + block * ROWS;
                let raw = source.reference(start as u64, ROWS);
                let actual = subject.read(block, &raw, &mut ids).unwrap();
                let expected = if block == 0 {
                    0
                } else {
                    source.blocks[block].length as usize
                };
                assert_eq!(actual, (true, expected));
                assert!(
                    ids.iter()
                        .copied()
                        .eq(data[start..start + ROWS].iter().map(|r| r[1]))
                );
                subject.commit(block, &raw, ROWS);
            }
        }
    }
}

#[test]
fn both_logical_fences_precede_publishing_a_continuation() {
    let data = osp_rows();
    for version in VERSIONS {
        let (source, _) = index(&data, version);
        let descriptor = |i: usize| source.reference((i * ROWS + 37) as u64, ROWS);
        let pos: Vec<_> = data[37..37 + 3 * ROWS]
            .iter()
            .map(|&[o, s, p]| [p, o, s])
            .collect();
        let (mut idx, _) = index(&pos, version);
        idx.osp = Some(source.file.try_clone().unwrap());
        for (i, meta) in idx.blocks.iter_mut().enumerate() {
            meta.length = REFERENCE as _;
            meta.checksum = block_codec::crc32c(&descriptor(i));
        }
        let mut ids = [TermId(0); ROWS];
        let mut series = Series::new(idx.osp.as_ref().unwrap(), idx.codec.unwrap(), KEY);
        let project = |i, series: &mut Series<'_>, ids: &mut [TermId; ROWS], idx: &DiskIndex<3>| {
            idx.project_with(
                i,
                &descriptor(i),
                KEY,
                ids,
                Some(series),
                std::iter::empty(),
            )
        };
        for wrong in [0, 1] {
            assert_eq!(
                project(0, &mut series, &mut ids, &idx).unwrap(),
                (Some(TailSource::Shared), Credit::default())
            );
            let old = idx.last_keys[wrong][2];
            idx.last_keys[wrong][2].0 += 3;
            assert!(project(1, &mut series, &mut ids, &idx).is_err());
            idx.last_keys[wrong][2] = old;
            assert!(series.next.is_none());
            assert_eq!(
                project(2, &mut series, &mut ids, &idx).unwrap(),
                (Some(TailSource::Shared), Credit::default())
            );
        }
        let mut broken = descriptor(0);
        broken[8] ^= 1;
        assert!(
            idx.project_with(
                0,
                &broken,
                KEY,
                &mut ids,
                Some(&mut series),
                std::iter::empty()
            )
            .is_err()
        );
        let mut other = lane(&source);
        assert!(project(0, &mut other, &mut ids, &idx).is_err());
    }
}

#[test]
fn invalid_unconsumed_suffix_and_new_donor_do_not_escape_validation() {
    for version in VERSIONS {
        let (source, file) = index(&osp_rows(), version);
        let mut subject = lane(&source);
        let first = source.reference(1, ROWS);
        let second = source.reference(257, ROWS);
        let mut ids = [TermId(0); ROWS];
        let corrupt = |block: usize| {
            let meta = source.blocks[block];
            let at = meta.offset + u64::from(meta.length) - 1;
            let mut b = [0];
            file.read_exact_at(&mut b, at).unwrap();
            file.write_all_at(&[b[0] ^ 1], at).unwrap();
        };
        corrupt(1);
        assert!(
            subject
                .read(0, &first, &mut ids)
                .unwrap_err()
                .to_string()
                .contains("checksum")
        );
        corrupt(1);
        assert_eq!(subject.read(0, &first, &mut ids).unwrap(), (true, 0));
        subject.commit(0, &first, ROWS);
        corrupt(2);
        assert!(
            subject
                .read(1, &second, &mut ids)
                .unwrap_err()
                .to_string()
                .contains("checksum")
        );
        assert!(subject.next.is_none());
        corrupt(2);
        assert_eq!(subject.read(1, &second, &mut ids).unwrap(), (true, 0));
    }
}

#[test]
fn mixed_final_donor_charges_reused_input_but_cannot_seed_a_suffix() {
    let mut data = osp_rows();
    data[3 * ROWS - 1][2] = TermId(4);
    for version in VERSIONS {
        let (source, _) = index(&data, version);
        let mut subject = lane(&source);
        let mut ids = [TermId(0); ROWS];
        let first = source.reference(1, ROWS);
        assert_eq!(subject.read(0, &first, &mut ids).unwrap(), (true, 0));
        subject.commit(0, &first, ROWS);
        let second = source.reference(257, ROWS);
        assert_eq!(
            subject.read(1, &second, &mut ids).unwrap(),
            (false, source.blocks[1].length as usize)
        );
        assert!(subject.next.is_none());
        assert_eq!(
            subject
                .read(2, &source.reference(513, ROWS), &mut ids)
                .unwrap(),
            (false, 0)
        );
    }
}

#[test]
fn each_alignment_reuses_only_suffixes_from_successful_lanes() {
    let data = osp_rows();
    for version in VERSIONS {
        let (source, _) = index(&data, version);
        let origin = (&source.file, source.codec.unwrap(), KEY);
        let mut ids = [TermId(0); ROWS];
        for skip in 1..ROWS {
            let mut subject = lane(&source);
            subject.run = Some(Run::default());
            let descriptors: [_; 4] =
                std::array::from_fn(|i| source.reference((i * ROWS + skip) as u64, ROWS));
            for block in 0..4 {
                let plan = descriptors[block..].iter().map(|b| b.as_slice());
                let raw = &descriptors[block];
                let (complete, credit) =
                    Series::project(origin, block, raw, &mut ids, Some(&mut subject), plan)
                        .unwrap();
                let expected = if block == 0 {
                    0
                } else {
                    source.blocks[block].length as usize
                };
                let start = block * ROWS + skip;
                assert!(complete);
                assert!(
                    ids.iter()
                        .copied()
                        .eq(data[start..start + ROWS].iter().map(|r| r[1]))
                );
                assert_eq!(
                    credit,
                    Credit {
                        lane: expected,
                        overlap: expected
                    }
                );
                subject.commit(block, raw, ROWS);
            }
        }
    }
}

#[test]
fn mixed_lanes_keep_raw_bytes_but_cannot_prove_continuation() {
    let mut data = osp_rows();
    data[ROWS - 1][2] = TermId(4);
    for version in VERSIONS {
        let (source, _) = index(&data, version);
        let origin = (&source.file, source.codec.unwrap(), KEY);
        let mut ids = [TermId(0); ROWS];
        let mut subject = lane(&source);
        subject.run = Some(Run::default());
        let descriptors: [_; 3] =
            std::array::from_fn(|i| source.reference((i * ROWS + 1) as u64, ROWS));
        for block in 0..3 {
            let plan = descriptors[block..].iter().map(|b| b.as_slice());
            let raw = &descriptors[block];
            let (complete, credit) =
                Series::project(origin, block, raw, &mut ids, Some(&mut subject), plan).unwrap();
            let size = source.blocks[block].length as usize;
            assert_eq!(complete, block != 0);
            assert_eq!(credit.overlap, if block == 0 { 0 } else { size });
            assert_eq!(credit.lane, if block == 2 { size } else { 0 });
            if complete {
                let start = block * ROWS + 1;
                assert!(
                    ids.iter()
                        .copied()
                        .eq(data[start..start + ROWS].iter().map(|r| r[1]))
                );
                subject.commit(block, raw, ROWS);
            }
        }
    }
}

mod boundary;
mod physical;
