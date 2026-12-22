//! Projection never sorts the two native tail orders. PSO and OSP
//! merge interval starts and SOP sorts one subject's eligible labels.
use super::{Order, Staircase, Tail, Triple, Work};
use std::{cmp::Reverse, collections::BinaryHeap, ops::Range};

#[derive(Clone, Copy)]
struct Window {
    low: u64,
    high: Option<u64>,
}
impl Window {
    const FULL: Self = Self { low: 0, high: None };
    fn contains(self, x: u64) -> bool {
        self.low <= x && self.high.is_none_or(|h| x < h)
    }
}
fn clip(span: Range<usize>, bounds: &Range<usize>) -> Range<usize> {
    span.start.max(bounds.start)..span.end.min(bounds.end)
}
fn unpack((order, values): Tail) -> Triple {
    let mut row = [0; 3];
    row[order[0]] = values[0];
    row[order[1]] = values[1];
    row
}
fn output(row: Triple, w: &mut Work, emit: &mut dyn FnMut(Triple) -> bool) -> bool {
    w.decoded += 1;
    emit(row)
}
impl Staircase {
    // Subject tails use the global subject ranks. Object tails are
    // label ranks inside one fixed P. These spans remain disjoint.
    fn intervals(
        &self,
        key: Tail,
        win: Window,
        w: &mut Work,
        mut emit: impl FnMut(Range<usize>, &mut Work) -> bool,
    ) {
        let [s, p, o] = unpack(key);
        let (axis, fixed, bounds) = match key.0[2] {
            0 => {
                let Some(label) = self.terms.terminal(p, o, w) else {
                    return;
                };
                (1, label, self.terms.rows(win.low, win.high, w))
            }
            2 => {
                let Some(rank) = self.terms.row(s, w) else {
                    return;
                };
                (0, rank, self.terms.labels(1, Some(p), win.low, win.high, w))
            }
            _ => unreachable!("predicate tails are filtered"),
        };
        if !bounds.is_empty() {
            self.paths.slices(axis, fixed, w, |range, w| {
                if range.start >= bounds.end {
                    return false;
                }
                let hit = clip(range, &bounds);
                hit.is_empty() || emit(hit, w)
            });
        }
    }

    fn id(&self, axis: usize, i: usize, w: &mut Work) -> u64 {
        if axis == 0 {
            self.terms.subject(i, w)
        } else {
            self.terms.object(i, w)
        }
    }
    fn tail(
        &self,
        key: Tail,
        win: Window,
        w: &mut Work,
        mut emit: impl FnMut(u64, &mut Work) -> bool,
    ) {
        let axis = key.0[2];
        if axis == 1 {
            let [s, _, o] = unpack(key);
            let Some(rank) = self.terms.row(s, w) else {
                return;
            };
            self.paths.slices(0, rank, w, |span, w| {
                for t in span {
                    if self.terms.object(t, w) != o {
                        continue;
                    }
                    let p = self.terms.first(1, t, w);
                    if win.contains(p) && !emit(p, w) {
                        return false;
                    }
                }
                true
            });
        } else {
            self.intervals(key, win, w, |mut span, w| {
                span.all(|i| emit(self.id(axis, i, w), w))
            });
        }
    }
    pub(super) fn overlap(
        &self,
        left: Tail,
        right: Tail,
        w: &mut Work,
        mut emit: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let mut count = 0;
        let axis = left.0[2];
        let shared =
            axis == right.0[2] && (axis == 0 || axis == 2 && unpack(left)[1] == unpack(right)[1]);
        if !shared {
            let mut values = Vec::new();
            self.tail(left, Window::FULL, w, |x, w| {
                values.push(x);
                w.buffered += 1;
                true
            });
            let mut i = 0;
            if !values.is_empty() {
                self.tail(right, Window::FULL, w, |x, _| {
                    while i < values.len() && values[i] < x {
                        i += 1;
                    }
                    if i == values.len() {
                        return false;
                    }
                    if values[i] == x {
                        count += 1;
                        return emit.as_mut().is_none_or(|f| f(x));
                    }
                    true
                });
            }
            return count;
        }
        let mut spans = Vec::new();
        self.intervals(left, Window::FULL, w, |span, w| {
            spans.push(span);
            w.buffered += 1;
            true
        });
        let mut i = 0;
        if !spans.is_empty() {
            self.intervals(right, Window::FULL, w, |span, w| {
                while i < spans.len() && spans[i].start < span.end {
                    let hit = clip(span.clone(), &spans[i]);
                    count += hit.len() as u64;
                    if let Some(sink) = emit.as_mut() {
                        for k in hit {
                            if !sink(self.id(axis, k, w)) {
                                return false;
                            }
                        }
                    }
                    if spans[i].end > span.end {
                        break;
                    }
                    i += 1;
                }
                i < spans.len()
            });
        }
        count
    }
    fn has(&self, [s, p, o]: Triple, w: &mut Work) -> bool {
        let Some(label) = self.terms.terminal(p, o, w) else {
            return false;
        };
        let Some(rank) = self.terms.row(s, w) else {
            return false;
        };
        let mut hit = false;
        self.paths.slices(1, label, w, |span, _| {
            hit = span.contains(&rank);
            span.end <= rank
        });
        hit
    }

