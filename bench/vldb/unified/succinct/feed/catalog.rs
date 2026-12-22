//! Distinct object labels from the POS run. Removing a label here never
//! changes the independently checked input stamp, row order or capacities.
use super::tape::CHUNK;
use std::cmp::Ordering;
use std::fmt::{self, Display};

const TAGS: usize = 16;

fn tag(id: u64) -> usize {
    (id >> 60) as usize
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Policy {
    Sort,
    Ordered,
    Bitmap,
    Mixed,
}

impl Policy {
    fn configured() -> Option<Self> {
        match std::env::var("TL_SUCCINCT_INVENTORY").as_deref() {
            Ok("sort") => Some(Self::Sort),
            Ok("ordered") => Some(Self::Ordered),
            Ok("bitmap") => Some(Self::Bitmap),
            Ok("mixed") => Some(Self::Mixed),
            _ => None,
        }
    }
}

/// Optional audit of requested vector capacities during the POS phase.
/// The input chunk goes out of scope before allocating the bitmap.
#[derive(Debug, Eq, PartialEq)]
pub struct Cost {
    method: &'static str,
    labels: usize,
    sorted: usize,
    requested_words: usize,
    selected_tags: u16,
    bitmap_bytes: usize,
    peak_arrays: usize,
}

impl Display for Cost {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            concat!(
                "{{\"method\":\"{}\",\"labels\":{},\"sorted\":{},\"requested_words\":{},",
                "\"selected_tags\":{},\"bitmap_bytes\":{},\"peak_arrays\":{}}}"
            ),
            self.method,
            self.labels,
            self.sorted,
            self.requested_words,
            self.selected_tags,
            self.bitmap_bytes,
            self.peak_arrays
        )
    }
}

#[derive(Clone, Copy, Default)]
struct Window {
    low: u64,
    high: u64,
    entries: usize,
    offset: usize,
}

impl Window {
    fn observe(&mut self, id: u64) {
        if self.entries == 0 || id < self.low {
            self.low = id;
        }
        self.high = self.high.max(id);
        self.entries += 1;
    }

    fn words(self) -> usize {
        if self.entries == 0 {
            return 0;
        }
        // Each nonempty interval fits in one 60-bit tag domain.
        ((self.high - self.low + 1) as usize).div_ceil(64)
    }
}

struct Cover {
    windows: [Window; TAGS],
    tags: u16,
    width: usize,
}

impl Cover {
    /// For each tag keep its minimum as the base, so no global-ID
    /// subtraction can wrap. The sum of all tag spans in words is
    /// at most 16 * 2^54, even when all u64 identifiers are possible.
    fn choose(ids: &[u64], policy: Policy, cost: &mut Cost) -> Self {
        let mut windows = [Window::default(); TAGS];
        for &id in ids {
            windows[tag(id)].observe(id);
        }
        cost.requested_words = windows.iter().map(|w| w.words()).sum();
        let all = cost.requested_words <= 3 * ids.len() / 4;
        let mut tags = 0;
        let mut width = 0;
        for (t, window) in windows.iter_mut().enumerate() {
            let words = window.words();
            if words != 0 && (all || policy == Policy::Mixed && words <= 3 * window.entries / 4) {
                tags |= 1 << t;
                window.offset = width;
                width += words;
            }
        }
        Self {
            windows,
            tags,
            width,
        }
    }

    /// Stable compaction keeps only entries outside the selected tags.
    /// No temporary copy of the unsorted or the sorted labels is needed.
    fn mark(&self, ids: &mut Vec<u64>, bits: &mut [u64]) -> usize {
        let mut distinct = 0;
        ids.retain(|&id| {
            let t = tag(id);
            if self.tags & (1 << t) == 0 {
                return true;
            }
            let w = self.windows[t];
            let rank = (id - w.low) as usize;
            let word = &mut bits[w.offset + rank / 64];
            let mask = 1u64 << (rank % 64);
            distinct += usize::from(*word & mask == 0);
            *word |= mask;
            false
        });
        distinct
    }

    /// After the sparse residual is sorted, fill the answer backwards.
    /// At each tag boundary write - read equals the unplaced dense count.
    fn merge(&self, ids: &mut Vec<u64>, bits: &[u64], distinct: usize) {
        let mut read = ids.len();
        let mut write = read + distinct;
        debug_assert!(write <= ids.capacity());
        ids.resize(write, 0);
        for (t, w) in self.windows.iter().enumerate().rev() {
            if self.tags & (1 << t) == 0 {
                let end = read;
                while read > 0 && tag(ids[read - 1]) == t {
                    read -= 1;
                }
                write -= end - read;
                ids.copy_within(read..end, write);
            } else {
                for i in (0..w.words()).rev() {
                    let mut word = bits[w.offset + i];
                    while word != 0 {
                        let bit = 63 - word.leading_zeros();
                        write -= 1;
                        ids[write] = w.low + 64 * i as u64 + u64::from(bit);
                        word ^= 1u64 << bit;
                    }
                }
            }
        }
        debug_assert_eq!((read, write), (0, 0));
    }
}

fn allocate(words: usize) -> Option<Vec<u64>> {
    let mut slots = Vec::new();
    slots.try_reserve_exact(words).ok()?;
    slots.resize(words, 0);
    Some(slots)
}

fn arrange(
    ids: &mut Vec<u64>,
    policy: Policy,
    boundary: Ordering,
    base_bytes: usize,
    reserve: impl FnOnce(usize) -> Option<Vec<u64>>,
) -> Cost {
    let mut cost = Cost {
        method: "sort",
        labels: ids.len(),
        sorted: ids.len(),
        requested_words: 0,
        selected_tags: 0,
        bitmap_bytes: 0,
        peak_arrays: base_bytes + CHUNK,
    };
    if policy != Policy::Sort && boundary != Ordering::Greater {
        cost.method = "strict";
        cost.sorted = 0;
        if boundary == Ordering::Equal {
            cost.method = "ordered";
            ids.dedup();
        }
        return cost;
    }
    if matches!(policy, Policy::Bitmap | Policy::Mixed) {
        let cover = Cover::choose(ids, policy, &mut cost);
        cost.method = "sparse";
        if cover.width != 0 {
            debug_assert!(cover.width <= 3 * ids.len() / 4);
            if let Some(mut bits) = reserve(cover.width) {
                let distinct = cover.mark(ids, &mut bits);
                cost.method = if ids.is_empty() { "bitmap" } else { "mixed" };
                cost.sorted = ids.len();
                cost.selected_tags = cover.tags;
                cost.bitmap_bytes = 8 * bits.capacity();
                cost.peak_arrays = base_bytes + CHUNK.max(cost.bitmap_bytes);
                if !ids.is_empty() {
                    ids.sort_unstable();
                    ids.dedup();
                }
                cover.merge(ids, &bits, distinct);
                return cost;
            }
            cost.method = "allocation";
        }
    }
    ids.sort_unstable();
    ids.dedup();
    cost
}

pub(super) fn distinct(ids: &mut Vec<u64>, boundary: Ordering, other_bytes: usize) -> Option<Cost> {
    if let Some(policy) = Policy::configured() {
        let base_bytes = other_bytes + 8 * ids.capacity();
        Some(arrange(ids, policy, boundary, base_bytes, allocate))
    } else {
        ids.sort_unstable();
        ids.dedup();
        None
    }
}

#[cfg(test)]
mod tests;
