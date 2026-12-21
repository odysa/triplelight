use super::{Truth, ABSENT, IDS};
use crate::{
    adaptive::Expansion,
    paged::{retained, Archive, Billing, Search, Traffic},
};
use std::io::Cursor;

struct Columns {
    masks: [[u64; 3]; 6],
    directory: u64,
    prices: Vec<u64>,
}

impl Columns {
    /// Contiguous strips of two rows. Measure each leaf by serializing
    /// just those rows. One root entry is 56 bytes, plus one checksum.
    fn new(rows: &[[u64; 3]], truth: &Truth) -> Self {
        let mut masks = [[0; 3]; 6];
        let mut prices = Vec::new();
        for (k, chunk) in rows.chunks(2).enumerate() {
            let (data, _) = super::super::image(chunk, 2);
            prices.push(data.len() as u64 - 28);
            for (lane, mask) in masks.iter_mut().enumerate() {
                let axis = if lane < 3 { 0 } else { 2 };
                let lo = chunk.iter().map(|r| r[axis]).min().unwrap();
                let hi = chunk.iter().map(|r| r[axis]).max().unwrap();
                for (v, id) in IDS.iter().enumerate() {
                    let step = if v == lane % 3 {
                        0
                    } else if lane < 3 {
                        truth.distance[lane][v]
                    } else {
                        truth.distance[v][lane % 3]
                    };
                    if step < ABSENT && (rows.len() <= 2 || (lo..=hi).contains(id)) {
                        mask[step] |= 1 << k;
                    }
                }
            }
        }
        let directory = if prices.len() > 1 {
            8 + 56 * prices.len() as u64
        } else {
            0
        };
        Self {
            masks,
            directory,
            prices,
        }
    }

    fn optimum(&self, truth: &Truth, labels: &[[usize; 2]]) -> u64 {
        if labels.iter().all(|&[i, j]| truth.decided(&[0; 6], i, j)) {
            return 0;
        }
        let mut best = u64::MAX;
        for purchased in 0..1u64 << self.prices.len() {
            let depth = std::array::from_fn(|k| {
                self.masks[k][..truth.stop[k]]
                    .iter()
                    .take_while(|&&pages| pages & !purchased == 0)
                    .count()
            });
            if labels.iter().all(|&[i, j]| truth.decided(&depth, i, j)) {
                let cost = self
                    .prices
                    .iter()
                    .enumerate()
                    .filter(|(k, _)| purchased & (1 << k) != 0)
                    .map(|(_, n)| n)
                    .sum::<u64>();
                best = best.min(cost);
            }
        }
        self.directory + best
    }
}

#[test]
fn all_three_node_graphs_and_every_physical_block_subset() {
    let mut strict = 0;
    let mut fractional = 0;
    for mask in 0..512usize {
        let rows: Vec<_> = (0..9)
            .filter_map(|k| (mask & (1 << k) != 0).then_some([IDS[k / 3], 7, IDS[k % 3]]))
            .collect();
        let (image, _) = super::super::image(&rows, 2);
        for star in [false, true] {
            let truth = Truth::new(mask, star);
            let columns = Columns::new(&rows, &truth);
            assert_eq!(
                columns.directory + columns.prices.iter().sum::<u64>() + 28,
                image.len() as u64
            );
            for labels in [
                &[[0, 0], [1, 2], [2, 1], [2, 1]][..],
                &[[0, 1], [0, 2], [1, 2], [1, 1], [2, 2]][..],
                &[[2, 0]][..],
                &[[0, 0], [1, 1], [2, 2]][..],
            ] {
                let optimum = columns.optimum(&truth, labels);
                let pairs: Vec<_> = labels.iter().map(|&[i, j]| [IDS[i], IDS[j]]).collect();
                let accepted: Vec<_> = labels
                    .iter()
                    .enumerate()
                    .filter_map(|(k, &[i, j])| (truth.distance[i][j] < ABSENT).then_some(k))
                    .collect();
                for (billing, expansion) in [
                    (Billing::Matched, Expansion::Neighbors),
                    (Billing::Paired, Expansion::Neighbors),
                    (Billing::Shared, Expansion::Neighbors),
                    (Billing::Shared, Expansion::Exact),
                    (Billing::Prune, Expansion::Neighbors),
                    (Billing::Choose, Expansion::Neighbors),
                    (Billing::Choose, Expansion::Exact),
                    (Billing::Forced, Expansion::Neighbors),
                ] {
                    let mut t = Traffic::default();
                    let mut reader = Archive::open(Cursor::new(&image), &mut t).unwrap();
                    let search = Search {
                        access: crate::adaptive::Access::Local,
                        predicate: 7,
                        star,
                        serial: false,
                        expansion,
                    };
                    let account = retained(&mut reader, search, &pairs, billing, &mut t).unwrap();
                    assert_eq!(account.accepted, accepted);
                    let cost = t.images + t.directory - 28;
                    assert!(cost >= optimum && cost + 28 <= image.len() as u64);
                    if billing != Billing::Matched {
                        let dual = account.epochs.iter().map(|e| e.dual).sum::<u64>();
                        assert!(cost <= 2 * dual && dual <= optimum);
                        strict += usize::from(cost > optimum);
                        fractional += usize::from(account.epochs.iter().any(|e| e.residual > 0));
                    }
                }
            }
        }
    }
    assert!(strict > 0 && fractional > 0);
}

