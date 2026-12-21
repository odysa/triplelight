use super::*;
use crate::{
    adaptive::{Policy, Strategy},
    contract::{Index, Triple},
};

fn check(index: &Relation, rows: &[Triple], front: [Frontier; 2]) {
    let mut truth: [Frontier; 2] = Default::default();
    for &[x, p, y] in rows {
        if p != 1 {
            continue;
        }
        if let Some(&mask) = front[0].get(&x) {
            *truth[0].entry(y).or_default() |= mask;
        }
        if let Some(&mask) = front[1].get(&y) {
            *truth[1].entry(x).or_default() |= mask;
        }
    }
    for mode in [
        Expansion::Neighbors,
        Expansion::Split,
        Expansion::Exact,
        Expansion::Density,
    ] {
        let mut cost = Flow::default();
        let mut w = Work::default();
        let mut actual = Default::default();
        index.expand(1, &front, mode, &mut w, &mut cost, &mut actual);
        assert_eq!(actual, truth, "{mode:?}");
        assert_eq!(cost.entries, cost.direct + cost.complete + cost.pruned);
        if mode == Expansion::Split {
            assert_eq!(cost.direct, cost.entries);
        }
        assert!(cost.words <= cost.budget);
        if mode != Expansion::Neighbors {
            assert_eq!(w.decoded, 0);
        }
    }
}

fn build(rows: &[Triple], bits: u8) -> Relation {
    let policy = Policy {
        strategy: Strategy::Anchors,
        band_bits: Some(bits),
        ..Policy::default()
    };
    let index = Relation::with_policy(rows, policy, |_, _, _| 1);
    let mut image = Vec::new();
    index.write(&mut image).unwrap();
    Relation::open(&image).unwrap()
}

#[test]
fn every_three_vertex_relation_and_all_frontier_subsets() {
    let ids = [0, 1, u64::MAX];
    let space: Vec<_> = ids
        .into_iter()
        .flat_map(|s| ids.map(|o| [s, 1, o]))
        .collect();
    // Each pair of three-bit frontiers has its own independent lane.
    let front: [Frontier; 2] = std::array::from_fn(|side| {
        ids.into_iter()
            .enumerate()
            .map(|(i, id)| {
                let mask = (0..64u64)
                    .filter(|k| k & (1 << (3 * side + i)) != 0)
                    .fold(0, |m, k| m | (1u64 << k));
                (id, mask)
            })
            .collect()
    });
    for bits in 0..=3 {
        for mask in 0..512 {
            let rows: Vec<_> = space
                .iter()
                .enumerate()
                .filter_map(|(i, &row)| (mask & (1 << i) != 0).then_some(row))
                .collect();
            check(&build(&rows, bits), &rows, front.clone());
        }
    }
}

#[test]
fn long_target_runs_straddle_words_and_share_band_edges() {
    let labels: Vec<_> = (0..349u64).map(|v| 3 * v * v).chain([u64::MAX]).collect();
    let mut rows = vec![];
    for (i, &x) in labels.iter().enumerate() {
        for (j, &y) in labels.iter().enumerate() {
            if j % 89 == 0 || (j + i) % 73 == 0 || (j < 32 && (i + 5 * j) % 17 < 9) {
                rows.push([x, 1, y]);
            }
        }
    }
    let mut seed = 379u64;
    for bits in 0..=10 {
        let index = build(&rows, bits);
        for trial in 0..7 {
            let front = std::array::from_fn(|side| {
                labels
                    .iter()
                    .enumerate()
                    .filter_map(|(j, &id)| {
                        seed = seed.rotate_left(7).wrapping_mul(0x9e3779b97f4a7c15);
                        match trial {
                            0 => Some((id, u64::MAX)),
                            1 | 2 if side + 1 == trial => None,
                            3 if j % 7 != 0 => None,
                            _ => Some((id, seed)),
                        }
                    })
                    .collect()
            });
            check(&index, &rows, front);
        }
    }
}

