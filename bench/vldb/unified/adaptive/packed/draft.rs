//! Mutable fields during construction. Only the sealed, immutable
//! bit array crosses the image boundary.
use super::{Packed, Work};

pub(in crate::adaptive) struct Draft(Packed);

impl Draft {
    pub(in crate::adaptive) fn blank(len: usize, max: u64) -> Self {
        let width = 64 - max.leading_zeros() as usize;
        Self(Packed {
            len,
            width,
            words: vec![0; (len * width).div_ceil(64)],
        })
    }

    fn get(&self, i: usize) -> u64 {
        self.0.get(i, &mut Work::default())
    }

    fn flip(&mut self, i: usize, delta: u64) {
        let Packed { len, width, words } = &mut self.0;
        debug_assert!(i < *len && 64 - delta.leading_zeros() as usize <= *width);
        if delta == 0 {
            return;
        }
        let at = i * *width;
        let shift = at % 64;
        words[at / 64] ^= delta << shift;
        if shift + *width > 64 {
            words[at / 64 + 1] ^= delta >> (64 - shift);
        }
    }

    /// Assign a virgin field once, including zero-width fields.
    pub(in crate::adaptive) fn put(&mut self, i: usize, value: u64) {
        debug_assert_eq!(self.get(i), 0);
        self.flip(i, value);
    }

    /// Advance a nondecreasing output cursor, returning its new offset.
    pub(in crate::adaptive) fn advance(&mut self, i: usize, increment: usize) -> usize {
        let old = self.get(i);
        let new = old + increment as u64;
        self.flip(i, old ^ new);
        new as usize
    }

    /// Replace counts by their exclusive prefix sums in the same fields.
    pub(in crate::adaptive) fn starts(&mut self) {
        let mut prior = 0;
        for i in 0..self.0.len {
            let n = self.get(i);
            self.flip(i, n ^ prior);
            prior += n;
        }
    }

    pub(in crate::adaptive) fn finish(self) -> Packed {
        self.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn fields_do_not_interfere_even_at_both_word_edges() {
        for width in 0..=64 {
            let high = ((1u128 << width) - 1) as u64;
            let mut x = Draft::blank(131, high);
            for i in (0..131).rev() {
                let old = high.wrapping_sub(i as u64) & high;
                x.put(i, old);
                assert_eq!(x.advance(i, (high - old) as usize), high as usize);
            }
            let column = x.finish();
            for i in 0..131 {
                assert_eq!(column.get(i, &mut Work::default()), high);
            }
        }
    }

    #[test]
    fn carries_convert_excess_counts_to_exclusive_prefixes() {
        let mut positions = Draft::blank(199, 20100);
        for i in 0..199 {
            positions.advance(i, i);
        }
        positions.starts();
        let mut next = 0;
        for i in 0..199 {
            assert_eq!(positions.get(i), next);
            next += i as u64;
        }
    }
}
