//! A set of selected rows and columns is a rectangle of the local
//! relation. Each selected target contributes a disjoint interval of
//! occurrences in each touched band. Coalesce those intervals by word.
use super::{lower, selector::Projection, stream::Stream, weights::Weights, Bands};
use crate::contract::Work;
use std::ops::Range;

struct Active<State> {
    group: usize,
    projection: Projection,
    block: usize,
    mask: u64,
    state: State,
}

impl<State: Default> Active<State> {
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
            state: State::default(),
        }
    }
}

fn pieces(range: Range<usize>) -> impl Iterator<Item = (usize, u64)> {
    (range.start / 64..range.end.div_ceil(64)).map(move |block| {
        let lo = range.start.saturating_sub(block * 64);
        let hi = (range.end - block * 64).min(64);
        (block, (u64::MAX << lo) & (u64::MAX >> (64 - hi)))
    })
}

#[derive(Default)]
struct Projected {
    live: bool,
}

impl Active<Projected> {
    fn matched(&mut self, stream: &Stream, range: Range<usize>, w: &mut Work) -> u64 {
        if matches!(self.projection, Projection::All) {
            return range.len() as u64;
        }
        let mut n = 0;
        for (block, bits) in pieces(range) {
            if !self.state.live || self.block != block {
                debug_assert!(!self.state.live || self.block < block);
                self.block = block;
                self.state.live = true;
                self.mask = stream.selected(block, u64::MAX, &mut self.projection, w);
                w.buffered += 1;
            }
            n += u64::from((bits & self.mask).count_ones());
        }
        n
    }
}

impl Active<Weights> {
    fn flush(&mut self, stream: &Stream, w: &mut Work) -> u128 {
        if self.mask == 0 {
            return 0;
        }
        let mask = std::mem::take(&mut self.mask);
        let matched = stream.selected(self.block, mask, &mut self.projection, w);
        self.state.sum(matched)
    }

    fn add(&mut self, stream: &Stream, range: Range<usize>, weight: u64, w: &mut Work) -> u128 {
        if matches!(self.projection, Projection::All) {
            return range.len() as u128 * u128::from(weight);
        }
        let mut n = 0;
        for (block, bits) in pieces(range) {
            if block != self.block {
                debug_assert!(block > self.block);
                n += self.flush(stream, w);
                self.block = block;
            }
            debug_assert_eq!(bits & self.mask, 0);
            if self.mask == 0 {
                w.buffered += 1;
                self.state.first(weight);
            } else {
                self.state.mark(bits, weight, w);
            }
            self.mask |= bits;
        }
        n
    }
}

impl Bands {
    fn selected_bands<T: Default>(
        &self,
        rows: &[u32],
        height: usize,
        w: &mut Work,
    ) -> Vec<Active<T>> {
        w.read_bytes += 1;
        rows.chunk_by(|a, b| *a >> self.bits == *b >> self.bits)
            .map(|slice| Active::new(self.bits, slice, height, w))
            .collect()
    }

    fn for_target<T>(
        &self,
        col: usize,
        groups: &mut [Active<T>],
        w: &mut Work,
        mut hit: impl FnMut(&mut Active<T>, Range<usize>, &mut Work),
    ) {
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
                hit(active, range, w);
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

    /// Retain one projected source word per active band. A target
    /// finishes before the next starts, so counts are emitted in
    /// target order without saving endpoint labels in masks.
    pub(in super::super) fn incidences(
        &self,
        rows: &[u32],
        targets: &[u32],
        height: usize,
        w: &mut Work,
        mut emit: impl FnMut(usize, u64),
    ) {
        if rows.is_empty() || targets.is_empty() {
            return;
        }
        let mut groups = self.selected_bands::<Projected>(rows, height, w);
        for (i, &target) in targets.iter().enumerate() {
            let mut hits = 0;
            self.for_target(target as usize, &mut groups, w, |active, range, w| {
                hits += active.matched(&self.data, range, w);
            });
            if hits != 0 {
                emit(i, hits);
            }
        }
    }

    /// Strict ascending axis ranks. A terminal can be selected at
    /// most once, even when several target segments share one word.
    pub(in super::super) fn rectangle(
        &self,
        rows: &[u32],
        targets: &[u32],
        height: usize,
        w: &mut Work,
    ) -> u64 {
        // Each edge can contribute at most once.
        self.weighted(rows, targets, &[], height, w) as u64
    }

    pub(in super::super) fn weighted(
        &self,
        rows: &[u32],
        targets: &[u32],
        weights: &[u64],
        height: usize,
        w: &mut Work,
    ) -> u128 {
        debug_assert!(weights.is_empty() || weights.len() == targets.len());
        if rows.is_empty() || targets.is_empty() {
            return 0;
        }
        w.read_bytes += 4;
        let mut groups = self.selected_bands::<Weights>(rows, height, w);
        let mut total = 0;
        if targets.len() == self.inverse.len() && weights.windows(2).all(|p| p[0] == p[1]) {
            let uniform = weights.first().copied().unwrap_or(1);
            for g in &mut groups {
                total += g.add(&self.data, self.occurrences.range(g.group, w), uniform, w);
            }
        } else {
            for (i, &target) in targets.iter().enumerate() {
                let weight = weights.get(i).copied().unwrap_or(1);
                let col = target as usize;
                self.for_target(col, &mut groups, w, |active, range, w| {
                    total += active.add(&self.data, range, weight, w);
                });
            }
        }
        for g in &mut groups {
            total += g.flush(&self.data, w);
        }
        total
    }
}
