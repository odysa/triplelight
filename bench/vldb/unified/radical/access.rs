//! Subject-first order visits all productions containing the rank. Label-first
//! order reads the grammar intervals. Interleaved orders merge streams.
use super::{partition, run, Relation, Tail};
use crate::contract::{Order, Triple, Work};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::ops::Range;

#[derive(Clone, Copy)]
struct Window {
    low: u64,
    high: Option<u64>,
}
impl Window {
    const ALL: Self = Self { low: 0, high: None };
    fn has(self, x: u64) -> bool {
        x >= self.low && self.high.is_none_or(|h| x < h)
    }
}

fn push(row: Triple, w: &mut Work, emit: &mut dyn FnMut(Triple) -> bool) -> bool {
    w.decoded += 1;
    emit(row)
}

impl Relation {
    fn limits(&self, win: Window, w: &mut Work) -> Range<usize> {
        let start = if win.low == 0 {
            0
        } else {
            self.rank(win.low, w)
        };
        start..win.high.map_or(self.subjects.len(), |h| self.rank(h, w))
    }

    fn label_range(
        &self,
        axis: usize,
        fixed: Option<u64>,
        win: Window,
        w: &mut Work,
    ) -> Range<usize> {
        let key = |i, w: &mut Work| {
            let t = self.by_order(axis, i, w);
            let [p, o] = self.pair(t, w);
            if axis == 1 {
                [p, o]
            } else {
                [o, p]
            }
        };
        let n = self.p.len();
        if fixed.is_none() && win.low == 0 && win.high.is_none() {
            return 0..n;
        }
        let floor = fixed.map_or([win.low, 0], |x| [x, win.low]);
        let start = partition(0..n, |i| key(i, w) < floor);
        let end = partition(start..n, |i| {
            let [a, b] = key(i, w);
            match fixed {
                None => win.has(a),
                Some(x) => a == x && win.has(b),
            }
        });
        start..end
    }

    fn local(&self, h: usize, t: &Range<usize>, w: &mut Work) -> Range<usize> {
        let span = run(&self.by_subject, h, w);
        if span.len() < 2 {
            let hit = t.contains(&(self.local_label(span.start, w)));
            return span.start..span.start + usize::from(hit);
        }
        let start = if t.start == 0 {
            span.start
        } else {
            partition(span.clone(), |i| self.local_label(i, w) < t.start)
        };
        let end = if t.end == self.p.len() {
            span.end
        } else {
            partition(start..span.end, |i| self.local_label(i, w) < t.end)
        };
        start..end
    }

    /// Priorities (P,O) are native to the local slots. Other local orders
    /// explicitly meter reordering. Only a subject's degree is exposed.
    fn star(
        &self,
        rank: usize,
        axis: usize,
        fixed: Option<u64>,
        win: Window,
        w: &mut Work,
        emit: &mut dyn FnMut([u64; 2], &mut Work) -> bool,
    ) -> bool {
        let label = if axis == 1 {
            self.label_range(1, fixed, win, w)
        } else {
            0..self.p.len()
        };
        if label.is_empty() {
            return true;
        }
        let mut buffer = Vec::new();
        let complete = self.ranges.covering(rank, w, |id, single, w| {
            let direct = single && (axis == 1 || fixed.is_some());
            for at in self.local(id, &label, w) {
                let t = self.local_label(at, w);
                let [p, o] = self.pair(t, w);
                if axis == 2 && !fixed.map_or_else(|| win.has(o), |x| o == x && win.has(p)) {
                    continue;
                }
                if direct {
                    if !emit([p, o], w) {
                        return false;
                    }
                } else {
                    w.buffered += 1;
                    buffer.push(if axis == 1 { [p, o] } else { [o, p] });
                }
            }
            true
        });
        if !complete {
            return false;
        }
        if buffer.len() > 1 {
            w.sorted += buffer.len() as u64;
            buffer.sort_unstable();
        }
        for [a, b] in buffer {
            if !emit(if axis == 1 { [a, b] } else { [b, a] }, w) {
                return false;
            }
        }
        true
    }

