//! Subject-first order visits all productions containing the rank. Label-first
//! order reads the grammar intervals. Interleaved orders merge streams.
use super::{partition, run, Relation, Series, Tail};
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

/// A single contiguous posting needs no workspace. If several receiver
/// groups contain a label, collect just the head IDs and order them once.
#[derive(Default)]
struct Posting {
    positions: Range<usize>,
    heads: Vec<usize>,
}

impl Relation {
    fn posting_span(&self, list: &Posting, i: usize, w: &mut Work) -> Series {
        if list.heads.is_empty() {
            self.owner(i, w)
        } else {
            self.series(list.heads[i], w)
        }
    }

    fn posting(&self, t: usize, w: &mut Work) -> Posting {
        let mut list = Posting::default();
        self.receivers.covering(t, w, |g, single, w| {
            let slots = run(&self.by_label, g, w);
            if single {
                list.positions = slots;
            } else {
                w.buffered += slots.len() as u64;
                list.heads
                    .extend(slots.map(|i| self.mapping.owner(i, &self.by_subject, w)));
                list.positions = 0..list.heads.len();
            }
            true
        });
        if list.heads.len() > 1 {
            w.sorted += list.heads.len() as u64;
            list.heads.sort_unstable();
        }
        list
    }

    fn fixed_tail(&self, (order, [x, y]): Tail, w: &mut Work) -> Option<usize> {
        self.terminal(if order[0] == 1 { [x, y] } else { [y, x] }, w)
    }

    fn postings(&self, key: Tail, w: &mut Work) -> Posting {
        self.fixed_tail(key, w)
            .map_or_else(Posting::default, |t| self.posting(t, w))
    }

