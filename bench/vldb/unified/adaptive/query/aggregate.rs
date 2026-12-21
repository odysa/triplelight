//! Fixed-subject triangle counts. Local witnesses and the anchor
//! contribute one joint bit-plane fold. All remaining witnesses use
//! the ordinary ordered tail intersection.
use super::super::{matrix::Matrix, Relation};
use crate::contract::{Triple, Work};

impl Relation {
    /// Count (x,y) satisfying (s,p,x), (x,q,y), (s,r,y). A repeated y
    /// contributes once for each qualifying x.
    pub fn aggregate(&self, s: u64, [p, q, r]: Triple, w: &mut Work) -> u128 {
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
