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
