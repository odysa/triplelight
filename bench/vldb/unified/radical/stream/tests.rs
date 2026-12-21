use super::*;
use crate::contract::{Index, ORDERS};
use crate::radical::Routing;
use std::fs::OpenOptions;

fn temp(name: &str) -> File {
    let path = std::env::temp_dir().join(format!("test-subject-run-{name}-{}", std::process::id()));
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create_new(true)
        .open(&path)
        .unwrap();
    std::fs::remove_file(path).unwrap();
    file
}

fn write(db: &Relation) -> Vec<u8> {
    let mut bytes = Vec::new();
    db.write(&mut bytes).unwrap();
    bytes
}

fn build(rows: &[Triple], temp: &mut File, b: usize, stitch: bool) -> (Relation, BuildWork) {
    temp.set_len(0).unwrap();
    let input = rows.iter().copied().map(Ok);
    let (db, stats) = Relation::streamed(input, temp, b, stitch).unwrap();
    assert_eq!(stats.source, rows.len() as u64);
    assert_eq!(stats.spill_bytes, temp.metadata().unwrap().len());
    assert_eq!(stats.spill_bytes, stats.tokens as u64 * 24);
    assert_eq!(stats.sorted_runs, stats.tokens.div_ceil(b));
    let reopened = Relation::open(&write(&db)).unwrap();
    assert_eq!(reopened.size(), db.size());
    (reopened, stats)
}

fn compare(db: &Relation, rows: &[Triple]) {
    let mut oracle = rows.to_vec();
    oracle.dedup();
    for order in ORDERS {
        oracle.sort_unstable_by_key(|row| order.map(|i| row[i]));
        let mut next = oracle.iter();
        db.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
            assert_eq!(next.next(), Some(&row));
            true
        });
        assert!(next.next().is_none());
    }
}

#[test]
fn all_four_star_cuts_preserve_the_exact_reverse_image() {
    let mut file = temp("four");
    let mut patched = 0;
    for graph in 0..7usize.pow(4) {
        let stars = [0, 1, 2, 3].map(|i| ((graph / 7usize.pow(i)) % 7 + 1) as u8);
        let mut rows = Vec::new();
        for (i, set) in stars.iter().enumerate() {
            for k in 0..3 {
                if set & (1 << k) != 0 {
                    let row = [i as u64, k, u64::MAX];
                    rows.extend([row, row]);
                }
            }
        }
        let expected = write(&Relation::routed(&rows, Shape::Runs, Routing::Reverse));
        for cap in [3, 4, 5, 7] {
            let (actual, work) = build(&rows, &mut file, cap, true);
            assert_eq!(write(&actual), expected, "stars={stars:?} cap={cap}");
            assert_eq!(work.giant_stars, 0);
            patched += work.patched_slots;
        }
    }
    assert!(patched > 0);
}

#[test]
fn a_shared_head_can_split_across_several_boundaries() {
    let mut rows = Vec::new();
    for i in 0..523 {
        for k in 0..22 {
            let stop = [177, 12, 511, 199, 2, 257, 523][k % 7];
            let p = if k < 11 { 0 } else { u64::MAX };
            let o = if i < stop {
                k as u64
            } else {
                (i as u64 + 1) * 1024 + k as u64
            };
            rows.push([i as u64, p, o]);
        }
    }
    rows.sort_unstable();
    let mut f = temp("long");
    let (db, work) = build(&rows, &mut f, 50, true);
    let (cut, independent) = build(&rows, &mut f, 50, false);
    assert_eq!(work.tokens + work.extensions, independent.tokens);
    assert!(work.extensions > work.patched_slots);
    assert_eq!(
        write(&db),
        write(&Relation::routed(&rows, Shape::Runs, Routing::Reverse))
    );
    compare(&db, &rows);
    compare(&cut, &rows);
}

#[test]
fn giant_subjects_consume_no_unbounded_input_block() {
    let mut rows = Vec::new();
    for (s, n) in [(0, 1), (1, 4097), (2, 5), (3, 33), (4, 33), (u64::MAX, 1)] {
        for o in 0..n {
            rows.extend([[s, 0, o], [s, 0, o]]);
        }
    }
    let mut f = temp("big");
    let (db, report) = build(&rows, &mut f, 32, true);
    assert_eq!(report.giant_stars, 3);
    assert_eq!(report.distinct, 4170);
    assert_eq!(report.tokens, 4170);
    compare(&db, &rows);
}

#[test]
fn empty_source_errors_and_protected_scratch() {
    let mut f = temp("bad");
    let (db, stats) = build(&[], &mut f, 1, true);
    assert_eq!(stats.tokens, 0);
    compare(&db, &[]);
    assert!(Relation::streamed([], &mut f, 0, true).is_err());
    let input = [Ok([1, 2, 0]), Ok([1, 1, 0])];
    assert!(Relation::streamed(input, &mut f, 2, true).is_err());
    let fault = [Ok([0, 0, 0]), Err(io::Error::other("injected"))];
    assert!(Relation::streamed(fault, &mut f, 2, true).is_err());
    f.set_len(17).unwrap();
    assert!(Relation::streamed([], &mut f, 1, true).is_err());
    assert_eq!(f.metadata().unwrap().len(), 17);
}

#[test]
fn grid_keeps_the_identical_stitched_image_across_reorders_and_short_blocks() {
    let mut rows = vec![];
    for s in 0..259 {
        for j in 0..21 {
            let p = if j % 2 == 0 { 7 } else { u64::MAX };
            let o = if s + j < 193 { j } else { 1000 + 103 * s + j };
            rows.extend([[s, p, o]; 2]);
        }
    }
    rows.sort_unstable();
    let mut disk = temp("grid");
    let reference = write(&Relation::routed(&rows, Shape::Runs, Routing::Grid));
    for cap in [21, 43, 257, 1024, 8192] {
        disk.set_len(0).unwrap();
        let (db, report) =
            Relation::streamed_grid(rows.iter().copied().map(Ok), &mut disk, cap, true).unwrap();
        assert_eq!(report.spill_bytes, report.tokens as u64 * 24);
        let bytes = write(&db);
        assert_eq!(bytes, reference);
        compare(&Relation::open(&bytes).unwrap(), &rows);
    }
    disk.set_len(0).unwrap();
    let (giant, report) =
        Relation::streamed_grid(rows.iter().copied().map(Ok), &mut disk, 17, true).unwrap();
    assert_eq!(report.giant_stars, 259);
    compare(&Relation::open(&write(&giant)).unwrap(), &rows);
}
