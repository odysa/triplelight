//! Globally aligned dyadic cells. Their origin never changes when a
//! parent expands its numeric range, so occupied cells merge exactly.
use super::{Entry, Triple};

pub(super) const FULL: u64 = 7 * 256 * 256 * 256;

#[derive(Clone, Copy)]
pub(super) struct Axis {
    shift: u32,
    start: u64,
    lo: u64,
    hi: u64,
}

impl Axis {
    fn new(lo: u64, hi: u64, bins: u32) -> Self {
        // At most one extra halving is needed when a power-of-two
        // boundary crosses the interval. Shift 64 spans all u64 IDs.
        let at = |x: u64, q: u32| (u128::from(x) >> q) as u64;
        let mut shift = if bins == 1 {
            64
        } else {
            u64::BITS - ((hi - lo) / u64::from(bins)).leading_zeros()
        };
        if at(hi, shift) - at(lo, shift) >= u64::from(bins) {
            shift += 1;
        }
        Self {
            shift,
            start: at(lo, shift),
            lo,
            hi,
        }
    }

    pub(super) fn bucket(self, id: u64) -> u32 {
        ((u128::from(id) >> self.shift) - u128::from(self.start)) as u32
    }

    fn left(self, rank: u32) -> u128 {
        (u128::from(self.start) + u128::from(rank)) << self.shift
    }

    pub(super) fn interval(self, rank: u32) -> [u64; 2] {
        let lo = self.left(rank).max(u128::from(self.lo));
        let hi = (self.left(rank + 1) - 1).min(u128::from(self.hi));
        debug_assert!(lo <= hi);
        [lo as u64, hi as u64]
    }

    fn mass(self, rank: u32) -> u64 {
        let n = u128::from(self.hi - self.lo) + 1;
        let prefix = |end: u128| {
            let x = end.saturating_sub(u128::from(self.lo)).min(n);
            (256 * x).div_ceil(n) as u64
        };
        prefix(self.left(rank + 1)) - prefix(self.left(rank))
    }
}

pub(super) fn cells(mut bits: u128) -> impl Iterator<Item = u32> {
    std::iter::from_fn(move || {
        if bits == 0 {
            return None;
        }
        let first = bits.trailing_zeros();
        bits &= bits - 1;
        Some(first)
    })
}

/// Mixed-radix order, S first. Inactive dimensions have radix one.
#[derive(Clone, Copy)]
pub(super) struct Grid {
    axes: [Axis; 3],
    radix: [u32; 3],
    scale: [u32; 3],
}

impl Grid {
    pub(super) fn new(bounds: Entry, selected: u8, bins: u32) -> Self {
        let radix = std::array::from_fn(|i| if selected & (1 << i) == 0 { 1 } else { bins });
        let axes = std::array::from_fn(|i| Axis::new(bounds.low[i], bounds.high[i], radix[i]));
        Self {
            axes,
            radix,
            scale: [1, radix[0], radix[0] * radix[1]],
        }
    }

    pub(super) fn bit(&self, row: Triple) -> u128 {
        let mut index = 0;
        for (i, x) in row.into_iter().enumerate() {
            index += self.scale[i] * self.axes[i].bucket(x);
        }
        1u128 << index
    }

    pub(super) fn axis(&self, k: usize) -> Axis {
        self.axes[k]
    }

    pub(super) fn digit(&self, index: u32, i: usize) -> u32 {
        (index / self.scale[i]) % self.radix[i]
    }

    /// An occupied source cell is wholly inside a destination cell.
    /// Use its lower corner as a representative, even if the corner
    /// is outside the clipped source bounds.
    pub(super) fn project(&self, target: &Self, bits: u128) -> u128 {
        let mut out = 0;
        for index in cells(bits) {
            let point = std::array::from_fn(|i| self.axes[i].left(self.digit(index, i)) as u64);
            out |= target.bit(point);
        }
        out
    }

    /// Multiply the three geometric series. The exponent of each term
    /// is a unique cell number, so the integer product has no carries.
    pub(super) fn window(&self, lo: Triple, hi: Triple) -> u128 {
        let mut set = 1u128;
        for i in 0..3 {
            let first = self.axes[i].bucket(lo[i]);
            let len = self.axes[i].bucket(hi[i]) + 1 - first;
            let step = self.scale[i];
            let sequence = ((1u128 << (len * step)) - 1) / ((1u128 << step) - 1);
            set *= sequence << (first * step);
        }
        set
    }

