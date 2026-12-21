//! Diagnostic-only replay model. Each vector gets a separate, initially
//! empty eight-way LRU cache with 64-byte lines and no prefetch.
#[derive(Default, Debug, PartialEq, Eq)]
pub struct Counts {
    pub references: u64,
    pub sequential_lines: u64,
    pub misses_32k: u64,
    pub misses_2m: u64,
}

struct Cache(Vec<[usize; 8]>);
impl Cache {
    fn new(lines: usize) -> Self {
        Self(vec![[usize::MAX; 8]; lines / 8])
    }
    fn miss(&mut self, line: usize) -> bool {
        let index = line % self.0.len();
        let set = &mut self.0[index];
        let position = set.iter().position(|&tag| tag == line);
        let i = position.unwrap_or(7);
        set[..=i].rotate_right(1);
        set[0] = line;
        position.is_none()
    }
}
pub(super) struct Tracker {
    counts: Counts,
    small: Cache,
    large: Cache,
}
impl Tracker {
    pub(super) fn new(bytes: usize) -> Self {
        Self {
            counts: Counts {
                sequential_lines: bytes.div_ceil(64) as u64,
                ..Counts::default()
            },
            small: Cache::new(512),
            large: Cache::new(32_768),
        }
    }
    pub(super) fn finish(self) -> Counts {
        self.counts
    }
    pub(super) fn touch(&mut self, word: usize) {
        let line = word / 8;
        self.counts.references += 1;
        self.counts.misses_32k += u64::from(self.small.miss(line));
        self.counts.misses_2m += u64::from(self.large.miss(line));
    }
}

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
    fn conflicting_ninth_line_evicts_the_least_recently_used() {
        let mut c = Cache::new(64);
        for i in 0..8 {
            assert!(c.miss(i * 8));
        }
        assert!(!c.miss(0));
        assert!(c.miss(64));
        assert!(!c.miss(0));
        assert!(c.miss(8));
        assert!(c.miss(1));
        assert!(!c.miss(0));
    }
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
