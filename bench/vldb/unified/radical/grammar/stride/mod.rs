//! A second order groups equal residue classes. One terminal may use
//! an ordinary prefix and suffix around a strided middle. Its physical
//! hulls stay disjoint and increasing without sorting successors.
mod product;
mod selector;
use super::super::{packed::invalid, spans::Spans};
use super::{Label, Production};
use crate::contract::{Triple, Work};
pub(crate) use product::count;
use std::cmp::Reverse;
use std::io;
use std::ops::Range;

/// One optional extra order, represented by a scalar stride. The normal
/// subject order always occupies the first S virtual ranks.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct Order {
    extra: Option<usize>,
    split: bool,
}

impl Order {
    pub fn from_stride(s: usize, step: usize, split: bool) -> Option<Self> {
        if step < 2 || step >= s || s.checked_mul(2 + usize::from(split)).is_none() {
            return None;
        }
        Some(Self {
            extra: Some(step),
            split,
        })
    }

    pub fn step(self) -> Option<usize> {
        self.extra
    }

    pub fn split(self) -> bool {
        self.split
    }
    pub fn lanes(self) -> usize {
        1 + usize::from(self.extra.is_some()) + usize::from(self.split)
    }
    fn universe(self, s: usize) -> usize {
        s * self.lanes()
    }

    /// Concatenate buckets of length floor(S/D) or ceil(S/D).
    fn striped(self, s: usize, rank: usize) -> usize {
        let step = self.extra.unwrap();
        let r = rank % step;
        s + (s / step) * r + r.min(s % step) + rank / step
    }

    pub fn views(self, s: usize, rank: usize) -> [Option<usize>; 3] {
        [
            Some(rank),
            self.extra.map(|_| self.striped(s, rank)),
            self.split.then(|| 2 * s + rank),
        ]
    }

    fn physical(self, s: usize, pos: usize) -> usize {
        if pos < s {
            return pos;
        }
        if self.split && pos >= 2 * s {
            return pos - 2 * s;
        }
        let step = self.extra.unwrap();
        let (q, r) = (s / step, s % step);
        let at = pos - s;
        let cut = (q + 1) * r;
        if at < cut {
            at / (q + 1) + (at % (q + 1)) * step
        } else {
            let tail = at - cut;
            r + tail / q + (tail % q) * step
        }
    }

    /// Validation checks both endpoints before calling this accessor.
    pub fn series(self, s: usize, span: Range<usize>) -> Series {
        if span.start < s || (self.split && span.start >= 2 * s) {
            let start = self.physical(s, span.start);
            Series {
                start,
                end: start + span.len(),
                step: 1,
            }
        } else {
            let start = self.physical(s, span.start);
            let step = self.extra.unwrap();
            Series {
                start,
                end: start + step * (span.len() - 1) + 1,
                step,
            }
        }
    }

    /// The entire interval must lie in one bucket. Return its bucket
    /// ID or zero for the ordinary order.
    fn bucket(self, s: usize, span: &Range<usize>) -> Option<usize> {
        if span.start < s {
            return (span.end <= s).then_some(0);
        }
        let step = self.extra?;
        if self.split && span.start >= 2 * s {
            return Some(0);
        }
        if span.end > 2 * s {
            return None;
        }
        let first = self.physical(s, span.start);
        let last = self.physical(s, span.end - 1);
        (first % step == last % step).then_some(1 + first % step)
    }

    /// Validate logical heads before any incidence lookup. A physical
    /// subject may be absent in one virtual order, but not in all.
    pub fn validate(self, s: usize, heads: usize, catalog: &Spans, w: &mut Work) -> io::Result<()> {
        if self.extra.is_none() {
            return catalog.validate(s, heads);
        }
        catalog.sparse(self.universe(s), heads)?;
        let mut covered = vec![false; s];
        let mut end = 0;
        let mut useful = false;
        for h in 0..heads {
            let span = catalog.span(h, w);
            let class = self.bucket(s, &span).ok_or_else(invalid)?;
            useful |= class > 0 && span.len() > 1;
            // Increasing starts let each virtual position be charged
            // at most once, including overlaps and nesting.
            for pos in end.max(span.start)..span.end {
                covered[self.physical(s, pos)] = true;
            }
            end = end.max(span.end);
        }
        if !useful || covered.iter().any(|&seen| !seen) {
            return Err(invalid());
        }
        Ok(())
    }
}

pub(crate) struct Posting {
    layout: Order,
    domain: usize,
    bucket: Option<usize>,
    end: usize,
}

impl Posting {
    pub fn new(layout: Order, domain: usize) -> Self {
        Self {
            layout,
            domain,
            bucket: None,
            end: 0,
        }
    }

    /// A single posting uses at most one residue. Separation is checked
    /// in physical ranks, including the prefix and suffix joins.
    pub fn accept(&mut self, span: Range<usize>) -> io::Result<()> {
        let class = self.layout.bucket(self.domain, &span).ok_or_else(invalid)?;
        if (class != 0 || !self.layout.split())
            && self.bucket.replace(class).is_some_and(|old| old != class)
        {
            return Err(invalid());
        }
        let physical = self.layout.series(self.domain, span);
        if physical.start < self.end {
            return Err(invalid());
        }
        self.end = physical.end;
        Ok(())
    }
}