    fn owner_count(&self, t: usize, w: &mut Work) -> u64 {
        let mut n = 0;
        self.receivers.covering(t, w, |g, _, w| {
            for i in run(&self.by_label, g, w) {
                n += self.owner(i, w).len() as u64;
            }
            true
        });
        n
    }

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
        if axis == 1 && self.p.mode() != super::PredicateMode::Flat {
            if let Some(p) = fixed {
                let span = self.p.range(p, w);
                let hi = span.end;
                let lo = if win.low == 0 {
                    span.start
                } else {
                    partition(span, |t| self.o.get(t, w) < win.low)
                };
                return lo..win
                    .high
                    .map_or(hi, |stop| partition(lo..hi, |t| self.o.get(t, w) < stop));
            }
            let lo = if win.low == 0 {
                0
            } else {
                self.p.range(win.low, w).start
            };
            return lo..win
                .high
                .map_or(n, |stop| lo.max(self.p.range(stop, w).start));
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

    /// Charge distinct matching rectangle incidences. This is the
    /// geometric objective. Work separately meters the catalog probes
    /// used to count them. Return None on weighted sum overflow.
    pub fn weighted_touches(&self, workload: super::Workload<'_>, w: &mut Work) -> Option<u128> {
        match workload {
            super::Workload::Subjects(queries) => queries
                .iter()
                .map(|q| {
                    let Some(rank) = self.subject(q.key, w) else {
                        return 0;
                    };
                    let start = partition(0..self.p.len(), |i| self.pair(i, w) < q.low);
                    let end = q.high.map_or(self.p.len(), |high| {
                        partition(start..self.p.len(), |i| self.pair(i, w) < high)
                    });
                    if start >= end {
                        return 0;
                    }
                    let mut visits = 0;
                    self.subject_heads(rank, w, |h, _, w| {
                        visits += self.local(h, &(start..end), w).len();
                        true
                    });
                    visits as u128 * u128::from(q.weight)
                })
                .try_fold(0u128, u128::checked_add),
            super::Workload::Labels(queries) => queries
                .iter()
                .map(|q| {
                    let Some(t) = self.terminal(q.key, w) else {
                        return 0;
                    };
                    let rows = self.limits(
                        Window {
                            low: q.low,
                            high: q.high,
                        },
                        w,
                    );
                    if rows.is_empty() {
                        return 0;
                    }
                    let mut visits = 0;
                    self.receivers.covering(t, w, |g, _, w| {
                        let slots = run(&self.by_label, g, w);
                        let start =
                            partition(slots.clone(), |i| self.owner(i, w).end <= rows.start);
                        let end =
                            partition(start..slots.end, |i| self.owner(i, w).start < rows.end);
                        // All owners of this terminal belong to one
                        // residue. A window between samples can cross
                        // at most one hull without touching a rank.
                        if self.stride().is_none()
                            || start == end
                            || self.owner(start, w).clipped(rows.clone()).len() != 0
                        {
                            visits += end - start;
                        }
                        true
                    });
                    visits as u128 * u128::from(q.weight)
                })
                .try_fold(0u128, u128::checked_add),
        }
    }

    fn local_range(&self, slot: usize, w: &mut Work) -> Range<usize> {
        self.receivers.span(self.local_label(slot, w), w)
    }

    fn local_count(&self, h: usize, t: &Range<usize>, w: &mut Work) -> u64 {
        let slots = self.local(h, t, w);
        if self.receivers.implicit() {
            return slots.len() as u64;
        }
        slots
            .map(|i| {
                let labels = self.local_range(i, w);
                (labels.start.max(t.start)..labels.end.min(t.end)).len() as u64
            })
            .sum()
    }

    fn local(&self, h: usize, t: &Range<usize>, w: &mut Work) -> Range<usize> {
        let span = run(&self.by_subject, h, w);
        if span.len() < 2 {
            let labels = self.local_range(span.start, w);
            let hit = labels.end > t.start && labels.start < t.end && !t.is_empty();
            return span.start..span.start + usize::from(hit);
        }
        let start = if t.start == 0 {
            span.start
        } else {
            partition(span.clone(), |i| self.local_range(i, w).end <= t.start)
        };
        let end = if t.end == self.p.len() {
            span.end
        } else {
            partition(start..span.end, |i| self.local_range(i, w).start < t.end)
        };
        start..end
    }

    /// Local receiver intervals clipped to one ordered terminal range.
    /// Adjacency for a given head is disjoint and sorted in this order.
    pub(super) fn local_spans(
        &self,
        h: usize,
        labels: &Range<usize>,
        mut emit: impl FnMut(Range<usize>) -> bool,
        w: &mut Work,
    ) {
        for slot in self.local(h, labels, w) {
            let span = self.local_range(slot, w);
            if !emit(span.start.max(labels.start)..span.end.min(labels.end)) {
                break;
            }
        }
    }

    /// First label rank in the requested window contributed by a
    /// particular subject head. Each local group can span many labels.
    pub(super) fn first_local(
        &self,
        h: usize,
        labels: Range<usize>,
        w: &mut Work,
    ) -> Option<usize> {
        let first = self.local(h, &labels, w).next()?;
        Some(labels.start.max(self.local_range(first, w).start))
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
        let complete = self.subject_heads(rank, w, |id, single, w| {
            let direct = single && (axis == 1 || fixed.is_some());
            for at in self.local(id, &label, w) {
                let group = self.local_range(at, w);
                for t in group.start.max(label.start)..group.end.min(label.end) {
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
            let list = self.postings((order, prefix), w);
            let mut tokens = list.positions.clone();
            let subjects = self.limits(win, w);
            if subjects.start > 0 {
                tokens.start = partition(tokens.clone(), |i| {
                    self.posting_span(&list, i, w).end <= subjects.start
                });
            }
            for at in tokens {
                let span = self.posting_span(&list, at, w);
                if span.start >= subjects.end {
                    break;
                }
                for r in span.clipped(subjects.clone()).positions() {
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
        !self.receivers.covering(t, w, |g, _, w| {
            let at = run(&self.by_label, g, w);
            let i = partition(at.clone(), |i| self.owner(i, w).end <= rank);
            i == at.end || !self.owner(i, w).contains(&rank)
        })
    }

    pub(super) fn cardinality(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        match prefix {
            [] => self.total,
            &[s] if order[0] == 0 => {
                let Some(r) = self.subject(s, w) else {
                    return 0;
                };
                let mut n = 0;
                self.subject_heads(r, w, |id, _, w| {
                    n += self.local_count(id, &(0..self.p.len()), w);
                    true
                });
                n
            }
            &[x] => {
                let mut n = 0;
                for i in self.label_range(order[0], Some(x), Window::ALL, w) {
                    let t = self.by_order(order[0], i, w);
                    n += self.owner_count(t, w);
                }
                n
            }
            &[x, y] if order[2] == 0 => self
                .fixed_tail((order, [x, y]), w)
                .map_or(0, |t| self.owner_count(t, w)),
            &[x, y] if order[2] == 2 => {
                let (s, p) = if order[0] == 0 { (x, y) } else { (y, x) };
                let Some(r) = self.subject(s, w) else {
                    return 0;
                };
                let t = self.label_range(1, Some(p), Window::ALL, w);
                let mut n = 0;
                self.subject_heads(r, w, |id, _, w| {
                    n += self.local_count(id, &t, w);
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

    /// Merge a cursor per label and covering receiver in this P or O group.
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
            self.receivers.covering(t, w, |g, _, w| {
                let tokens = run(&self.by_label, g, w);
                let at = if subjects.start == 0 {
                    tokens.start
                } else {
                    partition(tokens.clone(), |j| self.owner(j, w).end <= subjects.start)
                };
                if at < tokens.end {
                    let span = self.owner(at, w).clipped(subjects.clone());
                    if span.start < span.end {
                        let other = if axis == 1 {
                            self.o.get(t, w)
                        } else {
                            self.p.get(t, w)
                        };
                        queue.push(Reverse((
                            span.start,
                            other,
                            span.end,
                            span.step,
                            at + 1,
                            tokens.end,
                        )));
                        w.buffered += 1;
                        w.sorted += 1;
                    }
                }
                true
            });
        }
        while let Some(Reverse((rank, other, end, step, next, limit))) = queue.pop() {
            let s = self.subjects.at(rank, w);
            let row = if axis == 1 {
                [s, group, other]
            } else {
                [s, other, group]
            };
            if !push(row, w, emit) {
                return false;
            }
            let (r, e, stride, pos) = if end - rank > step {
                (rank + step, end, step, next)
            } else if next < limit {
                let span = self.owner(next, w);
                (span.start, span.end, span.step, next + 1)
            } else {
                continue;
            };
            if r < subjects.end {
                queue.push(Reverse((r, other, e, stride, pos, limit)));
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
                let list = self.posting(t, w);
                for at in list.positions.clone() {
                    for r in self.posting_span(&list, at, w).positions() {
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
            let la = self.postings(left, w);
            let lb = self.postings(right, w);
            let mut a = la.positions.clone();
            let mut b = lb.positions.clone();
            while !a.is_empty() && !b.is_empty() {
                let l = self.posting_span(&la, a.start, w);
                let r = self.posting_span(&lb, b.start, w);
                let overlap = l.overlap(r);
                if let Some(sink) = emit.as_deref_mut() {
                    for id in overlap.positions() {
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
        if let Some(step) = self.stride() {
            if let [left, right] = keys.as_slice() {
                return Some(super::grammar::stride::count(
                    step,
                    self.heads(),
                    |id, w| {
                        let a = self.local_count(id, left, w);
                        let b = if left == right {
                            a
                        } else {
                            self.local_count(id, right, w)
                        };
                        (self.series(id, w), [a, b])
                    },
                    w,
                ));
            }
            let mut degrees = vec![0; keys.len()];
            w.buffered += keys.len() as u64;
            let mut sum = 0u128;
            for s in 0..self.subjects.len() {
                degrees.fill(0);
                self.subject_heads(s, w, |h, _, w| {
                    for (n, key) in degrees.iter_mut().zip(&keys) {
                        *n += self.local_count(h, key, w);
                    }
                    true
                });
                sum = sum.checked_add(nonnegative_product(&degrees)?)?;
            }
            return Some(sum);
        }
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
                degrees.push(inherited + self.local_count(h, key, w));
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
                    *a -= self.local_count(expired, key, w);
                }
            }
            if let Some(span) = start {
                advance(span.start, &active)?;
                for (a, key) in active.iter_mut().zip(keys) {
                    *a += self.local_count(id, key, w);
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
