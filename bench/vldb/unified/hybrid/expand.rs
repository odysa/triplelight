//! Recover the requested term order. A head is the minimum of its class.
//! Its later members may interleave arbitrarily with subsequent heads.
use super::{merge, Directory, Fibers};
use crate::contract::{Index, Order, Triple, Work};
use std::{cmp::Reverse, collections::BinaryHeap};

type Pending = BinaryHeap<Reverse<(u64, usize, usize)>>;

fn drain(
    q: &mut Pending,
    d: &Directory,
    until: Option<u64>,
    w: &mut Work,
    sink: &mut dyn FnMut(u64) -> bool,
) -> bool {
    while let Some(&Reverse((id, mut i, end))) = q.peek() {
        if until.is_some_and(|hi| id >= hi) {
            break;
        }
        q.pop();
        if !sink(id) {
            return false;
        }
        i += 1;
        if i < end {
            q.push(Reverse((d.member(i, w), i, end)));
            w.buffered += 1;
        }
    }
    true
}

impl<const JOINT: bool> Fibers<JOINT> {
    pub(super) fn tail(
        &self,
        order: Order,
        key: [u64; 2],
        fixed: [u64; 2],
        (lo, hi): (u64, Option<u64>),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let d = self.directory(order[2]).unwrap();
        let mut pending = Pending::new();
        let mut extra = Work::default();
        let mut produced = 0;
        let mut output = |id| {
            let mut row = [0; 3];
            row[order[0]] = fixed[0];
            row[order[1]] = fixed[1];
            row[order[2]] = id;
            produced += 1;
            emit(row)
        };
        let mut live = true;
        self.core.visit(order, &key, 0, hi, w, &mut |row| {
            let id = row[order[2]];
            live = drain(&mut pending, d, Some(id), &mut extra, &mut output)
                && (id < lo || output(id));
            if live {
                let r = d.span(id, lo, hi, &mut extra);
                if !r.is_empty() {
                    pending.push(Reverse((d.member(r.start, &mut extra), r.start, r.end)));
                    extra.buffered += 1;
                }
            }
            live
        });
        if live {
            drain(&mut pending, d, None, &mut extra, &mut output);
        }
        merge(w, extra);
        w.decoded += produced;
    }

    /// Two or three free coordinates. Materialize the requested product and
    /// account for all its rows, then restore lexicographic order once.
    pub(super) fn expanded(
        &self,
        order: Order,
        fixed: &[u64],
        key: &[u64],
        (lo, hi): (u64, Option<u64>),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let mut extra = Work::default();
        let mut out = Vec::new();
        let axis = order[fixed.len()];
        self.core.visit(
            order,
            key,
            if axis == 1 { lo } else { 0 },
            hi,
            w,
            &mut |mut row| {
                let start = out.len();
                if let Some(&value) = fixed.first() {
                    row[order[0]] = value;
                }
                out.push(row);
                extra.buffered += 1;
                for &i in &order[fixed.len()..] {
                    if let Some(d) = self.directory(i) {
                        let end = out.len();
                        let members = if i == axis {
                            d.span(row[i], lo, hi, &mut extra)
                        } else {
                            d.span(row[i], 0, None, &mut extra)
                        };
                        for pos in members {
                            let id = d.member(pos, &mut extra);
                            for j in start..end {
                                let mut expanded = out[j];
                                expanded[i] = id;
                                out.push(expanded);
                                extra.buffered += 1;
                            }
                        }
                    }
                }
                true
            },
        );
        merge(w, extra);
        w.decoded += out.len() as u64;
        out.retain(|r| r[axis] >= lo);
        w.sorted += out.len() as u64;
        out.sort_unstable_by_key(|r| order.map(|i| r[i]));
        for row in out {
            if !emit(row) {
                break;
            }
        }
    }
}
