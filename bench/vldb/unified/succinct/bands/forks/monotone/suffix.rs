//! After the projected row levels, an edge can share its owner
//! with adjacent edges. Equal ordinals are valid in the same queue.
//! Reaching a clipped digit requires no extra queue or inverse lookup.
use super::super::super::Bits;
use super::{Clip, Frontier, Matrix, Queue, Sink, Span, Work};

pub(super) struct Suffix<'a> {
    matrix: &'a Matrix,
    clip: Option<Clip<'a>>,
    base: u32,
}

impl<'a> Suffix<'a> {
    pub(super) fn new(matrix: &'a Matrix, clip: Option<Clip<'a>>, base: u32) -> Self {
        Self { matrix, clip, base }
    }

    pub(super) fn report(
        &self,
        starts: &Bits,
        edges: Span,
        mut input: Queue,
        frontier: &mut Frontier,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        if edges.len() != input.len() {
            w.sorted += (edges.len() - input.len()) as u64;
            let mut packets = frontier.open(edges.len(), w);
            {
                let mut values = input.values();
                starts.runs(edges.clone(), w, |run, _| {
                    let tag = values.next().unwrap();
                    for _ in run {
                        packets.push(tag);
                    }
                    true
                });
            }
            frontier.release(input);
            input = packets;
        }
        self.descend((0, 0), edges, input, frontier, w, emit)
    }

    /// A paired label's zero and one positions must each retain the
    /// PS tie order. Two sequential passes avoid a second output array,
    /// even when one label covers the whole relation.
    fn terminal(
        &self,
        code: u32,
        first: usize,
        n: usize,
        mut tags: impl Iterator<Item = u32> + Clone,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let (x, digit) = self.clip.as_ref().map_or((code as usize, None), |clip| {
            clip.split_digit(code as usize)
        });
        let base = self.base + x as u32;
        let Some((bits, origin)) = digit else {
            return tags.all(|r| emit(base, r, w));
        };
        for bit in 0..2 {
            let mut stream = tags.clone();
            for start in (0..n).step_by(64) {
                let count = (n - start).min(64);
                let mut word = bits.slice(first - origin + start, count, w);
                for _ in 0..count {
                    let owner = stream.next().unwrap();
                    if word as u32 & 1 == bit && !emit(base + bit, owner, w) {
                        return false;
                    }
                    word >>= 1;
                }
            }
        }
        true
    }

    fn descend(
        &self,
        position: (usize, u32),
        edges: Span,
        owners: Queue,
        frontier: &mut Frontier,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let (depth, code) = position;
        let n = edges.len();
        debug_assert_eq!(n, owners.len());
        if depth == self.matrix.remaining() {
            let done = self.terminal(code, edges.start, n, owners.values(), w, emit);
            frontier.release(owners);
            return done;
        }
        if n + n / 2 <= frontier.scratch.len() {
            for (slot, owner) in frontier.scratch[..n].iter_mut().zip(owners.values()) {
                *slot = owner;
            }
            frontier.release(owners);
            w.buffered += n as u64;
            frontier.stats.dense += n as u64;
            return self.matrix.carry_at(
                position,
                edges,
                &mut frontier.scratch,
                w,
                &mut |x, start, run, w| {
                    self.terminal(x, start, run.len(), run.iter().copied(), w, emit)
                },
            );
        }
        let (plane, [left, right]) = self.matrix.divide(depth, edges.clone(), w);
        let below = (depth + 1, code << 1);
        let above = (depth + 1, (code << 1) | 1);
        if left.is_empty() {
            return self.descend(above, right, owners, frontier, w, emit);
        }
        if right.is_empty() {
            return self.descend(below, left, owners, frontier, w, emit);
        }
        let mut a = frontier.open(left.len(), w);
        let mut b = frontier.open(right.len(), w);
        {
            let mut values = owners.values();
            for i in (0..n).step_by(64) {
                let count = (n - i).min(64);
                let mut word = plane.slice(edges.start + i, count, w);
                for _ in 0..count {
                    let tag = values.next().unwrap();
                    if word & 1 == 0 {
                        a.push(tag);
                    } else {
                        b.push(tag);
                    }
                    word >>= 1;
                }
            }
        }
        frontier.release(owners);
        if !self.descend(below, left, a, frontier, w, emit) {
            frontier.release(b);
            return false;
        }
        self.descend(above, right, b, frontier, w, emit)
    }
}
