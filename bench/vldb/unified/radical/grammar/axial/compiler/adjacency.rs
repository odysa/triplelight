//! A path is a consecutive subsequence of a sparse line. Adjacency
//! uses original occurrence order, including arbitrary coordinate gaps.
use super::super::word::{LOW, SHIFT};
use super::{weight, Bond};

pub(super) struct Lines([Vec<Bond>; 3]);

impl Lines {
    pub fn discover(raw: &[u64]) -> Self {
        let mut edges = [Vec::new(), Vec::new(), Vec::new()];
        let mut order: Vec<_> = (0..raw.len()).collect();
        for axis in 0..3 {
            let bitmask = LOW[axis] << SHIFT[axis];
            if axis != 0 {
                order.sort_unstable_by_key(|&i| (raw[i] & !bitmask, raw[i] & bitmask));
            }
            for pair in order.windows(2) {
                let [first, last] = [pair[0], pair[1]];
                if (raw[first] ^ raw[last]) & !bitmask == 0 {
                    edges[axis].push(Bond { axis, first, last });
                }
            }
        }
        Self(edges)
    }
    pub fn bonds(&self) -> impl Iterator<Item = &Bond> {
        self.0.iter().flatten()
    }
    pub fn axis(&self, i: usize) -> &[Bond] {
        &self.0[i]
    }
    pub fn best(&self) -> usize {
        (0..3)
            .min_by_key(|&axis| std::cmp::Reverse(weight(&self.0[axis])))
            .unwrap()
    }
    pub fn joint(&self) -> bool {
        let mut roles = [usize::MAX; super::super::word::PAGE];
        for edge in self.bonds() {
            for i in [edge.first, edge.last] {
                if roles[i] != usize::MAX && roles[i] != edge.axis {
                    return false;
                }
                roles[i] = edge.axis;
            }
        }
        true
    }
}
