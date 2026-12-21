//! Joint covers for a batch of (s,p,q,r) endpoint-count requests.
//! Every extracted (s,p) star is also a complete middle row for
//! any request whose q=p and whose witnesses include s.
mod signatures;

use super::{
    deferred::{Anchors, Join, Middle, Pending},
    Archive, Entry, Relation, Traffic,
};
use crate::{
    adaptive::Owners,
    contract::{Index, Work},
};
use std::{
    borrow::Cow,
    collections::BTreeMap,
    io::{self, Read, Seek},
    ops::Range,
};

#[derive(Clone, Copy)]
pub(crate) enum Sharing {
    Pages,
    Stars,
    Classes,
    Cut,
    Ranks,
    Planes,
    Sweep,
    Proof,
    Admit,
    Coalesce,
    Hybrid,
}

impl Sharing {
    fn reuse(self) -> bool {
        !matches!(self, Self::Pages)
    }
}

#[derive(Default)]
pub(crate) struct Batch {
    pub(crate) join: Join,
    pub(crate) unique_stars: usize,
    pub(crate) known_rows: u64,
    pub(crate) cross_hits: u64,
    pub(crate) row_labels: u64,
    pub(crate) column_labels: u64,
    pub(crate) baseline: u64,
    pub(crate) shared_classes: u64,
    pub(crate) route_writes: u64,
    pub(crate) vertices: u64,
    pub(crate) arcs: u64,
    pub(crate) terminals: u64,
    pub(crate) planes: u64,
    pub(crate) budget: u64,
    pub(crate) considered: u64,
    pub(crate) qualified: u64,
    pub(crate) floor: u64,
    pub(crate) cap: u64,
    pub(crate) measured: u64,
    pub(crate) merged: u64,
    pub(crate) axis_floor: u64,
    pub(crate) axis_charge: u64,
    pub(crate) leaf_charge: u64,
    pub(crate) replacements: u64,
    pub(crate) swept_axes: u64,
}

impl Batch {
    fn charge(&mut self, cost: signatures::Cost) {
        let signatures::Cost {
            baseline,
            calls,
            rows,
            columns,
            shared,
            routes,
            vertices,
            arcs,
        } = cost;
        self.join.projected += calls;
        self.row_labels += rows;
        self.column_labels += columns;
        self.baseline += baseline;
        self.shared_classes += shared;
        self.route_writes += routes;
        self.vertices += vertices;
        self.arcs += arcs;
    }
}

struct Registry {
    rows: BTreeMap<[u64; 2], Vec<u64>>,
    owners: BTreeMap<u64, u64>,
    sharing: Sharing,
}

impl Registry {
    fn new(queries: &[[u64; 4]], sharing: Sharing) -> io::Result<Self> {
        if queries.len() > 64 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "batch exceeds 64 requests",
            ));
        }
        let mut rows = BTreeMap::new();
        let mut owners = BTreeMap::new();
        for (i, &[s, p, q, r]) in queries.iter().enumerate() {
            rows.entry([s, p]).or_default();
            rows.entry([s, r]).or_default();
            *owners.entry(q).or_default() |= 1u64 << i;
        }
        Ok(Self {
            rows,
            owners,
            sharing,
        })
    }

    fn group(&mut self, queries: &[[u64; 4]], join: Join, w: &mut Work) -> Group<'_> {
        w.buffered += (self.rows.len() + self.owners.len()) as u64;
        for row in self.rows.values_mut() {
            row.sort_unstable();
            w.sorted += row.len() as u64;
            debug_assert!(row.windows(2).all(|w| w[0] < w[1]));
        }
        let mut stats = Batch {
            join,
            unique_stars: self.rows.len(),
            ..Batch::default()
        };
        let requests: Vec<_> = queries
            .iter()
            .map(|&spec| self.prepare(spec, &mut stats, w))
            .collect();
        w.buffered += queries.len() as u64;
        Group {
            requests,
            registered: BTreeMap::new(),
            owners: &self.owners,
            sharing: self.sharing,
            stats,
        }
    }

    fn prepare<'a>(
        &'a self,
        [s, p, q, r]: [u64; 4],
        stats: &mut Batch,
        w: &mut Work,
    ) -> Request<'a> {
        let xs = &self.rows[&[s, p]];
        let ys = &self.rows[&[s, r]];
        let mut counts = vec![0u64; ys.len()];
        w.buffered += ys.len() as u64;
        let mut rest = None;
        if self.sharing.reuse() && !ys.is_empty() {
            for (index, &x) in xs.iter().enumerate() {
                if let Some(row) = self.rows.get(&[x, q]) {
                    rest.get_or_insert_with(|| xs[..index].to_vec());
                    let hits = intersect(row, ys, &mut counts);
                    stats.known_rows += 1;
                    if x == s {
                        stats.join.self_hits += hits;
                    } else {
                        stats.cross_hits += hits;
                    }
                } else if let Some(left) = &mut rest {
                    left.push(x);
                }
            }
        }
        let xs = if let Some(left) = rest {
            w.buffered += left.len() as u64;
            Cow::Owned(left)
        } else {
            Cow::Borrowed(xs.as_slice())
        };
        Request { xs, ys, counts }
    }
}

