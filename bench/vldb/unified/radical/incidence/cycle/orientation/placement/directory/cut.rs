//! Weighted mixed-directory cut. An incidence reaches the input
//! side of a leaf and an implication returns from its output side.
//! The same two implications propagate between adjacent levels.
use super::{bit, line_count, network::Residual, quote::Quote, Planning, Shape, Table, LINE_PRICE};
const SOURCE: usize = 0;
const SINK: usize = 1;
const INF: u64 = u64::MAX;
const FIRST: usize = 2;

pub(super) struct Cut {
    n: usize,
    shape: Option<Shape>,
    net: Residual,
    hits: Table<u64>,
    service: u64,
    fixed: u64,
    rate: u64,
}

impl Cut {
    fn limits(n: usize, shape: Option<Shape>) -> [usize; 3] {
        let lines = line_count(n);
        let mut nodes = FIRST + n + lines;
        let mut arcs = 3 * n + lines;
        let mut counts = 0;
        if let Some(tree) = shape {
            counts = tree.nodes();
            nodes += 2 * counts;
            arcs += 2 * n + 3 * counts - 2 * tree.roots();
        }
        [nodes, arcs, counts]
    }
    pub fn bound(n: usize, shape: Option<Shape>) -> usize {
        let [nodes, arcs, counts] = Self::limits(n, shape);
        Residual::bound(nodes, arcs) + 8 * (counts + n.div_ceil(64))
    }
    pub fn new(n: usize, shape: Option<Shape>, rent: u16) -> Self {
        let [nodes, arcs, counts] = Self::limits(n, shape);
        let words = n.div_ceil(64);
        let clears = 8 * (words + line_count(n).div_ceil(64));
        // Two visited and dirty maps, per-slot visits, dense tags
        // initialized once and one invalidation per tag line.
        let constant = 2 * (24 * n + clears) + 8 * words + 64 * words.div_ceil(8);
        Self {
            n,
            shape,
            net: Residual::allocate(nodes, arcs),
            hits: Table::filled(counts, 0),
            service: 0,
            fixed: constant as u64,
            rate: u64::from(rent),
        }
    }
    fn node(&self, i: usize) -> usize {
        FIRST + self.n + line_count(self.n) + 2 * i
    }
    pub fn access(&mut self, slot: usize, weight: u32) {
        let count = u64::from(weight);
        self.service += count;
        if self.shape.is_some() && weight != 0 {
            let pos = slot / 64;
            self.hits.set(pos, self.hits.get(pos) + count);
        }
    }
    pub fn group(&mut self, path: &[usize], q: &Quote) {
        let g = FIRST + path[0];
        let [ordinary, turned] = q.direction;
        self.fixed += 8 + ordinary.min(turned);
        if ordinary > turned {
            self.net.arc(SOURCE, g, ordinary - turned);
        } else if ordinary < turned {
            self.net.arc(g, SINK, turned - ordinary);
        }
        for &line in q.lines() {
            self.net.arc(g, FIRST + self.n + line, INF);
        }
        if self.shape.is_some() {
            for &slot in path {
                let leaf = self.node(slot / 64);
                self.net.arc(g, leaf, INF);
                self.net.arc(leaf + 1, g, INF);
            }
        }
        if path.len() > 2 {
            self.access(path[0], 1);
        }
    }
    fn layers(&mut self, tree: Shape) {
        let base = 8 * self.n.div_ceil(64) + 4 * tree.nodes() - 2 * tree.roots();
        self.fixed += base as u64 + 4 * tree.roots() as u64 * (1 + self.rate) + 4 * self.service;
        for i in tree.level(0) {
            let u = self.node(i);
            let amount = 8 * (2 + self.rate + self.hits.get(i));
            self.net.arc(u, u + 1, amount);
        }
        for d in 1..=tree.depth() {
            for i in tree.level(d) {
                let u = self.node(i);
                let children = tree.children(d, i);
                let mut mass = 0;
                for j in children.clone() {
                    let a = self.node(j);
                    self.net.arc(a, u, INF);
                    self.net.arc(u + 1, a + 1, INF);
                    mass += self.hits.get(j);
                }
                self.hits.set(i, mass);
                let amount = 4 * (children.len() as u64 * (1 + self.rate) + mass);
                self.net.arc(u, u + 1, amount);
            }
        }
    }
    pub fn solve(mut self, stats: &mut Planning) -> (u64, Vec<u64>) {
        if let Some(tree) = self.shape {
            self.layers(tree);
        } else {
            self.fixed += 8 * self.service + 8 * self.rate * self.n.div_ceil(64) as u64;
        }
        for i in 0..line_count(self.n) {
            self.net.arc(FIRST + self.n + i, SINK, LINE_PRICE);
        }
        let flow = self.net.max_flow();
        let mut tags = Table::filled(self.n.div_ceil(64), 0);
        for i in 0..self.n {
            if self.net.reached(FIRST + i) {
                tags.set(i / 64, tags.get(i / 64) | bit(i));
                stats.selected += 1;
            }
        }
        let (size, traffic, arcs, searches, visits) = self.net.report();
        stats.arcs = arcs;
        stats.searches = searches;
        stats.visits = visits;
        stats.peak += size + tags.bytes() + self.hits.bytes();
        stats.vectors += traffic + tags.traffic() + self.hits.traffic();
        (self.fixed + flow, tags.take())
    }
}
