//! Reuse exactly one word slice. A light predicate keeps two words
//! per run. A heavy one needs the whole slice as a slot bitmap.
//! All scratch loads and stores, including initial zeroing, are charged.
use super::{invalid, Points, Sweep, Work};
use std::{io, ops::Range};

pub(super) enum Labels {
    Consecutive(Range<usize>),
    Stored(usize),
}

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
    pub fn capacity(&self) -> usize {
        self.words.len() / 2
    }
    pub fn fits(&self, runs: usize) -> bool {
        runs <= self.capacity()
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
    pub fn stage_opposite(&mut self, k: usize, y: usize, slots: Range<usize>) {
        self.put(2 * k, y as u64);
        self.stage(k, slots);
    }
    fn less(&mut self, a: usize, b: usize) -> bool {
        self.comparisons += 1;
        let (x, y) = (self.load(2 * a), self.load(2 * b));
        x < y || (x == y && self.load(2 * a + 1) < self.load(2 * b + 1))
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
        labels: Labels,
        w: &mut Work,
        mut emit: impl FnMut(usize, usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        let mut n = match &labels {
            Labels::Consecutive(ids) => ids.len(),
            Labels::Stored(len) => *len,
        };
        for k in 0..n {
            let y = match &labels {
                Labels::Consecutive(ids) => ids.start + k,
                Labels::Stored(_) => self.load(2 * k) as usize,
            };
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

    /// A small subject sorts pairs of (object,PO label). For a fixed
    /// object, label order is predicate order. The object is a full ID.
    pub fn order(
        &mut self,
        slots: Range<usize>,
        w: &mut Work,
        mut key: impl FnMut(usize, &mut Work) -> (u64, usize),
        mut emit: impl FnMut(u64, usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        let n = slots.len();
        for (k, i) in slots.enumerate() {
            let (object, y) = key(i, w);
            self.put(2 * k, object);
            self.put(2 * k + 1, y as u64);
        }
        for k in (0..n / 2).rev() {
            self.sift(k, n);
        }
        for end in (0..n).rev() {
            emit(self.load(0), self.load(1) as usize, w)?;
            if end != 0 {
                self.swap(0, end);
                self.sift(0, end);
            }
        }
        Ok(())
    }

    pub fn clear(&mut self, n: usize) -> io::Result<()> {
        let need = n.div_ceil(64);
        if need > self.words.len() {
            return Err(invalid());
        }
        self.words[..need].fill(0);
        self.stores += need as u64;
        Ok(())
    }
    pub fn mark(&mut self, i: usize) {
        let marked = self.load(i / 64);
        self.put(i / 64, marked | (1 << (i % 64)));
    }
    pub fn contains(&mut self, i: usize) -> bool {
        self.load(i / 64) & (1 << (i % 64)) != 0
    }
    /// Distinct posting slots map to distinct local slots. Recover
    /// the label of each set bit in ascending local order.
    pub fn drain(
        &mut self,
        points: &Points,
        w: &mut Work,
        mut emit: impl FnMut(usize, usize, &mut Work) -> io::Result<()>,
    ) -> io::Result<()> {
        if self.words.len() != points.len().div_ceil(64) {
            return Err(invalid());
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
