//! Each leaf starts unassigned, then acquires a permanent witness
//! rank and finally becomes zero when its column retires. Padding
//! leaves are permanently zero and can never pass a prefix test.
use super::{END, Plan, Space, slots};

pub(super) struct Maxima {
    values: Vec<u32>,
    minimum: Vec<u32>,
    slots: slots::Slots,
    packed: bool,
    capacity: usize,
    n: usize,
}

impl Maxima {
    pub(super) fn charge(n: usize, runs: bool) -> usize {
        (1 + usize::from(runs)) * 2 * n.next_power_of_two() * size_of::<u32>()
    }

    pub(super) fn new(n: usize, runs: bool, packed: bool, space: &Space<'_>) -> Option<Self> {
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
        for k in (1..capacity).rev() {
            if k.is_multiple_of(4096) {
                space.check()
            }
            let value = values[2 * k].max(values[2 * k + 1]);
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
            slots: slots::Slots::default(),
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

    pub(super) fn bit(&self, rank: u32) -> u32 {
        self.slots.bit(rank)
    }

    /// Rebuilding the summary costs a linear scan, at most once per
    /// exact slot plus the epoch transition. The underlying ranks and
    /// all column ordinals remain unchanged.
    pub(super) fn admit(
        &mut self,
        rank: u32,
        plan: Plan,
        work: &mut slots::Work,
        space: &mut Space<'_>,
        passive: impl Fn(usize) -> bool,
    ) -> bool {
        let leaves = &mut self.values[self.capacity..self.capacity + self.n];
        if !self.slots.update(rank, plan, leaves, work, space, passive) {
            return false;
        }
        for i in (1..self.capacity).rev() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            self.values[i] = self.mask(2 * i) | self.mask(2 * i + 1);
        }
        true
    }

    /// Leaves retain exact ranks even in packed mode. Bit 31 must
    /// always remain visible for unassigned and unencoded ranks.
    pub(super) fn mask(&self, i: usize) -> u32 {
        let value = self.values[i];
        if i < self.capacity || value == 0 {
            value
        } else {
            match self.bit(value) {
                0 => 1 << 31,
                bit => bit,
            }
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
        if self.values[i] == END {
            self.slots.consume(rank);
        }
        self.values[i] = rank;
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
            let mut tree = Maxima::new(n as usize, true, false, &space).unwrap();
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
            let mut tree = Maxima::new(n as usize, false, true, &space).unwrap();
            let mut list = vec![END; n as usize];
            for pass in 0..=2 * n {
                if pass > 0 {
                    let k = (pass * 37) % n;
                    let rank = if pass <= n { pass % 63 + 1 } else { 0 };
                    list[k as usize] = rank;
                    tree.lower(k, rank);
                }
                for start in 0..=n {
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
