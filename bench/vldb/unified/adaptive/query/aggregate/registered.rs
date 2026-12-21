//! Register once per predicate. In each part a local row or column
//! has a mask of selecting requests. Mask intersection prevents
//! cross-query pairs without enumerating request-sized rectangles.
mod bounded;
use super::{Matrix, Rectangle};
use crate::{adaptive::Axis, contract::Work};
use std::collections::BTreeMap;

pub(crate) struct Owners {
    rows: Vec<(u64, u64)>,
    columns: Vec<(u64, u64)>,
}

fn intern(ids: &mut Vec<(u64, u64)>, w: &mut Work) {
    w.sorted += ids.len() as u64;
    w.buffered += ids.len() as u64;
    ids.sort_unstable_by_key(|e| e.0);
    ids.dedup_by(|next, prior| {
        if next.0 == prior.0 {
            prior.1 |= next.1;
            true
        } else {
            false
        }
    });
}

struct Local {
    union: u64,
    masks: Vec<u64>,
    ids: Vec<u64>,
    hits: u64,
}

impl Local {
    fn lookup(axis: &Axis, owners: &[(u64, u64)], labels: bool, sweep: bool, w: &mut Work) -> Self {
        let n = axis.len();
        let mut result = Self {
            union: 0,
            masks: vec![0; n],
            ids: vec![0; n * usize::from(labels)],
            hits: 0,
        };
        w.buffered += (result.masks.len() + result.ids.len()) as u64;
        let mut add = |rank: usize, id: u64, mask: u64| {
            result.union |= mask;
            result.masks[rank] = mask;
            if labels {
                result.ids[rank] = id;
            }
            result.hits += 1;
        };
        if sweep {
            let mut next = 0;
            for (rank, id) in axis.sweep(w).enumerate() {
                next += owners[next..].partition_point(|&(k, _)| k < id);
                let Some(&(k, mask)) = owners.get(next) else {
                    break;
                };
                if id == k {
                    add(rank, id, mask);
                }
            }
            return result;
        }
        w.read_bytes += 4;
        let low = axis.id(0, w);
        let high = axis.id(n - 1, w);
        let first = owners.partition_point(|&(k, _)| k < low);
        let last = owners.partition_point(|&(k, _)| k <= high);
        let slice = &owners[first..last];
        if high - low == n as u64 - 1 {
            for &(id, mask) in slice {
                add((id - low) as usize, id, mask);
            }
        } else if slice.len() <= n / (1 + n.ilog2() as usize) {
            for &(id, mask) in slice {
                if let Some(rank) = axis.rank(id, w) {
                    add(rank, id, mask);
                }
            }
        } else {
            let mut next = 0;
            for rank in 0..n {
                let id = axis.id(rank, w);
                next += slice[next..].partition_point(|&(k, _)| k < id);
                let Some(&(k, mask)) = slice.get(next) else {
                    break;
                };
                if k == id {
                    add(rank, id, mask);
                }
            }
        }
        result
    }
}

#[derive(Default)]
pub(crate) struct Projection {
    pub(crate) calls: u64,
    pub(crate) rows: u64,
    pub(crate) columns: u64,
    pub(crate) terminals: u64,
    pub(crate) planes: u64,
    pub(crate) budget: u64,
    pub(crate) merged: u64,
    pub(crate) axis_floor: u64,
    pub(crate) axis_charge: u64,
    pub(crate) leaf_charge: u64,
    pub(crate) replacements: u64,
    pub(crate) swept_axes: u64,
}

impl Rectangle<'_> {
    pub(crate) fn can_sweep(&self) -> bool {
        self.0.len() == 1 && matches!(self.0[0].grid, Matrix::Bands(_))
    }
}

