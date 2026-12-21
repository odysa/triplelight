use super::{lengths, transpose, Coverage, Plan, Rule, Triple};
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
                            lengths(&rows, k, r, Rule::Bounded),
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
    transpose(&mut rows, 7, 4, Plan::Bounded(None), 0);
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
                    lengths(&rows, k, r, Rule::Elastic),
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
    let bands = lengths(&rows, 1, 4, Rule::Elastic);
    assert_eq!(bands, [3, 6, 4, 3]);
    assert_ne!(rows[3][1], rows[8][1]);
    assert_eq!(bands, reference(&rows, 1, 4, true));
}

fn piece(rows: &[Triple], k: usize, r: usize, p: &Coverage, i: usize, j: usize) -> Option<usize> {
    let raw = &rows[i * k..(j * k).min(rows.len())];
    let count = |strip: &[Triple]| strip.iter().map(|r| r[1]).collect::<BTreeSet<_>>().len();
    if p.direct(i..j) {
        Some(raw.chunks(k).map(count).sum())
    } else if j - i <= r {
        Some((j - i) * count(raw))
    } else {
        None
    }
}

#[test]
fn combined_prices_need_two_separate_minimizations() {
    let rows: Vec<_> = (0..5u64)
        .flat_map(|i| [[0, i, 0], [1, i, u64::from(i != 2)]])
        .collect();
    let p = Coverage::new(&rows, 2, 0);
    let price = |i, j| piece(&rows, 2, 8, &p, i, j).unwrap();
    assert_eq!(
        (price(0, 4), price(1, 5), price(0, 5), price(1, 4)),
        (16, 16, 25, 3)
    );
    assert!(price(0, 4) + price(1, 5) > price(0, 5) + price(1, 4));
}

#[test]
fn mixed_price_matches_an_unrestricted_predecessor_search() {
    for seed in 1..=350u64 {
        let k = (seed % 6 + 1) as usize;
        let r = 4 + (seed % 5) as usize;
        let m = r + ((seed * 7) as usize % (r * r - r));
        let mut rows: Vec<_> = (0..(m * k) as u64)
            .map(|i| {
                [
                    i,
                    (i * 13 + seed * (i % 3)) % (seed % 37 + 1),
                    (seed * i + i / 2) % 17,
                ]
            })
            .collect();
        rows.sort_by_key(|&[s, p, o]| [p, o, s]);
        let p = Coverage::new(&rows, k, seed);
        let mut old = vec![None; m + 1];
        old[0] = Some(0);
        for _ in 0..r {
            let mut new = vec![None; m + 1];
            for (j, cost) in new.iter_mut().enumerate().skip(1) {
                *cost = (0..j)
                    .filter_map(|i| Some(old[i]? + piece(&rows, k, r, &p, i, j)?))
                    .min();
            }
            old = new;
        }
        let path = lengths(&rows, k, r, Rule::Overlap(&p, 0));
        let mut i = 0;
        let mut bill = 0;
        assert_eq!(path.len(), r);
        for len in path {
            bill += piece(&rows, k, r, &p, i, i + len).unwrap();
            i += len;
        }
        assert_eq!(i, m);
        assert_eq!(old[m], Some(bill), "seed {seed}");
    }
}
