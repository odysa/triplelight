//! Separate locality models for scratch tables touched during construction.
pub use super::super::diagnostics::cache::Counts;
pub(super) use super::super::diagnostics::cache::Tracker;

pub(super) struct Placement {
    width: usize,
    slots: Tracker,
    cursors: Tracker,
}
impl Placement {
    pub fn new(tokens: usize, labels: usize) -> Self {
        let width = usize::BITS as usize - tokens.saturating_sub(1).leading_zeros() as usize;
        Self {
            width,
            slots: Tracker::new((tokens * width).div_ceil(64) * 8),
            cursors: Tracker::new(labels * 8),
        }
    }
    pub fn write(&mut self, ticket: usize, post: usize) {
        self.cursors.touch(ticket);
        if self.width == 0 {
            return;
        }
        let bit = post * self.width;
        self.slots.touch(bit / 64);
        if bit % 64 + self.width > 64 {
            self.slots.touch(bit / 64 + 1);
        }
    }
    pub fn finish(self) -> [Counts; 2] {
        [self.cursors.finish(), self.slots.finish()]
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn packed_sequential_and_scrambled_replays_have_identical_word_counts() {
        for n in [0, 1, 2, 3, 64, 65, 1025, 65_537, 1_000_003] {
            let mut a = Placement::new(n, n);
            let mut b = Placement::new(n, n);
            for j in 0..n {
                a.write(j, j);
                let k = if j % 2 == 0 { j / 2 } else { n - 1 - j / 2 };
                b.write(k, k);
            }
            for (a, b) in a.finish().into_iter().zip(b.finish()) {
                assert_eq!(a.references, b.references);
                assert_eq!(a.sequential_lines, a.misses_32k);
                assert_eq!(a.sequential_lines, a.misses_2m);
                assert!(a.misses_32k <= b.misses_32k);
                assert!(a.misses_2m <= b.misses_2m);
            }
        }
    }
}
