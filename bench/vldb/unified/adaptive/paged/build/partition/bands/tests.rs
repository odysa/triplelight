use super::{lengths, transpose, Triple};
use std::collections::BTreeSet;

/// Direct DP over every feasible previous cut. Compute fragment
/// bounds from raw vocabulary sets, including partial final strips.
fn reference(rows: &[Triple], k: usize, r: usize, elastic: bool) -> Vec<usize> {
    let m = rows.len().div_ceil(k);
    let mut old = vec![None; m + 1];
    old[0] = Some((0, Vec::<usize>::new()));
    for _ in 0..m.min(r) {
        let mut new = vec![None; m + 1];
        for (i, state) in old.iter().enumerate() {
            let Some((prefix, path)) = state else {
                continue;
            };
            let mut labels = BTreeSet::new();
            for (len, strip) in rows[(i * k).min(rows.len())..].chunks(k).enumerate() {
                let end = ((i + len + 1) * k).min(rows.len());
                if len >= r
                    && (!elastic || !rows[i * k..end].windows(2).all(|w| w[0][2] <= w[1][2]))
                {
                    break;
                }
                labels.extend(strip.iter().map(|row| row[1]));
                let mut candidate = path.clone();
                candidate.push(len + 1);
                let entry = &mut new[i + len + 1];
                let price = (prefix + labels.len() * (len + 1), candidate);
                if entry.as_ref().is_none_or(|best| price < *best) {
                    *entry = Some(price);
                }
            }
        }
        old = new;
    }
    old.pop().unwrap().unwrap().1
}

#[test]
fn every_predicate_boundary_pattern_matches_the_full_recurrence() {
    for n in 1..=12 {
        for boundaries in 0usize..1 << (n - 1) {
            let rows: Vec<_> = (0..n)
                .map(|i| {
                    let p = (boundaries & ((1 << i) - 1)).count_ones();
                    [i as u64, u64::from(p) * 17, u64::MAX]
                })
                .collect();
            for k in 1..=4 {
                for r in 1..=5 {
                    if rows.len().div_ceil(k) <= r * r {
                        assert_eq!(
                            lengths(&rows, k, r, false),
                            reference(&rows, k, r, false),
                            "{boundaries} {n} {k} {r}"
                        );
                    }
                }
            }
        }
    }
}

#[test]
fn irregular_cuts_isolate_predicate_transitions_before_transposition() {
    let mut rows: Vec<_> = (0..73)
        .map(|i| {
            let p = match i {
                0..=41 => 0,
                42..=51 => 7,
                52..=65 => 11,
                _ => u64::MAX - i,
            };
            [i, p, (37 * i) % 17]
        })
        .collect();
    rows.sort_by_key(|&[s, p, o]| [p, o, s]);
    let mut expected = rows.clone();
    let mut start = 0;
    for len in reference(&rows, 7, 4, false) {
        let end = (start + len * 7).min(rows.len());
        expected[start..end].sort_by_key(|&[s, p, o]| [o, p, s]);
        start = end;
    }
    transpose(&mut rows, 7, 4, false);
    for (strip, goal) in rows.chunks_mut(7).zip(expected.chunks_mut(7)) {
        strip.sort();
        goal.sort();
        assert_eq!(strip, goal);
    }
}

#[test]
fn object_ordered_runs_reach_exactly_the_unrestricted_feasible_cuts() {
    for seed in 0..53u64 {
        for n in 1..98u64 {
            let mut rows: Vec<_> = (0..n)
                .map(|i| {
                    let p = (i * 17 + seed * (i % 7)) % (seed % 20 + 1);
                    let object = match seed % 5 {
                        0 => p,
                        1 => u64::MAX,
                        2 => u64::MAX - p,
                        3 => (p / 4) * 8 + (i % 5),
                        _ => (i * 29 + seed) % 11,
                    };
                    [i, p, object]
                })
                .collect();
            rows.sort_by_key(|&[s, p, o]| [p, o, s]);
            let k = 1 + (seed as usize % 7);
            let r = 4 + (n as usize % 7);
            if rows.len().div_ceil(k) <= r * r {
                assert_eq!(
                    lengths(&rows, k, r, true),
                    reference(&rows, k, r, true),
                    "{seed} {n} {k} {r}"
                );
            }
        }
    }
}

#[test]
fn ordered_mixed_band_is_longer_than_the_normal_width() {
    let rows: Vec<_> = (0..16u64)
        .map(|i| {
            let p = if i < 12 { i / 3 } else { i };
            [i, p, p]
        })
        .collect();
    let bands = lengths(&rows, 1, 4, true);
    assert_eq!(bands, [3, 6, 4, 3]);
    assert_ne!(rows[3][1], rows[8][1]);
    assert_eq!(bands, reference(&rows, 1, 4, true));
}