impl Owners {
    pub(crate) fn new<'a>(
        requests: impl Iterator<Item = (usize, &'a [u64], &'a [u64])>,
        w: &mut Work,
    ) -> Self {
        let mut rows = Vec::new();
        let mut columns = Vec::new();
        for (i, xs, ys) in requests {
            assert!(i < 64);
            if !xs.is_empty() && !ys.is_empty() {
                rows.extend(xs.iter().map(|&x| (x, 1u64 << i)));
                columns.extend(ys.iter().map(|&y| (y, 1u64 << i)));
            }
        }
        intern(&mut rows, w);
        intern(&mut columns, w);
        Self { rows, columns }
    }

    pub(crate) fn project(
        &self,
        view: &Rectangle<'_>,
        fused: bool,
        sweep: bool,
        w: &mut Work,
        mut emit: impl FnMut(u64, u64, u64),
    ) -> Projection {
        let mut stats = Projection::default();
        for part in view.0 {
            w.read_bytes += u64::from(sweep);
            let xs = Local::lookup(&part.axes[0], &self.rows, false, sweep, w);
            if xs.union == 0 {
                continue;
            }
            let ys = Local::lookup(&part.axes[1], &self.columns, true, sweep, w);
            if xs.union & ys.union == 0 {
                continue;
            }
            if let (true, Matrix::Bands(bands)) = (fused, &part.grid) {
                stats.calls += 1;
                stats.rows += xs.hits;
                stats.columns += ys.hits;
                let (terminals, planes, budget) =
                    bands.owned(&xs.masks, &ys.masks, sweep, w, |target, owners, n| {
                        emit(ys.ids[target], owners, n)
                    });
                stats.terminals += terminals;
                stats.planes += planes;
                stats.budget += budget;
                continue;
            }
            let mut grouped = BTreeMap::<u64, Vec<u32>>::new();
            for (i, mask) in xs.masks.into_iter().enumerate() {
                let active = mask & ys.union;
                if active != 0 {
                    grouped.entry(active).or_default().push(i as u32);
                    w.buffered += 1;
                    w.sorted += 1;
                }
            }
            w.buffered += grouped.len() as u64;
            for (mask, rows) in grouped {
                let targets: Vec<_> = ys
                    .masks
                    .iter()
                    .enumerate()
                    .filter_map(|(j, &m)| (mask & m != 0).then_some(j as u32))
                    .collect();
                w.buffered += targets.len() as u64;
                stats.calls += 1;
                stats.rows += rows.len() as u64;
                stats.columns += targets.len() as u64;
                part.count_columns(&rows, &targets, w, |i, n| {
                    let j = targets[i] as usize;
                    emit(ys.ids[j], mask & ys.masks[j], n);
                });
            }
        }
        stats
    }
}
#[test]
fn masks_cover_zero_widths_unaligned_bands_and_multiword_targets() {
    use crate::adaptive::{Policy, Relation, Strategy};
    use crate::contract::Index;
    let ids: Vec<_> = (0..256u64).map(|i| i * i).chain([u64::MAX]).collect();
    let mut rows = vec![];
    for (i, &x) in ids.iter().enumerate() {
        for (j, &y) in ids.iter().enumerate() {
            if j == 0 || j == 1 || j == 256 || (i + 29 * j) % 73 == 2 {
                rows.push([x, 17, y]);
            }
        }
    }
    let mut truth = BTreeMap::<(usize, u64), u64>::new();
    let requests: Vec<_> = (0..64usize)
        .map(|i| {
            let xs: Vec<_> = ids
                .iter()
                .enumerate()
                .filter_map(|(j, &x)| (i == 0 || (j * 3 + i) % (i + 2) < 5).then_some(x))
                .chain([u64::MAX - 1])
                .collect();
            let ys: Vec<_> = ids
                .iter()
                .enumerate()
                .filter_map(|(j, &y)| (i == 0 || (j * 7 + i) % (i + 3) < 8).then_some(y))
                .collect();
            for &[x, _, y] in &rows {
                if xs.contains(&x) && ys.contains(&y) {
                    *truth.entry((i, y)).or_default() += 1;
                }
            }
            (i, xs, ys)
        })
        .collect();
    let mut w = Work::default();
    let registry = Owners::new(
        requests
            .iter()
            .map(|(i, x, y)| (*i, x.as_slice(), y.as_slice())),
        &mut w,
    );
    let all = Owners::new([(63, ids.as_slice(), ids.as_slice())].into_iter(), &mut w);
    for bits in (0..=10).map(Some).chain([None]) {
        let policy = Policy {
            strategy: if bits.is_some() {
                Strategy::Anchors
            } else {
                Strategy::Auto
            },
            band_bits: bits,
            ..Policy::default()
        };
        let index = Relation::with_policy(&rows, policy, |_, _, _| 1);
        let mut image = Vec::new();
        index.write(&mut image).unwrap();
        let loaded = Relation::open(&image).unwrap();
        let rect = loaded.rectangle(17, &mut w).unwrap();
        assert_eq!(rect.can_sweep(), bits.is_some());
        for (fused, sweep) in [(true, true), (true, false), (false, false)] {
            let before = w.read_bytes;
            let mut observed = BTreeMap::<(usize, u64), u64>::new();
            let stats = registry.project(&rect, fused, sweep, &mut w, |y, mut lanes, n| {
                assert!(lanes != 0 && n > 0);
                while lanes != 0 {
                    let i = lanes.trailing_zeros() as usize;
                    *observed.entry((i, y)).or_default() += n;
                    lanes &= lanes - 1;
                }
            });
            if sweep && bits.is_some() {
                assert!(w.read_bytes - before <= image.len() as u64);
            }
            assert_eq!(observed, truth, "bits={bits:?} fused={fused}");
            let terminals = if fused && bits.is_some() {
                rows.len().div_ceil(64)
            } else {
                0
            };
            assert_eq!(stats.terminals, terminals as u64);
            assert_eq!(stats.budget, stats.terminals * u64::from(bits.unwrap_or(0)));
            assert!(stats.planes <= stats.budget);
        }
        let mut total = 0;
        let result = all.project(&rect, true, rect.can_sweep(), &mut w, |_, m, n| {
            assert_eq!(m, 1 << 63);
            total += n;
        });
        assert_eq!(total, rows.len() as u64);
        assert_eq!(result.planes, 0);
    }
    assert_eq!(w.decoded, 0);
}
