//! The two final directories double as per-band cursors. A segment
//! simultaneously introduces a first occurrence and a first distinct
//! target. One seen bit suffices for both mandatory units.
use super::{Draft, Ends};
use std::ops::Range;

pub(super) struct Place {
    seen: Vec<u64>,
    occurrences: Draft,
    distinct: Draft,
}

impl Place {
    pub(super) fn new(groups: usize, count: usize, tags: usize) -> Self {
        Self {
            seen: vec![0; groups.div_ceil(64)],
            occurrences: Draft::blank(groups, (count - groups) as u64),
            distinct: Draft::blank(groups, (tags - groups) as u64),
        }
    }

    pub(super) fn begin(&mut self) {
        self.occurrences.starts();
        self.distinct.starts();
        self.seen.fill(0);
    }

    /// Before begin, this counts excess per band. Afterwards it returns
    /// disjoint output ranges and leaves the final inclusive gap at rest.
    pub(super) fn add(&mut self, group: usize, length: usize) -> (Range<usize>, usize) {
        debug_assert!(length > 0);
        let word = &mut self.seen[group / 64];
        let mask = 1u64 << (group % 64);
        let extra = usize::from(*word & mask != 0);
        *word |= mask;
        let end = group + 1 + self.occurrences.advance(group, length - 1 + extra);
        let target = group + self.distinct.advance(group, extra);
        (end - length..end, target)
    }

    pub(super) fn finish(self) -> (Ends, Ends) {
        (
            Ends(self.occurrences.finish()),
            Ends(self.distinct.finish()),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::Work;

    #[test]
    fn scattered_segments_fill_destinations_without_per_band_pointers() {
        for groups in [1usize, 2, 63, 64, 65, 129] {
            let mut cases = vec![vec![1]; groups];
            for stride in [0, 2, 3, 31] {
                for (i, runs) in cases.iter_mut().enumerate() {
                    if stride != 0 && i % stride == 0 {
                        runs.push(1 + i % 5);
                    }
                }
                let n = cases.iter().flatten().sum();
                let tags = cases.iter().map(Vec::len).sum();
                let mut place = Place::new(groups, n, tags);
                let mut order = Vec::new();
                for k in 0..4 {
                    for i in (0..groups).rev() {
                        if let Some(&m) = cases[i].get(k) {
                            place.add(i, m);
                            order.push((i, m));
                        }
                    }
                }
                place.begin();
                let mut out = vec![None; n];
                let mut targets = vec![None; tags];
                for (i, m) in order {
                    let (span, at) = place.add(i, m);
                    for slot in span {
                        assert!(out[slot].replace(i).is_none());
                    }
                    assert!(targets[at].replace(i).is_none());
                }
                let (occ, distinct) = place.finish();
                let mut work = Work::default();
                let mut a = 0;
                let mut b = 0;
                for (i, runs) in cases.iter().enumerate() {
                    let s = runs.iter().sum::<usize>();
                    let t = runs.len();
                    assert_eq!(out[a..a + s], vec![Some(i); s]);
                    assert_eq!(targets[b..b + t], vec![Some(i); t]);
                    assert_eq!(occ.range(i, &mut work), a..a + s);
                    assert_eq!(distinct.range(i, &mut work), b..b + t);
                    a += s;
                    b += t;
                }
                assert_eq!((a, b), (n, tags));
            }
        }
    }
}
