//! One occurrence interval gives both Boolean matrix products. A
//! target's source ranks increase strictly, so intervals retain
//! exact edge counts while recursively testing coordinate planes.
use super::{choice::MAX_BITS, stream::Stream, Bands};
use crate::{
    adaptive::packed::{lower, ones},
    contract::Work,
};
use std::ops::Range;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Expansion {
    Neighbors,
    Split,
    Exact,
    Density,
}

#[derive(Default)]
pub(crate) struct Flow {
    pub(crate) words: u64,
    pub(crate) budget: u64,
    pub(crate) terminals: u64,
    pub(crate) tested: u64,
    pub(crate) direct: u64,
    pub(crate) complete: u64,
    pub(crate) pruned: u64,
    pub(crate) thresholds: u64,
    pub(crate) entries: u64,
}

#[derive(Default, Clone)]
struct Block {
    tag: usize,
    read: u16,
    values: [u64; MAX_BITS],
}

struct Planes<'a> {
    source: &'a Stream,
    cache: Vec<Block>,
}

impl Planes<'_> {
    /// Each segment has at most 2^b positions. The ring holds its
    /// entire footprint plus the possibly shared boundary word.
    fn split(&mut self, span: Range<usize>, bit: usize, cost: &mut Flow) -> usize {
        lower(span.start, span.end, |at| {
            let block = at / 64;
            let slot = block % self.cache.len();
            let current = &mut self.cache[slot];
            if current.tag != block {
                current.tag = block;
                current.read = 0;
            }
            if current.read & (1 << bit) == 0 {
                current.read |= 1 << bit;
                current.values[bit] = self.source.plane(block, bit);
                cost.words += 1;
            }
            (current.values[bit] >> (at % 64)) & 1 == 0
        })
    }
}

#[derive(Clone, Copy)]
struct Node {
    rows: usize,
    possible: u64,
    certain: u64,
    reverse: u64,
}

impl Node {
    const EMPTY: Self = Self {
        rows: 0,
        possible: 0,
        certain: u64::MAX,
        reverse: u64::MAX,
    };

    fn parent(a: Self, b: Self) -> Self {
        Self {
            rows: a.rows + b.rows,
            possible: a.possible | b.possible,
            certain: a.certain & b.certain,
            reverse: a.reverse & b.reverse,
        }
    }
}

#[derive(Default)]
struct Tree {
    nodes: Vec<Node>,
    population: Vec<[u64; MAX_BITS + 1]>,
}

impl Tree {
    fn reset(&mut self, bits: usize, forward: &[u64], reverse: u64, counts: bool, w: &mut Work) {
        let n = 1 << bits;
        self.nodes.resize(2 * n, Node::EMPTY);
        self.nodes[n..].fill(Node::EMPTY);
        for (node, &mask) in self.nodes[n..].iter_mut().zip(forward) {
            *node = Node {
                rows: 1,
                possible: mask,
                certain: mask,
                reverse: 0,
            };
        }
        for i in (1..n).rev() {
            self.nodes[i] = Node::parent(self.nodes[2 * i], self.nodes[2 * i + 1]);
        }
        self.nodes[1].reverse = reverse;
        w.buffered += (2 * n) as u64;
        if counts {
            self.population.resize(2 * n, [0; MAX_BITS + 1]);
            w.buffered += (2 * n) as u64;
            for i in n..2 * n {
                self.population[i][0] = self.nodes[i].possible;
            }
            for i in (1..n).rev() {
                let height = bits - i.ilog2() as usize;
                let mut carry = 0;
                for k in 0..height {
                    let a = self.population[2 * i][k];
                    let b = self.population[2 * i + 1][k];
                    self.population[i][k] = a ^ b ^ carry;
                    carry = (a & b) | (carry & (a ^ b));
                }
                self.population[i][height] = carry;
            }
        }
    }

    /// Return the lanes with strictly more than n selected rows.
    fn above(&self, i: usize, bits: usize, n: usize) -> u64 {
        let mut greater = 0;
        for (j, &bit) in self.population[i][..=bits].iter().enumerate() {
            if n & (1 << j) == 0 {
                greater |= bit;
            } else {
                greater &= bit;
            }
        }
        greater
    }

    fn finish(&mut self, out: &mut [u64]) {
        let n = self.nodes.len() / 2;
        for i in 1..n {
            let all = self.nodes[i].reverse;
            self.nodes[2 * i].reverse |= all;
            self.nodes[2 * i + 1].reverse |= all;
        }
        for (dest, node) in out.iter_mut().zip(&self.nodes[n..]) {
            *dest |= node.reverse;
        }
    }
}