fn intersect(row: &[u64], ys: &[u64], counts: &mut [u64]) -> u64 {
    let mut at = 0;
    let mut hits = 0;
    for (&y, n) in ys.iter().zip(counts) {
        while at < row.len() && row[at] < y {
            at += 1;
        }
        if row.get(at) == Some(&y) {
            *n += 1;
            hits += 1;
        }
    }
    hits
}

impl Anchors for Registry {
    fn anchor(&self, e: Entry) -> bool {
        self.rows
            .range([e.low[0], 0]..=[e.high[0], u64::MAX])
            .any(|(&[_, p], _)| e.contains(1, p))
    }

    fn possible(&self, e: Entry) -> bool {
        self.owners.range(e.low[1]..=e.high[1]).any(|(&q, _)| {
            !self.sharing.reuse()
                || e.low[0] != e.high[0]
                || !self.rows.contains_key(&[e.low[0], q])
        })
    }

    fn extract(&mut self, e: Entry, leaf: &Relation, w: &mut Work) -> bool {
        for (&[s, p], out) in self.rows.range_mut([e.low[0], 0]..=[e.high[0], u64::MAX]) {
            if e.contains(1, p) {
                let before = out.len();
                leaf.visit([0, 1, 2], &[s, p], 0, None, w, &mut |row| {
                    out.push(row[2]);
                    true
                });
                w.buffered += (out.len() - before) as u64;
            }
        }
        self.possible(e)
    }
}

struct Request<'a> {
    xs: Cow<'a, [u64]>,
    ys: &'a [u64],
    counts: Vec<u64>,
}

fn indices(mut mask: u64) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if mask == 0 {
            return None;
        }
        let i = mask.trailing_zeros();
        mask &= mask - 1;
        Some(i as usize)
    })
}

struct Group<'a> {
    requests: Vec<Request<'a>>,
    registered: BTreeMap<u64, Owners>,
    owners: &'a BTreeMap<u64, u64>,
    sharing: Sharing,
    stats: Batch,
}

fn clip(e: Entry, keys: &[u64], axis: usize) -> Range<usize> {
    keys.partition_point(|v| *v < e.low[axis])..keys.partition_point(|v| *v <= e.high[axis])
}

impl Group<'_> {
    fn visible(&mut self, e: Entry, mask: u64) -> u64 {
        let mut active = 0;
        for i in indices(mask) {
            let r = &self.requests[i];
            let rows = clip(e, &r.xs, 0);
            let cols = clip(e, r.ys, 2);
            self.stats.join.axis_checks += 4;
            if !rows.is_empty() && !cols.is_empty() {
                active |= 1u64 << i;
            }
        }
        active
    }

    /// A pure strip exposes the exact bounds of both axes. Each
    /// clipped source needs a rank probe, even if its ID is absent.
    /// A source at either bound also forces all target rank probes.
    fn qualify(&mut self, e: Entry, mask: u64) -> Option<u64> {
        let mut floor = 0u64;
        self.stats.considered += 1;
        for i in indices(mask) {
            let r = &self.requests[i];
            let rows = &r.xs[clip(e, &r.xs, 0)];
            let cols = clip(e, r.ys, 2);
            self.stats.join.axis_checks += 4;
            if rows.is_empty() || cols.is_empty() {
                continue;
            }
            let hit = rows[0] == e.low[0] || rows[rows.len() - 1] == e.high[0];
            let terms = 1 + rows.len() + usize::from(hit) * cols.len();
            floor = floor.saturating_add(22u64.saturating_mul(terms as u64));
        }
        if floor < e.bytes {
            return None;
        }
        self.stats.qualified += 1;
        self.stats.floor += floor;
        self.stats.cap += e.bytes;
        Some(floor)
    }
}

