//! Share each label probe across its owners. If a whole field
//! is cheaper than a lower bound on those probes, scan it instead.
//! Only savings already certified on these axes can pay for a
//! switch from the original matrix probes to one joint traversal.
use super::{Axis, Matrix, Owners, Projection, Rectangle, Work};

#[derive(Default)]
struct Selection {
    active: u64,
    matches: Vec<(u32, u64, u64)>,
}

impl Selection {
    fn select(&mut self, rank: usize, id: u64, mask: u64, w: &mut Work) {
        self.active |= mask;
        self.matches.push((rank as u32, id, mask));
        w.buffered += 1;
    }

    fn labels(&self, request: u64, w: &mut Work) -> Vec<u32> {
        let ranks: Vec<_> = self
            .matches
            .iter()
            .filter_map(|&(i, _, m)| (m & request != 0).then_some(i))
            .collect();
        w.buffered += ranks.len() as u64;
        ranks
    }

    fn lookup(
        axis: &Axis,
        owners: &[(u64, u64)],
        active: u64,
        bounds: [u64; 2],
        source: bool,
        w: &mut Work,
        cost: &mut Projection,
    ) -> Self {
        let lo = owners.partition_point(|&(v, _)| v < bounds[0]);
        let hi = owners.partition_point(|&(v, _)| v <= bounds[1]);
        let slice = &owners[lo..hi];
        let labels = || {
            slice.iter().filter_map(|&(id, mask)| {
                let selected = mask & active;
                (selected != 0).then_some((id, selected))
            })
        };
        let mut minimum = 0;
        for (id, mask) in labels() {
            let copies = u64::from(mask.count_ones());
            cost.merged += copies - 1;
            minimum += axis.header().probe_floor(id, source) * copies;
        }
        let mut selected = Self::default();
        if minimum == 0 {
            return selected;
        }
        if axis.header().sweep_bytes() <= minimum {
            cost.swept_axes += 1;
            cost.axis_floor += minimum;
            let mut requested = labels().peekable();
            for (rank, id) in axis.sweep(w).enumerate() {
                while requested.peek().is_some_and(|&(key, _)| key < id) {
                    requested.next();
                }
                let Some(&(key, mask)) = requested.peek() else {
                    break;
                };
                if key == id {
                    selected.select(rank, id, mask, w);
                }
            }
        } else {
            let mut direct = 0;
            for (id, mask) in labels() {
                let before = w.read_bytes;
                if let Some(rank) = axis.rank(id, w) {
                    selected.select(rank, id, mask, w);
                }
                direct += (w.read_bytes - before) * u64::from(mask.count_ones());
            }
            assert!(direct >= minimum);
            cost.axis_floor += direct;
        }
        selected
    }
}

impl Owners {
    /// All active requests use the same clipped object interval.
    /// Each source interval is tightened to the actual part bounds
    /// by the baseline's mandatory first and last label reads.
    pub(crate) fn bounded(
        &self,
        view: &Rectangle<'_>,
        active: u64,
        objects: [u64; 2],
        sweep_cap: Option<u64>,
        w: &mut Work,
        mut emit: impl FnMut(u64, u64, u64),
    ) -> Projection {
        let mut cost = Projection::default();
        if active == 0 {
            return cost;
        }
        for part in view.0 {
            let before = w.read_bytes;
            let prior = cost.axis_floor;
            let [x, y] = part.axes.both();
            w.read_bytes += 4;
            let bounds = [x.id(0, w), x.id(x.len() - 1, w)];
            cost.axis_floor += (w.read_bytes - before) * u64::from(active.count_ones());
            let rows = Selection::lookup(x, &self.rows, active, bounds, true, w, &mut cost);
            let cols = if rows.active != 0 {
                Selection::lookup(y, &self.columns, rows.active, objects, false, w, &mut cost)
            } else {
                Selection::default()
            };
            let axis_bytes = w.read_bytes - before;
            cost.axis_charge += axis_bytes;
            let allowance = (cost.axis_floor - prior)
                .checked_sub(axis_bytes)
                .expect("axis overrun");
            if cols.active == 0 {
                continue;
            }
            if let (Some(cap), Matrix::Bands(bands)) = (sweep_cap, &part.grid) {
                if allowance >= cap {
                    let mut source = vec![0; x.len()];
                    let mut targets = vec![0; y.len()];
                    let mut labels = vec![0; y.len()];
                    w.buffered += (source.len() + targets.len() + labels.len()) as u64;
                    for &(i, _, mask) in &rows.matches {
                        source[i as usize] = mask;
                    }
                    for &(i, id, mask) in &cols.matches {
                        targets[i as usize] = mask;
                        labels[i as usize] = id;
                    }
                    let start = w.read_bytes;
                    w.read_bytes += 1;
                    let (terminals, planes, budget) =
                        bands.owned(&source, &targets, true, w, |j, mask, n| {
                            emit(labels[j], mask, n)
                        });
                    let charge = w.read_bytes - start;
                    assert!(charge <= cap);
                    cost.calls += 1;
                    cost.rows += rows.matches.len() as u64;
                    cost.columns += cols.matches.len() as u64;
                    cost.terminals += terminals;
                    cost.planes += planes;
                    cost.budget += budget;
                    cost.leaf_charge += charge;
                    cost.replacements += 1;
                    continue;
                }
            }
            let mut pending = cols.active;
            while pending != 0 {
                let owner = pending.isolate_lowest_one();
                pending ^= owner;
                let xs = rows.labels(owner, w);
                let ys = cols.labels(owner, w);
                debug_assert!(!xs.is_empty() && !ys.is_empty());
                cost.calls += 1;
                cost.rows += xs.len() as u64;
                cost.columns += ys.len() as u64;
                part.count_columns(&xs, &ys, w, |j, n| {
                    let idx = cols.matches.binary_search_by_key(&ys[j], |e| e.0).unwrap();
                    emit(cols.matches[idx].1, owner, n);
                });
            }
        }
        cost
    }
}

