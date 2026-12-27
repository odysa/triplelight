//! Resume a sorted posting from its predecessor without caching an entire ID.
//! Each flat position belongs to exactly one complete (owner, predicate)
//! list in its direction. A cursor always starts at its beginning and
//! advances by one, including on a hit or refusal. Thus the first lower
//! bound is the domain minimum and each subsequent one is the previous
//! original ID plus one. An installed gap is independent of the cursor.
//!
//! This codec must never serve a random seek, a sliced list, or an
//! inverse prefetch whose predecessor is unknown.
use super::{LinkWork, Links, Routing};

#[derive(Clone, Copy)]
pub(super) struct Page {
    // The low eight bits of each gap occupy four full words. Its high
    // two, four or eight bits occupy one, two or four more words.
    high: u32,
    policy: Routing,
}
impl Routing {
    pub(super) fn page(self) -> Option<Page> {
        let high = match self {
            Self::Fill | Self::Pin | Self::Replace => 2,
            Self::Fill12 => 4,
            Self::Fill16 => 8,
            _ => return None,
        };
        Some(Page { high, policy: self })
    }
}

impl Page {
    fn words(self) -> usize {
        5 + self.high as usize / 2
    }
    pub(super) fn usable(self, pairs: usize) -> usize {
        pairs / self.words() * self.words()
    }
    fn field(self, i: usize) -> (usize, u32, u32) {
        let bit = i as u32 * self.high;
        (5 + (bit / 32) as usize, bit % 32, (1 << self.high) - 1)
    }
    fn get(self, page: &[u32], i: usize) -> u64 {
        let low = (page[1 + i / 4] >> (8 * (i % 4))) & 255;
        let (j, off, mask) = self.field(i);
        let upper = (page[j] >> off) & mask;
        u64::from(low | (upper << 8))
    }
    fn set(self, page: &mut [u32], i: usize, value: u32) {
        let off = 8 * (i % 4);
        let byte = &mut page[1 + i / 4];
        *byte = (*byte & !(255 << off)) | ((value & 255) << off);
        let (j, off, mask) = self.field(i);
        page[j] = (page[j] & !(mask << off)) | ((value >> 8) << off);
    }
    fn replace(self, header: u32, i: usize, left: usize) -> bool {
        match self.policy {
            Routing::Replace => true,
            Routing::Pin => false,
            // A new run may take a sparsely occupied page only at
            // its boundary with half a page left in the current list.
            _ => i == 0 && left >= 8 && (header as u16).count_ones() < 8,
        }
    }
}

impl Links {
    pub(super) fn page_next(
        &mut self,
        codec: Page,
        side: usize,
        range: (usize, usize),
        state: &mut u64,
        cost: &mut LinkWork,
        decode: impl FnOnce() -> u64,
    ) -> u64 {
        let lower = if *state == u64::MAX {
            self.origin[side]
        } else {
            *state + 1
        };
        let value = codec.next(&mut self.lanes, side, range, lower, cost, decode);
        *state = value;
        value
    }
}

impl Page {
    fn next(
        self,
        lanes: &mut [u32],
        side: usize,
        (p, end): (usize, usize),
        lower: u64,
        cost: &mut LinkWork,
        decode: impl FnOnce() -> u64,
    ) -> u64 {
        cost.lookups += 1;
        let count = lanes.len() / (2 * self.words());
        let block = p / 16;
        let quotient = block / count;
        if quotient >= usize::from(u16::MAX) {
            cost.refused += 1;
            return decode();
        }
        let q = ((quotient as u32) + 1) << 16;
        let start = (2 * (block % count) + side) * self.words();
        let page = &mut lanes[start..start + self.words()];
        let header = page[0];
        let same = header >> 16 == q >> 16;
        let i = p % 16;
        let bit = 1u32 << i;
        if same && header & bit != 0 {
            cost.hits += 1;
            return lower + self.get(page, i);
        }
        let value = decode();
        let Some(gap) = value
            .checked_sub(lower)
            .filter(|&g| g < 1 << (self.high + 8))
        else {
            cost.refused += 1;
            return value;
        };
        if !same {
            if header != 0 {
                if !self.replace(header, i, end - p) {
                    cost.skipped += 1;
                    return value;
                }
                cost.replaced += 1;
            }
            // Tag change clears every validity bit before the first write.
            page[0] = q;
        }
        self.set(page, i, gap as u32);
        page[0] |= bit;
        cost.installed += 1;
        value
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn overwrite_and_reject_exactly_at_the_boundaries() {
        for variant in [
            Routing::Fill,
            Routing::Fill12,
            Routing::Fill16,
            Routing::Pin,
            Routing::Replace,
        ] {
            let page = variant.page().unwrap();
            let limit = 1u64 << (8 + page.high);
            let mut table = vec![0; 2 * page.words()];
            let mut work = LinkWork::default();
            let mut run = |p, expected: u64, miss: bool| {
                let mut seen = false;
                let result = page.next(&mut table, 1, (p, p + 32), 5, &mut work, || {
                    seen = true;
                    expected
                });
                assert_eq!((result, seen), (expected, miss));
            };
            run(1, 5 + limit, true);
            run(1, 5 + limit, true);
            run(0, 4 + limit, true);
            run(0, 4 + limit, false);
            run(16, 5, true);
            run(0, 4 + limit, variant != Routing::Pin);
            run(0, 4 + limit, false);
            run(65535 * 16, 5, true);
            run(65535 * 16, 5, true);
            run(0, 4 + limit, false);
        }
    }

    #[test]
    fn packed_slots_change_only_the_requested_field() {
        for route in [Routing::Fill, Routing::Fill12, Routing::Fill16] {
            let page = route.page().unwrap();
            let mask: u32 = (1 << (8 + page.high)) - 1;
            let mut buf = vec![0; page.words()];
            let mut expected = [0u64; 16];
            for raw in 0..=mask {
                let i = (raw.wrapping_mul(7u32) % 16) as usize;
                page.set(&mut buf, i, raw);
                expected[i] = u64::from(raw);
                for (j, &v) in expected.iter().enumerate() {
                    assert_eq!(page.get(&buf, j), v);
                }
                assert_eq!(buf[0], 0);
            }
        }
    }
}
