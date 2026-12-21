use super::super::{bits::Span, Relation};
use super::{certificates, Terminals};
use crate::contract::{Order, Triple, Work};
use std::{cmp::Reverse, collections::BinaryHeap};

struct Filter {
    order: Order,
    fixed: [Option<u64>; 3],
    axis: Option<usize>,
    band: (u64, Option<u64>),
}

impl Filter {
    fn new(order: Order, prefix: &[u64], band: (u64, Option<u64>)) -> Self {
        let mut fixed = [None; 3];
        for (&j, &v) in order.iter().zip(prefix) {
            fixed[j] = Some(v);
        }
        Self {
            order,
            fixed,
            axis: order.get(prefix.len()).copied(),
            band,
        }
    }

    fn accepts(&self, i: usize, value: u64) -> bool {
        self.fixed[i].is_none_or(|x| x == value)
            && (self.axis != Some(i)
                || (self.band.0 <= value && self.band.1.is_none_or(|v| value < v)))
    }

    fn range(&self, index: &Terminals, w: &mut Work) -> Span {
        let end = index.subjects.len();
        if let Some(s) = self.fixed[0] {
            return index.subjects.lookup(s, w).map_or(0..0, |v| v..v + 1);
        }
        if self.axis == Some(0) {
            return index.subjects.lower(self.band.0, w)
                ..self.band.1.map_or(end, |u| index.subjects.lower(u, w));
        }
        0..end
    }

    fn rows(&self, index: &Terminals, w: &mut Work) -> Span {
        if let Some(o) = self.fixed[2].filter(|_| certificates()) {
            let end = o
                .checked_add(1)
                .map_or(index.rows.len(), |x| index.at([x, 0], w));
            index.at([o, 0], w)..end
        } else {
            0..index.rows.len()
        }
    }

    fn key(&self, row: Triple) -> Triple {
        self.order.map(|i| row[i])
    }

    fn canonical(&self, key: Triple) -> Triple {
        let mut t = [0; 3];
        for (i, j) in self.order.into_iter().enumerate() {
            t[j] = key[i];
        }
        t
    }
}

/// Each promoted OP row is already sorted under every logical order
/// because only S varies. Merge at most one live head per row.
struct Cursor<'a> {
    leaves: &'a Terminals,
    filter: Filter,
    end: usize,
    heap: BinaryHeap<Reverse<(Triple, usize, usize)>>,
}

impl<'a> Cursor<'a> {
    fn new(leaves: &'a Terminals, filter: Filter, w: &mut Work) -> Self {
        let range = filter.range(leaves, w);
        let mut cursor = Self {
            leaves,
            filter,
            end: range.end,
            heap: BinaryHeap::new(),
        };
        if !range.is_empty() {
            for i in cursor.filter.rows(leaves, w) {
                let r = &leaves.rows[i];
                w.read_bytes += leaves.row_bytes();
                if cursor.filter.accepts(2, r.key[0]) && cursor.filter.accepts(1, r.key[1]) {
                    cursor.push(i, range.start, w);
                }
            }
        }
        cursor
    }

    fn push(&mut self, i: usize, start: usize, w: &mut Work) {
        if start >= self.end {
            return;
        }
        let row = &self.leaves.rows[i];
        let Some(s) = row.bits.next_one(start, w) else {
            return;
        };
        if s >= self.end {
            return;
        }
        w.read_bytes += self.leaves.row_bytes();
        let [o, p] = row.key;
        let key = self.filter.key([self.leaves.subjects.get(s, w), p, o]);
        self.heap.push(Reverse((key, i, s)));
        w.buffered += 1;
        w.sorted += 1;
        w.decoded += 1;
    }

    fn flush(
        &mut self,
        before: Option<Triple>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        while let Some(&Reverse((key, i, s))) = self.heap.peek() {
            if before.is_some_and(|limit| limit <= key) {
                break;
            }
            if !emit(self.filter.canonical(key)) {
                return false;
            }
            self.heap.pop();
            self.push(i, s + 1, w);
        }
        true
    }
}

pub(super) fn charge(w: &mut Work, other: Work) {
    w.read_bytes += other.read_bytes;
    w.buffered += other.buffered;
    w.decoded += other.decoded;
    w.sorted += other.sorted;
}

