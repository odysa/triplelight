//! One projection per distinct owner set or one residual projection
//! per request. Rejecting any shared group activates the residual
//! target list of each owner, a directed closure constraint.
use super::indices;
use crate::{
    adaptive::cut::{Network, HARD},
    contract::Work,
};
use std::collections::{BTreeMap, BTreeSet};

pub(super) type Window<'a> = (&'a [u64], &'a [u64], &'a mut [u64]);

#[derive(Default)]
pub(super) struct Cost {
    pub(super) baseline: u64,
    pub(super) calls: u64,
    pub(super) rows: u64,
    pub(super) columns: u64,
    pub(super) shared: u64,
    pub(super) routes: u64,
    pub(super) vertices: u64,
    pub(super) arcs: u64,
}

struct Class {
    mask: u64,
    labels: Vec<u64>,
    width: u64,
}

impl Class {
    fn shared(&self) -> u64 {
        1 + self.labels.len() as u64 + self.width
    }
    fn separate(&self) -> u64 {
        self.labels.len() as u64 * u64::from(self.mask.count_ones())
    }
}

/// A source-side class takes the independent route. The expensive
/// constraints force an active residual job for each of its owners.
fn optimum(classes: &[Class], widths: &[u64], cost: &mut Cost) -> (u64, Vec<bool>) {
    let mut network = Network::new();
    let owners: Vec<_> = widths
        .iter()
        .map(|&len| {
            let vertex = network.node();
            network.fee(vertex, true, len + 1);
            cost.arcs += 1;
            vertex
        })
        .collect();
    let groups: Vec<_> = classes
        .iter()
        .map(|class| {
            let vertex = network.node();
            network.fee(vertex, false, class.shared());
            network.fee(vertex, true, class.separate());
            cost.arcs += 2;
            for i in indices(class.mask) {
                network.arc(vertex, owners[i], HARD);
                cost.arcs += 1;
            }
            vertex
        })
        .collect();
    cost.vertices += (2 + classes.len() + widths.len()) as u64;
    let (price, positions) = network.solve();
    (price, groups.into_iter().map(|i| !positions[i]).collect())
}