    pub(super) fn prefix_count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        let mut n = 0;
        match *prefix {
            [] => return self.size as u64,
            [s] if order[0] == 0 => {
                if let Some(rank) = self.terms.row(s, w) {
                    self.paths.slices(0, rank, w, |span, _| {
                        n += span.len() as u64;
                        true
                    });
                }
            }
            [v] => {
                let axis = order[0];
                for id in self.terms.labels(axis, Some(v), 0, None, w) {
                    let t = self.terms.label(axis, id, w);
                    self.paths.slices(1, t, w, |span, _| {
                        n += span.len() as u64;
                        true
                    });
                }
            }
            [x, y] if order[2] == 1 => {
                self.tail((order, [x, y]), Window::FULL, w, |_, _| {
                    n += 1;
                    true
                });
            }
            [x, y] => {
                self.intervals((order, [x, y]), Window::FULL, w, |hit, _| {
                    n += hit.len() as u64;
                    true
                });
            }
            [x, y, z] => {
                let mut row = unpack((order, [x, y]));
                row[order[2]] = z;
                n = u64::from(self.has(row, w));
            }
            _ => {}
        }
        n
    }

    fn star(
        &self,
        i: usize,
        axis: usize,
        win: Window,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        let s = self.terms.subject(i, w);
        let labels = if axis == 1 {
            self.terms.labels(1, None, win.low, win.high, w)
        } else {
            0..self.terms.degree()
        };
        let mut buffer = Vec::new();
        let mut running = true;
        self.paths.slices(0, i, w, |span, w| {
            if span.start >= labels.end {
                return false;
            }
            for u in clip(span, &labels) {
                let [p, o] = self.terms.pair(u, w);
                if axis == 1 {
                    running = output([s, p, o], w, emit);
                    if !running {
                        return false;
                    }
                } else if win.contains(o) {
                    buffer.push([o, p]);
                    w.buffered += 1;
                }
            }
            true
        });
        if buffer.len() > 1 {
            w.sorted += buffer.len() as u64;
            buffer.sort_unstable();
        }
        running && buffer.into_iter().all(|[o, p]| output([s, p, o], w, emit))
    }

    fn interleave(
        &self,
        axis: usize,
        group: u64,
        ids: Range<usize>,
        ranks: &Range<usize>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        let mut queue = BinaryHeap::new();
        for i in ids {
            let label = self.terms.label(axis, i, w);
            let other = if axis == 1 {
                self.terms.object(label, w)
            } else {
                self.terms.first(1, label, w)
            };
            self.paths.slices(1, label, w, |span, w| {
                if span.start >= ranks.end {
                    return false;
                }
                let hit = clip(span, ranks);
                if !hit.is_empty() {
                    queue.push(Reverse((hit.start, other, hit.end)));
                    w.buffered += 1;
                    w.sorted += 1;
                }
                true
            });
        }
        while let Some(Reverse((r, v, end))) = queue.pop() {
            let s = self.terms.subject(r, w);
            let row = if axis == 1 {
                [s, group, v]
            } else {
                [s, v, group]
            };
            if !output(row, w, emit) {
                return false;
            }
            if r + 1 < end {
                queue.push(Reverse((r + 1, v, end)));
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
        if hi.is_some_and(|v| v <= lo) {
            return;
        }
        let win = Window { low: lo, high: hi };
        if prefix.len() >= 2 {
            let key = (order, [prefix[0], prefix[1]]);
            let mut row = unpack(key);
            if prefix.len() == 3 {
                row[order[2]] = prefix[2];
                if self.has(row, w) {
                    output(row, w, emit);
                }
            } else if prefix.len() == 2 {
                self.tail(key, win, w, |x, w| {
                    row[order[2]] = x;
                    output(row, w, emit)
                });
            }
            return;
        }
        let axis = order[0];
        let fixed = prefix.first().copied();
        if axis == 0 {
            if let Some(s) = fixed {
                if let Some(i) = self.terms.row(s, w) {
                    self.star(i, order[1], win, w, emit);
                }
            } else {
                for i in self.terms.rows(lo, hi, w) {
                    if !self.star(i, order[1], Window::FULL, w, emit) {
                        break;
                    }
                }
            }
        } else if order[2] == 0 {
            for id in self.terms.labels(axis, fixed, lo, hi, w) {
                let label = self.terms.label(axis, id, w);
                let [p, o] = self.terms.pair(label, w);
                if !self.paths.slices(1, label, w, |mut span, w| {
                    span.all(|i| output([self.terms.subject(i, w), p, o], w, emit))
                }) {
                    break;
                }
            }
        } else if let Some(group) = fixed {
            let ranks = self.terms.rows(lo, hi, w);
            if !ranks.is_empty() {
                let ids = self.terms.labels(axis, Some(group), 0, None, w);
                self.interleave(axis, group, ids, &ranks, w, emit);
            }
        } else {
            let ranks = self.terms.rows(0, None, w);
            let ids = self.terms.labels(axis, None, lo, hi, w);
            let mut start = ids.start;
            while start < ids.end {
                let group = self.terms.first(axis, start, w);
                let mut end = start + 1;
                while end < ids.end && self.terms.first(axis, end, w) == group {
                    end += 1;
                }
                if !self.interleave(axis, group, start..end, &ranks, w, emit) {
                    break;
                }
                start = end;
            }
        }
    }
}
