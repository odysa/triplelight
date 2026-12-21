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