impl Terminals {
    pub(in super::super) fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        let filter = Filter::new(order, prefix, (0, None));
        let r = filter.range(self, w);
        if r.is_empty() {
            return 0;
        }
        if let Some(directory) = &self.directory {
            if filter.fixed[0].is_some() && filter.fixed[2].is_none() {
                w.read_bytes += 16;
                return if filter.accepts(1, self.rows[0].key[1]) {
                    directory.get(r.start, w).0 as u64
                } else {
                    0
                };
            }
        }
        if certificates() {
            if let [s, Some(p), Some(o)] = filter.fixed {
                return self.lookup([o, p], w).map_or(0, |bits| {
                    if s.is_some() {
                        bits.test(r.start, w) as u64
                    } else {
                        bits.ones() as u64
                    }
                });
            }
            if filter.fixed[0].is_some()
                && filter.fixed[2].is_none()
                && r.start < self.complete_until
            {
                w.read_bytes += 16;
                return if filter.accepts(1, self.rows[0].key[1]) {
                    self.rows.len() as u64
                } else {
                    0
                };
            }
        }
        let mut n = 0;
        for row in &self.rows[filter.rows(self, w)] {
            w.read_bytes += self.row_bytes();
            if filter.accepts(2, row.key[0]) && filter.accepts(1, row.key[1]) {
                n += if filter.fixed[0].is_some() {
                    row.bits.test(r.start, w) as u64
                } else {
                    row.bits.ones() as u64
                };
            }
        }
        n
    }

    pub(in super::super) fn seek(
        &self,
        base: &Relation,
        order: Order,
        prefix: &[u64],
        lo: u64,
        w: &mut Work,
    ) -> Option<Triple> {
        let filter = Filter::new(order, prefix, (lo, None));
        if prefix.len() == 2 && order[2] == 0 {
            let o = filter.fixed[2]?;
            let p = filter.fixed[1]?;
            if let Some(bits) = self.lookup([o, p], w) {
                let s = bits.next_one(self.subjects.lower(lo, w), w)?;
                w.decoded += 1;
                return Some([self.subjects.get(s, w), p, o]);
            }
            return base.base_seek(order, prefix, lo, w);
        }
        let cold = base.base_seek(order, prefix, lo, w);
        let r = filter.range(self, w);
        if r.is_empty() {
            return cold;
        }
        if certificates() && prefix.len() == 2 && order[2] == 2 {
            let first = self.at([lo, 0], w);
            for row in &self.rows[first..] {
                w.read_bytes += self.row_bytes();
                let [o, p] = row.key;
                if cold.is_some_and(|t| t[2] <= o) {
                    break;
                }
                if filter.fixed[1] == Some(p)
                    && (r.start < self.complete_until || row.bits.test(r.start, w))
                {
                    w.decoded += 1;
                    return Some([filter.fixed[0]?, p, o]);
                }
            }
            return cold;
        }
        let mut first = cold.map(|row| filter.key(row));
        for row in &self.rows[filter.rows(self, w)] {
            w.read_bytes += self.row_bytes();
            let [o, p] = row.key;
            if !filter.accepts(1, p) || !filter.accepts(2, o) {
                continue;
            }
            if let Some(s) = row.bits.next_one(r.start, w).filter(|&s| s < r.end) {
                let candidate = filter.key([self.subjects.get(s, w), p, o]);
                w.decoded += 1;
                first = Some(first.map_or(candidate, |old| old.min(candidate)));
            }
        }
        first.map(|key| filter.canonical(key))
    }

    pub(in super::super) fn visit(
        &self,
        base: &Relation,
        order: Order,
        prefix: &[u64],
        band: (u64, Option<u64>),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if band.1.is_some_and(|hi| band.0 >= hi) {
            return;
        }
        let filter = Filter::new(order, prefix, band);
        let mut cursor = Cursor::new(self, filter, w);
        let mut more = true;
        let mut extra = Work::default();
        base.base_visit(order, prefix, band.0, band.1, w, &mut |row| {
            more = cursor.flush(Some(order.map(|j| row[j])), &mut extra, emit) && emit(row);
            more
        });
        charge(w, extra);
        if more {
            cursor.flush(None, w, emit);
        }
    }
}
