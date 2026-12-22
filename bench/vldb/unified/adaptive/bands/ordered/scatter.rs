//! Per-row linked lists hold either present or absent object ordinals.
//! A complete group requires neither lists nor a scan of local ranks.
use super::super::Stream;
use super::{BandRule, Segment, Space, Work};
use std::ops::Range;

#[derive(Default, Clone, Copy, PartialEq, Eq)]
enum Mode {
    #[default]
    Stripe,
    Full,
    Present,
    Missing,
}

#[derive(Default)]
pub(super) struct Scatter {
    memory: Vec<u32>,
    heads: usize,
    bits: usize,
    objects: Range<usize>,
    mode: Mode,
    next: usize,
    at: usize,
    skip: usize,
}

/// Each terminal word is read once. Visit physical segments in
/// descending object order, even across an unaligned group boundary.
fn descending(
    stream: &Stream,
    span: Range<usize>,
    w: &mut Work,
    mut visit: impl FnMut(Range<usize>, &mut Work),
) {
    let mut stop = span.end;
    for block in (span.start / 64..=(span.end - 1) / 64).rev() {
        let base = block * 64;
        let lo = span.start.saturating_sub(base);
        let hi = (span.end - base).min(64);
        let mut marks = stream.terminal(block, w) & (u64::MAX << lo) & (u64::MAX >> (64 - hi));
        while marks != 0 {
            let bit = 63 - marks.leading_zeros() as usize;
            let after = base + bit + 1;
            if after < stop {
                visit(after..stop, w);
                stop = after;
            }
            marks ^= 1u64 << bit;
        }
    }
    visit(span.start..stop, w);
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
        self.objects = objects;
        if heads == 1 {
            space.direct += 1;
            self.mode = Mode::Full;
            return;
        }
        let occupied = span.len();
        let missing = heads * self.objects.len() - occupied;
        if missing == 0 && space.rule != BandRule::Edges {
            space.full_groups += 1;
            space.full_slots += occupied as u64;
            self.mode = Mode::Full;
            return;
        }
        let holes =
            missing < occupied && matches!(space.rule, BandRule::Missing | BandRule::Search);
        let n = if holes { missing } else { occupied };
        let bits = (usize::BITS - n.leading_zeros()) as usize;
        let high = (usize::BITS - (self.objects.len() - 1).leading_zeros()) as usize;
        self.mode = Mode::Stripe;
        if bits + high > 32 {
            space.oversized += 1;
            return;
        }
        if !space.assign(&mut self.memory, heads + n) {
            return;
        }
        self.bits = bits;
        self.mode = if holes { Mode::Missing } else { Mode::Present };
        self.fill(stream, span, n, w, space);
    }

    fn fill(
        &mut self,
        stream: &Stream,
        span: Range<usize>,
        n: usize,
        w: &mut Work,
        space: &mut Space,
    ) {
        let (heads, links) = self.memory.split_at_mut(self.heads);
        heads.fill(0);
        let mut left = n;
        let mut append = |source: usize, target: usize| {
            left -= 1;
            let later = std::mem::replace(&mut heads[source], (left + 1) as u32);
            links[left] = ((target << self.bits) as u32) | later;
        };
        let mut target = self.objects.len();
        if self.mode == Mode::Missing {
            descending(stream, span, w, |range, w| {
                target -= 1;
                let mut segment = Segment::new(range, self.heads, space);
                while !segment.done() {
                    let (_, absent) = segment.split(stream, w, space);
                    for source in absent {
                        append(source, target);
                    }
                }
            });
            space.missing_groups += 1;
            space.holes += n as u64;
        } else {
            let mut markers = 0;
            for i in span.clone().rev() {
                if i == span.end - 1 || i % 64 == 63 {
                    markers = stream.terminal(i / 64, w);
                }
                target -= ((markers >> (i % 64)) & 1) as usize;
                append(stream.local(i, w), target);
            }
            space.local_reads += n as u64;
        }
        debug_assert_eq!((target, left), (0, 0));
        space.batches += 1;
        space.links += n as u64;
        w.sorted += n as u64;
        w.buffered += (n + self.heads) as u64;
        w.read_bytes += 4 * n as u64;
        space.writes += 4 * (2 * n + self.heads) as u64;
    }

    fn pop(&mut self, w: &mut Work) -> Option<usize> {
        if self.next == 0 {
            return None;
        }
        let word = self.memory[self.heads + self.next - 1] as usize;
        w.read_bytes += 4;
        self.next = word & ((1 << self.bits) - 1);
        Some(self.objects.start + (word >> self.bits))
    }

    pub(super) fn start(&mut self, local: usize, w: &mut Work) -> bool {
        if self.mode == Mode::Stripe {
            return false;
        }
        self.at = self.objects.start;
        self.skip = self.objects.end;
        if self.mode != Mode::Full {
            self.next = self.memory[local] as usize;
            w.read_bytes += 4;
            if self.mode == Mode::Missing {
                self.skip = self.pop(w).unwrap_or(self.objects.end);
            }
        }
        true
    }

    pub(super) fn next(&mut self, w: &mut Work) -> Option<usize> {
        if self.mode == Mode::Present {
            return self.pop(w);
        }
        while self.at < self.objects.end {
            let pos = self.at;
            self.at += 1;
            if pos != self.skip {
                return Some(pos);
            }
            self.skip = self.pop(w).unwrap_or(self.objects.end);
        }
        None
    }

    pub(super) fn release(&mut self, space: &mut Space) {
        space.debit(&mut self.memory);
    }
}