/// A half-open hull containing its first and last ranks. The only
/// possible strides in one image are one and the single chosen D.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Series {
    pub start: usize,
    pub end: usize,
    pub step: usize,
}

impl Series {
    pub fn len(self) -> usize {
        (self.end - self.start).div_ceil(self.step)
    }

    pub fn contains(self, rank: &usize) -> bool {
        self.start <= *rank && *rank < self.end && (*rank - self.start).is_multiple_of(self.step)
    }

    pub fn clipped(self, r: Range<usize>) -> Self {
        let offset = r.start.saturating_sub(self.start).div_ceil(self.step);
        let end = self.end.min(r.end);
        let start = self
            .start
            .saturating_add(offset.saturating_mul(self.step))
            .min(end);
        Self {
            start,
            end,
            step: self.step,
        }
    }

    pub fn overlap(self, other: Self) -> Self {
        if self.step < other.step {
            return other.clipped(self.start..self.end);
        }
        if other.step != 1 && self.start % self.step != other.start % other.step {
            return Self {
                start: 0,
                end: 0,
                step: 1,
            };
        }
        self.clipped(other.start..other.end)
    }

    pub fn positions(self) -> impl Iterator<Item = usize> {
        (self.start..self.end).step_by(self.step)
    }
}

type Pair = (Label, usize);

pub(crate) fn build(
    rows: &[Triple],
    force: Option<usize>,
    split: bool,
) -> (Vec<u64>, Order, impl Iterator<Item = Production>) {
    let mut subjects = Vec::new();
    let mut pairs = Vec::with_capacity(rows.len());
    let mut previous = None;
    for &[s, p, o] in rows {
        if previous == Some([s, p, o]) {
            continue;
        }
        previous = Some([s, p, o]);
        if subjects.last() != Some(&s) {
            subjects.push(s);
        }
        pairs.push(([p, o], subjects.len() - 1));
    }
    pairs.sort_unstable();
    let s = subjects.len();
    let order = selector::choose(&pairs, s, force, split);
    let mut items = Vec::new();
    for posting in pairs.chunk_by(|a, b| a.0 == b.0) {
        let key = posting[0].0;
        let middle = selector::segment(posting, order);
        for (lane, subset) in [
            &posting[..middle.start],
            &posting[middle.clone()],
            &posting[middle.end..],
        ]
        .into_iter()
        .enumerate()
        {
            if subset.is_empty() {
                continue;
            }
            let d = if lane == 1 { order.extra.unwrap() } else { 1 };
            for run in subset.chunk_by(|a, b| b.1 - a.1 == d) {
                let first = run[0].1;
                let start = if lane == 1 {
                    order.striped(s, first)
                } else {
                    lane * s + first
                };
                items.push((start, Reverse(start + run.len()), key));
            }
        }
    }
    drop(pairs);
    items.sort_unstable();
    let mut rules = Vec::new();
    for block in items.chunk_by(|a, b| a.0 == b.0 && a.1 == b.1) {
        let (start, Reverse(end), _) = block[0];
        rules.push((start..end, block.iter().map(|e| e.2).collect()));
    }
    (subjects, order, rules.into_iter())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn order_is_a_bijection_and_validates_exactly_one_residue() {
        for n in 3..=48 {
            for d in 2..n {
                let map = Order::from_stride(n, d, false).unwrap();
                let mut expected: Vec<_> = (0..n).collect();
                expected.sort_by_key(|i| i % d);
                for i in 0..n {
                    assert_eq!(map.physical(n, i + n), expected[i]);
                    assert_eq!(map.striped(n, expected[i]), i + n);
                    for j in i + 1..=n {
                        let span = n + i..n + j;
                        if expected[i..j].iter().all(|v| v % d == expected[i] % d) {
                            assert_eq!(map.bucket(n, &span), Some(1 + expected[i] % d));
                            let series = map.series(n, span);
                            assert_eq!(series.positions().collect::<Vec<_>>(), expected[i..j]);
                        } else {
                            assert_eq!(map.bucket(n, &span), None);
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn optimal_stride_for_every_pair_of_seven_rank_postings() {
        const N: usize = 7;
        let count = |mask: usize, d: usize| {
            let ones = (0..N).filter(|i| mask >> i & 1 == 1).collect::<Vec<_>>();
            let runs = |step: usize| {
                ones.iter()
                    .filter(|&&v| v < step || mask >> (v - step) & 1 == 0)
                    .count()
            };
            if ones.iter().all(|&i| i % d == ones[0] % d) {
                runs(1).min(runs(d))
            } else {
                runs(1)
            }
        };
        for a in 0..1usize << N {
            for b in 0..1usize << N {
                let mut rows = Vec::new();
                for s in 0..N {
                    rows.push([s as u64, 0, 1]);
                    for (label, mask) in [(1, a), (2, b)] {
                        if mask >> s & 1 == 1 {
                            rows.extend([[s as u64, label, 1]; 2]);
                        }
                    }
                }
                let (_, layout, rules) = build(&rows, None, false);
                let tokens = rules.map(|(_, labels)| labels.len()).sum::<usize>();
                let best = (1..N)
                    .map(|d| (1 + count(a, d) + count(b, d), d))
                    .min()
                    .unwrap();
                assert_eq!((tokens, layout.step().unwrap_or(1)), best);
            }
        }
    }
}
