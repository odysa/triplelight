//! Split the roles of subjects and objects. A path must take at least
//! one incidence step before it can reach a receiving object class.
use super::dag::{Failure, Solver, Wavefront};
use crate::contract::Work;
use std::ops::Range;

#[derive(Debug, Default, Clone, Copy)]
pub struct Reach {
    pub count: u128,
    pub tokens: usize,
    pub heads: usize,
    pub slabs: usize,
    pub classes: usize,
    pub bridges: usize,
    pub flow: Wavefront,
}

pub(super) struct Predicate {
    tokens: usize,
    // Each head covers an interval of slabs. The corresponding graph
    // edges originate at a logarithmic cover of segment tree vertices.
    spans: Vec<Range<usize>>,
    boundaries: Vec<usize>,
    base: usize,
    // Consecutive objects whose ordered list of owner heads is identical
    // share a single destination. Offsets index into the owner list.
    offsets: Vec<usize>,
    owners: Vec<usize>,
    bridges: Vec<(usize, usize)>,
    weights: Vec<u128>,
}

fn slab(bounds: &[usize], rank: usize) -> Option<usize> {
    let i = bounds.partition_point(|&x| x <= rank);
    (i != 0 && i < bounds.len()).then(|| i - 1)
}

/// Stream of ordered labels. Neither the query graph nor its SCC solver
/// needs to know the physical index or even the RDF identifiers.
pub(super) struct Receivers {
    tokens: usize,
    offsets: Vec<usize>,
    owners: Vec<usize>,
    weights: Vec<u128>,
    bridges: Vec<(usize, usize)>,
}
impl Receivers {
    pub fn new(d: usize, c: usize, lanes: usize) -> Self {
        Self {
            tokens: 0,
            offsets: Vec::with_capacity(d + 1),
            owners: Vec::with_capacity(c),
            weights: Vec::with_capacity(d),
            bridges: Vec::with_capacity(d * lanes),
        }
    }
    pub fn push(
        &mut self,
        weight: u128,
        views: impl Iterator<Item = usize>,
        heads: impl Iterator<Item = usize>,
    ) {
        let start = self.owners.len();
        self.owners.extend(heads);
        self.tokens += self.owners.len() - start;
        if self
            .offsets
            .last()
            .is_some_and(|&prev| self.owners[prev..start] == self.owners[start..])
        {
            self.owners.truncate(start);
        } else {
            self.offsets.push(start);
            self.weights.push(0);
        }
        let v = self.weights.len() - 1;
        self.weights[v] += weight;
        for rank in views {
            self.bridges.push((v, rank));
        }
    }
}

impl Predicate {
    pub fn capture(
        stream: Receivers,
        mut span: impl FnMut(usize, &mut Work) -> Range<usize>,
        w: &mut Work,
    ) -> Self {
        let Receivers {
            tokens,
            mut offsets,
            mut owners,
            mut bridges,
            weights,
        } = stream;
        offsets.push(owners.len());
        let mut active = owners.clone();
        active.sort_unstable();
        active.dedup();
        w.sorted += owners.len() as u64;
        w.buffered += (offsets.len() + weights.len() + bridges.len() + owners.len()) as u64;
        for head in &mut owners {
            *head = active.binary_search(head).unwrap();
        }
        let mut spans: Vec<_> = active.into_iter().map(|h| span(h, w)).collect();
        let mut boundaries = Vec::with_capacity(2 * spans.len());
        for span in &spans {
            boundaries.extend([span.start, span.end]);
        }
        boundaries.sort_unstable();
        boundaries.dedup();
        w.sorted += (2 * spans.len()) as u64;
        w.buffered += (3 * spans.len()) as u64;
        for span in &mut spans {
            *span = boundaries.binary_search(&span.start).unwrap()
                ..boundaries.binary_search(&span.end).unwrap();
        }
        bridges.retain_mut(|(_, rank)| {
            let Some(u) = slab(&boundaries, *rank) else {
                return false;
            };
            *rank = u;
            true
        });
        bridges.dedup();
        let base = (boundaries.len() - 1).next_power_of_two();
        Self {
            tokens,
            spans,
            boundaries,
            base,
            offsets,
            owners,
            bridges,
            weights,
        }
    }

    fn objects(&self) -> usize {
        2 * self.base + self.spans.len()
    }

    fn enumerate(&self, add: &mut dyn FnMut(usize, usize)) {
        for i in 2..2 * self.base {
            add(i, i / 2);
        }
        for (h, span) in self.spans.iter().enumerate() {
            let node = 2 * self.base + h;
            let (mut a, mut b) = (self.base + span.start, self.base + span.end);
            while a < b {
                if a % 2 == 1 {
                    add(a, node);
                    a += 1;
                }
                if b % 2 == 1 {
                    b -= 1;
                    add(b, node);
                }
                a /= 2;
                b /= 2;
            }
        }
        let base = self.objects();
        for (v, range) in self.offsets.windows(2).enumerate() {
            for &h in &self.owners[range[0]..range[1]] {
                add(2 * self.base + h, base + v);
            }
        }
        for &(v, u) in &self.bridges {
            add(base + v, self.base + u);
        }
    }

    pub fn count(
        self,
        sources: &[(u64, u64)],
        mut views: impl FnMut(u64, &mut Work) -> [Option<usize>; 3],
        dual: bool,
        capture: usize,
        limit: usize,
        w: &mut Work,
    ) -> Result<Reach, Failure> {
        let n = self.objects() + self.weights.len();
        // One source hub fans into all address spaces. Charging the
        // source at each slab instead would count a target reached
        // through two paths twice.
        let mut hubs = Vec::new();
        if dual {
            hubs.reserve_exact(sources.len());
            w.buffered += sources.len() as u64;
            for &(s, _) in sources {
                hubs.push(views(s, w).map(|r| {
                    r.and_then(|i| slab(&self.boundaries, i))
                        .unwrap_or(usize::MAX)
                }));
            }
        }
        let mut graph = Solver::build(
            n + hubs.len(),
            capture,
            limit,
            |emit| {
                self.enumerate(emit);
                for (i, pair) in hubs.iter().enumerate() {
                    for &target in pair {
                        if target != usize::MAX {
                            emit(n + i, self.base + target);
                        }
                    }
                }
            },
            w,
        )?;
        for (i, &(s, weight)) in sources.iter().enumerate() {
            if weight > 0 {
                if dual {
                    graph.add_source(n + i, weight);
                } else if let Some(id) = views(s, w)[0].and_then(|r| slab(&self.boundaries, r)) {
                    graph.add_source(self.base + id, weight);
                }
            }
        }
        for (v, &weight) in self.weights.iter().enumerate() {
            graph.add_target(self.objects() + v, weight);
        }
        let (count, flow) = graph.solve(w)?;
        Ok(Reach {
            count,
            tokens: self.tokens,
            heads: self.spans.len(),
            slabs: self.boundaries.len() - 1,
            classes: self.weights.len(),
            bridges: self.bridges.len(),
            flow,
        })
    }
}
