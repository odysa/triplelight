//! Reuse exactly one word slice. A light predicate keeps two words
//! per run. A heavy one needs the whole slice as a slot bitmap.
//! All scratch loads and stores, including initial zeroing, are charged.
use super::{invalid, Points, Sweep, Work};
use std::{io, ops::Range};

pub(super) struct Workspace {
    words: Vec<u64>,
    loads: u64,
    stores: u64,
    comparisons: u64,
}

fn pair(first: usize, second: usize) -> u64 {
    debug_assert!(first <= u32::MAX as usize && second <= u32::MAX as usize);
    ((first as u64) << 32) | second as u64
}
fn unpack(word: u64) -> (usize, usize) {
    ((word >> 32) as usize, word as u32 as usize)
}

impl Workspace {
    pub fn new(n: usize, labels: usize) -> Self {
        let len = n.div_ceil(64).min(2 * labels);
        Self {
            words: vec![0; len],
            loads: 0,
            stores: len as u64,
            comparisons: 0,
        }
    }
    pub fn finish(self, bill: &mut Sweep) {
        bill.scratch = self.words.len() * 8;
        bill.loads = self.loads;
        bill.stores = self.stores;
        bill.comparisons = self.comparisons;
    }
    pub fn fits(&self, runs: usize) -> bool {
        2 * runs <= self.words.len()
    }
    fn load(&mut self, i: usize) -> u64 {
        self.loads += 1;
        self.words[i]
    }
    fn put(&mut self, i: usize, x: u64) {
        self.stores += 1;
        self.words[i] = x;
    }
    /// Before a predicate closes only posting boundaries are needed.
    /// The bounded prefix can be discarded upon overflow since the
    /// entire predicate occupies one interval in posting order.
    pub fn stage(&mut self, k: usize, slots: Range<usize>) {
        self.put(2 * k + 1, pair(slots.start, slots.end));
    }
    fn less(&mut self, a: usize, b: usize) -> bool {
        self.comparisons += 1;
        self.load(2 * a) < self.load(2 * b)
    }
    fn swap(&mut self, a: usize, b: usize) {
        self.loads += 4;
        self.stores += 4;
        self.words.swap(2 * a, 2 * b);
        self.words.swap(2 * a + 1, 2 * b + 1);
    }
    fn sift(&mut self, mut i: usize, n: usize) {
        while 2 * i + 1 < n {
            let mut j = 2 * i + 1;
            if j + 1 < n && self.less(j + 1, j) {
                j += 1;
            }
            if !self.less(j, i) {
                break;
            }
            self.swap(i, j);
            i = j;
        }
    }

    /// The head packs (local slot, PO label) followed by (cursor,end).
    /// Head replacement can only increase the key, so sift down once.
    pub fn merge(
        &mut self,
        points: &Points,
        labels: Range<usize>,
        w: &mut Work,
        mut emit: impl FnMut(usize, usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut n = labels.len();
        for (k, y) in labels.enumerate() {
            let (start, end) = unpack(self.load(2 * k + 1));
            let i = points.local(start, w);
            self.put(2 * k, pair(i, y));
            self.put(2 * k + 1, pair(start + 1, end));
        }
        for k in (0..n / 2).rev() {
            self.sift(k, n);
        }
        while n > 0 {
            let (slot, label) = unpack(self.load(0));
            emit(slot, label, w)?;
            let (j, end) = unpack(self.load(1));
            if j == end {
                n -= 1;
                if n != 0 {
                    self.swap(0, n);
                }
            } else {
                let next = points.local(j, w);
                self.put(0, pair(next, label));
                self.put(1, pair(j + 1, end));
            }
            self.sift(0, n);
        }
        Ok(())
    }

    /// No per-subject table. Distinct posting slots map to distinct
    /// local slots. Iterate set bits in ascending local order.
    pub fn scatter(
        &mut self,
        points: &Points,
        slots: Range<usize>,
        w: &mut Work,
        mut emit: impl FnMut(usize, usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        if self.words.len() != points.len().div_ceil(64) {
            return Err(invalid());
        }
        self.words.fill(0);
        self.stores += self.words.len() as u64;
        for j in slots {
            let i = points.local(j, w);
            let marked = self.load(i / 64);
            self.put(i / 64, marked | (1 << (i % 64)));
        }
        for k in 0..self.words.len() {
            let mut bits = self.load(k);
            while bits != 0 {
                let i = 64 * k + bits.trailing_zeros() as usize;
                let y = points.value(0, i, w);
                emit(i, y, w)?;
                bits &= bits - 1;
            }
        }
        Ok(())
    }
}
