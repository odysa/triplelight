//! Traverse the source direction. Reversing Y in one pass per plane
//! makes the contiguous PS rows available to both PSO and SP scans.
use super::{footprint, width, Sink, Sweep};
use crate::contract::Work;

impl Sweep<'_> {
    pub(super) fn predicates_first(&self, w: &mut Work, emit: &mut Sink) {
        let n = self.cuts.len();
        let m = self.cuts.ones();
        let objects = self.objects.restore(n, self.budget, w);
        let mut tags = vec![0; m];
        self.owners(&mut tags, &mut vec![0; m.min(self.budget - n - m)], w);
        for p in 0..self.index.domain[1].len() {
            let rows = self.index.p_rows(p, w);
            let edges = self.cuts.expand(rows.clone(), w);
            let mut owners = tags[rows].iter();
            let base = edges.start;
            if !self.cuts.runs(edges, w, |r, w| {
                let s = *owners.next().unwrap();
                objects[base + r.start..base + r.end]
                    .iter()
                    .all(|&o| emit([s, p as u32, o], w))
            }) {
                return;
            }
        }
    }

    fn initial(&self, w: &mut Work) -> Vec<u32> {
        let n = self.index.domain[1].len();
        w.buffered += n as u64;
        (0..n)
            .map(|p| self.cuts.cut(self.index.p_rows(p, w).start, w) as u32)
            .collect()
    }

    fn advance(&self, next: &mut [u32], p: u32, w: &mut Work) -> std::ops::Range<usize> {
        let at = &mut next[p as usize];
        let first = *at as usize;
        let end = self.cuts.next_one(first + 1, w).unwrap_or(self.cuts.len());
        *at = end as u32;
        first..end
    }

    /// Turn logical PS owners into SP labels by packing (destination,p)
    /// in one u32 per row. Destination numbers form a permutation. Each
    /// swap places one row permanently, so the cycle pass is linear.
    fn transpose_programs(&self, m: usize, shift: usize, w: &mut Work) -> (Vec<u32>, Vec<u32>) {
        let mut tags = vec![0u32; m];
        self.owners(&mut tags, &mut vec![0; m / 2], w);
        let mut ends = vec![0u32; self.index.domain[0].len()];
        for &s in &tags {
            ends[s as usize] += 1;
        }
        let mut cursor = 0;
        for value in &mut ends {
            let count = *value;
            *value = cursor;
            cursor += count;
        }
        for p in 0..self.index.domain[1].len() {
            for tag in &mut tags[self.index.p_rows(p, w)] {
                let at = &mut ends[*tag as usize];
                *tag = (*at << shift) | p as u32;
                *at += 1;
            }
        }
        let mask = (1u32 << shift) - 1;
        for i in 0..m {
            loop {
                let dest = (tags[i] >> shift) as usize;
                if dest == i {
                    break;
                }
                tags.swap(i, dest);
                w.buffered += 2;
            }
            tags[i] &= mask;
        }
        w.sorted += m as u64;
        w.buffered += (2 * m + ends.len()) as u64;
        (tags, ends)
    }

    fn subject_runs(
        &self,
        ends: &[u32],
        m: usize,
        w: &mut Work,
        mut visit: impl FnMut(std::ops::Range<usize>, &mut Work) -> bool,
    ) -> bool {
        if ends.is_empty() {
            return self.index.subjects.runs(0..m, w, visit);
        }
        let mut start = 0;
        for &end in ends {
            if !visit(start..end as usize, w) {
                return false;
            }
            start = end as usize;
        }
        true
    }

    pub(super) fn subjects_first(&self, sop: bool, w: &mut Work, emit: &mut Sink) -> bool {
        let n = self.cuts.len();
        let m = self.cuts.ones();
        let predicates = self.index.domain[1].len();
        let shift = width(predicates);
        let signed = self.index.forest.is_some();
        let directory = if signed {
            self.index.domain[0].len()
        } else {
            0
        };
        if n + footprint(m).max(m + predicates + directory) > self.budget
            || signed && shift + width(m) > 32
            || sop && shift + width(self.index.domain[2].len()) > 32
        {
            return false;
        }
        let low = (1u32 << shift) - 1;
        let objects = self.objects.restore(n, self.budget, w);
        let (labels, ends) = if signed {
            self.transpose_programs(m, shift, w)
        } else {
            (
                self.index.predicates.restore(m, self.budget - n, w),
                Vec::new(),
            )
        };
        let mut maximum = 0;
        if sop {
            // Budget the largest reordered S run exactly before emitting
            // anything. A rejection is charged and safe to fall back.
            let mut next = self.initial(w);
            let free = self.budget - (n + m + predicates + directory);
            if !self.subject_runs(&ends, m, w, |r, w| {
                let mut degree = 0;
                for &p in &labels[r] {
                    degree += self.advance(&mut next, p, w).len();
                }
                maximum = maximum.max(degree);
                maximum <= free
            }) {
                return false;
            }
        }
        let mut pairs = Vec::with_capacity(maximum);
        let mut next = self.initial(w);
        let mut s = 0;
        self.subject_runs(&ends, m, w, |r, w| {
            for &p in &labels[r] {
                let range = self.advance(&mut next, p, w);
                if sop {
                    w.buffered += range.len() as u64;
                    pairs.extend(objects[range].iter().map(|o| (o << shift) | p));
                } else if !objects[range].iter().all(|&o| emit([s, p, o], w)) {
                    return false;
                }
            }
            if sop {
                if !pairs.is_sorted() {
                    w.sorted += pairs.len() as u64;
                    pairs.sort_unstable();
                }
                for &key in &pairs {
                    if !emit([s, key & low, key >> shift], w) {
                        return false;
                    }
                }
                pairs.clear();
            }
            s += 1;
            true
        });
        true
    }
}
