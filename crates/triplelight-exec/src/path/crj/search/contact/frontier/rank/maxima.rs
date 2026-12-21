//! Each leaf starts unassigned, then acquires a permanent witness
//! rank and finally becomes zero when its column retires. Padding
//! leaves are permanently zero and can never pass a prefix test.
use super::{END, Space};

pub(super) struct Maxima {
    values: Vec<u32>,
    minimum: Vec<u32>,
    unowned: Vec<u64>,
    packed: bool,
    capacity: usize,
    n: usize,
}

impl Maxima {
    pub(super) fn charge(n: usize, runs: bool, full: bool) -> usize {
        let capacity = n.next_power_of_two();
        (1 + usize::from(runs)) * 2 * capacity * size_of::<u32>()
            + usize::from(full) * capacity.div_ceil(64) * size_of::<u64>()
    }

    pub(super) fn new(
        n: usize,
        runs: bool,
        packed: bool,
        full: bool,
        space: &Space<'_>,
    ) -> Option<Self> {
        debug_assert!(!runs || !packed);
        let capacity = n.next_power_of_two();
        let mut values = Vec::new();
        values.try_reserve_exact(2 * capacity).ok()?;
        while values.len() < 2 * capacity {
            space.check();
            values.resize((values.len() + 4096).min(2 * capacity), 0);
        }
        for batch in values[capacity..capacity + n].chunks_mut(4096) {
            space.check();
            batch.fill(END)
        }
        // One extra bit per internal node. The packed overflow bit
        // alone cannot distinguish an exact high rank from no owner.
        let mut unowned = Vec::new();
        if full {
            let words = capacity.div_ceil(64);
            unowned.try_reserve_exact(words).ok()?;
            unowned.resize(words, 0u64)
        }
        for k in (1..capacity).rev() {
            if k.is_multiple_of(4096) {
                space.check()
            }
            let value = values[2 * k].max(values[2 * k + 1]);
            if full && value != 0 {
                unowned[k / 64] |= 1 << (k % 64)
            }
            values[k] = if packed && value != 0 { 1 << 31 } else { value };
        }
        let mut minimum = Vec::new();
        if runs {
            minimum.try_reserve_exact(2 * capacity).ok()?;
            while minimum.len() < 2 * capacity {
                space.check();
                minimum.resize((minimum.len() + 4096).min(2 * capacity), END);
            }
        }
        Some(Self {
            values,
            minimum,
            unowned,
            capacity,
            packed,
            n,
        })
    }

    pub(super) fn width(&self) -> usize {
        self.capacity
    }

    pub(super) fn at(&self, k: u32) -> u32 {
        self.values[self.capacity + k as usize]
    }

    /// Leaves retain exact ranks even in packed mode. Internal nodes
    /// summarize ranks 1..=31. Bit 31 must always remain visible,
    /// representing both unassigned columns and larger ranks.
    pub(super) fn mask(&self, i: usize) -> u32 {
        let value = self.values[i];
        if i < self.capacity || value == 0 {
            value
        } else {
            1 << (value - 1).min(31)
        }
    }

    pub(super) fn lower(&mut self, k: u32, rank: u32) {
        let mut i = self.capacity + k as usize;
        debug_assert!(self.values[i] == END || rank == 0);
        if !self.minimum.is_empty() {
            let mut j = i;
            self.minimum[j] = if rank == 0 { END } else { rank };
            while j > 1 {
                j /= 2;
                let min = self.minimum[2 * j].min(self.minimum[2 * j + 1]);
                if self.minimum[j] == min {
                    break;
                }
                self.minimum[j] = min;
            }
        }
        let assign = self.values[i] == END;
        self.values[i] = rank;
        if assign && !self.unowned.is_empty() {
            let mut j = i;
            while j > 1 {
                if self.pending(j ^ 1) {
                    break;
                }
                j /= 2;
                self.unowned[j / 64] &= !(1 << (j % 64));
            }
        }
        while i > 1 {
            i /= 2;
            let summary = if self.packed {
                self.mask(2 * i) | self.mask(2 * i + 1)
            } else {
                self.values[2 * i].max(self.values[2 * i + 1])
            };
            if self.values[i] == summary {
                break;
            }
            self.values[i] = summary;
        }
    }