struct Segment<'a, 'b> {
    mode: Expansion,
    planes: &'a mut Planes<'b>,
    forward: &'a mut u64,
    cost: &'a mut Flow,
}

impl Tree {
    fn project(
        &mut self,
        session: &mut Segment<'_, '_>,
        i: usize,
        bits: usize,
        span: Range<usize>,
        mut reverse: u64,
    ) {
        if span.is_empty() {
            return;
        }
        let Segment {
            mode,
            planes,
            forward,
            cost,
        } = session;
        let n = self.nodes[i];
        let degree = span.len();
        debug_assert!(degree <= n.rows);
        cost.tested += 1;
        if bits == 0 || (*mode != Expansion::Split && n.rows == degree) {
            **forward |= n.possible;
            self.nodes[i].reverse |= reverse;
            if bits == 0 {
                cost.direct += 1;
            } else {
                cost.complete += degree as u64;
            }
            return;
        }
        if *mode != Expansion::Split {
            **forward |= n.certain;
            if *mode == Expansion::Density && degree > 1 && n.possible & !**forward != 0 {
                let guaranteed = self.above(i, bits, n.rows - degree);
                cost.thresholds += u64::from((guaranteed & !**forward).count_ones());
                **forward |= guaranteed;
            }
            reverse &= !n.reverse;
            if reverse == 0 && n.possible & !**forward == 0 {
                cost.pruned += degree as u64;
                return;
            }
        }
        let at = if n.rows <= 1 << (bits - 1) {
            span.end
        } else {
            planes.split(span.clone(), bits - 1, cost)
        };
        self.project(session, 2 * i, bits - 1, span.start..at, reverse);
        self.project(session, 2 * i + 1, bits - 1, at..span.end, reverse);
        self.nodes[i].reverse |= self.nodes[2 * i].reverse & self.nodes[2 * i + 1].reverse;
    }
}

impl Bands {
    pub(in super::super) fn transfer(
        &self,
        front: [&[u64]; 2],
        out: [&mut [u64]; 2],
        mode: Expansion,
        w: &mut Work,
        cost: &mut Flow,
    ) {
        let [forward, reverse] = front;
        let [dest, origins] = out;
        let width = 1usize << self.bits;
        let mut planes = Planes {
            source: &self.data,
            cache: vec![Block::default(); 1 + width.div_ceil(64)],
        };
        w.buffered += planes.cache.len() as u64;
        let blocks = self.data.blocks();
        let words = blocks.len() as u64;
        let before = cost.words;
        let mut terminals = blocks
            .enumerate()
            .flat_map(|(i, b)| ones(b[0]).map(move |j| 64 * i + j + 1));
        let mut tree = Tree::default();
        let mut columns = Vec::new();
        let mut keys = self.targets.sweep(w);
        let mut first = 0;
        let mut occurrence = 0;
        for (group, extra) in self.distinct.0.sweep(w).enumerate() {
            let stop = group + 1 + extra as usize;
            columns.clear();
            columns.extend(keys.by_ref().take(stop - first).map(|id| id as usize));
            w.buffered += columns.len() as u64;
            first = stop;
            let base = group * width;
            let end = forward.len().min(base + width);
            // Every local source has an incident target in this band.
            let universal = if mode == Expansion::Split {
                0
            } else {
                columns.iter().fold(u64::MAX, |m, &y| m & reverse[y])
            };
            tree.reset(
                self.bits,
                &forward[base..end],
                universal,
                mode == Expansion::Density,
                w,
            );
            for &y in &columns {
                let last = terminals.next().unwrap();
                let mut segment = Segment {
                    mode,
                    planes: &mut planes,
                    forward: &mut dest[y],
                    cost,
                };
                tree.project(&mut segment, 1, self.bits, occurrence..last, reverse[y]);
                occurrence = last;
            }
            tree.finish(&mut origins[base..end]);
        }
        debug_assert!(terminals.next().is_none() && keys.next().is_none());
        let inspected = cost.words - before;
        assert!(inspected <= words * self.bits as u64);
        cost.entries += occurrence as u64;
        cost.terminals += words;
        cost.budget += words * self.bits as u64;
        w.read_bytes += 1 + 8 * (words + inspected);
    }
}