pub(super) fn project(
    tasks: &mut [Window<'_>],
    choose: bool,
    w: &mut Work,
    mut rectangle: impl FnMut(&[u64], &[u64], &mut [u64], &mut Work),
) -> Cost {
    let baseline = tasks
        .iter()
        .map(|(xs, ys, _)| (1 + xs.len() + ys.len()) as u64)
        .sum();
    let mut cost = Cost {
        baseline,
        ..Default::default()
    };
    let mut apply = |xs: &[u64], ys: &[u64], out: &mut [u64], w: &mut Work, cost: &mut Cost| {
        cost.calls += 1;
        cost.rows += xs.len() as u64;
        cost.columns += ys.len() as u64;
        rectangle(xs, ys, out, w);
    };
    if tasks.len() <= 1 || baseline >= HARD {
        for (xs, ys, out) in tasks {
            apply(xs, ys, out, w, &mut cost);
        }
        return cost;
    }
    let mut rows = BTreeMap::<u64, u64>::new();
    let mut columns = BTreeMap::<u64, u64>::new();
    let mut widths = Vec::new();
    for (i, (xs, ys, _)) in tasks.iter().enumerate() {
        widths.push(ys.len() as u64);
        for &x in *xs {
            *rows.entry(x).or_default() |= 1u64 << i;
        }
        for &y in *ys {
            *columns.entry(y).or_default() |= 1u64 << i;
        }
    }
    w.sorted += baseline - tasks.len() as u64;
    w.buffered += (rows.len() + columns.len() + widths.len()) as u64;
    let mut histogram = BTreeMap::<u64, u64>::new();
    let mut signatures = BTreeMap::<u64, Vec<u64>>::new();
    for (&x, &mask) in &rows {
        signatures.entry(mask).or_default().push(x);
    }
    for &mask in columns.values() {
        *histogram.entry(mask).or_default() += 1;
    }
    w.sorted += (rows.len() + columns.len()) as u64;
    w.buffered += (rows.len() + signatures.len() + histogram.len()) as u64;
    let classes: Vec<_> = signatures
        .into_iter()
        .map(|(mask, labels)| {
            let width = histogram
                .iter()
                .filter(|&(targets, _)| mask & targets != 0)
                .map(|(_, n)| *n)
                .sum();
            Class {
                mask,
                labels,
                width,
            }
        })
        .collect();
    let (best, selected) = if choose {
        optimum(&classes, &widths, &mut cost)
    } else {
        (
            classes.iter().map(Class::shared).sum(),
            vec![true; classes.len()],
        )
    };
    w.buffered += cost.vertices + 2 * cost.arcs + classes.len() as u64;
    if choose && best == baseline {
        for (xs, ys, out) in tasks {
            apply(xs, ys, out, w, &mut cost);
        }
        return cost;
    }
    let mut residual = BTreeSet::new();
    for (class, share) in classes.into_iter().zip(selected) {
        let mask = class.mask;
        if !share {
            residual.insert(mask);
            continue;
        }
        let targets: Vec<_> = columns
            .iter()
            .filter_map(|(&y, &m)| (m & mask != 0).then_some(y))
            .collect();
        let mut counts = vec![0u64; targets.len()];
        w.buffered += 2 * targets.len() as u64;
        cost.shared += 1;
        apply(&class.labels, &targets, &mut counts, w, &mut cost);
        for (y, n) in targets.into_iter().zip(counts) {
            if n == 0 {
                continue;
            }
            for i in indices(columns[&y] & mask) {
                let (_, ys, out) = &mut tasks[i];
                let j = ys.binary_search(&y).expect("owner has endpoint");
                out[j] += n;
                cost.routes += 1;
            }
        }
    }
    if !residual.is_empty() {
        let mut rest = vec![Vec::new(); tasks.len()];
        w.buffered += (residual.len() + rest.len()) as u64;
        for (x, mask) in rows {
            if residual.contains(&mask) {
                for i in indices(mask) {
                    rest[i].push(x);
                    w.buffered += 1;
                }
            }
        }
        for (xs, (_, ys, out)) in rest.into_iter().zip(tasks) {
            if !xs.is_empty() {
                apply(&xs, ys, out, w, &mut cost);
            }
        }
    }
    assert_eq!(best, cost.calls + cost.rows + cost.columns);
    cost
}

#[test]
fn cut_matches_all_assignments_of_every_three_request_family() {
    let widths = [1, 4, 7];
    for present in 1..128 {
        let classes: Vec<_> = (1u64..8)
            .filter(|&m| present & (1 << (m - 1)) != 0)
            .map(|mask| Class {
                mask,
                labels: vec![0; 1 + (mask % 5) as usize],
                width: indices(mask).map(|i| widths[i]).max().unwrap(),
            })
            .collect();
        let (price, _) = optimum(&classes, &widths, &mut Cost::default());
        let expected = (0..1usize << classes.len())
            .map(|bits| {
                let mut closed = 0u64;
                let mut total = 0;
                for (i, g) in classes.iter().enumerate() {
                    if bits & (1 << i) != 0 {
                        total += g.shared();
                    } else {
                        closed |= g.mask;
                        total += g.separate();
                    }
                }
                total + indices(closed).map(|i| widths[i] + 1).sum::<u64>()
            })
            .min()
            .unwrap();
        assert_eq!(price, expected);
    }
}

#[test]
fn preserves_offsets_and_accumulated_counts_in_arbitrary_lanes() {
    fn apply(xs: &[u64], ys: &[u64], out: &mut [u64], _: &mut Work) {
        assert!(xs.windows(2).all(|w| w[0] < w[1]));
        assert!(ys.windows(2).all(|w| w[0] < w[1]));
        assert_eq!(ys.len(), out.len());
        for (&y, n) in ys.iter().zip(out) {
            *n += xs.iter().filter(|&&x| (x ^ y) % 13 < 5).count() as u64;
        }
    }
    let mut seed = 97u64;
    let mut axis = || {
        (0..37u64)
            .chain([u64::MAX])
            .filter(|&x| {
                seed = seed.wrapping_mul(0x9e3779b97f4a7c15).rotate_left(37);
                seed % 5 < 2 || x == u64::MAX
            })
            .collect::<Vec<_>>()
    };
    for lanes in 1..=64 {
        let mut records: Vec<_> = (0..lanes)
            .map(|i| {
                let (xs, ys) = (axis(), axis());
                let prior: Vec<_> = (0..ys.len()).map(|j| (i + j) as u64).collect();
                let mut expected = prior.clone();
                apply(&xs, &ys, &mut expected, &mut Work::default());
                (xs, ys, prior, expected)
            })
            .collect();
        let mut limit = u64::MAX;
        for choose in [false, true] {
            let mut tasks: Vec<Window<'_>> = records
                .iter_mut()
                .map(|(xs, ys, out, _)| (xs.as_slice(), ys.as_slice(), out.as_mut_slice()))
                .collect();
            let cost = project(&mut tasks, choose, &mut Work::default(), apply);
            let value = cost.calls + cost.rows + cost.columns;
            if choose {
                assert!(value <= limit.min(cost.baseline));
            }
            limit = value;
            for (i, (_, _, out, expected)) in records.iter_mut().enumerate() {
                assert_eq!(out, expected);
                for (j, n) in out.iter_mut().enumerate() {
                    *n = (i + j) as u64;
                }
            }
        }
    }
}
