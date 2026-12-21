//! When full bitplanes exceed the budget, tile by a *leading key*.
//! A subject window gathers PS runs, a predicate window covers a contiguous
//! source range, and an object window is a stable wavelet prefix. Each
//! window can be sorted independently without a merge across windows.
use super::super::bits::Span;
use super::Relation;
use crate::contract::{Order, Triple, Work};

type Key = [u32; 3];

struct Output<'a> {
    index: &'a Relation,
    order: Order,
    prior: Key,
    ids: Triple,
    emit: &'a mut dyn FnMut(Triple) -> bool,
}

impl Output<'_> {
    fn send(&mut self, row: Key, w: &mut Work) -> bool {
        for (i, ordinal) in row.into_iter().enumerate() {
            if ordinal != self.prior[i] {
                self.ids[i] = self.index.domain[i].get(ordinal as usize, w);
                self.prior[i] = ordinal;
            }
        }
        (self.emit)(self.ids)
    }

    fn ordered(&mut self, keys: &mut [Key], w: &mut Work) -> bool {
        // Complete temporary ordinal triples count as decodes even if
        // the client stops on the very first key in a prepared window.
        w.buffered += keys.len() as u64;
        w.sorted += keys.len() as u64;
        w.decoded += keys.len() as u64;
        keys.sort_unstable();
        let [x, y, z] = self.order;
        for &[a, b, c] in keys.iter() {
            let mut row = [0; 3];
            row[x] = a;
            row[y] = b;
            row[z] = c;
            if !self.send(row, w) {
                return false;
            }
        }
        true
    }
}

struct Run {
    start: u32,
    end: u32,
    s: u32,
    p: u32,
}

impl Relation {
    pub(in super::super) fn windowed(
        &self,
        order: Order,
        capacity: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let mut out = Output {
            index: self,
            order,
            prior: [u32::MAX; 3],
            ids: [0; 3],
            emit,
        };
        match order[0] {
            0 => self.subject_windows(capacity, w, &mut out),
            1 => {
                for p in 0..self.domain[1].len() {
                    let span = self.bands.starts().expand(self.p_rows(p, w), w);
                    let more = if order[1] == 0 {
                        self.physical_windows(span, p, capacity, w, &mut out)
                    } else {
                        self.object_windows(span, capacity, w, &mut out)
                    };
                    if !more {
                        return;
                    }
                }
            }
            2 => {
                self.object_windows(0..self.bands.starts().len(), capacity, w, &mut out);
            }
            _ => unreachable!(),
        }
    }

    fn physical_windows(
        &self,
        edges: Span,
        p: usize,
        capacity: usize,
        w: &mut Work,
        out: &mut Output,
    ) -> bool {
        let mut start = edges.start;
        while start < edges.end {
            let end = (start + capacity).min(edges.end);
            let objects = self.bands.flat().unwrap().symbols(
                start..end,
                self.bands.flat().unwrap().remaining(),
                0,
                w,
            );
            let mut next = start;
            let mut s = 0;
            for (edge, object) in (start..end).zip(objects) {
                if edge == next {
                    let r = self.bands.starts().owner(edge, w);
                    next = self.bands.starts().cut(r + 1, w);
                    s = self.label(r, w).0;
                }
                w.decoded += 1;
                if !out.send([s as u32, p as u32, object], w) {
                    return false;
                }
            }
            start = end;
        }
        true
    }

    fn object_windows(&self, edges: Span, capacity: usize, w: &mut Work, out: &mut Output) -> bool {
        let mut keys = Vec::with_capacity(capacity.min(edges.len()));
        self.bands.flat().unwrap().partitions(
            edges,
            capacity,
            w,
            &mut |positions, remaining, base, w| {
                if positions.len() > capacity {
                    debug_assert_eq!(remaining, 0);
                    return self.large_object(positions, base, w, out);
                }
                let objects =
                    self.bands
                        .flat()
                        .unwrap()
                        .symbols(positions.clone(), remaining, base, w);
                let mut last = None;
                let mut label = (0, 0);
                keys.clear();
                for (i, o) in positions.zip(objects) {
                    let edge = self.bands.flat().unwrap().source(i, remaining, w);
                    let r = self.bands.starts().owner(edge, w);
                    if last != Some(r) {
                        label = self.label(r, w);
                        last = Some(r);
                    }
                    let row = [label.0 as u32, label.1 as u32, o];
                    keys.push(out.order.map(|j| row[j]));
                }
                out.ordered(&mut keys, w)
            },
        )
    }

