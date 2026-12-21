//! Conservative vector and final-file envelopes from maximum input
//! dimensions, independent of the number and extent of (P,O) labels.
use super::{exceeded, merge, Triple, SECTION};
use crate::radical::packed::HEADER;
use std::io;

fn growth(n: usize) -> usize {
    if n == 0 {
        0
    } else {
        n.max(4).next_power_of_two()
    }
}

fn packed(n: usize, extent: usize) -> usize {
    let bits = (usize::BITS - extent.leading_zeros()) as usize;
    8 * (n * bits).div_ceil(64)
}

// With q or q+1 distinct heads at each first rank, the shortest
// possible intervals have lengths 1..q or 1..q+1. Any less balanced
// distribution has at least as much total length.
fn head_limit(n: usize, s: usize) -> usize {
    let (mut lo, mut hi) = (0, n + 1);
    while hi - lo > 1 {
        let mid = (lo + hi) / 2;
        let (q, r) = (mid / s, mid % s);
        if s * q * (q + 1) / 2 + r * (q + 1) <= n {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    lo
}

/// Requested vector storage only. Leave address space and disk for
/// runtime, allocator, producers, filesystem metadata and the caller.
#[derive(Clone, Copy, Debug)]
pub struct WirePlan {
    rows: usize,
    subjects: usize,
    predicates: usize,
    cap: usize,
}

impl WirePlan {
    /// Positive upper bounds, also usable for smaller and empty inputs.
    pub fn new(rows: usize, subjects: usize, predicates: usize, cap: usize) -> io::Result<Self> {
        if usize::BITS != 64
            || !(1..=u32::MAX as usize).contains(&rows)
            || !(1..=rows).contains(&subjects)
            || !(1..=rows).contains(&predicates)
            || !(1..=1 << 20).contains(&cap)
        {
            return Err(exceeded("unsupported migration dimensions"));
        }
        Ok(Self {
            rows,
            subjects,
            predicates,
            cap,
        })
    }

    /// Peak vector envelope and final file envelope, in bytes. Include
    /// one growing buffer's previous extent at reallocation.
    pub fn required(self) -> [u64; 2] {
        let Self {
            rows: n,
            subjects: s,
            predicates: p,
            cap: b,
        } = self;
        let h = head_limit(n, s);
        let rank_bytes = 12 * (16 * s).div_ceil(64);
        let giants = 4 * growth(s.min(n / (b + 1)));
        let stars = 68 * growth(b);
        let cells = 12 * growth(h);
        let raw = 8 * growth(s);
        let assemble = 2 * raw + cells + stars + giants;
        let tree = 24 * growth(b.min(h));
        let roots = 4 * growth(s + 1);
        let subject = 8 * s;
        let catalog = subject + 2 * packed(h, s - 1) + packed(h + 1, n);
        let indexed = catalog + packed(h, h.max(s) - 1);
        let by_label = packed(n + 1, n);
        let positions = packed(n, n - 1);
        let words = n.div_ceil(64);
        let marks = 2 * n / 17;
        let shortcuts = 8 * words + packed(words, marks) + packed(marks, n - 1);
        let complete = indexed + positions + by_label + shortcuts;
        let growth_peak = raw.max(cells).max(giants).max(24 * growth(b)) / 2;
        let lookup = indexed + roots + giants + rank_bytes;
        let runs = 16 * p;
        // Fixed-size vectors charged at word length above may use a
        // minimum four-word allocation. Allow 32 bytes for each of 13
        // columns, plus short registration lists and output padding.
        let fixed = 4096;
        let memory = [
            assemble + growth_peak,
            assemble + subject + rank_bytes,
            4 * growth(s) + cells.max(roots) + catalog + giants + rank_bytes + stars,
            lookup + stars + tree.max(4 * h),
            lookup + 4 * h + positions + 8 * words + runs + SECTION,
            complete + 16 * words + 8 * marks + runs + SECTION,
            complete + merge::PER_RUN * p + SECTION,
        ]
        .into_iter()
        .max()
        .unwrap()
            + fixed;
        let disk = 16 + 13 * HEADER + (complete + 16 * n + positions) as u64;
        [memory as u64, disk]
    }

    pub(super) fn degrees(self) -> (usize, usize) {
        (self.cap, self.predicates)
    }
    pub(super) fn guard(
        self,
        rows: impl IntoIterator<Item = io::Result<Triple>>,
    ) -> impl Iterator<Item = io::Result<Triple>> {
        let mut last: Option<Triple> = None;
        let (mut edges, mut starts) = (0, 0);
        rows.into_iter().map(move |item| {
            let row = item?;
            if last != Some(row) {
                edges += 1;
                if last.is_none_or(|prev| prev[0] != row[0]) {
                    starts += 1;
                }
                if edges > self.rows || starts > self.subjects {
                    return Err(exceeded("SPO row or subject ceiling exceeded"));
                }
                last = Some(row);
            }
            Ok(row)
        })
    }
}