fn joint_oracle(columns: &Columns, truth: &Truth, labels: &[[usize; 2]]) -> [u64; 3] {
    let mut best = [u64::MAX; 3];
    let mut positions = [[0; 3]; 6];
    for (lane, levels) in positions.iter_mut().enumerate() {
        levels[0] = 1;
        for j in 0..3 {
            let distance = if lane < 3 {
                truth.distance[lane][j]
            } else {
                truth.distance[j][lane % 3]
            };
            if lane % 3 != j && distance < ABSENT {
                levels[distance] += 1;
            }
        }
    }
    for state in 0..4096usize {
        let depth = std::array::from_fn(|i| (state >> (2 * i)) & 3);
        if (0..6).any(|i| depth[i] > truth.stop[i])
            || !labels.iter().all(|&[i, j]| truth.decided(&depth, i, j))
        {
            continue;
        }
        let mut selected = 0;
        let mut count = 0;
        let mut steps = 0;
        for (i, &stop) in depth.iter().enumerate() {
            steps += stop as u64;
            for (k, &mask) in columns.masks[i][..stop].iter().enumerate() {
                selected |= mask;
                count += positions[i][k];
            }
        }
        let base = if steps == 0 { 0 } else { columns.directory };
        let cost = base
            + columns
                .prices
                .iter()
                .enumerate()
                .filter(|(i, _)| selected & (1 << i) != 0)
                .map(|(_, p)| p)
                .sum::<u64>();
        for (opt, work) in best.iter_mut().zip([4096 * steps, 8 * count, 64 * count]) {
            *opt = (*opt).min(cost + work);
        }
    }
    best
}

#[test]
fn combined_prefix_charges_bound_files_and_root_actions() {
    use crate::paged::Tariff;
    for mask in 0..512usize {
        let rows: Vec<_> = (0..9)
            .filter_map(|k| (mask & (1 << k) != 0).then_some([IDS[k / 3], 7, IDS[k % 3]]))
            .collect();
        let (image, _) = super::super::image(&rows, 2);
        for star in [false, true] {
            let truth = Truth::new(mask, star);
            let columns = Columns::new(&rows, &truth);
            for labels in [
                &[[0, 0], [1, 2], [2, 1], [2, 1]][..],
                &[[0, 1], [0, 2], [1, 2], [1, 1], [2, 2]][..],
            ] {
                let opts = joint_oracle(&columns, &truth, labels);
                let pairs: Vec<_> = labels.iter().map(|&[i, j]| [IDS[i], IDS[j]]).collect();
                let accepted: Vec<_> = labels
                    .iter()
                    .enumerate()
                    .filter_map(|(k, &[i, j])| (truth.distance[i][j] < ABSENT).then_some(k))
                    .collect();
                for (access, expansion) in [
                    (crate::adaptive::Access::Local, Expansion::Neighbors),
                    (crate::adaptive::Access::Handles, Expansion::Neighbors),
                    (crate::adaptive::Access::Links, Expansion::Neighbors),
                    (crate::adaptive::Access::Handles, Expansion::Exact),
                    (crate::adaptive::Access::Paid(12), Expansion::Neighbors),
                ] {
                    for (tariff, opt) in [
                        Tariff::Layer(4096),
                        Tariff::Position(8),
                        Tariff::Position(64),
                    ]
                    .into_iter()
                    .zip(opts)
                    {
                        let mut t = Traffic::default();
                        let mut reader = Archive::open(Cursor::new(&image), &mut t).unwrap();
                        let search = Search {
                            access,
                            predicate: 7,
                            star,
                            serial: false,
                            expansion,
                        };
                        let account = retained(
                            &mut reader,
                            search,
                            &pairs,
                            Billing::Combined(tariff),
                            &mut t,
                        )
                        .unwrap();
                        assert_eq!(account.accepted, accepted);
                        let mut cost = t.images + t.directory - 28;
                        let mut dual = 0;
                        for event in account.epochs {
                            let actual = match tariff {
                                Tariff::Layer(c) => {
                                    c * event
                                        .advance
                                        .into_iter()
                                        .map(|m| u64::from(m.count_ones()))
                                        .sum::<u64>()
                                }
                                Tariff::Position(c) => c * event.positions,
                            };
                            assert_eq!(event.work, actual);
                            cost += actual;
                            dual += event.dual;
                        }
                        assert!(opt <= cost && cost <= 2 * dual && dual <= opt);
                    }
                }
            }
        }
    }
}

#[test]
fn combined_rejects_zero_and_excessive_prices() {
    use crate::paged::Tariff;
    let (data, _) = super::super::image(&[[0, 7, 1]], 1);
    for tariff in [Tariff::Layer(0), Tariff::Position(u64::MAX)] {
        let mut t = Traffic::default();
        let mut reader = Archive::open(Cursor::new(&data), &mut t).unwrap();
        let search = Search {
            access: crate::adaptive::Access::Local,
            predicate: 7,
            star: false,
            serial: false,
            expansion: Expansion::Exact,
        };
        assert!(retained(
            &mut reader,
            search,
            &[[0, 1]],
            Billing::Combined(tariff),
            &mut t
        )
        .is_err());
    }
}
