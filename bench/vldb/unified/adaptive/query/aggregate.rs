//! Fixed-subject triangle counts. Local witnesses share the anchor
//! fold. The other source bands receive matching endpoint segments
//! through the inverse directory, with one pending mask per band.
mod natural;
mod registered;
pub(crate) use registered::Owners;

use super::super::{matrix::Matrix, packed::Axis, Relation};
use crate::contract::{Triple, Work};

/// A view of the fragments of one predicate. The caller supplies
/// strictly sorted endpoint sets and owns the accumulated result.
pub(crate) struct Rectangle<'a>(&'a [super::Part]);

fn degrees(
    axes: &[Axis; 2],
    grid: &Matrix,
    n: usize,
    side: usize,
    w: &mut Work,
    mut emit: impl FnMut(u64, u64),
) {
    let axis = &axes[side];
    let end = axes[1 - side].len();
    w.read_bytes += 8;
    for (rank, label) in axis.sweep(w).enumerate() {
        let mass = if axis.len() == n {
            1
        } else {
            grid.degree(side, rank, end, w)
        };
        emit(label, mass);
    }
}

impl Rectangle<'_> {
    /// Marginals in local ID order within each predicate fragment.
    /// A legal page body has exactly one fragment per predicate.
    pub(crate) fn degrees(&self, reverse: bool, w: &mut Work, mut emit: impl FnMut(u64, u64)) {
        let side = usize::from(reverse);
        for part in self.0 {
            degrees(part.axes.both(), &part.grid, part.count, side, w, &mut emit);
        }
    }

    pub(crate) fn add(&self, xs: &[u64], ys: &[u64], counts: &mut [u64], w: &mut Work) {
        assert_eq!(ys.len(), counts.len());
        for part in self.0 {
            let rows = part.project_sources(xs, w);
            if rows.is_empty() {
                continue;
            }
            let (targets, positions) =
                part.project_targets(ys.iter().enumerate().map(|(i, &y)| (y, i)), w);
            if !targets.is_empty() {
                part.count_columns(&rows, &targets, w, |i, n| counts[positions[i]] += n);
            }
        }
    }
}

impl Relation {
    pub(crate) fn rectangle(&self, predicate: u64, w: &mut Work) -> Option<Rectangle<'_>> {
        let parts = self.matching(predicate, None, w);
        (!parts.is_empty()).then_some(Rectangle(parts))
    }

    /// Count (x,y) satisfying (s,p,x), (x,q,y), (s,r,y). A repeated y
    /// contributes once for each qualifying x.
    pub fn aggregate(&self, s: u64, predicates: Triple, w: &mut Work) -> u128 {
        let [p, q, r] = predicates;
        let [part] = self.matching(q, None, w) else {
            return self.local_aggregate(s, predicates, w);
        };
        let Matrix::Bands(grid) = &part.grid else {
            return self.local_aggregate(s, predicates, w);
        };
        let [subjects, objects] = part.axes.both();
        let anchor = if q == r {
            let Some(row) = subjects.rank(s, w) else {
                return 0;
            };
            Some(row)
        } else {
            None
        };
        let mut local = anchor.map(|row| grid.batch(subjects, row, w));
        let mut rows = Vec::new();
        let mut roots = self.tail(([0, 1, 2], [s, p]), w);
        while let Some(x) = roots.next(w) {
            if local.as_mut().is_some_and(|b| b.include(x, w)) {
                continue;
            }
            if let Some(i) = subjects.rank(x, w) {
                rows.push(i as u32);
                w.buffered += 1;
            }
        }
        let joint = local.map_or(0, |group| group.count(w));
        if rows.is_empty() {
            return u128::from(joint);
        }
        let mut targets = Vec::new();
        if let Some(row) = anchor {
            w.read_bytes += 4;
            let mut neighbors = grid.stripe(0, row, 0..objects.len(), w);
            while let Some(j) = neighbors.next(w) {
                targets.push(j as u32);
            }
        } else {
            let mut ends = self.tail(([0, 1, 2], [s, r]), w);
            while let Some(y) = ends.next(w) {
                if let Some(j) = objects.rank(y, w) {
                    targets.push(j as u32);
                }
            }
        }
        w.read_bytes += 4;
        w.buffered += targets.len() as u64;
        u128::from(joint + grid.rectangle(&rows, &targets, subjects.len(), w))
    }

    pub(crate) fn local_aggregate(&self, s: u64, [p, q, r]: Triple, w: &mut Work) -> u128 {
        let forward = |subject, predicate| ([0, 1, 2], [subject, predicate]);
        let mut roots = self.tail(forward(s, p), w);
        let mut local = None;
        if q == r {
            match self.matching(q, None, w) {
                [] => return 0,
                [part] => {
                    if let Matrix::Bands(grid) = &part.grid {
                        let axis = &part.axes[0];
                        let Some(anchor) = axis.rank(s, w) else {
                            return 0;
                        };
                        local = Some(grid.batch(axis, anchor, w));
                    }
                }
                _ => {}
            }
        }
        let mut result = 0u128;
        while let Some(x) = roots.next(w) {
            if local.as_mut().is_some_and(|group| group.include(x, w)) {
                continue;
            }
            result += u128::from(self.match_tails(forward(x, q), forward(s, r), w, None));
        }
        result + local.map_or(0, |group| u128::from(group.count(w)))
    }
}

