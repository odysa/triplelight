//! A short-lived monotone list. The high bits are unary differentials,
//! the low bits a packed stream. Both streams are forward only. The root
//! is the implicit list 0..groups. Identical adjacent values are legal
//! after one owner contributes several edges to a packet.

pub(super) struct Queue {
    count: usize,
    shift: usize,
    low: usize,
    data: Vec<u64>,
    written: usize,
}

impl Queue {
    /// Every shift is an upper bound on the encoded unary and low
    /// fields. Suppose the children together carry c rows. Charge each
    /// child with low width a and its parent with low width b. A parent
    /// has <= c rows, so together they pay (2+a+b)c ordinal bits before
    /// the unary tails. Pending siblings have <= n-c rows and can pay
    /// the same coefficient by taking width 1+a+b. Include all rounding.
    pub(super) fn split_limit(n: usize, groups: usize, depth: usize) -> usize {
        let u = groups - 1;
        let mut bits = usize::MAX;
        for a in 0..=6 {
            for b in 0..=6 {
                let charge = n * (2 + a + b) + depth * (u >> (1 + a + b)) + 2 * (u >> a) + (u >> b);
                bits = bits.min(charge);
            }
        }
        8 * (bits.div_ceil(64) + 2 * (depth + 3))
    }

    pub(super) fn root(groups: usize) -> Self {
        Self {
            count: groups,
            shift: 0,
            low: 0,
            data: Vec::new(),
            written: groups,
        }
    }

    pub(super) fn new(universe: usize, count: usize) -> Self {
        debug_assert!(universe > 0 && count > 0);
        let shift = (universe / count).max(1).ilog2() as usize;
        let low = (count + ((universe - 1) >> shift)).div_ceil(64);
        let words = low + (count * shift).div_ceil(64);
        Self {
            count,
            shift,
            low,
            data: vec![0; words],
            written: 0,
        }
    }

    pub(super) fn bytes(&self) -> usize {
        self.data.capacity() * 8
    }

    pub(super) fn len(&self) -> usize {
        self.count
    }

    #[inline]
    pub(super) fn push(&mut self, x: u32) {
        let i = self.written;
        debug_assert!(i < self.count);
        let hi = i + ((x as usize) >> self.shift);
        self.data[hi / 64] |= 1 << (hi % 64);
        if self.shift != 0 {
            let lo = u64::from(x) & ((1 << self.shift) - 1);
            let pos = i * self.shift;
            let word = self.low + pos / 64;
            let bit = pos % 64;
            self.data[word] |= lo << bit;
            if bit + self.shift > 64 {
                self.data[word + 1] = lo >> (64 - bit);
            }
        }
        self.written += 1;
    }

    pub(super) fn values(&self) -> impl Iterator<Item = u32> + Clone + '_ {
        debug_assert_eq!(self.written, self.count);
        let (high, low) = self.data.split_at(self.low);
        let mut word = 0;
        let mut active = 0u64;
        (0..self.count).map(move |i| {
            if high.is_empty() {
                return i as u32;
            }
            while active == 0 {
                active = high[word];
                word += 1;
            }
            let position = 64 * (word - 1) + active.trailing_zeros() as usize;
            active &= active - 1;
            let hi = (position - i) as u32;
            if self.shift == 0 {
                return hi;
            }
            let pos = i * self.shift;
            let offset = pos % 64;
            let mut lo = low[pos / 64] >> offset;
            if offset + self.shift > 64 {
                lo |= low[pos / 64 + 1] << (64 - offset);
            }
            (hi << self.shift) | (lo as u32 & ((1 << self.shift) - 1))
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn split_limit_covers_all_live_compositions_of_small_frontiers() {
        for n in (1..=19).chain([63, 64, 65, 127, 128, 129, 257]) {
            let universes: Vec<_> = if n <= 19 {
                (1..=n).collect()
            } else {
                vec![1, 2, 7, n / 2, n - 1, n]
            };
            for groups in universes {
                let cost = std::iter::once(0)
                    .chain((1..=n).map(|k| Queue::new(groups, k).bytes()))
                    .collect::<Vec<_>>();
                // The possible true parents are a subset of 0..=c.
                // Let every pair of children share any such parent.
                let current = (0..=n)
                    .map(|c| {
                        let children = (0..=c).map(|l| cost[l] + cost[c - l]).max().unwrap();
                        children + cost[..=c].iter().max().unwrap()
                    })
                    .collect::<Vec<_>>();
                let mut pending = vec![0; n + 1];
                for d in 0..=8 {
                    let worst = (0..=n).map(|c| current[c] + pending[n - c]).max().unwrap();
                    assert!(worst <= Queue::split_limit(n, groups, d));
                    pending = (0..=n)
                        .map(|budget| {
                            (0..=budget)
                                .map(|k| cost[k] + pending[budget - k])
                                .max()
                                .unwrap()
                        })
                        .collect();
                }
            }
        }
    }

    #[test]
    fn lists_cross_every_alignment_and_replicate_owners() {
        for universe in [1, 2, 3, 7, 63, 64, 128, 501, 4097, u32::MAX as usize] {
            for n in [1usize, 2, 3, 63, 64, 65, 997, 5133] {
                let mut list = Queue::new(universe, n);
                let values = (0..n)
                    .map(|i| ((universe - 1) * i / (n - 1).max(1)) as u32)
                    .collect::<Vec<_>>();
                for &value in &values {
                    list.push(value);
                }
                assert_eq!(list.values().collect::<Vec<_>>(), values);
                let ratio = (universe.max(n) as f64) / n as f64;
                let bits = n as f64 * (2.0 + ratio.log2());
                assert!((8 * list.bytes()) as f64 <= bits + 126.0);
            }
        }
    }
}
