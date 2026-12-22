//! A packed select costs at least one directory and one payload word.
//! A saved call can fund at most two additional probes, including misses.
use super::{inspect, Bits, Span, Work};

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

    /// A complete PS walk omits one interior upper rank per eligible
    /// plane. Local eligibility is a suffix of the clipped planes.
    pub(super) fn fund_initial(
        &mut self,
        cursors: &mut [Inverse],
        lower: usize,
        local: usize,
    ) -> bool {
        if !std::mem::take(&mut self.start) {
            return false;
        }
        let boundary = cursors.len() - local;
        debug_assert!(lower <= boundary);
        for (d, cursor) in cursors.iter_mut().enumerate() {
            if (1..lower).contains(&d) || d >= boundary {
                cursor.words = 1;
                self.initial += 1;
            }
        }
        true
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
    affine: bool,
}

impl Inverse {
    /// Bind the first suffix already read by a forward rank, or
    /// represent an all-one-polarity span by an affine inverse.
    pub(super) fn bind(
        &mut self,
        bits: &Bits,
        parent: Span,
        bit: usize,
        mode: &str,
        w: &mut Work,
    ) -> Span {
        let (split, word) = bits.split_word(parent.clone(), w);
        let child = split[bit].clone();
        if child.is_empty() {
            return child;
        }
        let one = bit == 1;
        let first = if one {
            child.start - (bits.n - bits.ones)
        } else {
            child.start
        };
        if matches!(mode, "affine" | "both") && child.len() == parent.len() {
            self.affine = true;
            self.one = one;
            self.next = first;
            self.base = parent.start;
            self.pending = parent.len() as u64;
        } else if let Some(word) = word.filter(|_| matches!(mode, "left" | "both")) {
            self.one = one;
            self.next = first;
            self.base = parent.start & !63;
            self.pending = (if one { word } else { !word }) & (u64::MAX << (parent.start % 64));
        }
        child
    }

    /// Only during the first complete-PS inverse. A successful cold
    /// probe returns two words. Transfer one to an adjacent unfunded
    /// selector if its desired occurrence can still be in word zero.
    pub(super) fn relay(cursors: &mut [Self], depth: usize, rank: usize) {
        if rank < 64
            && depth + 1 < cursors.len()
            && cursors[depth].words == 0
            && cursors[depth + 1].words >= 2
        {
            cursors[depth + 1].words -= 1;
            cursors[depth].words = 1;
        }
    }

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
        if self.affine {
            let offset = rank.wrapping_sub(self.next);
            if self.one == one && offset < self.pending as usize {
                return self.base + offset;
            }
            *self = Self::default();
        }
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