    fn tails(
        &self,
        (order, prefix): Tail,
        win: Window,
        w: &mut Work,
        emit: &mut dyn FnMut(u64, &mut Work) -> bool,
    ) {
        if order[2] == 0 {
            let mut tokens = self.postings((order, prefix), w);
            let subjects = self.limits(win, w);
            if subjects.start > 0 {
                tokens.start =
                    partition(tokens.clone(), |i| self.owner(i, w).end <= subjects.start);
            }
            for at in tokens {
                let span = self.owner(at, w);
                if span.start >= subjects.end {
                    break;
                }
                for r in span.start.max(subjects.start)..span.end.min(subjects.end) {
                    let s = self.subjects.at(r, w);
                    if !emit(s, w) {
                        return;
                    }
                }
            }
        } else {
            let k = usize::from(order[0] != 0);
            if let Some(rank) = self.subject(prefix[k], w) {
                self.star(
                    rank,
                    order[1 - k],
                    Some(prefix[1 - k]),
                    win,
                    w,
                    &mut |label, w| emit(label[order[2] - 1], w),
                );
            }
        }
    }

    fn exact(&self, row: Triple, w: &mut Work) -> bool {
        let [s, p, o] = row;
        let Some(t) = self.terminal([p, o], w) else {
            return false;
        };
        let Some(rank) = self.subject(s, w) else {
            return false;
        };
        let at = run(&self.by_label, t, w);
        let i = partition(at.clone(), |i| self.owner(i, w).end <= rank);
        i < at.end && self.owner(i, w).start <= rank
    }

    pub(super) fn cardinality(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        match prefix {
            [] => self.total,
            &[s] if order[0] == 0 => {
                let Some(r) = self.subject(s, w) else {
                    return 0;
                };
                let mut n = 0;
                self.ranges.covering(r, w, |id, _, w| {
                    n += run(&self.by_subject, id, w).len() as u64;
                    true
                });
                n
            }
            &[x] => {
                let mut n = 0;
                for i in self.label_range(order[0], Some(x), Window::ALL, w) {
                    let t = self.by_order(order[0], i, w);
                    for at in run(&self.by_label, t, w) {
                        n += self.owner(at, w).len() as u64;
                    }
                }
                n
            }
            &[x, y] if order[2] == 0 => self
                .postings((order, [x, y]), w)
                .map(|i| self.owner(i, w).len() as u64)
                .sum(),
            &[x, y] if order[2] == 2 => {
                let (s, p) = if order[0] == 0 { (x, y) } else { (y, x) };
                let Some(r) = self.subject(s, w) else {
                    return 0;
                };
                let t = self.label_range(1, Some(p), Window::ALL, w);
                let mut n = 0;
                self.ranges.covering(r, w, |id, _, w| {
                    n += self.local(id, &t, w).len() as u64;
                    true
                });
                n
            }
            &[x, y] => {
                let mut n = 0;
                self.tails((order, [x, y]), Window::ALL, w, &mut |_, _| {
                    n += 1;
                    true
                });
                n
            }
            &[x, y, z] => {
                let mut row = [0; 3];
                for (col, v) in order.into_iter().zip([x, y, z]) {
                    row[col] = v
                }
                u64::from(self.exact(row, w))
            }
            _ => 0,
        }
    }

