//! Temporary ordinal space for split refinement. Use fixed leading radix
//! digits to isolate tag gaps, without assuming a particular RDF term codec.
//! Concatenation keeps key order. Hole elimination by rank is optional.
//! The input stays in SPO order and no key or edge list is sorted here.
use super::{Triple, NONE};

const BITS: usize = 4;
const LANES: usize = 1 << BITS;

fn lane(key: u64) -> usize {
    (key >> (64 - BITS)) as usize
}

struct Lane {
    lo: u64,
    len: usize,
    bias: u64,
}

struct Present {
    bits: Vec<u64>,
    below: Vec<u32>,
}

impl Present {
    fn ordinal(&self, p: usize) -> usize {
        let (word, bit) = (p / 64, p % 64);
        debug_assert_ne!(self.bits[word] & (1u64 << bit), 0);
        (self.below[word] + (self.bits[word] & ((1u64 << bit) - 1)).count_ones()) as usize
    }
}

pub(super) struct Bands {
    lanes: [Lane; LANES],
    present: Option<Present>,
    labels: Vec<u32>,
}

impl Bands {
    pub(super) fn build(input: &[Triple], rank: bool) -> Option<Self> {
        let mut ranges = [(u64::MAX, 0u64); LANES];
        for &[_, _, key] in input {
            let (lo, hi) = &mut ranges[lane(key)];
            *lo = (*lo).min(key);
            *hi = (*hi).max(key);
        }
        let mut width = 0usize;
        let bound = input.len().saturating_mul(if rank { 16 } else { 1 });
        let mut lanes = std::array::from_fn(|_| Lane {
            lo: 0,
            len: 0,
            bias: 0,
        });
        for (lane, (lo, hi)) in lanes.iter_mut().zip(ranges) {
            if hi < lo {
                continue;
            }
            let len = usize::try_from(hi - lo + 1).ok()?;
            // Within this lane the bias implements base + (key - lo).
            // Modular addition cancels any wrap, since the result fits.
            *lane = Lane {
                lo,
                len,
                bias: (width as u64).wrapping_sub(lo),
            };
            width = width.checked_add(len)?;
            if width > bound {
                return None;
            }
        }
        let mut out = Self {
            lanes,
            present: None,
            labels: Vec::new(),
        };
        let count = if rank {
            let mut bits = vec![0u64; width.div_ceil(64)];
            for &[_, _, key] in input {
                let p = out.position(key);
                bits[p / 64] |= 1u64 << (p % 64);
            }
            let mut count = 0;
            let below = bits
                .iter()
                .map(|w| {
                    let start = count;
                    count += w.count_ones();
                    start
                })
                .collect();
            out.present = Some(Present { bits, below });
            count as usize
        } else {
            width
        };
        out.labels = vec![NONE; count];
        Some(out)
    }

    fn position(&self, key: u64) -> usize {
        key.wrapping_add(self.lanes[lane(key)].bias) as usize
    }

    pub(super) fn ordinal(&self, key: u64) -> usize {
        let p = self.position(key);
        self.present.as_ref().map_or(p, |mask| mask.ordinal(p))
    }

    pub(super) fn slot(&self, key: u64) -> u32 {
        self.labels[self.ordinal(key)]
    }

    pub(super) fn slot_mut(&mut self, key: u64) -> &mut u32 {
        let i = self.ordinal(key);
        &mut self.labels[i]
    }

    pub(super) fn visit(&self, mut f: impl FnMut(u64, usize)) {
        let mut position = 0usize;
        let mut next = 0usize;
        for bucket in &self.lanes {
            for offset in 0..bucket.len {
                let p = position + offset;
                if self
                    .present
                    .as_ref()
                    .is_some_and(|m| (m.bits[p / 64] >> (p % 64)) & 1 == 0)
                {
                    continue;
                }
                let label = self.labels[next];
                if label != NONE {
                    f(bucket.lo + offset as u64, label as usize);
                }
                next += 1;
            }
            position += bucket.len;
        }
        debug_assert_eq!(next, self.labels.len());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tags_holes_and_unseen_members() {
        let mut rows = Vec::new();
        for start in [0, 1u64 << 60, u64::MAX - 95] {
            for offset in 0..96 {
                if offset % 5 != 2 {
                    rows.extend([[0, 0, start + offset]; 2]);
                }
            }
        }
        for rank in [false, true] {
            let mut slots = Bands::build(&rows, rank).unwrap();
            let mut expected = Vec::new();
            for (i, pair) in rows.as_chunks::<2>().0.iter().enumerate() {
                let key = pair[0][2];
                if rank {
                    assert_eq!(slots.ordinal(key), i);
                }
                if i % 3 != 1 {
                    *slots.slot_mut(key) = i as u32;
                    expected.push((key, i));
                }
            }
            let mut seen = Vec::new();
            slots.visit(|k, i| {
                assert_eq!(slots.slot(k), i as u32);
                seen.push((k, i));
            });
            assert_eq!(seen, expected);
        }
        let mut sparse = vec![[0, 0, 0], [0, 0, 31]];
        assert!(Bands::build(&sparse, false).is_none());
        assert!(Bands::build(&sparse, true).is_some());
        sparse[1][2] = 32;
        assert!(Bands::build(&sparse, true).is_none());
        assert!(Bands::build(&[], true).is_some());
    }
}
