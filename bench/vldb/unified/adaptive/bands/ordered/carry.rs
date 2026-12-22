//! A band spanning h internal block boundaries needs log2(h+1)
//! bits of rolling state. Place them directly at that band's first
//! boundary in a bit array. The ranges are disjoint since log2(h+1)
//! rounded up is at most h, including zero for a single-block band.
use super::{Space, Work};
use std::ops::Range;

pub(super) struct Carry {
    shift: usize,
    boundaries: usize,
    admitted: bool,
    state: Vec<u64>,
}

#[derive(Clone, Copy)]
struct Counter {
    first: usize,
    width: usize,
}

impl Counter {
    fn load(self, state: &[u64], w: &mut Work) -> usize {
        let i = self.first / 64;
        let bit = self.first % 64;
        w.read_bytes += 8;
        let mut value = state[i] >> bit;
        if bit + self.width > 64 {
            w.read_bytes += 8;
            value |= state[i + 1] << (64 - bit);
        }
        value as usize & ((1 << self.width) - 1)
    }

    fn store(self, state: &mut [u64], value: usize, w: &mut Work, space: &mut Space) {
        debug_assert!(value < (1 << self.width));
        let i = self.first / 64;
        let bit = self.first % 64;
        let mask = (1u64 << self.width) - 1;
        let value = value as u64;
        w.read_bytes += 8;
        space.writes += 8;
        state[i] = (state[i] & !(mask << bit)) | (value << bit);
        if bit + self.width > 64 {
            w.read_bytes += 8;
            space.writes += 8;
            state[i + 1] = (state[i + 1] & !(mask >> (64 - bit))) | (value >> (64 - bit));
        }
    }
}

impl Carry {
    pub(super) fn new(count: usize, shift: usize) -> Self {
        Self {
            shift,
            boundaries: (count - 1) >> shift,
            admitted: false,
            state: Vec::new(),
        }
    }

    pub(super) fn begin(&mut self, col: usize, w: &mut Work, space: &mut Space) -> bool {
        // Decide once at the first column. Late admission would need
        // a separate reconstruction of all omitted prefixes.
        if col == 0 {
            let words = self.boundaries.div_ceil(64);
            self.admitted = space.assign(&mut self.state, words);
            if self.admitted {
                space.bits += self.boundaries as u64;
                space.writes += 8 * words as u64;
                w.buffered += words as u64;
            }
        }
        self.admitted
    }

    pub(super) fn segment(
        &mut self,
        span: Range<usize>,
        tag: usize,
        finish: impl FnOnce(usize, &mut Work) -> usize,
        w: &mut Work,
        space: &mut Space,
    ) -> Range<usize> {
        let k = self.shift;
        let first = span.start >> k;
        let h = ((span.end - 1) >> k) - first;
        let counter = Counter {
            first,
            width: (usize::BITS - h.leading_zeros()) as usize,
        };
        let prior = if h == 0 {
            0
        } else {
            counter.load(&self.state, w)
        };
        let block = first + prior;
        let start = (block << k) | (tag & ((1 << k) - 1));
        debug_assert!(span.contains(&start));
        let end = finish(start, w);
        debug_assert!(end <= span.end);
        space.segments += 1;
        space.steps += u64::from(h != 0);
        if end < span.end && end >> k != block {
            let next = (end >> k) - first;
            counter.store(&mut self.state, next, w, space);
            space.changes += 1;
            space.crossed += (next - prior) as u64;
        }
        start..end
    }

    pub(super) fn release(&mut self, space: &mut Space) {
        space.debit(&mut self.state);
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adjacent_counter_fields_can_straddle_word_boundaries() {
        for width in 1..=32 {
            for first in 0..128 {
                let counter = Counter { first, width };
                let mut s = [u64::MAX; 3];
                let mut w = Work::default();
                let mut space = Space::default();
                for value in [0, 1, (1usize << width) - 1] {
                    counter.store(&mut s, value, &mut w, &mut space);
                    assert_eq!(counter.load(&s, &mut w), value);
                    for i in 0..192 {
                        if !(first..first + width).contains(&i) {
                            assert_eq!((s[i / 64] >> (i % 64)) & 1, 1);
                        }
                    }
                }
            }
        }
    }
}
