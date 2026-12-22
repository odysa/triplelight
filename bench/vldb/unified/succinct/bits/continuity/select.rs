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

/// A rank-bound first hit is new relative to the unbound cursor.
/// Preserve its ordinary balance by discarding or isolating the rebate.
#[derive(Default, Clone, Copy)]
enum Rebate {
    #[default]
    Ordinary,
    Discard,
    Reserve,
}

#[derive(Default, Clone, Copy)]
pub(super) struct Inverse {
    pending: u64,
    next: usize,
    base: usize,
    one: bool,
    words: u8,
    affine: bool,
    first: Rebate,
    reserve: u8,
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
        if matches!(mode, "affine" | "both" | "guarded" | "reserve") && child.len() == parent.len()
        {
            self.affine = true;
            self.one = one;
            self.next = first;
            self.base = parent.start;
            self.pending = parent.len() as u64;
        } else if let Some(word) =
            word.filter(|_| matches!(mode, "left" | "both" | "guarded" | "reserve"))
        {
            self.one = one;
            self.next = first;
            self.first = match mode {
                "guarded" => Rebate::Discard,
                "reserve" => Rebate::Reserve,
                _ => Rebate::Ordinary,
            };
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
    ) -> Option<(usize, Rebate)> {
        let mut need = skip;
        let mut extra = false;
        let start = if self.next == 0 {
            0
        } else {
            self.base / 64 + 1
        };
        for j in start..bits.words.len() {
            // Covers backward jumps (wrapping subtraction) too.
            // The ordinary cursor would stop at the first failed
            // capacity test. Continue only from the separate reserve.
            extra |= need >= 64 * self.words as usize;
            if extra {
                if need >= 64 * self.reserve as usize {
                    break;
                }
                self.reserve -= 1;
            } else {
                self.words -= 1;
            }
            meter.spent += 1;
            let value = inspect(&bits.words, j, w);
            let word = if self.one { value } else { !value };
            let found = word.count_ones() as usize;
            if need < found {
                self.pending = word;
                self.base = j * 64;
                meter.hits += 1;
                return Some((
                    need,
                    if extra {
                        Rebate::Reserve
                    } else {
                        Rebate::Ordinary
                    },
                ));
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
        let first = std::mem::take(&mut self.first);
        let skip = rank.wrapping_sub(self.next);
        let saved = self.pending.count_ones() as usize;
        let remaining = if self.one != one {
            None
        } else if skip < saved {
            if meter.enabled {
                meter.reused += 1;
            }
            Some((skip, first))
        } else if self.words != 0 || self.reserve != 0 {
            self.advance(bits, skip - saved, meter, w)
        } else {
            None
        };
        let at = if let Some((k, rebate)) = remaining {
            if meter.enabled {
                match rebate {
                    Rebate::Ordinary => self.words = MAX.min(self.words + 2),
                    Rebate::Reserve => self.reserve += 2,
                    Rebate::Discard => (),
                }
                self.reserve = self.reserve.min(MAX - self.words);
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reserve_couples_the_non_affine_cursor_at_every_call() {
        let mut saved = 0;
        let mut exercised = 0;
        for n in [63, 65, 511, 513, 2047, 4097] {
            for stride in [2, 3, 8, 63, 64, 103, 509] {
                let bits = Bits::starts(n, (0..n).filter(|i| i % stride < 2 || i % 149 == 15));
                for left in [1, 3, 29, 62, 63, 64, 127, 509] {
                    if left >= n - 1 {
                        continue;
                    }
                    let span = left..n;
                    for bit in [0, 1] {
                        let child = bits.split(span.clone(), &mut Work::default())[bit].clone();
                        if child.is_empty() || child.len() == span.len() {
                            continue;
                        }
                        let offset = if bit == 1 { n - bits.ones } else { 0 };
                        let ranks = child.start - offset..child.end - offset;
                        for mode in ["guarded", "reserve"] {
                            let (mut a, mut b) = (Inverse::default(), Inverse::default());
                            let (mut wa, mut wb) = (Work::default(), Work::default());
                            let (mut ma, mut mb) =
                                (SelectMeter::new(true, false), SelectMeter::new(true, false));
                            bits.split(span.clone(), &mut wa);
                            b.bind(&bits, span.clone(), bit, mode, &mut wb);
                            assert_eq!(wa.read_bytes, wb.read_bytes);
                            for i in ranks
                                .clone()
                                .take(32)
                                .chain(ranks.clone().step_by(17))
                                .chain(ranks.clone().rev().step_by(7))
                            {
                                assert_eq!(
                                    a.step(&bits, bit == 1, i, &mut ma, &mut wa),
                                    b.step(&bits, bit == 1, i, &mut mb, &mut wb)
                                );
                                assert_eq!(
                                    (a.pending, a.next, a.base, a.one, a.words),
                                    (b.pending, b.next, b.base, b.one, b.words)
                                );
                                assert!(b.words + b.reserve <= MAX);
                                assert!(wb.read_bytes + 8 * b.reserve as u64 <= wa.read_bytes);
                                saved += u64::from(wa.read_bytes > wb.read_bytes);
                                exercised += u64::from(mb.spent > ma.spent);
                            }
                        }
                    }
                }
            }
        }
        assert!(saved > 0 && exercised > 0);
    }
}