#[test]
fn incremental_ownership_survives_growth_reordered_arrivals_and_reset() {
    let labels: Vec<_> = (0..72u64).map(|v| 7 * v * v).chain([u64::MAX]).collect();
    let mut rows = vec![];
    for (i, &s) in labels.iter().enumerate() {
        for p in 0..3 {
            for (j, &o) in labels.iter().enumerate() {
                if j % 19 == 0 || i == j || (j + 31 * i + p) % 37 == 0 {
                    rows.push([s, p as u64, o]);
                }
            }
        }
    }
    let groups: Vec<_> = rows.chunks(47).rev().collect();
    for (access, mode) in [
        (Access::Local, Expansion::Neighbors),
        (Access::Handles, Expansion::Neighbors),
        (Access::Links, Expansion::Neighbors),
        (Access::Handles, Expansion::Exact),
    ] {
        let mut registry = Registry::new(1, mode, access);
        let mut work = Work::default();
        let mut storage = vec![];
        for (i, block) in groups.iter().enumerate() {
            storage.push(
                registry
                    .store(build(block, (i % 8) as u8), &mut work)
                    .unwrap(),
            );
            for k in 0..3 {
                let front: [Frontier; 2] = std::array::from_fn(|d| {
                    labels
                        .iter()
                        .enumerate()
                        .filter_map(|(j, &id)| {
                            (k != 2 && (i + d * 3 + j * 7) % 5 <= k)
                                .then_some((id, 1u64 << ((i + j * 11) % 64)))
                        })
                        .collect()
                });
                let mut output: [Frontier; 2] = Default::default();
                let mut expected: [Frontier; 2] = Default::default();
                for block in &groups[..=i] {
                    for &[s, p, o] in *block {
                        if p == 1 {
                            for (d, [x, y]) in [[s, o], [o, s]].into_iter().enumerate() {
                                if let Some(mask) = front[d].get(&x) {
                                    *expected[d].entry(y).or_default() |= mask;
                                }
                            }
                        }
                    }
                }
                let mut flow = Flow::default();
                assert_eq!(
                    registry
                        .expand(storage.iter(), &front, &mut work, &mut flow, &mut output)
                        .unwrap(),
                    storage.len() as u64
                );
                assert_eq!(output, expected);
            }
        }
        let result = registry.receipt();
        if access != Access::Local {
            assert_eq!(result.vertices, labels.len() as u64);
            assert_eq!(
                result.retained,
                rows.iter().filter(|r| r[1] == 1).count() as u64
            );
            assert_eq!(work.decoded, 0);
        }
    }
}

#[test]
fn promotions_cover_registration_even_on_holes_and_disappearing_roles() {
    let mut strips = Vec::new();
    for scale in [1, 7, 89, 1613] {
        let mut rows = Vec::new();
        for k in 0..48u64 {
            rows.push([scale * k, 1, 8_000 + 7 * k]);
            rows.push([scale * k, 2, u64::MAX - k]);
        }
        strips.push(rows);
    }
    strips.push(vec![[0, 1, u64::MAX], [1, 1, 1], [u64::MAX, 1, 5]]);
    let mut promoted = 0;
    for fee in [12, 80, 256] {
        let mut direct = Registry::new(1, Expansion::Neighbors, Access::Local);
        let mut paid = Registry::new(1, Expansion::Neighbors, Access::Paid(fee));
        let mut raw = vec![];
        let mut linked = vec![];
        let mut a = Work::default();
        let mut b = Work::default();
        for (k, rows) in strips.iter().enumerate() {
            raw.push(direct.store(build(rows, 2), &mut a).unwrap());
            linked.push(paid.store(build(rows, 2), &mut b).unwrap());
            for iteration in 0..9 {
                let front = std::array::from_fn(|side| {
                    let range = match iteration {
                        3 | 7 => 512,
                        5 => 32,
                        _ => 1,
                    };
                    (0..range)
                        .map(|i| (if side == 1 { 8000 + i } else { 3 * i }, 1u64 << (i % 64)))
                        .chain([(u64::MAX, 1), (k as u64, 2)])
                        .collect()
                });
                let (before, old) = (a.read_bytes, b.read_bytes);
                let (mut x, mut y) = (Default::default(), Default::default());
                direct
                    .expand(raw.iter(), &front, &mut a, &mut Flow::default(), &mut x)
                    .unwrap();
                paid.expand(linked.iter(), &front, &mut b, &mut Flow::default(), &mut y)
                    .unwrap();
                assert_eq!(x, y);
                assert!(b.read_bytes - old <= a.read_bytes - before);
            }
        }
        let stats = paid.receipt();
        assert!(stats.floor >= stats.setup + stats.allowance);
        assert_eq!(stats.allowance, stats.slots * u64::from(fee));
        assert!(b.read_bytes + stats.floor - stats.setup <= a.read_bytes);
        promoted += stats.groups;
    }
    assert!(promoted >= 3);
}
