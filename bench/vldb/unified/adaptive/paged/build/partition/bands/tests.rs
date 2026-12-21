use super::{lengths, transpose, Triple};
use std::collections::BTreeSet;

/// Direct DP over every feasible previous cut. Compute fragment
/// bounds from raw vocabulary sets, including partial final strips.
fn reference(rows: &[Triple], k: usize, r: usize) -> Vec<usize> {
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
            for (len, strip) in rows[(i * k).min(rows.len())..]
                .chunks(k)
                .take(r)
                .enumerate()
            {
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
                            lengths(&rows, k, r),
                            reference(&rows, k, r),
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
    for len in reference(&rows, 7, 4) {
        let end = (start + len * 7).min(rows.len());
        expected[start..end].sort_by_key(|&[s, p, o]| [o, p, s]);
        start = end;
    }
    transpose(&mut rows, 7, 4);
    for (strip, goal) in rows.chunks_mut(7).zip(expected.chunks_mut(7)) {
        strip.sort();
        goal.sort();
        assert_eq!(strip, goal);
    }
}
