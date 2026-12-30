//! Whole-subject binary margins. No witness or completion is consulted.
use std::cmp::Reverse;

#[derive(Clone, Copy, Debug, Default)]
pub struct Column {
    pub key: u32,          // global object ordinal
    pub count: u32,        // appearances in this block
    pub weights: [u32; 2], // inner degrees in the common ID space
}

pub const KINDS: [&str; 6] = [
    "uniform_unique",
    "uniform_mobile",
    "mixed_unique",
    "mixed_mobile_exact",
    "mixed_mobile_displaced",
    "mixed_mobile_different",
];
pub const PROFILES: [&str; 3] = ["106", "279", "both"];

#[derive(Clone, Copy, Default, Debug)]
pub struct Results {
    pub kind: [usize; 3],
    pub bands: u64,
    pub mobile_bands: u64,
    pub mobile_rows: u64,
    pub mobile_edges: u64,
    pub bridge_labels: u64,
    pub positives: [u64; 2],
    pub both: u64,
    pub mass: [u64; 2],
    pub margins: u64,
    pub ids: u64,
    pub exceptions: [u64; 3],
}
#[derive(Default)]
pub struct Scratch {
    distinct: Vec<u64>,
}

#[inline]
pub fn width(n: u32) -> u64 {
    debug_assert!(n > 0);
    (u32::BITS - (n - 1).leading_zeros()) as u64
}
#[inline]
fn gamma(n: u32) -> u64 {
    1 + 2 * n.ilog2() as u64
}
#[inline]
fn difference(a: [u32; 2], b: [u32; 2]) -> u8 {
    u8::from(a[0] != b[0]) | (u8::from(a[1] != b[1]) << 1)
}

fn marginal(columns: &[Column], n: u32, universe: u32) -> u64 {
    let m = columns.len() as u32;
    let mut gap = 0;
    let mut counts = 0;
    let mut prior = 0;
    for (i, c) in columns.iter().enumerate() {
        gap += gamma(c.key + 1 - prior);
        prior = c.key + 1;
        if i + 1 < columns.len() {
            counts += gamma(c.count);
        }
    }
    // Store label IDs as gaps or fixed width. When m=n all counts are 1.
    gamma(m) + 1 + gap.min(m as u64 * width(universe)) + if m == n { 0 } else { counts }
}

impl Scratch {
    fn bits(
        &mut self,
        labels: &[Column],
        prior: &[Column],
        lo: u32,
        hi: u32,
        profile: usize,
    ) -> u64 {
        self.distinct.clear();
        for c in labels
            .iter()
            .chain(prior.iter().filter(|c| lo < c.key && c.key < hi))
        {
            let [a, b] = c.weights;
            self.distinct.push(match profile {
                0 => a as u64,
                1 => b as u64,
                _ => (a as u64) << 32 | b as u64,
            });
        }
        self.distinct.sort_unstable();
        self.distinct.dedup();
        width(self.distinct.len() as u32)
    }

    // The result depends only on row lengths and sorted labeled counts.
    // Both inputs are scratch. Sorting rows leaves the test and code length
    // unchanged, while actual exception symbols always use original row order.
    pub fn solve(&mut self, rows: &mut [u32], columns: &mut [Column], universe: u32) -> Results {
        assert!(!rows.is_empty() && !columns.is_empty());
        let mut out = Results::default();
        let mut mixed = 0u8;
        let mut n = 0u32;
        for c in columns.iter() {
            n += c.count;
            mixed |= difference(c.weights, columns[0].weights);
            for d in 0..2 {
                out.mass[d] += c.count as u64 * c.weights[d] as u64;
                out.positives[d] += if c.weights[d] > 0 { c.count as u64 } else { 0 };
            }
            if c.weights[0] > 0 && c.weights[1] > 0 {
                out.both += c.count as u64;
            }
        }
        columns.sort_unstable_by_key(|c| c.key);
        out.margins = marginal(columns, n, universe);
        columns.sort_unstable_by_key(|c| (Reverse(c.count), c.key));
        rows.sort_unstable();
        let mut used = 0;
        let mut cap = 0;
        let mut cursor = 0;
        let mut left = 0;
        let mut row0 = 0;
        let mut changed = 0u8;
        let mut displaced = 0u8;
        for k in 1..=columns.len() {
            // f(k)-f(k-1) = number of rows with at least k cells.
            while cursor < rows.len() && rows[cursor] < k as u32 {
                cursor += 1;
            }
            cap += rows.len() - cursor;
            used += columns[k - 1].count as usize;
            assert!(cap >= used, "infeasible row and column counts");
            if cap != used {
                continue;
            }
            out.bands += 1;
            if k > left + 1 {
                let band = &columns[left..k];
                let prior = &columns[..left];
                let mut lo = u32::MAX;
                let mut hi = 0;
                let first = band[0].weights;
                let mut local = 0u8;
                for c in band {
                    lo = lo.min(c.key);
                    hi = hi.max(c.key);
                    local |= difference(first, c.weights);
                }
                changed |= local;
                let mut bridges = 0u64;
                for c in prior {
                    if lo < c.key && c.key < hi {
                        local |= difference(first, c.weights);
                        bridges += 1;
                    }
                }
                displaced |= local;
                out.bridge_labels += bridges;
                out.mobile_bands += 1;
                // Every nontrivial band contains at least one row strictly
                // between its bounding degrees. Different bands use disjoint
                // rows. Thus the preceding scans of 0..left total <= n.
                while row0 < cursor && rows[row0] <= left as u32 {
                    row0 += 1;
                }
                assert!(row0 < cursor);
                let masks = [1, 2, 3];
                let widths = std::array::from_fn::<_, 3, _>(|d| {
                    if masks[d] & local == 0 {
                        0
                    } else {
                        self.bits(band, prior, lo, hi, d)
                    }
                });
                let span = (k - left) as u32;
                let bits = width(span);
                for &degree in &rows[row0..cursor] {
                    let r = degree - left as u32;
                    out.mobile_rows += 1;
                    out.mobile_edges += r as u64;
                    let ids = r.min(span - r) as u64 * bits;
                    out.ids += ids;
                    for d in 0..3 {
                        out.exceptions[d] += ids.min((r as u64 + bridges) * widths[d]);
                    }
                }
            }
            left = k;
            row0 = cursor;
        }
        assert_eq!(left, columns.len());
        assert_eq!(rows.iter().sum::<u32>(), n);
        for (d, mask) in [1, 2, 3].into_iter().enumerate() {
            let class = if mixed & mask == 0 {
                usize::from(out.mobile_bands > 0)
            } else if out.mobile_bands == 0 {
                2
            } else if changed & mask != 0 {
                5
            } else if displaced & mask != 0 {
                4
            } else {
                3
            };
            out.kind[d] = class;
            assert_eq!(class < 4, out.exceptions[d] == 0);
        }
        assert_eq!(out.kind[2] < 4, out.kind[0] < 4 && out.kind[1] < 4);
        out
    }
}
