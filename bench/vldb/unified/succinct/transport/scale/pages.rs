//! Constant-time PS ordinal → (S,P) on a bounded scratch grant.
//! Each predicate's owners are strictly increasing. At most one run
//! has any fixed (predicate, high subject half) key.
use super::{Relation, Work};

const MIXED: u32 = 1 << 31;
const WIDTH: usize = 64;

pub(super) struct Plan {
    pages: usize,
    extras: usize,
}

impl Plan {
    pub(super) fn price(m: usize, subjects: usize, predicates: usize) -> Option<Self> {
        if m == 0
            || subjects == 0
            || predicates == 0
            || predicates > 1 << 15
            || subjects > u32::MAX as usize
        {
            return None;
        }
        let pages = m.div_ceil(WIDTH);
        let runs = m.min(predicates * subjects.div_ceil(1 << 16));
        // Per noninitial change at most one extra descriptor. Per
        // mixed page two mask words and its first descriptor.
        let changes = runs - 1;
        let extras = changes + 3 * changes.min(pages);
        if extras >= MIXED as usize || pages + extras >= m {
            return None;
        }
        Some(Self { pages, extras })
    }

    pub(super) fn words(&self, m: usize) -> usize {
        m.div_ceil(2) + self.pages + self.extras
    }

    pub(super) fn compile(self, index: &Relation, owners: Vec<u32>, w: &mut Work) -> Directory {
        let mut headers = Vec::with_capacity(self.pages);
        let mut mixed = Vec::with_capacity(self.extras);
        let mut low = Vec::with_capacity(owners.len());
        let mut rewrites = 0;
        let mut p = 0;
        let mut end = index.p_rows(p, w).end;
        for page in owners.chunks(WIDTH) {
            let mut mask = 0u64;
            let mut previous = 0;
            let offset = mixed.len();
            for (j, &s) in page.iter().enumerate() {
                if low.len() == end {
                    p += 1;
                    end = index.p_rows(p, w).end;
                }
                let current = ((p as u32) << 16) | (s >> 16);
                if j != 0 && current != previous {
                    if mask == 0 {
                        mixed.extend([0, 0, previous]);
                    }
                    mask |= 1 << j;
                    mixed.push(current);
                }
                previous = current;
                low.push(s as u16);
            }
            if mask == 0 {
                headers.push(previous);
            } else {
                rewrites += 2;
                mixed[offset] = mask as u32;
                mixed[offset + 1] = (mask >> 32) as u32;
                headers.push(MIXED | offset as u32);
            }
        }
        debug_assert_eq!(headers.len(), self.pages);
        debug_assert!(mixed.len() <= self.extras);
        w.buffered += (low.len() + headers.len() + mixed.len() + rewrites) as u64;
        Directory {
            low,
            headers,
            mixed,
        }
    }
}

pub(super) struct Directory {
    low: Vec<u16>,
    headers: Vec<u32>,
    mixed: Vec<u32>,
}

impl Directory {
    #[inline]
    pub(super) fn get(&self, i: usize) -> [u32; 2] {
        let mut key = self.headers[i / WIDTH];
        if key >= MIXED {
            let off = (key ^ MIXED) as usize;
            let mask = u64::from(self.mixed[off]) | (u64::from(self.mixed[off + 1]) << 32);
            // Keep changes through and including the queried slot.
            let rank = (mask << (63 - i % WIDTH)).count_ones() as usize;
            key = self.mixed[off + 2 + rank];
        }
        [(key << 16) | u32::from(self.low[i]), key >> 16]
    }
}
