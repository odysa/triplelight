use super::*;
use crate::{
    contract::Index,
    radical::{
        stair::{Navigation, Staircase},
        stream::PointPlan,
    },
};
use std::collections::{BTreeMap, BTreeSet};

fn check(mut source: Vec<Triple>) -> (Work, Sweep) {
    source.sort_unstable();
    let mut raw = Vec::new();
    Staircase::points(&source, Navigation::Sweep)
        .write(&mut raw)
        .unwrap();
    source.dedup();
    let n = source.len();
    let mut keys = BTreeMap::new();
    let mut subjects = BTreeSet::new();
    for &[s, p, o] in &source {
        let (labels, count) = keys.entry(p).or_insert((BTreeSet::new(), 0u64));
        labels.insert(o);
        *count += 1;
        subjects.insert(s);
    }
    let plan = PointPlan::new(n.max(1), subjects.len().max(1), keys.len().max(1)).unwrap();
    let bytes = raw.len() as u64;
    let charge = plan.read_limit(bytes, None).unwrap();
    let (db, _) = plan.open(&mut raw.as_slice(), bytes, charge).unwrap();
    source.sort_unstable_by_key(|&[s, p, o]| [p, s, o]);
    let mut output = Vec::new();
    let (work, stats) = db
        .sweep_pso(|row| {
            output.push(row);
            Ok(())
        })
        .unwrap();
    assert_eq!(output, source);
    assert_eq!(work.decoded, n as u64);
    if n != 0 {
        for stop in [1, n] {
            let mut count = 0;
            let result = db.sweep_pso(|row| {
                assert_eq!(row, source[count]);
                count += 1;
                if count == stop {
                    Err(io::Error::other("stop"))
                } else {
                    Ok(())
                }
            });
            assert!(result.is_err());
            assert_eq!(count, stop);
        }
    }
    let d: usize = keys.values().map(|a| a.0.len()).sum();
    let w = n.div_ceil(64);
    let k = w / 2;
    assert!(stats.scratch <= 8 * w);
    let mut counts = [[0u64; 2]; 3];
    let mut staged = 0;
    let mut peak = 0;
    if keys.len() == 1 && d > 1 {
        assert_eq!(stats.local_rows, n as u64);
        assert_eq!(stats.scratch, 0);
    } else {
        assert_eq!(stats.local_rows, 0);
        assert_eq!(stats.scratch, 8 * w.min(2 * d));
        for (labels, rows) in keys.values() {
            let j = if labels.len() == 1 {
                0
            } else if labels.len() <= k {
                1
            } else {
                2
            };
            counts[j][0] += 1;
            counts[j][1] += rows;
            staged += labels.len().min(k);
            peak = peak.max(labels.len().min(k));
        }
    }
    assert_eq!(stats.peak_runs, peak);
    assert_eq!(stats.staged, staged as u64);
    assert_eq!([stats.inline_keys, stats.inline_rows], counts[0]);
    assert_eq!([stats.heap_keys, stats.heap_rows], counts[1]);
    assert_eq!([stats.bitmap_keys, stats.bitmap_rows], counts[2]);
    assert_eq!(work.sorted, stats.heap_rows + stats.bitmap_rows);
    assert_eq!(work.buffered, work.sorted + stats.staged);
    assert!(stats.bitmap_keys < 128);
    assert!(stats.loads >= stats.bitmap_rows + stats.bitmap_keys * w as u64);
    assert!(stats.stores >= stats.bitmap_rows + stats.bitmap_keys * w as u64 + stats.staged);
    if stats.heap_rows == 0 {
        assert_eq!(stats.comparisons, 0);
        assert_eq!(
            stats.loads,
            stats.bitmap_rows + stats.bitmap_keys * w as u64
        );
        assert_eq!(
            stats.stores,
            stats.loads + stats.staged + (stats.scratch / 8) as u64
        );
    }
    (work, stats)
}
#[test]
fn every_small_dual_projection_with_ties_and_duplicates() {
    for mask in 0..4096 {
        let mut rows = Vec::new();
        for i in 0..12 {
            if mask & (1 << i) != 0 {
                let s = [0, u64::MAX][i / 6];
                let p = [u64::MAX, 0][(i / 3) % 2];
                rows.extend([[s, p, [0, 1, u64::MAX][i % 3]]; 2]);
            }
        }
        check(rows);
    }
}
#[test]
fn whole_predicate_and_one_object_per_key_are_degenerate() {
    let (_, b) = check(
        (0..4096)
            .map(|i| [u64::MAX - i / 7, u64::MAX, i % 61])
            .collect(),
    );
    assert_eq!(b.local_rows, 4096);
    assert_eq!(b.scratch, 0);
    let (_, c) = check((0..4096).map(|i| [i, i % 3, 0]).collect());
    assert_eq!(c.inline_rows, 4096);
    assert_eq!(c.scratch, 48);
    let (_, e) = check((0..4096).map(|i| [i, 7, 7]).collect());
    assert_eq!(e.inline_rows, 4096);
}
#[test]
fn many_switches_and_word_boundaries() {
    for n in [
        63u64, 64, 65, 127, 128, 129, 192, 193, 255, 256, 257, 511, 512, 513, 1023, 1024, 1025,
        4096, 8192,
    ] {
        let mut rows = Vec::new();
        for i in 0..n {
            let k = i % 7;
            let p = [10, 11, 12, 13, 14, 15, 16][k as usize] * 1000;
            let o = match k {
                0 | 3 => u64::MAX - i,
                1 | 4 => i % 2,
                2 => 0,
                5 => i % 17,
                _ => i % 3,
            };
            rows.push([i.wrapping_mul(6700417), p, o]);
        }
        check(rows);
    }
}
#[test]
fn no_static_row_count_can_predict_per_predicate_order() {
    let mut rows = Vec::new();
    for s in 0..513 {
        for p in [0, 7, u64::MAX] {
            let width = match p {
                0 => 3,
                7 => 41,
                _ => 2,
            };
            for o in 0..width {
                if (s + o) % 3 != 0 {
                    rows.push([s, p, o])
                }
            }
        }
    }
    let (_, b) = check(rows);
    assert_eq!(b.heap_keys, 3);
    assert!(b.comparisons > 0);
}
#[test]
fn dense_trigger_is_sharp_for_whole_sweeps() {
    let n = 128 * 127;
    let (_, b) = check((0..n).map(|i| [n - i, i / 128, i % 128]).collect());
    assert_eq!(b.bitmap_keys, 127);
    assert_eq!(b.peak_runs, 127);
    assert_eq!(b.bitmap_rows, n);
    assert_eq!(b.loads - n, 127 * (n / 64));
    let (_, c) = check((0..n).map(|i| [n - i, i / 127, i % 127]).collect());
    assert_eq!(c.heap_keys, 128);
    assert_eq!(c.heap_rows, n);
    assert_eq!(c.bitmap_keys, 0);
}
