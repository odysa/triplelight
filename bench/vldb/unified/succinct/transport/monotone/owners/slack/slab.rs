//! Sparse samples in **both** coordinates. Ordinal samples bracket
//! the touched slab, then slab counts select within those bounds.
//! The terminal unary scan cannot leave its four-word slab.
use super::{Bin, PackedWork};

const SIZE: usize = 256;
pub(super) const WORDS: usize = SIZE / 64;

struct Layout {
    ranks: usize,
    blocks: usize,
}

impl Layout {
    fn new(groups: usize, high: usize) -> Self {
        Self {
            ranks: (groups - 1) / SIZE,
            blocks: (groups + high - 1) / SIZE,
        }
    }
}

pub(super) struct Slab {
    subjects: usize,
    filled: usize,
}

impl Slab {
    pub(super) fn new(subjects: usize) -> Self {
        Self {
            subjects,
            filled: 0,
        }
    }

    pub(super) fn count(groups: usize, high: usize) -> usize {
        let layout = Layout::new(groups, high);
        layout.ranks + layout.blocks
    }

    fn layout(&self, bin: Bin) -> Layout {
        let gap = bin.gap as usize;
        Layout::new(self.subjects - gap, gap >> bin.shift)
    }

    pub(super) fn record(
        &mut self,
        bin: Bin,
        rank: usize,
        position: usize,
        samples: &mut [u32],
        price: &mut PackedWork,
    ) {
        let layout = self.layout(bin);
        let first = bin.sample as usize;
        let block = position / SIZE;
        if rank == 0 {
            self.filled = 0;
        } else if rank.is_multiple_of(SIZE) {
            samples[first + rank / SIZE - 1] = block as u32;
            price.stores += 1;
        }
        // The first rank at or after a boundary also owns the
        // intervening empty slabs. Unreached tail slabs start at g.
        let counts = &mut samples[first + layout.ranks..][..layout.blocks];
        counts[self.filled..block].fill(rank as u32);
        price.stores += (block - self.filled) as u64;
        self.filled = block;
        if rank + 1 == self.subjects - bin.gap as usize {
            counts[block..].fill((rank + 1) as u32);
            price.stores += (layout.blocks - block) as u64;
        }
    }

    /// Return start word and remaining rank within the chosen slab.
    #[inline]
    pub(super) fn locate(
        &self,
        bin: Bin,
        rank: usize,
        samples: &[u32],
        price: &mut PackedWork,
    ) -> (usize, usize) {
        let layout = self.layout(bin);
        let samples = &samples[bin.sample as usize..];
        let (ranks, counts) = samples.split_at(layout.ranks);
        let page = rank / SIZE;
        let mut left = if page == 0 {
            0
        } else {
            price.anchors += 1;
            ranks[page - 1] as usize
        };
        let mut right = if page == layout.ranks {
            layout.blocks
        } else {
            price.anchors += 1;
            ranks[page] as usize
        };
        let mut before = if left == 0 {
            0
        } else {
            price.anchors += 1;
            counts[left - 1] as usize
        };
        while left < right {
            let mid = left + (right - left) / 2;
            let first = counts[mid] as usize;
            price.anchors += 1;
            if first <= rank {
                left = mid + 1;
                before = first;
            } else {
                right = mid;
            }
        }
        debug_assert!(rank >= before && rank - before < SIZE);
        (left * WORDS, rank - before)
    }
}