    pub(super) fn valid(&self, bounds: Entry, bits: u128) -> bool {
        if bits == 0 || bits & !self.window(bounds.low, bounds.high) != 0 {
            return false;
        }
        for i in 0..3 {
            if self.radix[i] == 1 {
                continue;
            }
            let mut left = bounds.high;
            left[i] = bounds.low[i];
            let mut right = bounds.low;
            right[i] = bounds.high[i];
            if self.window(bounds.low, left) & bits == 0
                || self.window(right, bounds.high) & bits == 0
            {
                return false;
            }
        }
        true
    }

    pub(super) fn count(&self, axis: usize, bits: u128) -> u64 {
        cells(bits).map(|rank| self.axes[axis].mass(rank)).sum()
    }

    /// For each nonempty subset of fixed coordinates, collapse all
    /// other dimensions and count each distinct projected cell once.
    pub(super) fn joint_cost(&self, bits: u128) -> u64 {
        let mut seen = [0u128; 7];
        let mut total = 0;
        for index in cells(bits) {
            let digits: [u32; 3] = std::array::from_fn(|i| self.digit(index, i));
            let mass: [u64; 3] = std::array::from_fn(|i| self.axes[i].mass(digits[i]));
            for (j, prior) in seen.iter_mut().enumerate() {
                let mut hits = 1;
                let mut at = 0;
                for i in 0..3 {
                    if (j + 1) & (1 << i) != 0 {
                        hits *= mass[i];
                        at += digits[i] * self.scale[i];
                    } else {
                        hits *= 256;
                    }
                }
                let bit = 1u128 << at;
                if *prior & bit == 0 {
                    total += hits;
                    *prior |= bit;
                }
            }
        }
        total
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn minimal_shift_and_virtual_mass_cover_unsigned_extremes() {
        for k in 2..=106 {
            for lo in [0u64, 1, 7, 128, u64::MAX / 2, u64::MAX - 16, u64::MAX] {
                for delta in [0, 1, 2, 7, 63, 64, 255, 256, 1 << 47, 1 << 63, u64::MAX] {
                    let hi = lo.saturating_add(delta);
                    let axis = Axis::new(lo, hi, k);
                    let q = (0..=64)
                        .find(|&w| (u128::from(hi) >> w) - (u128::from(lo) >> w) < u128::from(k))
                        .unwrap();
                    assert_eq!(axis.shift, q);
                    let mut frequencies = vec![0u64; k as usize];
                    for j in 0..256u128 {
                        let value = u128::from(lo) + j * (u128::from(hi - lo) + 1) / 256;
                        frequencies[axis.bucket(value as u64) as usize] += 1;
                    }
                    for (i, observed) in frequencies.into_iter().enumerate() {
                        assert_eq!(axis.mass(i as u32), observed);
                    }
                }
            }
        }
    }

    #[test]
    fn mixed_radix_product_is_the_explicit_cartesian_region() {
        let first = [0u64, u64::MAX - 3, (1 << 63) - 2];
        let e = Entry {
            low: first,
            high: first.map(|x| x + 3),
            bytes: 1,
        };
        let intervals: Vec<_> = (0..4u64)
            .flat_map(|a| (a..4).map(move |b| (a, b)))
            .collect();
        for mask in 1..8 {
            let grid = Grid::new(e, mask, 4);
            for &s in &intervals {
                for &p in &intervals {
                    for &o in &intervals {
                        let q = [s, p, o];
                        let lo = std::array::from_fn(|i| first[i] + q[i].0);
                        let hi = std::array::from_fn(|i| first[i] + q[i].1);
                        let mut expected = 0;
                        for x in lo[0]..=hi[0] {
                            for y in lo[1]..=hi[1] {
                                for z in lo[2]..=hi[2] {
                                    expected |= grid.bit([x, y, z]);
                                }
                            }
                        }
                        assert_eq!(grid.window(lo, hi), expected);
                    }
                }
            }
        }
    }
}