#[test]
fn missing_keys_duplicate_requests_and_unsorted_slot_outputs_preserve_cost() {
    use crate::{
        adaptive::{Policy, Relation, Strategy},
        contract::Index,
    };
    use std::collections::BTreeMap;
    let labels: Vec<_> = (0..65u64).map(|i| i * i * 17).chain([u64::MAX]).collect();
    let mut rows = Vec::new();
    for &s in &labels {
        for &o in &labels {
            if (s ^ o) % 13 <= 3 {
                rows.push([s, 1, o]);
            }
        }
    }
    let mut requests = Vec::new();
    for i in 0..64 {
        let mut xs: Vec<_> = labels
            .iter()
            .copied()
            .filter(|x| x % 7 == i % 7)
            .chain([1, 27, 43])
            .collect();
        let mut ys: Vec<_> = labels
            .iter()
            .copied()
            .filter(|y| y % 11 > i % 3)
            .chain([3, 72, 126])
            .collect();
        xs.sort_unstable();
        ys.sort_unstable();
        requests.push((xs, ys));
    }
    for strategy in [Strategy::Auto, Strategy::Balanced, Strategy::Anchors] {
        let policy = Policy {
            strategy,
            ..Policy::default()
        };
        let relation = Relation::with_policy(&rows, policy, |_, _, _| 1);
        let mut image = Vec::new();
        relation.write(&mut image).unwrap();
        let rect = relation.rectangle(1, &mut Work::default()).unwrap();
        for size in [1, 2, 16, 64] {
            let mut reference = BTreeMap::new();
            let mut direct = Work::default();
            for (i, (xs, ys)) in requests[..size].iter().enumerate() {
                let mut results = vec![0; ys.len()];
                rect.add(xs, ys, &mut results, &mut direct);
                for (&y, n) in ys.iter().zip(results) {
                    if n > 0 {
                        reference.insert((i, y), n);
                    }
                }
            }
            let owners = Owners::new(
                requests[..size]
                    .iter()
                    .enumerate()
                    .map(|(i, (xs, ys))| (i, xs.as_slice(), ys.as_slice())),
                &mut Work::default(),
            );
            for limit in [None, Some(image.len() as u64)] {
                let mut w = Work::default();
                let mut observed = BTreeMap::<(usize, u64), u64>::new();
                let stats = owners.bounded(
                    &rect,
                    u64::MAX >> (64 - size),
                    [0, u64::MAX],
                    limit,
                    &mut w,
                    |y, mut mask, n| {
                        while mask != 0 {
                            let i = mask.trailing_zeros() as usize;
                            *observed.entry((i, y)).or_default() += n;
                            mask &= mask - 1;
                        }
                    },
                );
                assert_eq!(reference, observed);
                let saving = stats.axis_floor - stats.axis_charge - stats.leaf_charge;
                assert!(w.read_bytes + saving <= direct.read_bytes);
            }
        }
    }
}