impl Relation {
    fn bindings(&self, s: u64, p: u64, w: &mut Work) -> Vec<u64> {
        let mut tail = self.tail(([0, 1, 2], [s, p]), w);
        let mut ids = Vec::new();
        while let Some(x) = tail.next(w) {
            ids.push(x);
        }
        w.buffered += ids.len() as u64;
        ids
    }

    /// Emit (endpoint y, number of distinct witnesses x) in ascending
    /// y order. A false callback stops emission. All query work,
    /// including any callback reads, is charged to the same counters.
    pub fn endpoint_counts(
        &self,
        s: u64,
        [p, q, r]: Triple,
        w: &mut Work,
        mut emit: impl FnMut(u64, u64, &mut Work) -> bool,
    ) {
        let Some(rectangle) = self.rectangle(q, w) else {
            return;
        };
        let xs = self.bindings(s, p, w);
        if xs.is_empty() {
            return;
        }
        let ends = (p != r).then(|| self.bindings(s, r, w));
        let ys = ends.as_deref().unwrap_or(&xs);
        if ys.is_empty() {
            return;
        }
        let mut counts = vec![0u64; ys.len()];
        w.buffered += counts.len() as u64;
        rectangle.add(&xs, ys, &mut counts, w);
        for (&y, n) in ys.iter().zip(counts) {
            if n > 0 && !emit(y, n, w) {
                break;
            }
        }
    }

    /// Weight each endpoint y once, retaining one contribution per
    /// matching x. The callback can charge reads to the same work log.
    pub fn weighted_aggregate(
        &self,
        s: u64,
        [p, q, r]: Triple,
        w: &mut Work,
        mut weight: impl FnMut(u64, &mut Work) -> u64,
    ) -> u128 {
        let parts = self.matching(q, None, w);
        if parts.is_empty() {
            return 0;
        }
        let xs = self.bindings(s, p, w);
        if xs.is_empty() {
            return 0;
        }
        let mut ends = self.tail(([0, 1, 2], [s, r]), w);
        let mut ys = Vec::new();
        while let Some(y) = ends.next(w) {
            let value = weight(y, w);
            if value != 0 {
                ys.push((y, value));
            }
        }
        w.buffered += ys.len() as u64;
        if ys.is_empty() {
            return 0;
        }
        parts.iter().map(|part| part.weighted(&xs, &ys, w)).sum()
    }
}

impl super::Part {
    fn project_sources(&self, xs: &[u64], w: &mut Work) -> Vec<u32> {
        let subjects = &self.axes[0];
        w.read_bytes += 4;
        let height = subjects.len();
        let low = subjects.id(0, w);
        let high = subjects.id(height - 1, w);
        let from = xs.partition_point(|&x| x < low);
        let to = xs.partition_point(|&x| x <= high);
        let rows: Vec<u32> = xs[from..to]
            .iter()
            .filter_map(|&x| subjects.rank(x, w).map(|i| i as u32))
            .collect();
        w.buffered += rows.len() as u64;
        rows
    }

    fn project_targets<T>(
        &self,
        ys: impl Iterator<Item = (u64, T)>,
        w: &mut Work,
    ) -> (Vec<u32>, Vec<T>) {
        let objects = &self.axes[1];
        let mut targets = Vec::new();
        let mut values = Vec::new();
        for (y, amount) in ys {
            if let Some(i) = objects.rank(y, w) {
                targets.push(i as u32);
                values.push(amount);
            }
        }
        w.buffered += targets.len() as u64;
        (targets, values)
    }

    fn weighted(&self, xs: &[u64], ys: &[(u64, u64)], w: &mut Work) -> u128 {
        let rows = self.project_sources(xs, w);
        if rows.is_empty() {
            return 0;
        }
        let (targets, weights) = self.project_targets(ys.iter().copied(), w);
        if targets.is_empty() {
            return 0;
        }
        if let Matrix::Bands(bands) = &self.grid {
            w.read_bytes += 4;
            return bands.weighted(&rows, &targets, &weights, self.axes[0].len(), w);
        }
        let mut total = 0;
        self.count_columns(&rows, &targets, w, |i, n| {
            total += u128::from(n) * u128::from(weights[i])
        });
        total
    }

    fn count_columns(
        &self,
        rows: &[u32],
        targets: &[u32],
        w: &mut Work,
        mut emit: impl FnMut(usize, u64),
    ) {
        w.read_bytes += 4;
        if let Matrix::Bands(bands) = &self.grid {
            return bands.incidences(rows, targets, self.axes[0].len(), w, emit);
        }
        let objects = &self.axes[1];
        for &x in rows {
            let mut stripe = self.grid.stripe(0, x as usize, 0..objects.len(), w);
            let mut at = 0;
            while let Some(y) = stripe.next(w) {
                at += targets[at..].partition_point(|&id| id < y as u32);
                if at == targets.len() {
                    break;
                }
                if targets[at] == y as u32 {
                    emit(at, 1);
                    at += 1;
                }
            }
        }
    }
}
