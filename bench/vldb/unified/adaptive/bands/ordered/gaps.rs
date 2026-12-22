//! A sorted segment is a subsequence of [0,height). At position j
//! the excess of the stored rank over j is a nondecreasing count of
//! preceding holes. Probe only increases of that count when cheaper
//! than reading the segment in full.
use super::super::Stream;
use super::{BandRule, Space};
use crate::contract::Work;
use std::ops::Range;

#[derive(Default)]
enum Mode {
    #[default]
    Literal,
    Consecutive,
    Search,
}

#[derive(Default)]
pub(super) struct Segment {
    slots: Range<usize>,
    rows: Range<usize>,
    mode: Mode,
}

impl Segment {
    pub(super) fn new(slots: Range<usize>, height: usize, space: &mut Space) -> Self {
        let n = slots.len();
        debug_assert!(n > 0 && n <= height);
        let holes = height - n;
        let per_search = (usize::BITS - n.leading_zeros()) as usize;
        let mode = if space.rule == BandRule::Edges {
            Mode::Literal
        } else if holes == 0 {
            space.full_segments += 1;
            space.full_entries += n as u64;
            Mode::Consecutive
        } else if space.rule == BandRule::Search && holes * per_search < n {
            space.search_segments += 1;
            space.search_entries += n as u64;
            Mode::Search
        } else {
            Mode::Literal
        };
        Self {
            slots,
            rows: 0..height,
            mode,
        }
    }

    pub(super) fn done(&self) -> bool {
        self.rows.is_empty()
    }

    /// The two returned intervals are disjoint. Their relative order
    /// is immaterial because each orientation consumes only one.
    pub(super) fn split(
        &mut self,
        stream: &Stream,
        w: &mut Work,
        space: &mut Space,
    ) -> (Range<usize>, Range<usize>) {
        let lo = self.rows.start;
        if matches!(self.mode, Mode::Literal) {
            if let Some(i) = self.slots.next() {
                let row = stream.local(i, w);
                space.local_reads += 1;
                self.rows.start = row + 1;
                return (row..row + 1, lo..row);
            }
            self.rows.start = self.rows.end;
            return (0..0, lo..self.rows.end);
        }
        let n = self.slots.len();
        if self.rows.len() == n {
            self.rows.start = self.rows.end;
            self.slots.start = self.slots.end;
            return (lo..self.rows.end, 0..0);
        }
        // Virtual last rank height represents a trailing gap. Every
        // successful comparison stores its value for the next split.
        space.search_calls += 1;
        let (mut a, mut z, mut after) = (0, n, self.rows.end);
        while a < z {
            let mid = a + (z - a) / 2;
            let rank = stream.local(self.slots.start + mid, w);
            space.search_reads += 1;
            space.local_reads += 1;
            if rank > lo + mid {
                z = mid;
                after = rank;
            } else {
                a = mid + 1;
            }
        }
        debug_assert!(after > lo + a);
        self.slots.start += a;
        self.rows.start = after;
        (lo..lo + a, lo + a..after)
    }
}
