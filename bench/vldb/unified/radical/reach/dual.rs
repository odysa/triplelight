//! Reachability on a disjoint rectangle partition. Segment covers on
//! both axes avoid expanding either star lists or receiver signatures.
use super::dag::{admit, Failure, Solver};
use super::Reach;
use crate::contract::Work;
use std::ops::Range;

struct Axis {
    spans: Vec<Range<usize>>,
    boundaries: Vec<usize>,
    base: usize,
    offset: usize,
}

impl Axis {
    fn new(mut spans: Vec<Range<usize>>, offset: usize, w: &mut Work) -> Self {
        let mut boundaries = Vec::with_capacity(spans.len() * 2);
        for s in &spans {
            boundaries.extend([s.start, s.end]);
        }
        w.buffered += (spans.len() + boundaries.len()) as u64;
        w.sorted += boundaries.len() as u64;
        boundaries.sort_unstable();
        boundaries.dedup();
        let base = (boundaries.len() - 1).next_power_of_two();
        for s in &mut spans {
            s.start = boundaries.binary_search(&s.start).unwrap();
            s.end = boundaries.binary_search(&s.end).unwrap();
        }
        Self {
            spans,
            boundaries,
            base,
            offset,
        }
    }

    fn slabs(&self) -> usize {
        self.boundaries.len() - 1
    }

    fn leaf(&self, slab: usize) -> usize {
        self.offset + self.base + slab
    }

    fn rule(&self, pos: usize) -> usize {
        self.offset + 2 * self.base + pos
    }

    fn end(&self) -> usize {
        self.rule(self.spans.len())
    }

    fn node(&self, rank: usize) -> Option<usize> {
        let i = self.boundaries.partition_point(|&x| x <= rank);
        (i > 0 && i <= self.slabs()).then(|| self.leaf(i - 1))
    }

    fn emit(&self, mut add: impl FnMut(usize, usize)) {
        for i in 2..2 * self.base {
            add(self.offset + i, self.offset + i / 2);
        }
        for (id, range) in self.spans.iter().enumerate() {
            let node = self.rule(id);
            let (mut a, mut b) = (self.base + range.start, self.base + range.end);
            while a < b {
                if a % 2 == 1 {
                    add(self.offset + a, node);
                    a += 1;
                }
                if b % 2 == 1 {
                    b -= 1;
                    add(self.offset + b, node);
                }
                a /= 2;
                b /= 2;
            }
        }
    }
}

/// Both rank catalogs are strictly increasing in ID on the projected
/// predicate. A matched pair of slabs needs one witness. The smaller
/// last ID certifies which slab can have no witness in a later opposite
/// slab. This bounds the bridge list even for a dense self product.
impl Axis {
    fn bridges(
        left: &Self,
        right: &Self,
        subject: impl Fn(usize, &mut Work) -> u64,
        object: impl Fn(usize, &mut Work) -> u64,
        w: &mut Work,
    ) -> Vec<(usize, usize)> {
        let mut out = Vec::with_capacity(left.slabs() + right.slabs());
        let (mut i, mut j) = (0, 0);
        let (mut a, mut b) = (left.boundaries[0], right.boundaries[0]);
        while i < left.slabs() && j < right.slabs() {
            let s = subject(a, w);
            let o = object(b, w);
            let end_a = left.boundaries[i + 1];
            let end_b = right.boundaries[j + 1];
            if s == o {
                out.push((right.leaf(j), left.leaf(i)));
                let last_a = subject(end_a - 1, w);
                let last_b = object(end_b - 1, w);
                if last_a <= last_b {
                    a = end_a;
                }
                if last_b <= last_a {
                    b = end_b;
                }
            } else if s < o {
                a += 1;
            } else {
                b += 1;
            }
            i += usize::from(a == end_a);
            j += usize::from(b == end_b);
        }
        w.buffered += out.len() as u64;
        out
    }
}

/// Only the producer knows how to look up a projected rectangle. This
/// layer works with rank intervals and callbacks into ordered catalogs.
pub(super) struct Tiles {
    pairs: Vec<(usize, usize)>,
    cols: Vec<Range<usize>>,
    capture: usize,
    limit: usize,
}

impl Tiles {
    pub(super) fn new(tokens: usize, limit: usize) -> Result<Self, Failure> {
        // At most one incidence pair, two spans, four boundary ranks
        // and four bridges per token. Admit SCC workspace separately.
        let capture = admit(144 * tokens as u128 + 512, limit)?;
        Ok(Self {
            pairs: Vec::with_capacity(tokens),
            cols: Vec::with_capacity(tokens),
            capture,
            limit,
        })
    }

    pub(super) fn push(&mut self, span: Range<usize>, heads: impl Iterator<Item = usize>) {
        self.pairs.extend(heads.map(|h| (h, self.cols.len())));
        self.cols.push(span);
    }

    pub(super) fn finish(
        self,
        head: impl Fn(usize, &mut Work) -> Range<usize>,
        subject: impl Fn(usize, &mut Work) -> u64,
        object: impl Fn(usize, &mut Work) -> u64,
        w: &mut Work,
    ) -> Result<Closure, Failure> {
        let Self {
            mut pairs,
            cols,
            capture,
            limit,
        } = self;
        let tokens = pairs.len();
        w.buffered += tokens as u64;
        w.sorted += tokens as u64;
        pairs.sort_unstable();
        let mut rows = Vec::with_capacity(tokens);
        let mut last = None;
        for (h, _) in &mut pairs {
            if last != Some(*h) {
                rows.push(head(*h, w));
                last = Some(*h);
            }
            *h = rows.len() - 1;
        }
        let heads = rows.len();
        let left = Axis::new(rows, 0, w);
        let right = Axis::new(cols, left.end(), w);
        let links = Axis::bridges(&left, &right, subject, object, w);
        let solver = Solver::build(
            right.end(),
            capture,
            limit,
            |add| {
                left.emit(&mut *add);
                right.emit(|u, v| add(v, u));
                for &(h, g) in &pairs {
                    add(left.rule(h), right.rule(g));
                }
                for &(v, u) in &links {
                    add(v, u);
                }
            },
            w,
        )?;
        let report = Reach {
            tokens,
            heads,
            slabs: left.slabs(),
            classes: right.slabs(),
            bridges: links.len(),
            ..Reach::default()
        };
        Ok(Closure {
            left,
            right,
            solver,
            report,
        })
    }
}

pub(super) struct Closure {
    left: Axis,
    right: Axis,
    solver: Solver,
    report: Reach,
}

impl Closure {
    pub(super) fn source(&mut self, rank: usize, weight: u64) {
        if let Some(node) = self.left.node(rank) {
            self.solver.add_source(node, weight);
        }
    }
    pub(super) fn target(&mut self, rank: usize, weight: u64) {
        if let Some(node) = self.right.node(rank) {
            self.solver.add_target(node, u128::from(weight));
        }
    }
    pub(super) fn solve(self, w: &mut Work) -> Result<Reach, Failure> {
        let (count, flow) = self.solver.solve(w)?;
        Ok(Reach {
            count,
            flow,
            ..self.report
        })
    }
}
