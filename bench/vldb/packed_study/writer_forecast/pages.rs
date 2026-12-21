//! Count exchanges and vector batches on the same sequence of granted
//! page counts. There is no payload, directory, writer or snapshot here.
use super::{ENTRY, MAX_PAGES, PAGE_SIZE};
use std::array;

const VIEWS: usize = 64;
const LABELS: [&str; 6] = [
    "adjacent", "preserve", "first", "dyadic", "deferred", "pages",
];

/// Bit i at height k represents the entire aligned interval of length
/// 2^k. This tree is updated by child membership, independently of the
/// engine's masks for eligible 16-page groups.
struct FreeTree([[u64; MAX_PAGES.div_ceil(64)]; 4]);

impl FreeTree {
    fn new() -> Self {
        let mut tree = Self(Default::default());
        for page in 0..MAX_PAGES {
            tree.release(page);
        }
        tree
    }

    fn release(&mut self, mut pos: usize) {
        for layer in &mut self.0 {
            let word = &mut layer[pos / 64];
            let bit = 1 << (pos % 64);
            assert_eq!(*word & bit, 0);
            *word |= bit;
            let pair = 3 << (pos & 62);
            if *word & pair != pair {
                break;
            }
            pos /= 2;
        }
    }

    fn take(&mut self, tail: Option<usize>, prefer: bool) -> usize {
        let next = tail
            .map(|x| x + 1)
            .filter(|&i| i < MAX_PAGES && self.0[0][i / 64] & (1 << (i % 64)) != 0);
        let page = next.unwrap_or_else(|| {
            for level in (0..=if prefer { 3 } else { 0 }).rev() {
                if let Some((index, word)) = self.0[level]
                    .iter()
                    .enumerate()
                    .find(|&(_, &word)| word != 0)
                {
                    return (64 * index + word.trailing_zeros() as usize) << level;
                }
            }
            panic!("empty forecast arena")
        });
        assert!(page < MAX_PAGES);
        let mut pos = page;
        for layer in &mut self.0 {
            layer[pos / 64] &= !(1 << (pos % 64));
            pos /= 2;
        }
        page
    }
}

struct Permutation {
    positions: [usize; MAX_PAGES],
    labels: [usize; MAX_PAGES],
    histogram: [usize; MAX_PAGES],
    swaps: usize,
    still: usize,
}

impl Permutation {
    fn gather(&mut self, chain: &[usize]) {
        let mut first = 0;
        for (i, &label) in chain.iter().enumerate() {
            if let Some(begin) = self.positions[label]
                .checked_sub(i)
                .filter(|&p| p + chain.len() <= MAX_PAGES)
            {
                self.histogram[begin] += 1;
                if self.histogram[begin] > self.histogram[first]
                    || self.histogram[begin] == self.histogram[first] && begin < first
                {
                    first = begin;
                }
            }
        }
        let previous = self.swaps;
        for (i, &label) in chain.iter().enumerate() {
            let dest = i + first;
            let from = self.positions[label];
            if from != dest {
                let other = self.labels[dest];
                self.labels.swap(dest, from);
                self.positions.swap(label, other);
                self.swaps += 1;
            }
        }
        self.still += usize::from(previous == self.swaps);
        self.histogram.fill(0);
    }
}

#[derive(Default)]
struct Vector {
    views: usize,
    longest: usize,
    batches: usize,
}

impl Vector {
    fn retire(&mut self, views: usize) {
        assert!(views > 0 && views <= MAX_PAGES);
        self.views += views;
        self.longest = self.longest.max(views);
        self.batches += views.div_ceil(VIEWS);
    }
}

#[derive(Default)]
pub(super) struct Prefix {
    parts: [[Vec<usize>; 5]; 2],
    body: usize,
    entries: usize,
}

impl Prefix {
    pub(super) fn spans(&self) -> [usize; 2] {
        [self.body, self.entries]
    }

    pub(super) fn after(&self, n: usize) -> usize {
        (self.body + n).div_ceil(PAGE_SIZE) + (self.entries + ENTRY).div_ceil(PAGE_SIZE)
    }