impl Middle for Group<'_> {
    fn accept(&mut self, e: Entry) -> bool {
        self.owners.range(e.low[1]..=e.high[1]).any(|(_, mask)| {
            indices(*mask).any(|i| {
                let r = &self.requests[i];
                [(0, r.xs.as_ref()), (2, r.ys)]
                    .into_iter()
                    .all(|(axis, keys)| {
                        self.stats.join.axis_checks += 1;
                        let j = keys.partition_point(|&x| x < e.low[axis]);
                        keys.get(j).is_some_and(|&x| x <= e.high[axis])
                    })
            })
        })
    }

    fn project(&mut self, e: Entry, leaf: &Relation, w: &mut Work) {
        for (&q, &mask) in self.owners.range(e.low[1]..=e.high[1]) {
            let Some(rectangle) = leaf.rectangle(q, w) else {
                continue;
            };
            let bounded = matches!(self.sharing, Sharing::Coalesce | Sharing::Hybrid);
            let floor = if (bounded || matches!(self.sharing, Sharing::Admit | Sharing::Proof))
                && e.low[1] == e.high[1]
                && rectangle.can_sweep()
            {
                self.qualify(e, mask)
            } else {
                None
            };
            let sweep = (matches!(self.sharing, Sharing::Sweep) && rectangle.can_sweep())
                || ((bounded || matches!(self.sharing, Sharing::Admit)) && floor.is_some());
            let before = w.read_bytes;
            if sweep || bounded || matches!(self.sharing, Sharing::Ranks | Sharing::Planes) {
                let active = if bounded && !sweep {
                    self.visible(e, mask)
                } else {
                    mask
                };
                if active == 0 {
                    continue;
                }
                let lanes = self.registered.entry(q).or_insert_with(|| {
                    let lanes = indices(mask).map(|i| {
                        let request = &self.requests[i];
                        (i, request.xs.as_ref(), request.ys)
                    });
                    w.buffered += 1;
                    Owners::new(lanes, w)
                });
                let record = |y, owners, n| {
                    for i in indices(owners) {
                        let r = &mut self.requests[i];
                        let j = r.ys.binary_search(&y).expect("registered endpoint");
                        r.counts[j] += n;
                        self.stats.route_writes += 1;
                    }
                };
                let cost = if bounded && !sweep {
                    let cap = matches!(self.sharing, Sharing::Hybrid).then_some(e.bytes);
                    lanes.bounded(&rectangle, active, [e.low[2], e.high[2]], cap, w, record)
                } else {
                    lanes.project(
                        &rectangle,
                        sweep || matches!(self.sharing, Sharing::Planes),
                        sweep,
                        w,
                        record,
                    )
                };
                self.stats.join.projected += cost.calls;
                self.stats.row_labels += cost.rows;
                self.stats.column_labels += cost.columns;
                self.stats.terminals += cost.terminals;
                self.stats.planes += cost.planes;
                self.stats.budget += cost.budget;
                self.stats.merged += cost.merged;
                self.stats.axis_floor += cost.axis_floor;
                self.stats.axis_charge += cost.axis_charge;
                self.stats.leaf_charge += cost.leaf_charge;
                self.stats.replacements += cost.replacements;
                self.stats.swept_axes += cost.swept_axes;
                if sweep {
                    let used = w.read_bytes - before;
                    assert!(used <= e.bytes);
                    if floor.is_some() {
                        self.stats.measured += used;
                    }
                }
                continue;
            }
            if matches!(self.sharing, Sharing::Classes | Sharing::Cut) {
                self.stats.join.axis_checks += 4 * u64::from(mask.count_ones());
                let mut tasks: Vec<signatures::Window<'_>> = self
                    .requests
                    .iter_mut()
                    .enumerate()
                    .filter_map(|(i, r)| {
                        if mask & (1u64 << i) == 0 {
                            return None;
                        }
                        let rows = clip(e, &r.xs, 0);
                        let cols = clip(e, r.ys, 2);
                        if rows.is_empty() || cols.is_empty() {
                            return None;
                        }
                        Some((&r.xs[rows], &r.ys[cols.clone()], &mut r.counts[cols]))
                    })
                    .collect();
                w.buffered += tasks.len() as u64;
                let cost = signatures::project(
                    &mut tasks,
                    matches!(self.sharing, Sharing::Cut),
                    w,
                    |xs, ys, out, w| rectangle.add(xs, ys, out, w),
                );
                self.stats.charge(cost);
                continue;
            }
            for i in indices(mask) {
                let r = &mut self.requests[i];
                let rows = clip(e, &r.xs, 0);
                let cols = clip(e, r.ys, 2);
                self.stats.join.axis_checks += 4;
                if rows.is_empty() || cols.is_empty() {
                    continue;
                }
                self.stats.join.projected += 1;
                self.stats.baseline += (1 + rows.len() + cols.len()) as u64;
                self.stats.row_labels += rows.len() as u64;
                self.stats.column_labels += cols.len() as u64;
                rectangle.add(&r.xs[rows], &r.ys[cols.clone()], &mut r.counts[cols], w);
            }
            if let Some(minimum) = floor {
                let used = w.read_bytes - before;
                assert!(used >= minimum);
                self.stats.measured += used;
            }
        }
    }
}

/// Results are ordered by request position, then ascending endpoint.
/// Repeated requests retain distinct positions. Emission can stop early.
pub(crate) fn batch<R: Read + Seek>(
    archive: &mut Archive<R>,
    queries: &[[u64; 4]],
    sharing: Sharing,
    t: &mut Traffic,
    emit: &mut dyn FnMut(usize, u64, u64) -> bool,
) -> io::Result<Batch> {
    let mut registry = Registry::new(queries, sharing)?;
    if archive.root.rows == 0 || queries.is_empty() {
        return Ok(Batch::default());
    }
    let (pending, join) = Pending::gather(archive, &mut registry, t)?;
    let mut group = registry.group(queries, join, &mut t.local);
    group.stats.join.reused = pending.evaluate(archive, &mut group, t)?;
    for (i, task) in group.requests.into_iter().enumerate() {
        for (&y, n) in task.ys.iter().zip(task.counts) {
            if n != 0 && !emit(i, y, n) {
                return Ok(group.stats);
            }
        }
    }
    Ok(group.stats)
}
