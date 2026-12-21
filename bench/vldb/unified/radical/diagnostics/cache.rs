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
pub(crate) struct Tracker {
    counts: Counts,
    small: Cache,
    large: Cache,
}
impl Tracker {
    pub(crate) fn new(bytes: usize) -> Self {
        Self {
            counts: Counts {
                sequential_lines: bytes.div_ceil(64) as u64,
                ..Counts::default()
            },
            small: Cache::new(512),
            large: Cache::new(32_768),
        }
    }
    pub(crate) fn finish(self) -> Counts {
        self.counts
    }
    pub(crate) fn touch(&mut self, word: usize) {
        let line = word / 8;
        self.counts.references += 1;
        self.counts.misses_32k += u64::from(self.small.miss(line));
        self.counts.misses_2m += u64::from(self.large.miss(line));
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
}