    pub(super) fn used(&self) -> usize {
        self.body.div_ceil(PAGE_SIZE) + self.entries.div_ceil(PAGE_SIZE)
    }
}

pub(super) struct Layouts {
    lists: [Vec<usize>; 2],
    contiguous: [FreeTree; 3],
    permutation: Permutation,
    views: [Vector; 6],
    granted: usize,
    released: usize,
}

impl Layouts {
    pub(super) fn new() -> Self {
        Self {
            lists: array::from_fn(|_| (0..MAX_PAGES).rev().collect()),
            contiguous: array::from_fn(|_| FreeTree::new()),
            permutation: Permutation {
                positions: array::from_fn(|i| i),
                labels: array::from_fn(|i| i),
                histogram: [0; MAX_PAGES],
                swaps: 0,
                still: 0,
            },
            views: Default::default(),
            granted: 0,
            released: 0,
        }
    }

    pub(super) fn append(&mut self, prefix: &mut Prefix, n: usize) {
        prefix.body += n;
        prefix.entries += ENTRY;
        for (spans, length) in prefix.parts.iter_mut().zip([prefix.body, prefix.entries]) {
            while spans[0].len() < length.div_ceil(PAGE_SIZE) {
                for (chain, available) in spans.iter_mut().zip(&mut self.lists) {
                    chain.push(available.pop().unwrap());
                }
                for (policy, (chain, free)) in
                    spans[2..].iter_mut().zip(&mut self.contiguous).enumerate()
                {
                    let dyadic = policy == 1 || policy == 2 && !chain.is_empty();
                    let label = free.take(chain.last().copied(), dyadic);
                    chain.push(label);
                }
                self.granted += 1;
            }
        }
    }

    pub(super) fn retire(&mut self, prefix: &mut Prefix) {
        for spans in &mut prefix.parts {
            self.permutation.gather(&spans[0]);
            self.released += spans[0].len();
            self.views[5].retire(spans[0].len());
            for (meter, chain) in self.views.iter_mut().zip(spans.iter()) {
                meter.retire(1 + chain.windows(2).filter(|p| p[1] != p[0] + 1).count());
            }
            self.lists[0].append(&mut spans[0]);
            self.lists[1].extend(spans[1].drain(..).rev());
            for (chain, free) in spans[2..].iter_mut().zip(&mut self.contiguous) {
                for label in chain.drain(..) {
                    free.release(label);
                }
            }
        }
        prefix.body = 0;
        prefix.entries = 0;
    }

    fn verify(&mut self, grants: usize, spans: usize) {
        assert_eq!(self.granted, self.released);
        assert_eq!(grants, self.granted);
        for tree in &self.contiguous {
            assert_eq!(tree.0, FreeTree::new().0);
        }
        for labels in &mut self.lists {
            labels.sort_unstable();
            assert!(labels.iter().copied().eq(0..MAX_PAGES));
        }
        let p = &self.permutation;
        assert!(
            p.labels
                .iter()
                .enumerate()
                .all(|(i, &x)| p.positions[x] == i)
        );
        assert!(p.swaps <= grants && p.still <= spans);
        for v in &self.views {
            assert!(v.batches >= spans && v.batches <= spans + (grants - spans) / VIEWS);
        }
    }

    pub(super) fn dyadic(mut self, grants: usize, spans: usize) -> [usize; 3] {
        self.verify(grants, spans);
        let v = &self.views[3];
        [v.views, v.longest, v.batches]
    }

    pub(super) fn print(mut self, scenario: &str, grants: usize, spans: usize) {
        self.verify(grants, spans);
        let p = self.permutation;
        println!(
            "output_gather scenario={scenario} swaps={} stationary={} moved={}",
            p.swaps,
            p.still,
            p.swaps * 2 * PAGE_SIZE
        );
        for (mode, v) in LABELS.into_iter().zip(self.views) {
            println!(
                "output_vector scenario={scenario} mode={mode} views={} longest={} batches={}",
                v.views, v.longest, v.batches
            );
        }
    }
}
