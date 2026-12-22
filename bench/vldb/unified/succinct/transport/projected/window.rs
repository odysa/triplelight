//! PSO with one predicate bound. Invert only branches touched by
//! the predicate, then reuse the evacuated plane for subject labels.
use super::{Relation, Selection, Sink, Work};

fn charge(edges: usize, groups: usize, masks: usize) -> usize {
    (2 * edges).max(edges + groups + masks)
}

impl Relation {
    pub(super) fn predicate_window(
        &self,
        id: u64,
        threshold: usize,
        budget: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        if self.bands.is_clipped() || !self.bands.is_forked() || self.domain[2].len() > 1 << 31 {
            return false;
        }
        let Some(p) = self.domain[1].lookup(id, w) else {
            return true;
        };
        let rows = self.p_rows(p, w);
        let m = rows.len();
        let support = Selection::new(self, p, rows.clone());
        let masks = support.masks(self.subjects.len());
        if charge(m, m, masks) > budget {
            return false;
        }
        let n = self.bands.weight(rows.clone(), w);
        if n < threshold || charge(n, m, masks) > budget {
            return false;
        }
        let mut objects = vec![0; n];
        let mut tmp = vec![0; n];
        let packets = self.bands.marked_window(rows, &mut objects, &mut tmp, w);
        // A support using both masks can require a third allocation.
        // Release unused capacity before allocating masks, even when
        // their total live size would fit the current quota.
        if masks > 0 && m < n {
            drop(tmp);
            tmp = vec![0; m];
        }
        let tags = &mut tmp[..m];
        support.fill(self, tags, w);
        for (i, o) in packets {
            if !emit([tags[i], p as u32, o], w) {
                break;
            }
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::super::Orientation;
    use super::super::tests::{build, fixture};
    use super::*;
    use crate::contract::Triple;

    fn check(index: &Relation, rows: &[Triple], id: u64) {
        let mut tmp = Work::default();
        let p = index.domain[1].lookup(id, &mut tmp).unwrap();
        let groups = index.p_rows(p, &mut tmp);
        let m = groups.len();
        let support = Selection::new(index, p, groups);
        let expected: Vec<_> = rows.iter().copied().filter(|r| r[1] == id).collect();
        let n = expected.len();
        let grant = charge(n, m, support.masks(index.subjects.len()));
        for (threshold, words) in [(n, grant - 1), (n + 1, grant)] {
            let mut w = Work::default();
            assert!(!index
                .predicate_window(id, threshold, words, &mut w, &mut |_, _| panic!("rejected")));
            assert_eq!(w.buffered, 0);
        }
        for stop in [1, 131, usize::MAX] {
            let mut w = Work::default();
            let mut seen = vec![];
            let mut out = |r| {
                seen.push(r);
                seen.len() < stop
            };
            assert!(index.predicate_window(
                id,
                n,
                grant,
                &mut w,
                &mut index.translator(None, &mut out)
            ));
            assert_eq!(seen, expected[..stop.min(n)]);
            assert_eq!(w.decoded, seen.len() as u64);
            assert_eq!(w.sorted, 0);
            assert!(w.buffered >= (n + m) as u64);
        }
    }

    #[test]
    fn selective_packets_match_each_predicate_under_exact_budget() {
        let mut rows = fixture();
        for axis in [
            Orientation::BranchDepth(1),
            Orientation::BranchDepth(5),
            Orientation::Branch,
            Orientation::Ternary(Some(2)),
            Orientation::Ternary(Some(8)),
        ] {
            for forest in [None, Some("cover")] {
                let index = build(&rows, axis, forest);
                rows.dedup();
                for id in [0, 1, 2, 3, u64::MAX] {
                    check(&index, &rows, id);
                }
                assert!(index
                    .predicate_window(7, 1, 0, &mut Work::default(), &mut |_, _| panic!("absent")));
            }
        }
    }

    #[test]
    fn full_shared_and_disjoint_planes_keep_each_window_aligned() {
        let mut rows = vec![];
        for s in 0..137 {
            for p in 0..5 {
                for i in 0..16 {
                    rows.push([s, p, 4 * i + (s + p) % 4]);
                }
            }
        }
        for axis in [
            Orientation::BranchDepth(2),
            Orientation::Branch,
            Orientation::Binary,
        ] {
            let index = build(&rows, axis, None);
            for p in 0..5 {
                check(&index, &rows, p);
            }
        }
        let other = build(&rows, Orientation::Rows, None);
        assert!(!other.predicate_window(
            1,
            1,
            usize::MAX,
            &mut Work::default(),
            &mut |_, _| panic!("flat")
        ));
    }
}