    fn pending(&self, i: usize) -> bool {
        if i >= self.capacity {
            self.values[i] == END
        } else {
            self.unowned[i / 64] & (1 << (i % 64)) != 0
        }
    }

    pub(super) fn settled(&self) -> bool {
        self.unowned.is_empty() || !self.pending(1)
    }

    /// A dense or universal proof must stop at the next unowned
    /// column in the complete nomination control. Other plans use the
    /// original skip, with no extra allocation.
    pub(super) fn cap(&self, start: u32, end: u32) -> Option<u32> {
        let end = if self.unowned.is_empty() {
            end
        } else {
            end.min(self.next_where(start, |i| self.pending(i)))
        };
        (end > start).then_some(end)
    }

    pub(super) fn outside(&self, start: u32, low: u32, high: u32) -> u32 {
        debug_assert!(!self.packed);
        self.next_where(start, |i| {
            self.values[i] > high || (low > 1 && self.minimum[i] < low)
        })
    }

    pub(super) fn uncovered(&self, start: u32, reached: u32) -> u32 {
        debug_assert!(self.packed && reached < 1 << 31);
        self.next_where(start, |i| self.mask(i) & !reached != 0)
    }

    /// Climb the dyadic cover of the remaining suffix until one
    /// segment has a visible leaf. Descend to its leftmost match.
    fn next_where(&self, start: u32, visible: impl Fn(usize) -> bool) -> u32 {
        let mut i = self.capacity + start as usize;
        while i < 2 * self.capacity {
            while i.is_multiple_of(2) {
                i /= 2
            }
            if visible(i) {
                while i < self.capacity {
                    i *= 2;
                    i += usize::from(!visible(i));
                }
                return (i - self.capacity) as u32;
            }
            i += 1;
            if i.is_power_of_two() {
                break;
            }
        }
        self.n as u32
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rank_thresholds_match_a_suffix_scan_across_padding_and_deletions() {
        let space = Space::new(None, 0, None).unwrap();
        for n in [0u32, 1, 2, 7, 8, 9, 31, 64, 127] {
            let mut tree = Maxima::new(n as usize, true, false, false, &space).unwrap();
            let mut list = vec![END; n as usize];
            for pass in 0..=2 * n {
                if pass > 0 {
                    let k = (pass * 37) % n;
                    let rank = if pass <= n { pass % 7 + 1 } else { 0 };
                    list[k as usize] = rank;
                    tree.lower(k, rank);
                }
                for start in 0..=n {
                    for floor in 0..=7 {
                        for low in [1, floor.max(1)] {
                            let want = (start..n)
                                .find(|&i| {
                                    let rank = list[i as usize];
                                    rank > 0 && !(low..=floor).contains(&rank)
                                })
                                .unwrap_or(n);
                            assert_eq!(tree.outside(start, low, floor), want);
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn packed_rank_summaries_never_skip_overflow_or_unassigned_columns() {
        let space = Space::new(None, 0, None).unwrap();
        for n in [0u32, 1, 2, 7, 32, 63, 127] {
            let mut tree = Maxima::new(n as usize, false, true, true, &space).unwrap();
            let mut list = vec![END; n as usize];
            for pass in 0..=2 * n {
                if pass > 0 {
                    let k = (pass * 37) % n;
                    let rank = if pass <= n { pass % 63 + 1 } else { 0 };
                    list[k as usize] = rank;
                    tree.lower(k, rank);
                }
                assert_eq!(tree.settled(), !list.contains(&END));
                for start in 0..=n {
                    let stop = (start..n).find(|&i| list[i as usize] == END).unwrap_or(n);
                    assert_eq!(tree.cap(start, n), (stop > start).then_some(stop));
                    for mask in [0, 1, 7, 0x7fff_ffff, 0x5555_5555] {
                        let want = (start..n)
                            .find(|&i| {
                                let rank = list[i as usize];
                                rank > 31 || (rank != 0 && mask & (1 << (rank - 1)) == 0)
                            })
                            .unwrap_or(n);
                        assert_eq!(tree.uncovered(start, mask), want);
                    }
                }
            }
        }
    }
}
