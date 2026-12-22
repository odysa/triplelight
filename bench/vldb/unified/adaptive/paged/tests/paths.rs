#[path = "paths/blocks.rs"]
mod blocks;
#[path = "paths/certified.rs"]
mod certified;
use super::{packed, Archive, Cursor, Plan, Traffic};
use crate::{
    adaptive::Expansion,
    paged::{reach, Proofs, Search},
};

const IDS: [u64; 3] = [0, 1, u64::MAX];
const ABSENT: usize = 20;

struct Truth {
    distance: [[usize; 3]; 3],
    stop: [usize; 6],
}

impl Truth {
    fn new(mask: usize, star: bool) -> Self {
        let mut distance = std::array::from_fn(|i| {
            std::array::from_fn(|j| {
                if mask & (1 << (3 * i + j)) == 0 {
                    ABSENT
                } else {
                    1usize
                }
            })
        });
        for k in 0..3 {
            for i in 0..3 {
                for j in 0..3 {
                    distance[i][j] = distance[i][j].min(distance[i][k] + distance[k][j]);
                }
            }
        }
        let mut stop = [1; 6];
        for (i, row) in distance.iter_mut().enumerate() {
            for (j, d) in row.iter_mut().enumerate() {
                if i == j && star {
                    *d = 0;
                }
                if i != j && *d < ABSENT {
                    stop[i] = stop[i].max(*d + 1);
                    stop[j + 3] = stop[j + 3].max(*d + 1);
                }
            }
        }
        Truth { distance, stop }
    }

    fn decided(&self, depth: &[usize; 6], i: usize, j: usize) -> bool {
        depth[i] >= self.stop[i]
            || depth[3 + j] >= self.stop[3 + j]
            || depth[i] + depth[3 + j] >= self.distance[i][j]
    }

    fn optimum(&self) -> usize {
        let mut best = 18;
        for state in 0..4096usize {
            let depth = std::array::from_fn(|k| (state >> (2 * k)) & 3);
            let total = depth.iter().sum();
            if total < best && (0..3).all(|i| (0..3).all(|j| self.decided(&depth, i, j))) {
                best = total;
            }
        }
        best
    }

    fn check(&self, proofs: Proofs, serial: bool, optimum: usize, labels: &[[usize; 2]]) {
        let accepted: Vec<_> = labels
            .iter()
            .enumerate()
            .filter_map(|(k, &[i, j])| (self.distance[i][j] < ABSENT).then_some(k))
            .collect();
        assert_eq!(proofs.accepted, accepted);
        let mut depth = [0; 6];
        for r in proofs.rounds {
            let mut chosen = vec![];
            let mut used = [false; 6];
            for &[i, j] in labels {
                if !used[i] && !used[j + 3] && !self.decided(&depth, i, j) {
                    chosen.push([i, j]);
                    used[i] = true;
                    used[j + 3] = true;
                    if serial {
                        break;
                    }
                }
            }
            assert_eq!(chosen, r.selected);
            for [i, j] in chosen {
                depth[i] += 1;
                depth[j + 3] += 1;
            }
        }
        assert!(labels.iter().all(|&[i, j]| self.decided(&depth, i, j)));
        assert!(depth.iter().sum::<usize>() <= 2 * optimum);
    }
}

#[test]
fn every_three_vertex_closure_matches_all_prefix_allocations() {
    let labels: Vec<_> = (0..9)
        .map(|k| [(k * 5 % 9) / 3, k * 5 % 3])
        .chain([[0, 0], [1, 2], [0, 0]])
        .collect();
    let requests: Vec<_> = labels.iter().map(|&[i, j]| [IDS[i], IDS[j]]).collect();
    for mask in 0..512usize {
        let rows: Vec<_> = (0..9)
            .filter_map(|k| (mask & (1 << k) != 0).then_some([IDS[k / 3], 7, IDS[k % 3]]))
            .collect();
        let (image, _) = packed(&rows, 2, Some(Plan::Online));
        for star in [false, true] {
            let oracle = Truth::new(mask, star);
            let optimum = oracle.optimum();
            for (serial, expansion) in [
                (true, Expansion::Density),
                (false, Expansion::Neighbors),
                (false, Expansion::Split),
                (false, Expansion::Exact),
                (false, Expansion::Density),
            ] {
                let search = Search {
                    access: crate::adaptive::Access::Local,
                    predicate: 7,
                    star,
                    serial,
                    expansion,
                };
                let mut t = Traffic::default();
                let mut reader = Archive::open(Cursor::new(&image), &mut t).unwrap();
                let result = reach(&mut reader, search, &requests, &mut t).unwrap();
                assert!(result
                    .rounds
                    .iter()
                    .all(|r| r.bytes + 28 <= image.len() as u64));
                oracle.check(result, serial, optimum, &labels);
            }
        }
    }
}

#[test]
fn unconditional_second_step_exhausts_one_common_empty_target() {
    let rows: Vec<_> = (0..64).map(|x| [x, 1, x]).collect();
    let pairs: Vec<_> = (0..65).map(|x| [x, u64::MAX]).collect();
    let (image, _) = packed(&rows, 3, None);
    let mut t = Traffic::default();
    let mut reader = Archive::open(Cursor::new(&image), &mut t).unwrap();
    let search = Search {
        access: crate::adaptive::Access::Local,
        predicate: 2,
        star: false,
        serial: false,
        expansion: Expansion::Density,
    };
    let proof = reach(&mut reader, search, &pairs[..64], &mut t).unwrap();
    assert_eq!(proof.rounds.len(), 1);
    assert_eq!(proof.rounds[0].exhausted, [1, 1]);
    assert!(proof.accepted.is_empty());
    assert!(reach(&mut reader, search, &pairs, &mut t).is_err());
    assert!(reach(&mut reader, search, &[], &mut t)
        .unwrap()
        .rounds
        .is_empty());
}
