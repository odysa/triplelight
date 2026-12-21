//! Fixed-subject triangle counts. Local witnesses share the anchor
//! fold. The other source bands receive matching endpoint segments
//! through the inverse directory, with one pending mask per band.
use super::super::{matrix::Matrix, Relation};
use crate::contract::{Triple, Work};

impl Relation {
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
        let [subjects, objects] = &part.axes;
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
        let mut roots = self.tail(([0, 1, 2], [s, p]), w);
        let mut xs = Vec::new();
        while let Some(x) = roots.next(w) {
            xs.push(x);
        }
        w.buffered += xs.len() as u64;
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
    fn weighted(&self, xs: &[u64], ys: &[(u64, u64)], w: &mut Work) -> u128 {
        let [subjects, objects] = &self.axes;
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
        if rows.is_empty() {
            return 0;
        }
        let mut targets = Vec::new();
        let mut weights = Vec::new();
        for &(y, amount) in ys {
            if let Some(i) = objects.rank(y, w) {
                targets.push(i as u32);
                weights.push(amount);
            }
        }
        w.buffered += targets.len() as u64;
        if targets.is_empty() {
            return 0;
        }
        if let Matrix::Bands(bands) = &self.grid {
            return bands.weighted(&rows, &targets, &weights, height, w);
        }
        let mut total = 0;
        w.read_bytes += 4;
        for x in rows {
            let mut stripe = self.grid.stripe(0, x as usize, 0..objects.len(), w);
            let mut at = 0;
            while let Some(y) = stripe.next(w) {
                at += targets[at..].partition_point(|&id| id < y as u32);
                if at == targets.len() {
                    break;
                }
                if targets[at] == y as u32 {
                    total += u128::from(weights[at]);
                    at += 1;
                }
            }
        }
        total
    }
}