    /// Merge one interval cursor per label in this P or O group.
    fn interleave(
        &self,
        axis: usize,
        group: u64,
        labels: Range<usize>,
        subjects: Range<usize>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        let mut queue = BinaryHeap::new();
        for i in labels {
            let t = self.by_order(axis, i, w);
            let tokens = run(&self.by_label, t, w);
            let at = if subjects.start == 0 {
                tokens.start
            } else {
                partition(tokens.clone(), |j| self.owner(j, w).end <= subjects.start)
            };
            if at < tokens.end {
                let span = self.owner(at, w);
                if span.start < subjects.end {
                    let other = if axis == 1 {
                        self.o.get(t, w)
                    } else {
                        self.p.get(t, w)
                    };
                    queue.push(Reverse((
                        span.start.max(subjects.start),
                        other,
                        span.end,
                        at + 1,
                        tokens.end,
                    )));
                    w.buffered += 1;
                    w.sorted += 1;
                }
            }
        }
        while let Some(Reverse((rank, other, end, next, limit))) = queue.pop() {
            let s = self.subjects.at(rank, w);
            let row = if axis == 1 {
                [s, group, other]
            } else {
                [s, other, group]
            };
            if !push(row, w, emit) {
                return false;
            }
            let (r, e, pos) = if rank + 1 < end {
                (rank + 1, end, next)
            } else if next < limit {
                let span = self.owner(next, w);
                (span.start, span.end, next + 1)
            } else {
                continue;
            };
            if r < subjects.end {
                queue.push(Reverse((r, other, e, pos, limit)));
                w.buffered += 1;
                w.sorted += 1;
            }
        }
        true
    }

    pub(super) fn ordered(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        if hi.is_some_and(|h| h <= lo) {
            return;
        }
        let win = Window { low: lo, high: hi };
        if prefix.len() >= 2 {
            let mut row = [0; 3];
            for (col, &x) in order.into_iter().zip(prefix) {
                row[col] = x
            }
            if prefix.len() == 3 {
                if self.exact(row, w) {
                    push(row, w, emit);
                }
            } else if let &[x, y] = prefix {
                self.tails((order, [x, y]), win, w, &mut |v, w| {
                    row[order[2]] = v;
                    push(row, w, emit)
                });
            }
            return;
        }
        let fixed = prefix.first().copied();
        if order[0] == 0 {
            let (subjects, range) = if let Some(s) = fixed {
                let Some(r) = self.subject(s, w) else { return };
                (r..r + 1, win)
            } else {
                (self.limits(win, w), Window::ALL)
            };
            for rank in subjects {
                let s = self.subjects.at(rank, w);
                if !self.star(rank, order[1], None, range, w, &mut |[p, o], w| {
                    push([s, p, o], w, emit)
                }) {
                    return;
                }
            }
        } else if order[2] == 0 {
            for i in self.label_range(order[0], fixed, win, w) {
                let t = self.by_order(order[0], i, w);
                let [p, o] = self.pair(t, w);
                for at in run(&self.by_label, t, w) {
                    for r in self.owner(at, w) {
                        let s = self.subjects.at(r, w);
                        if !push([s, p, o], w, emit) {
                            return;
                        }
                    }
                }
            }
        } else {
            let axis = order[0];
            let labels = self.label_range(
                axis,
                fixed,
                if fixed.is_some() { Window::ALL } else { win },
                w,
            );
            let subjects = if fixed.is_some() {
                self.limits(win, w)
            } else {
                0..self.subjects.len()
            };
            if subjects.is_empty() {
                return;
            }
            let mut i = labels.start;
            while i < labels.end {
                let key = self.first(axis, i, w);
                let end = partition(i + 1..labels.end, |j| self.first(axis, j, w) == key);
                if !self.interleave(axis, key, i..end, subjects.clone(), w, emit) {
                    return;
                }
                i = end;
            }
        }
    }

    pub(super) fn common(
        &self,
        left: Tail,
        right: Tail,
        w: &mut Work,
        mut emit: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let mut count = 0;
        if left.0[2] == 0 && right.0[2] == 0 {
            let mut a = self.postings(left, w);
            let mut b = self.postings(right, w);
            while !a.is_empty() && !b.is_empty() {
                let l = self.owner(a.start, w);
                let r = self.owner(b.start, w);
                let overlap = l.start.max(r.start)..l.end.min(r.end);
                if let Some(sink) = emit.as_deref_mut() {
                    for id in overlap {
                        count += 1;
                        if !sink(self.subjects.at(id, w)) {
                            return count;
                        }
                    }
                } else {
                    count += overlap.len() as u64
                }
                if l.end <= r.end {
                    a.start += 1
                }
                if r.end <= l.end {
                    b.start += 1
                }
            }
            return count;
        }
        let mut ids = Vec::new();
        self.tails(left, Window::ALL, w, &mut |id, w| {
            ids.push(id);
            w.buffered += 1;
            true
        });
        if ids.is_empty() {
            return 0;
        }
        let mut at = 0;
        self.tails(right, Window::ALL, w, &mut |id, _| {
            while at < ids.len() && ids[at] < id {
                at += 1
            }
            if at < ids.len() && ids[at] == id {
                count += 1;
                if emit.as_deref_mut().is_some_and(|sink| !sink(id)) {
                    return false;
                }
                at += 1;
            }
            at < ids.len()
        });
        count
    }
}

