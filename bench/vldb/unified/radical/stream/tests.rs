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

fn logged(rows: &[Triple], cap: usize, f: &mut File) -> Vec<u8> {
    f.set_len(0).unwrap();
    let (db, t) = Relation::journaled(rows.iter().copied().map(Ok), f, cap, rows.len()).unwrap();
    assert_eq!(t.sorted_runs, 0);
    assert_eq!(t.spill_bytes, 4 * t.tokens as u64);
    assert_eq!(t.spill_bytes, f.metadata().unwrap().len());
    f.set_len(0).unwrap();
    let (pages, stats) = Relation::paged(rows.iter().copied().map(Ok), f, cap).unwrap();
    assert_eq!(stats.counts.tokens, t.tokens);
    assert_eq!(stats.counts.labels, t.labels);
    let logged = write(&db);
    assert_eq!(write(&pages), logged);
    logged
}

fn dual(rows: &[Triple], cap: usize) -> (Relation, MigrationWork) {
    let mut labels = rows.to_vec();
    labels.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
    let (db, report) = Relation::migrate(
        rows.iter().copied().map(Ok),
        labels.into_iter().map(Ok),
        cap,
    )
    .unwrap();
    assert_eq!(report.counts.spill_bytes, 0);
    assert_eq!(report.counts.sorted_runs, 0);
    assert_eq!(report.counts.source, rows.len() as u64);
    assert_eq!(report.pos_source, report.counts.source);
    assert_eq!(
        report.label_mask_bytes,
        8 * report.counts.tokens.div_ceil(64)
    );
    (db, report)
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
            let (migration, report) = dual(&rows, cap);
            assert_eq!(
                write(&migration),
                expected,
                "dual stars={stars:?} cap={cap}"
            );
            assert_eq!(report.counts.tokens, work.tokens);
            assert_eq!(logged(&rows, cap, &mut file), expected);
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

#[test]
fn migration_covers_small_sparse_domains_and_giant_cuts() {
    let mut f = temp("migration");
    for mask in 0..512 {
        let mut rows = Vec::new();
        for k in 0..9 {
            if mask & (1 << k) != 0 {
                let s = [0, 1, u64::MAX][k / 3];
                let key = [[0, 0], [0, u64::MAX], [u64::MAX, 0]][k % 3];
                rows.push([s, key[0], key[1]]);
            }
        }
        for cap in 1..=3 {
            let (db, report) = dual(&rows, cap);
            let (reference, work) = build(&rows, &mut f, cap, true);
            assert_eq!(write(&db), write(&reference), "{mask}/{cap}");
            assert_eq!(
                logged(&rows, cap, &mut f),
                write(&reference),
                "log {mask}/{cap}"
            );
            assert_eq!(report.counts.giant_stars, work.giant_stars);
            compare(&Relation::open(&write(&db)).unwrap(), &rows);
        }
    }
}

#[test]
fn migration_group_counts_span_dense_bitmaps_and_word_boundaries() {
    let mut rows = Vec::new();
    for s in 0..193 {
        for j in 0..129 {
            if s <= j || s > 128 && j == 0 {
                rows.push([u64::MAX - 384 + 2 * s, 0, j]);
            }
        }
    }
    let (db, report) = dual(&rows, 129);
    let reference = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
    assert_eq!(write(&db), write(&reference));
    assert_eq!(report.largest_bucket, 129);
    assert_eq!(logged(&rows, 129, &mut temp("dense-log")), write(&db));
    assert!(report.rank_bytes > 0);
    compare(&Relation::open(&write(&db)).unwrap(), &rows);
}

#[test]
fn migration_distinguishes_shape_compatibility_from_graph_equality() {
    let rows = [[0, 0, 0], [u64::MAX, 0, u64::MAX]];
    let swapped = [[u64::MAX, 0, 0], [0, 0, u64::MAX]];
    let (db, counts) = Relation::migrate(
        rows.into_iter().flat_map(|r| [Ok(r), Ok(r)]),
        swapped.into_iter().map(Ok),
        4,
    )
    .unwrap();
    assert_eq!((counts.pos_source, counts.counts.source), (2, 4));
    compare(&db, &swapped);
    for bad in [
        vec![rows[0]],
        vec![[1, 0, 0], rows[1]],
        vec![rows[1], rows[0]],
        vec![[0, 0, 0], [0, 0, u64::MAX]],
        vec![[0, 0, 0], [u64::MAX, 0, 0]],
        vec![[0, 0, 0], [u64::MAX, 1, u64::MAX]],
    ] {
        assert!(Relation::migrate(rows.into_iter().map(Ok), bad.into_iter().map(Ok), 4).is_err());
    }
    assert!(
        Relation::migrate(rows.into_iter().rev().map(Ok), rows.into_iter().map(Ok), 4).is_err()
    );
    assert!(Relation::migrate(rows.into_iter().map(Ok), rows.into_iter().map(Ok), 0).is_err());
    let broken = || [Ok(rows[0]), Err(io::Error::other("injected"))];
    let intact = || rows.into_iter().map(Ok);
    let a = Relation::migrate(broken(), intact(), 4);
    let b = Relation::migrate(intact(), broken(), 4);
    for failed in [a, b] {
        assert_eq!(failed.err().unwrap().to_string(), "injected");
    }
}

#[test]
fn migration_processes_the_last_label_after_an_oversize_subject() {
    let mut rows = Vec::new();
    for s in 0..3 {
        for o in 0..if s == 1 { 65537 } else { 7 } {
            rows.push([s, 0, o]);
        }
    }
    let (db, report) = dual(&rows, 65536);
    assert_eq!(report.largest_star, 65537);
    assert_eq!(logged(&rows, 65536, &mut temp("giant-log")), write(&db));
    assert_eq!(report.counts.giant_stars, 1);
    assert_eq!(report.counts.heads, 3);
    assert_eq!(report.counts.tokens, rows.len());
    compare(&Relation::open(&write(&db)).unwrap(), &rows);
}

#[test]
fn journal_rejects_unknown_capacity_and_preserves_an_occupied_log() {
    let mut scratch = temp("log-bound");
    let rows = (0..4096)
        .flat_map(|s| [[s, 0, s % 2], [s, 1, 0], [s, 1, 1]])
        .collect::<Vec<_>>();
    let run =
        |f: &mut File, b, limit| Relation::journaled(rows.iter().copied().map(Ok), f, b, limit);
    scratch.set_len(7).unwrap();
    assert_eq!(
        run(&mut scratch, 8, 4).err().unwrap().kind(),
        io::ErrorKind::InvalidInput
    );
    assert_eq!(scratch.metadata().unwrap().len(), 7);
    scratch.set_len(0).unwrap();
    assert_eq!(
        run(&mut scratch, 0, 4).err().unwrap().kind(),
        io::ErrorKind::InvalidInput
    );
    assert_eq!(
        run(&mut scratch, 8, 3).err().unwrap().kind(),
        io::ErrorKind::Unsupported
    );
    scratch.set_len(0).unwrap();
    let (db, w) = run(&mut scratch, 8, 4).unwrap();
    assert_eq!((w.tokens, w.labels, w.heads), (4098, 4, 4097));
    compare(&Relation::open(&write(&db)).unwrap(), &rows);
    scratch.set_len(0).unwrap();
    let bad = [Ok(rows[0]), Err(io::Error::other("interrupted"))];
    assert_eq!(
        Relation::journaled(bad, &mut scratch, 8, 4)
            .err()
            .unwrap()
            .to_string(),
        "interrupted"
    );
}

#[test]
fn journal_flushes_multiple_interleaved_expiry_buckets_in_label_order() {
    let mut file = temp("log-order");
    for m in [7, 31, 256] {
        let mut rows = Vec::new();
        for s in 0..m {
            for p in 0..4 {
                for o in 0..49 {
                    if s % ((o + 2) % 7 + 2) != p {
                        rows.push([s * 17, p, o]);
                    }
                }
            }
        }
        let reference = Relation::routed(&rows, Shape::Runs, Routing::Reverse);
        assert_eq!(logged(&rows, 256, &mut file), write(&reference));
    }
}

#[test]
fn counted_migration_matches_unreserved_images() {
    for labels in [0, 1, 2, 3, 4, 5, 31, 32, 33, 255, 256, 257] {
        let mut rows = Vec::new();
        for s in [0, 1, u64::MAX] {
            for j in 0..labels {
                // Alternating full-width and narrow keys, repeated in
                // disjoint runs and with duplicate input triples.
                let row = [s, if j == 0 { 0 } else { u64::MAX }, u64::MAX - j as u64];
                rows.extend([row, row]);
            }
        }
        rows.sort_unstable();
        let mut pos = rows.clone();
        pos.sort_unstable_by_key(|&[s, p, o]| [p, o, s]);
        pos.dedup();
        for cap in [1, 4, 129, 65536] {
            let (plain, old) = dual(&rows, cap);
            let (sized, new) = Relation::migrate_counted(
                rows.iter().copied().map(Ok),
                pos.iter().copied().map(Ok),
                cap,
                labels,
            )
            .unwrap();
            assert_eq!(write(&sized), write(&plain));
            assert_eq!(new.counts.labels, labels);
            assert_eq!(new.counts.tokens, old.counts.tokens);
            assert_eq!(new.lookup_bytes, old.lookup_bytes);
            assert_eq!(new.pos_source, pos.len() as u64);
        }
    }
}

#[test]
fn counted_migration_rejects_overflow_and_underfill() {
    let rows = [[0, 1, 1], [1, 1, 2], [2, 1, 1], [3, 1, 2]];
    let pos = [rows[0], rows[2], rows[1], rows[3]];
    let read = |count| {
        Relation::migrate_counted(rows.into_iter().map(Ok), pos.into_iter().map(Ok), 3, count)
    };
    assert_eq!(read(2).unwrap().1.counts.tokens, 4);
    for count in [0, 1, 3, 4, 5, usize::MAX] {
        let error = read(count).err().unwrap();
        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
        assert_eq!(error.to_string(), "incorrect POS label count");
    }
    // An impossible request is rejected before opening a posting or
    // pulling any record from the second input.
    let unreachable = std::iter::from_fn(|| panic!("unexpected POS read"));
    assert!(Relation::migrate_counted(rows.into_iter().map(Ok), unreachable, 3, 5).is_err());
    // Reject a new excess label at the first completed run, even when
    // multiple runs of the final admissible label are legal.
    let excess = pos
        .into_iter()
        .map(Ok)
        .chain(std::iter::from_fn(|| panic!("too late")));
    assert!(Relation::migrate_counted(rows.into_iter().map(Ok), excess, 3, 1).is_err());
    let broken = pos
        .into_iter()
        .map(Ok)
        .chain([Err(io::Error::other("last POS read"))]);
    let error = Relation::migrate_counted(rows.into_iter().map(Ok), broken, 3, 2)
        .err()
        .unwrap();
    assert_eq!(error.to_string(), "last POS read");
}
