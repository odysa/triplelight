//! A packed select costs at least one directory and one payload word.
//! A saved call can fund at most two additional probes, including misses.
use super::{inspect, Bits, Work};

const MAX: u8 = 8;

#[derive(Default)]
pub(in super::super::super) struct SelectMeter {
    enabled: bool,
    start: bool,
    reused: u64,
    spent: u64,
    hits: u64,
    initial: u64,
}

impl SelectMeter {
    pub(in super::super::super) fn new(enabled: bool, start: bool) -> Self {
        debug_assert!(!start || enabled);
        Self {
            enabled,
            start,
            ..Self::default()
        }
    }

    /// Valid only on a complete PS walk where the first predicate's
    /// upper endpoint was omitted. At every layer after layer zero,
    /// its rank input is strictly interior (codes zero and one exist).
    pub(super) fn fund_initial(&mut self, cursors: &mut [Inverse]) {
        if self.start {
            for cursor in cursors.iter_mut().skip(1) {
                cursor.words = 1;
                self.initial += 1;
            }
            self.start = false;
        }
    }

    pub(in super::super::super) fn counters(self) -> [u64; 4] {
        [self.reused, self.spent, self.hits, self.initial]
    }
}

#[derive(Default, Clone, Copy)]
pub(super) struct Inverse {
    pending: u64,
    next: usize,
    base: usize,
    one: bool,
    words: u8,
}

impl Inverse {
    fn advance(
        &mut self,
        bits: &Bits,
        skip: usize,
        meter: &mut SelectMeter,
        w: &mut Work,
    ) -> Option<usize> {
        let mut need = skip;
        let start = if self.next == 0 {
            0
        } else {
            self.base / 64 + 1
        };
        for j in start..bits.words.len() {
            // Covers backward jumps (wrapping subtraction) too.
            if need >= 64 * self.words as usize {
                break;
            }
            self.words -= 1;
            meter.spent += 1;
            let value = inspect(&bits.words, j, w);
            let word = if self.one { value } else { !value };
            let found = word.count_ones() as usize;
            if need < found {
                self.pending = word;
                self.base = j * 64;
                meter.hits += 1;
                return Some(need);
            }
            need -= found;
        }
        None
    }

    #[inline]
    pub(super) fn step(
        &mut self,
        bits: &Bits,
        one: bool,
        rank: usize,
        meter: &mut SelectMeter,
        w: &mut Work,
    ) -> usize {
        debug_assert!(bits.n <= u32::MAX as usize);
        let skip = rank.wrapping_sub(self.next);
        let saved = self.pending.count_ones() as usize;
        let remaining = if self.one != one {
            None
        } else if skip < saved {
            if meter.enabled {
                meter.reused += 1;
            }
            Some(skip)
        } else if self.words != 0 {
            self.advance(bits, skip - saved, meter, w)
        } else {
            None
        };
        let at = if let Some(k) = remaining {
            if meter.enabled {
                self.words = MAX.min(self.words + 2);
            }
            for _ in 0..k {
                self.pending &= self.pending - 1;
            }
            let at = self.base + self.pending.trailing_zeros() as usize;
            self.pending &= self.pending - 1;
            at
        } else {
            let (at, word) = bits.selected(one, rank, w);
            self.base = at & !63;
            self.one = one;
            self.pending = (if one { word } else { !word }) & ((u64::MAX << 1) << (at % 64));
            at
        };
        self.next = rank + 1;
        at
    }
}
