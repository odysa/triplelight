//! Prepend descending slots to per-subject lists in one pass.
//! A list cell packs a local target ordinal and one-based link.
//! No absolute endpoint ID or complete row permutation is copied.
use super::super::Stream;
use super::{Space, Work};
use std::ops::Range;

#[derive(Default)]
pub(super) struct Scatter {
    memory: Vec<u32>,
    direct: Option<Range<usize>>,
    ready: bool,
    heads: usize,
    bits: usize,
    first: usize,
    next: usize,
}

impl Scatter {
    pub(super) fn load(
        &mut self,
        heads: usize,
        objects: Range<usize>,
        span: Range<usize>,
        stream: &Stream,
        w: &mut Work,
        space: &mut Space,
    ) {
        self.heads = heads;
        if heads == 1 {
            space.direct += 1;
            self.direct = Some(objects);
            return;
        }
        self.direct = None;
        self.ready = self.fill(stream, span, objects, w, space);
    }

    pub(super) fn start(&mut self, local: usize, w: &mut Work) -> bool {
        if self.direct.is_some() {
            return true;
        }
        if self.ready {
            self.next = self.memory[local] as usize;
            w.read_bytes += 4;
        }
        self.ready
    }

    fn fill(
        &mut self,
        stream: &Stream,
        span: Range<usize>,
        objects: Range<usize>,
        w: &mut Work,
        space: &mut Space,
    ) -> bool {
        let n = span.len();
        let t = objects.len();
        let bits = (usize::BITS - n.leading_zeros()) as usize;
        let high = (usize::BITS - (t - 1).leading_zeros()) as usize;
        if bits + high > 32 {
            space.oversized += 1;
            return false;
        }
        if !space.assign(&mut self.memory, self.heads + n) {
            return false;
        }
        self.bits = bits;
        self.first = objects.start;
        let (heads, slots) = self.memory.split_at_mut(self.heads);
        heads.fill(0);
        let mut target = t;
        let mut ends = 0;
        for i in span.clone().rev() {
            if i == span.end - 1 || i % 64 == 63 {
                ends = stream.terminal(i / 64, w);
            }
            target -= ((ends >> (i % 64)) & 1) as usize;
            let source = stream.local(i, w);
            let here = i - span.start;
            let later = std::mem::replace(&mut heads[source], (here + 1) as u32);
            slots[here] = ((target << bits) as u32) | later;
        }
        debug_assert_eq!(target, 0);
        space.batches += 1;
        space.links += n as u64;
        w.sorted += n as u64;
        w.buffered += (n + self.heads) as u64;
        w.read_bytes += 4 * n as u64;
        space.writes += 4 * (2 * n + self.heads) as u64;
        true
    }

    pub(super) fn next(&mut self, w: &mut Work) -> Option<usize> {
        let ordinal = if let Some(targets) = &mut self.direct {
            targets.next()?
        } else {
            if self.next == 0 {
                return None;
            }
            let word = self.memory[self.heads + self.next - 1] as usize;
            w.read_bytes += 4;
            self.next = word & ((1 << self.bits) - 1);
            self.first + (word >> self.bits)
        };
        Some(ordinal)
    }

    pub(super) fn release(&mut self, space: &mut Space) {
        space.debit(&mut self.memory);
    }
}
