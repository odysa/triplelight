use super::*;
use crate::{
    contract::Index,
    radical::{
        stair::{Navigation, Staircase},
        stream::PointPlan,
    },
};
use std::collections::{BTreeMap, BTreeSet};

fn dual(db: &PointIndex, rows: &[Triple], p: usize) {
    let n = rows.len();
    let words = n.div_ceil(64);
    let k = words / 2;
    let mut subs = BTreeMap::<u64, usize>::new();
    let mut objects = BTreeMap::<u64, (BTreeSet<u64>, usize)>::new();
    for &[s, p, o] in rows {
        *subs.entry(s).or_default() += 1;
        let group = objects.entry(o).or_default();
        group.0.insert(p);
        group.1 += 1;
    }
    let d: usize = objects.values().map(|x| x.0.len()).sum();
    for order in [[0, 2, 1], [2, 0, 1]] {
        let mut expected = rows.to_vec();
        expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
        let mut next = expected.iter();
        let (work, b) = db
            .sweep(order, |row| {
                assert_eq!(next.next(), Some(&row));
                Ok(())
            })
            .unwrap();
        assert_eq!(next.next(), None);
        assert_eq!(work.decoded, n as u64);
        assert!(b.scratch <= 8 * words);
        assert_eq!(work.sorted, b.bitmap_rows + b.heap_rows);
        assert_eq!(work.buffered, work.sorted + b.staged);
        assert!(b.bitmap_keys < 128);
        if n > 0 {
            let mut stop = 0;
            assert!(db
                .sweep(order, |row| {
                    assert_eq!(expected[stop], row);
                    stop += 1;
                    if stop == n / 2 + 1 {
                        Err(io::Error::other("stop"))
                    } else {
                        Ok(())
                    }
                })
                .is_err());
            assert_eq!(stop, n / 2 + 1);
        }
        if p <= 1 || objects.len() <= 1 || subs.len() <= 1 {
            assert_eq!(b.scratch, 0);
            assert_eq!(b.local_rows, n as u64);
            continue;
        }
        let is_row = order[0] == 0;
        let groups: Vec<_> = if is_row {
            subs.values().map(|&n| (n, n)).collect()
        } else {
            objects.values().map(|(keys, n)| (keys.len(), *n)).collect()
        };
        let (mut staged, mut max) = (0, 0);
        let mut counts = [[0u64; 2]; 3];
        for (degree, edges) in groups {
            let id = if degree == 1 {
                0
            } else if degree <= k {
                1
            } else {
                2
            };
            counts[id][0] += 1;
            counts[id][1] += edges as u64;
            if id == 1 {
                max = max.max(degree);
                if !is_row {
                    staged += degree;
                }
            }
        }
        assert_eq!(b.scratch, 8 * words.min(2 * if is_row { d } else { p }));
        assert_eq!(b.staged, staged as u64);
        assert_eq!(b.peak_runs, max);
        assert_eq!(b.local_rows, 0);
        assert_eq!([b.inline_keys, b.inline_rows], counts[0]);
        assert_eq!([b.heap_keys, b.heap_rows], counts[1]);
        assert_eq!([b.bitmap_keys, b.bitmap_rows], counts[2]);
        if b.heap_rows == 0 {
            let scan = if is_row { d } else { words };
            let clear = if is_row { d.div_ceil(64) } else { words };
            assert_eq!(b.loads, b.bitmap_rows + b.bitmap_keys * scan as u64);
            assert_eq!(
                b.stores,
                (b.scratch / 8) as u64 + b.bitmap_rows + b.bitmap_keys * clear as u64
            );
            assert_eq!(b.comparisons, 0);
        }
    }
    assert!(db.sweep([0, 0, 2], |_| Ok(())).is_err());
}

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
    dual(&db, &source, keys.len());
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

#[test]
fn on_and_off_the_alternate_capacity_boundaries() {
    for size in [127u64, 128] {
        let n = 127 * 128;
        check((0..n).map(|i| [i / size, i % size, u64::MAX - i]).collect());
        check((0..n).map(|i| [u64::MAX - i, i % size, i / size]).collect());
    }
}

#[test]
fn heap_tie_resolutions_use_full_secondary_ids() {
    for cap in [2u64, 3, 5, 127] {
        let n = cap * 128 + 1;
        let mut rows = Vec::new();
        for i in 0..n {
            let subject = i / cap;
            let predicate = [0, u64::MAX, 1 << 63][(i % 3) as usize];
            let object = u64::MAX - (i / 3) % cap.div_ceil(3);
            rows.push([subject, predicate, object]);
        }
        check(rows);
    }
    check((0..1025).map(|i| [i % 2, u64::MAX - i, 17]).collect());
    check((0..1025).map(|i| [13, u64::MAX - i, i % 7]).collect());
}
