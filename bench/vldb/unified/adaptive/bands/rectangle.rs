//! A set of selected rows and columns is a rectangle of the local
//! relation. Each selected target contributes a disjoint interval of
//! occurrences in each touched band. Coalesce those intervals by word.
use super::{lower, selector::Projection, stream::Stream, Bands};
use crate::contract::Work;
use std::ops::Range;

struct Active {
    group: usize,
    projection: Projection,
    block: usize,
    mask: u64,
}

impl Active {
    fn new(bits: usize, rows: &[u32], height: usize, w: &mut Work) -> Self {
        let group = rows[0] as usize >> bits;
        let count = (height - (group << bits)).min(1 << bits);
        let projection = Projection::new(rows, count, bits, w);
        w.buffered += 1;
        Self {
            group,
            projection,
            block: 0,
            mask: 0,
        }
    }

    fn flush(&mut self, stream: &Stream, w: &mut Work) -> u64 {
        if self.mask == 0 {
            return 0;
        }
        let mask = std::mem::take(&mut self.mask);
        stream.selected(self.block, mask, &mut self.projection, w)
    }

    fn add(&mut self, stream: &Stream, range: Range<usize>, w: &mut Work) -> u64 {
        if matches!(self.projection, Projection::All) {
            return range.len() as u64;
        }
        let mut n = 0;
        for block in range.start / 64..range.end.div_ceil(64) {
            if block != self.block {
                debug_assert!(block > self.block);
                n += self.flush(stream, w);
                self.block = block;
            }
            if self.mask == 0 {
                w.buffered += 1;
            }
            let lo = range.start.saturating_sub(block * 64);
            let hi = (range.end - block * 64).min(64);
            let bits = (u64::MAX << lo) & (u64::MAX >> (64 - hi));
            debug_assert_eq!(bits & self.mask, 0);
            self.mask |= bits;
        }
        n
    }
}

impl Bands {
    /// Strict ascending axis ranks. A terminal can be selected at
    /// most once, even when several target segments share one word.
    pub(in super::super) fn rectangle(
        &self,
        rows: &[u32],
        targets: &[u32],
        height: usize,
        w: &mut Work,
    ) -> u64 {
        if rows.is_empty() || targets.is_empty() {
            return 0;
        }
        w.read_bytes += 5;
        let mut groups: Vec<_> = rows
            .chunk_by(|a, b| *a >> self.bits == *b >> self.bits)
            .map(|slice| Active::new(self.bits, slice, height, w))
            .collect();
        let mut total = 0;
        if targets.len() == self.inverse.len() {
            for g in &mut groups {
                total += g.add(&self.data, self.occurrences.range(g.group, w), w);
            }
        } else {
            for &target in targets {
                let col = target as usize;
                let mut tags = self.inverse.range(col, w);
                let mut next = 0;
                while let Some(slot) = tags.next() {
                    let tag = self.tags.tag(slot, w);
                    let group = self.tags.group(tag);
                    next += groups[next..].partition_point(|g| g.group < group);
                    let Some(active) = groups.get_mut(next) else {
                        break;
                    };
                    if active.group == group {
                        let range = self.segment(tag, col, w);
                        total += active.add(&self.data, range, w);
                        next += 1;
                        if next == groups.len() {
                            break;
                        }
                    } else if tags.len() >= 16 {
                        tags.start = lower(tags.start, tags.end, |i| {
                            self.tags.group(self.tags.tag(i, w)) < active.group
                        });
                    }
                }
            }
        }
        for g in &mut groups {
            total += g.flush(&self.data, w);
        }
        total
    }
}
