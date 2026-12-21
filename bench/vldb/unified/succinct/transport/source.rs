//! Traverse the source direction. Reversing Y in one pass per plane
//! makes the contiguous PS rows available to both PSO and SP scans.
use super::{footprint, scale, width, Sink, Source};
use crate::contract::Work;
mod bounded;

pub(super) fn limited() -> bool {
    std::env::var("TL_SUCCINCT_SOURCE").as_deref() == Ok("bounded")
}

/// Local to one subject. Distinct (O,P) pairs fit in one or
/// two u32 slots, including non-power-of-two domain sizes.
enum Pairs {
    Packed(Vec<u32>),
    Wide(Vec<[u32; 2]>),
}

impl Pairs {
    fn extend(&mut self, objects: &[u32], p: u32, shift: usize) {
        match self {
            Self::Packed(keys) => keys.extend(objects.iter().map(|o| (o << shift) | p)),
            Self::Wide(keys) => keys.extend(objects.iter().map(|&o| [o, p])),
        }
    }

    fn emit(&mut self, s: u32, shift: usize, w: &mut Work, emit: &mut Sink) -> bool {
        fn ordered<T: Ord>(
            keys: &mut Vec<T>,
            w: &mut Work,
            mut visit: impl FnMut(&T, &mut Work) -> bool,
        ) -> bool {
            if !keys.is_sorted() {
                w.sorted += keys.len() as u64;
                keys.sort_unstable();
            }
            let more = keys.iter().all(|k| visit(k, w));
            keys.clear();
            more
        }
        match self {
            Self::Packed(keys) => {
                let low = (1u32 << shift) - 1;
                ordered(keys, w, |&k, w| emit([s, k & low, k >> shift], w))
            }
            Self::Wide(keys) => ordered(keys, w, |&[o, p], w| emit([s, p, o], w)),
        }
    }
}

/// Advance the PS runs for a subject's sorted predicate iterator. Both
/// materialized labels and generated memberships use this same sink.
struct Rows<'a> {
    scan: &'a Source<'a>,
    objects: Vec<u32>,
    next: Vec<u32>,
    pairs: Option<Pairs>,
    shift: usize,
}

impl Rows<'_> {
    fn send<const TRANSPOSE: bool>(
        &mut self,
        s: u32,
        predicates: impl Iterator<Item = u32>,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        for p in predicates {
            if TRANSPOSE {
                w.sorted += 1;
            }
            let range = self.scan.advance(&mut self.next, p, w);
            if let Some(pairs) = &mut self.pairs {
                w.buffered += range.len() as u64;
                pairs.extend(&self.objects[range], p, self.shift);
            } else if !self.objects[range].iter().all(|&o| emit([s, p, o], w)) {
                return false;
            }
        }
        self.pairs
            .as_mut()
            .is_none_or(|pairs| pairs.emit(s, self.shift, w, emit))
    }
}

impl Source<'_> {
    fn wide_pairs(&self) -> bool {
        width(self.index.domain[1].len()) + width(self.index.domain[2].len()) > 32
    }
    fn source(&self, objects: Vec<u32>, pairs: Option<usize>, w: &mut Work) -> Rows<'_> {
        Rows {
            scan: self,
            objects,
            next: self.initial(w),
            pairs: pairs.map(|cap| {
                if self.wide_pairs() {
                    Pairs::Wide(Vec::with_capacity(cap))
                } else {
                    Pairs::Packed(Vec::with_capacity(cap))
                }
            }),
            shift: width(self.index.domain[1].len()),
        }
    }

    pub(super) fn predicates_first(&mut self, w: &mut Work, emit: &mut Sink) {
        let n = self.cuts.len();
        let m = self.cuts.ones();
        let objects = self.restore(w);
        let mut tags = vec![0; m];
        self.index
            .owner_tags(&mut tags, &mut vec![0; m.min(self.budget - n - m)], w);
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
        self.index.owner_tags(&mut tags, &mut vec![0; m / 2], w);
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

    /// The sum of the largest group under each predicate bounds every
    /// subject degree. This admission test does not consume the stream.
    pub(super) fn sop_bound(&self, w: &mut Work) -> usize {
        let mut total = 0;
        for p in 0..self.index.domain[1].len() {
            let mut maximum = 0;
            let edges = self.cuts.expand(self.index.p_rows(p, w), w);
            self.cuts.runs(edges, w, |r, _| {
                maximum = maximum.max(r.len());
                true
            });
            total += maximum;
        }
        total
    }

    pub(super) fn transpose_scan(&mut self, sop: bool, w: &mut Work, emit: &mut Sink) -> bool {
        let Some(forest) = &self.index.forest else {
            return false;
        };
        let n = self.cuts.len();
        let p = self.index.domain[1].len();
        let wide = sop && self.wide_pairs();
        if footprint(n) > self.budget || wide && !scale::allow() {
            return false;
        }
        let maximum = if sop { self.sop_bound(w) } else { 0 };
        if n + p + maximum * (1 + usize::from(wide)) + forest.transpose_slots() > self.budget {
            return false;
        }
        let objects = self.restore(w);
        let mut rows = self.source(objects, sop.then_some(maximum), w);
        forest.ordered(self.index, w, &mut |s, members, w| {
            rows.send::<true>(s, members, w, emit)
        });
        true
    }

    pub(super) fn subjects_first(&mut self, sop: bool, w: &mut Work, emit: &mut Sink) -> bool {
        self.subject_order(sop, scale::allow(), w, emit)
    }

    pub(super) fn subject_order(
        &mut self,
        sop: bool,
        wide_ok: bool,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let wide = sop && self.wide_pairs();
        if wide && !wide_ok {
            return false;
        }
        let n = self.cuts.len();
        let m = self.cuts.ones();
        let predicates = self.index.domain[1].len();
        let shift = width(predicates);
        let signed = self.index.forest.is_some();
        if signed
            && std::env::var("TL_SUCCINCT_SOURCE").as_deref() == Ok("transpose")
            && self.transpose_scan(sop, w, emit)
        {
            return true;
        }
        let directory = if signed {
            self.index.domain[0].len()
        } else {
            0
        };
        if n + footprint(m).max(m + predicates + directory) > self.budget
            || signed && shift + width(m) > 32
        {
            return false;
        }
        let objects = self.restore(w);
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
            let free = (self.budget - (n + m + predicates + directory)) / (1 + usize::from(wide));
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
        let mut rows = self.source(objects, sop.then_some(maximum), w);
        let mut s = 0;
        self.subject_runs(&ends, m, w, |r, w| {
            let keep = rows.send::<false>(s, labels[r].iter().copied(), w, emit);
            s += 1;
            keep
        });
        true
    }
}
