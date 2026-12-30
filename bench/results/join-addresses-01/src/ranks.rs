//! Batched row feasibility ranks, using the *transposed* binary margin
//! slack indexed by row count. No completion is needed for these ranks.
const INF: i32 = i32::MAX / 4;

#[derive(Clone, Copy)]
struct Minima {
    plain: i32,
    shifted: i32,
    lazy: i32,
}
impl Minima {
    const EMPTY: Self = Self {
        plain: INF,
        shifted: INF,
        lazy: 0,
    };
    #[inline]
    fn increment(&mut self) {
        self.plain += 1;
        self.shifted += 1;
        self.lazy += 1;
    }
}

#[derive(Default)]
pub(super) struct Ranks {
    levels: Vec<Minima>,
    base: usize,
    split: Vec<usize>,
}

impl Ranks {
    // Descending row and column orders. The threshold t=0..rows denotes
    // how many of the largest remaining row demands are tested.
    pub fn reset(
        &mut self,
        degrees: &[u32],
        by_row: &[usize],
        counts: &[super::Column],
        by_label: &[usize],
    ) {
        let r = degrees.len();
        let m = counts.len();
        self.base = (r + 1).next_power_of_two();
        self.levels.clear();
        self.levels.resize(2 * self.base, Minima::EMPTY);
        self.split.clear();
        self.split.resize(m + 1, 0);
        let mut live = m;
        let mut slack = 0i32;
        for h in 0..=r {
            let next = if h == r { 0 } else { degrees[by_row[h]] as i32 };
            if h < r {
                self.split[next as usize] = h + 1;
            }
            self.levels[self.base + h] = Minima {
                plain: slack,
                shifted: slack - next,
                lazy: 0,
            };
            while live > 0 && counts[by_label[live - 1]].count as usize <= h {
                live -= 1;
            }
            slack += live as i32 - next;
            assert!(slack >= 0);
        }
        assert_eq!(slack, 0);
        for i in (1..self.base).rev() {
            self.merge(i);
        }
    }
    #[inline(always)]
    fn merge(&mut self, i: usize) {
        let a = self.levels[2 * i];
        let b = self.levels[2 * i + 1];
        let parent = &mut self.levels[i];
        parent.plain = a.plain.min(b.plain) + parent.lazy;
        parent.shifted = a.shifted.min(b.shifted) + parent.lazy;
    }
    // Adding an element of frequency c to X adds one at h<c.
    pub fn insert(&mut self, c: u32) {
        let mut i = self.base + c as usize;
        while i > 1 {
            if i & 1 == 1 {
                self.levels[i - 1].increment();
            }
            i >>= 1;
            self.merge(i);
        }
    }
    // max |T intersect X| over feasible contents T of a row of size d.
    // The additional penalty is max(0, d - degree[h]), using degree[r]=0.
    #[inline]
    pub fn rank(&self, d: u32) -> usize {
        let mut i = self.base + self.split[d as usize];
        let mut left = INF;
        let mut right = self.levels[i].shifted;
        while i > 1 {
            if i & 1 != 0 {
                left = left.min(self.levels[i - 1].plain);
            } else {
                right = right.min(self.levels[i + 1].shifted);
            }
            i >>= 1;
            left += self.levels[i].lazy;
            right += self.levels[i].lazy;
        }
        let result = left.min(right + d as i32);
        debug_assert!(result >= 0 && result <= d as i32);
        result as usize
    }
}