    fn large_object(&self, positions: Span, o: u32, w: &mut Work, out: &mut Output) -> bool {
        if out.order == [2, 0, 1] && self.domain[1].len() > 1 {
            // The OSP transpose can exceed RAM for one giant object.
            // A forward membership pass trades repeated probes for space.
            for g in 0..self.subjects.len() {
                let (p, r) = self.predicates.route(g, w);
                let row = self.bands.starts().group(r, w);
                if !self
                    .bands
                    .flat()
                    .unwrap()
                    .map(row, o as usize, w)
                    .is_empty()
                {
                    let s = self.subjects.owner(g, w);
                    w.decoded += 1;
                    if !out.send([s as u32, p as u32, o], w) {
                        return false;
                    }
                }
            }
        } else {
            for y in positions {
                let (s, p) = self.endpoints(y, w);
                w.decoded += 1;
                if !out.send([s as u32, p as u32, o], w) {
                    return false;
                }
            }
        }
        true
    }

    fn subject_windows(&self, capacity: usize, w: &mut Work, out: &mut Output) {
        let mut runs = Vec::with_capacity(capacity);
        let mut pending = Vec::with_capacity(capacity);
        let mut total = 0;
        for s in 0..self.domain[0].len() {
            let mut degree = 0;
            pending.clear();
            for g in self.subjects.group(s, w) {
                let (p, r) = self.predicates.route(g, w);
                let edges = self.bands.starts().group(r, w);
                degree += edges.len();
                if degree > capacity {
                    break;
                }
                pending.push(Run {
                    start: edges.start as u32,
                    end: edges.end as u32,
                    s: s as u32,
                    p: p as u32,
                });
            }
            w.buffered += pending.len() as u64;
            if degree + total > capacity {
                if !self.restore_subjects(&mut runs, total, w, out) {
                    return;
                }
                runs.clear();
                total = 0;
            }
            if degree > capacity {
                if !self.large_subject(s, w, out) {
                    return;
                }
            } else {
                total += degree;
                w.buffered += pending.len() as u64;
                runs.append(&mut pending);
            }
        }
        self.restore_subjects(&mut runs, total, w, out);
    }

    fn restore_subjects(
        &self,
        runs: &mut [Run],
        total: usize,
        w: &mut Work,
        out: &mut Output,
    ) -> bool {
        runs.sort_unstable_by_key(|r| r.start);
        w.sorted += runs.len() as u64;
        let mut keys = Vec::with_capacity(total);
        for batch in runs.chunk_by(|a, b| a.end == b.start) {
            let first = batch[0].start;
            let span = first as usize..batch.last().unwrap().end as usize;
            let symbols = (span.len() >= 64).then(|| {
                self.bands.flat().unwrap().symbols(
                    span,
                    self.bands.flat().unwrap().remaining(),
                    0,
                    w,
                )
            });
            for r in batch {
                for e in r.start..r.end {
                    let o = match &symbols {
                        Some(ids) => ids[(e - first) as usize],
                        None => self.bands.flat().unwrap().route(e as usize, w).0 as u32,
                    };
                    let row = [r.s, r.p, o];
                    keys.push(out.order.map(|i| row[i]));
                }
            }
        }
        out.ordered(&mut keys, w)
    }

    fn large_subject(&self, s: usize, w: &mut Work, out: &mut Output) -> bool {
        if out.order == [0, 1, 2] || self.domain[1].len() == 1 {
            return self.one([0, 1, 2], s, 0..self.domain[1].len(), w, &mut |row, w| {
                w.decoded += 1;
                out.send(row.map(|i| i as u32), w)
            });
        }
        for o in 0..self.domain[2].len() {
            if !self.predicates_between(s, o, 0..self.domain[1].len(), w, &mut |p, w| {
                w.decoded += 1;
                out.send([s as u32, p as u32, o as u32], w)
            }) {
                return false;
            }
        }
        true
    }
}