impl Relation {
    /// Sum over subjects of the product of predicate degrees. Each arm
    /// has a different private variable, including repeated predicates.
    /// None means a missing arm specification or checked arithmetic overflow.
    pub fn witness_count(&self, predicates: &[u64], w: &mut Work) -> Option<u128> {
        if predicates.is_empty() {
            return None;
        }
        let keys: Vec<_> = predicates
            .iter()
            .map(|&p| self.label_range(1, Some(p), Window::ALL, w))
            .collect();
        w.buffered += keys.len() as u64;
        if self.ranges.crossing() {
            return self.sweep(&keys, w);
        }
        let mut stack: Vec<(usize, Vec<u64>, u128)> = Vec::new();
        let mut sum = 0u128;
        for h in 0..self.heads() {
            let span = self.ranges.span(h, w);
            while stack.last().is_some_and(|(end, _, _)| *end <= span.start) {
                stack.pop();
            }
            let mut degrees = Vec::with_capacity(keys.len());
            for (i, key) in keys.iter().enumerate() {
                let inherited = stack.last().map_or(0, |(_, v, _)| v[i]);
                degrees.push(inherited + self.local(h, key, w).len() as u64);
            }
            let product = nonnegative_product(&degrees)?;
            let added = product - stack.last().map_or(0, |x| x.2);
            sum = sum.checked_add(added.checked_mul(span.len() as u128)?)?;
            w.buffered += keys.len() as u64 + 1;
            stack.push((span.end, degrees, product));
        }
        Some(sum)
    }

    /// A rule enters once in start order and expires once by end rank.
    /// Keep only (end, head) in the heap. The outgoing weights are looked
    /// up again on expiration, so both accesses are charged.
    fn sweep(&self, keys: &[Range<usize>], w: &mut Work) -> Option<u128> {
        let mut pending: BinaryHeap<Reverse<(usize, usize)>> = BinaryHeap::new();
        let mut active = vec![0u64; keys.len()];
        w.buffered += keys.len() as u64;
        let mut last = 0;
        let mut total = 0u128;
        let mut advance = |to: usize, degrees: &[u64]| -> Option<()> {
            if to > last {
                let value = nonnegative_product(degrees)?.checked_mul((to - last) as u128)?;
                total = total.checked_add(value)?;
                last = to;
            }
            Some(())
        };
        for id in 0..=self.heads() {
            let start = (id < self.heads()).then(|| self.ranges.span(id, w));
            while pending
                .peek()
                .is_some_and(|Reverse((end, _))| start.as_ref().is_none_or(|s| *end <= s.start))
            {
                let Reverse((end, expired)) = pending.pop().unwrap();
                advance(end, &active)?;
                for (a, key) in active.iter_mut().zip(keys) {
                    *a -= self.local(expired, key, w).len() as u64;
                }
            }
            if let Some(span) = start {
                advance(span.start, &active)?;
                for (a, key) in active.iter_mut().zip(keys) {
                    *a += self.local(id, key, w).len() as u64;
                }
                pending.push(Reverse((span.end, id)));
                w.buffered += 1;
                w.sorted += 1;
            }
        }
        Some(total)
    }
}

fn nonnegative_product(degrees: &[u64]) -> Option<u128> {
    if degrees.contains(&0) {
        Some(0)
    } else {
        degrees
            .iter()
            .try_fold(1u128, |n, &d| n.checked_mul(u128::from(d)))
    }
}
