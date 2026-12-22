//! Enumerate high-coordinate tiles by Cartesian address when that
//! directory is small. Dispersed u64 IDs use a sorted sparse table.
use super::word::{LOW, ROOM};
use crate::contract::{Order, Triple, Work};
use std::collections::BTreeSet;
use std::ops::Range;

pub(super) fn high(t: Triple) -> Triple {
    std::array::from_fn(|i| t[i] & !LOW[i])
}

pub(super) enum Geometry {
    Dense([Vec<u64>; 3]),
    Sparse(Vec<Triple>),
}

pub(super) fn address([s, p, o]: [usize; 3], dims: [usize; 3]) -> usize {
    (p * dims[2] + o) * dims[0] + s
}

pub(super) fn range(values: &[u64], minimum: u64, maximum: u64, w: &mut Work) -> Range<usize> {
    let mut cut = |x: u64, strict: bool| {
        let mut lo = 0;
        let mut hi = values.len();
        while lo < hi {
            let mid = (lo + hi) / 2;
            w.read_bytes += 8;
            let val = values[mid];
            if val < x || (val == x && strict) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    };
    cut(minimum, false)..cut(maximum, true)
}

fn compact(d: [usize; 3], n: usize) -> bool {
    let count = d.into_iter().try_fold(1usize, usize::checked_mul);
    count.is_some_and(|v| v <= 4096.max(n / 2)) && (0..3).all(|i| d[i] * d[(i + 1) % 3] <= ROOM)
}

impl Geometry {
    pub fn discover(source: &[Triple]) -> Self {
        let n = source.chunk_by(|a, b| a == b).count();
        let mut bands: [BTreeSet<u64>; 3] = std::array::from_fn(|_| BTreeSet::new());
        for &triple in source {
            let base = high(triple);
            for i in 0..3 {
                bands[i].insert(base[i]);
            }
            if !compact(bands.each_ref().map(BTreeSet::len), n) {
                drop(bands);
                let mut keys: Vec<_> = source.iter().copied().map(high).collect();
                keys.sort_unstable();
                keys.dedup();
                keys.shrink_to_fit();
                return Self::Sparse(keys);
            }
        }
        Self::Dense(bands.map(|v| v.into_iter().collect()))
    }
    pub fn count(&self) -> usize {
        match self {
            Self::Sparse(keys) => keys.len(),
            Self::Dense(d) => d.iter().map(Vec::len).product(),
        }
    }
    pub fn index(&self, point: Triple) -> usize {
        let base = high(point);
        match self {
            Self::Sparse(keys) => keys.binary_search(&base).unwrap(),
            Self::Dense(d) => address(
                std::array::from_fn(|i| d[i].binary_search(&base[i]).unwrap()),
                d.each_ref().map(Vec::len),
            ),
        }
    }
    pub fn payload(&self) -> u64 {
        match self {
            Self::Dense(groups) => groups.iter().map(|v| 8 * v.len() as u64).sum(),
            Self::Sparse(keys) => 24 * keys.len() as u64,
        }
    }
    pub fn validate(&self) -> bool {
        match self {
            Self::Dense(groups) => {
                let dims = groups.each_ref().map(Vec::len);
                let mut checked = dims.into_iter().all(|x| x == 0);
                checked |= dims.into_iter().all(|x| x != 0) && compact(dims, usize::MAX);
                checked
                    && (0..3).all(|i| {
                        groups[i].windows(2).all(|w| w[0] < w[1])
                            && groups[i].iter().all(|&base| base & LOW[i] == 0)
                    })
            }
            Self::Sparse(keys) => {
                !keys.is_empty()
                    && keys.windows(2).all(|w| w[0] < w[1])
                    && keys.iter().all(|&t| high(t) == t)
            }
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct Bounds {
    pub lo: Triple,
    pub hi: Triple,
}

impl Bounds {
    pub fn new(order: Order, prefix: &[u64], lo: u64, hi: Option<u64>) -> Option<Self> {
        let mut bounds = Self {
            lo: [0; 3],
            hi: [u64::MAX; 3],
        };
        for (index, &x) in prefix.iter().enumerate() {
            let d = order[index];
            bounds.lo[d] = x;
            bounds.hi[d] = x;
        }
        if let Some(&axis) = order.get(prefix.len()) {
            bounds.lo[axis] = lo;
            if let Some(stop) = hi {
                if stop <= lo {
                    return None;
                }
                bounds.hi[axis] = stop - 1;
            }
        }
        Some(bounds)
    }
    pub fn overlaps(self, base: Triple) -> bool {
        (0..3).all(|i| self.hi[i] >= base[i] && self.lo[i] <= base[i] + LOW[i])
    }
    pub fn clip(self, base: Triple) -> super::read::Window {
        if self.lo == [0; 3] && self.hi == [u64::MAX; 3] {
            return super::read::Window::ALL;
        }
        super::read::Window::clipped(
            std::array::from_fn(|i| self.lo[i].saturating_sub(base[i])),
            std::array::from_fn(|i| (self.hi[i] - base[i]).min(LOW[i])),
        )
    }
}
