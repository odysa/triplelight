//! Enumerate a complete predicate matrix one support rank at a time.
//! A row pass turns a band in bounded scratch. A column pass infers
//! missing high position bits from the previously completed segment.
mod carry;
mod gaps;
use gaps::Segment;
mod scatter;
#[cfg(test)]
mod tests;
use super::{BandStripe, Bands, Work};
use carry::Carry;
use scatter::Scatter;
use std::ops::Range;

#[derive(Default, Clone, Copy, PartialEq, Eq)]
pub(in crate::adaptive) enum BandRule {
    #[default]
    Edges,
    Full,
    Missing,
    Search,
}

/// Dynamic scratch is shared across all predicates of one visit.
#[derive(Default)]
pub(crate) struct Space {
    pub(in crate::adaptive) rule: BandRule,
    pub(crate) full_groups: u64,
    pub(crate) full_slots: u64,
    pub(crate) missing_groups: u64,
    pub(crate) holes: u64,
    pub(crate) local_reads: u64,
    pub(crate) full_segments: u64,
    pub(crate) full_entries: u64,
    pub(crate) search_segments: u64,
    pub(crate) search_entries: u64,
    pub(crate) search_calls: u64,
    pub(crate) search_reads: u64,
    pub(crate) limit: usize,
    pub(crate) live: usize,
    pub(crate) peak: usize,
    pub(crate) allocated: u64,
    pub(crate) writes: u64,
    pub(crate) fallback: u64,
    pub(crate) direct: u64,
    pub(crate) batches: u64,
    pub(crate) links: u64,
    pub(crate) oversized: u64,
    pub(crate) refused: u64,
    pub(crate) bits: u64,
    pub(crate) segments: u64,
    pub(crate) steps: u64,
    pub(crate) changes: u64,
    pub(crate) crossed: u64,
}

impl Space {
    fn debit<T>(&mut self, buf: &mut Vec<T>) {
        self.live -= buf.capacity() * size_of::<T>();
        *buf = Vec::new();
    }

    fn assign<T: Default + Clone>(&mut self, buf: &mut Vec<T>, n: usize) -> bool {
        if n <= buf.len() {
            return true;
        }
        let available = (self.limit - self.live) / size_of::<T>() + buf.capacity();
        if n > available {
            self.refused += 1;
            return false;
        }
        // Drop the old region before allocating. No live band requires
        // its contents after moving to the next one.
        let size = if buf.is_empty() {
            n
        } else {
            n.next_power_of_two().min(available)
        };
        self.debit(buf);
        *buf = vec![T::default(); size];
        let bytes = buf.capacity() * size_of::<T>();
        self.allocated += bytes as u64;
        self.live += bytes;
        self.peak = self.peak.max(self.live);
        debug_assert!(self.live <= self.limit);
        true
    }
}

struct Columns {
    carry: Carry,
    tags: Range<usize>,
    segment: Segment,
    run: Range<usize>,
    base: usize,
}

enum Route {
    Stripe,
    Rows(Scatter),
    Columns(Columns),
}

pub(in crate::adaptive) struct BandCursor<'a> {
    grid: &'a Bands,
    side: usize,
    dims: [usize; 2],
    route: Route,
    stripe: Option<BandStripe<'a>>,
}

impl<'a> BandCursor<'a> {
    pub(in crate::adaptive) fn new(
        grid: &'a Bands,
        side: usize,
        dims: [usize; 2],
        count: usize,
        optimized: bool,
    ) -> Self {
        let route = if !optimized {
            Route::Stripe
        } else if side == 0 {
            Route::Rows(Scatter::default())
        } else {
            Route::Columns(grid.columns(count))
        };
        Self {
            grid,
            side,
            dims,
            route,
            stripe: None,
        }
    }
}

impl Bands {
    fn columns(&self, count: usize) -> Columns {
        Columns {
            carry: Carry::new(count, self.tags.shift()),
            tags: 0..0,
            segment: Segment::default(),
            run: 0..0,
            base: 0,
        }
    }

    fn start_row(
        &self,
        rows: &mut Scatter,
        rank: usize,
        height: usize,
        w: &mut Work,
        space: &mut Space,
    ) -> bool {
        let width = 1 << self.bits;
        let local = rank & (width - 1);
        if local == 0 {
            let size = (height - rank).min(width);
            let group = rank >> self.bits;
            let objects = self.distinct.range(group, w);
            let slots = if size == 1 {
                0..0
            } else {
                self.occurrences.range(group, w)
            };
            rows.load(size, objects, slots, &self.data, w, space);
        }
        rows.start(local, w)
    }

    fn next_target(&self, rows: &mut Scatter, w: &mut Work) -> Option<usize> {
        Some(self.targets.get(rows.next(w)?, w) as usize)
    }

    fn start_column(
        &self,
        cols: &mut Columns,
        rank: usize,
        w: &mut Work,
        space: &mut Space,
    ) -> bool {
        if !cols.carry.begin(rank, w, space) {
            return false;
        }
        debug_assert!(cols.tags.is_empty() && cols.run.is_empty() && cols.segment.done());
        cols.tags = self.inverse.range(rank, w);
        true
    }

    fn next_source(
        &self,
        cols: &mut Columns,
        height: usize,
        w: &mut Work,
        space: &mut Space,
    ) -> Option<usize> {
        loop {
            if let Some(rank) = cols.run.next() {
                return Some(cols.base + rank);
            }
            if cols.segment.done() {
                let tag = self.tags.tag(cols.tags.next()?, w);
                let group = self.tags.group(tag);
                cols.base = group << self.bits;
                let slots = cols.carry.segment(
                    self.occurrences.range(group, w),
                    tag,
                    |start, w| self.data.finish_at(start, w),
                    w,
                    space,
                );
                let occupied = (height - cols.base).min(1 << self.bits);
                cols.segment = Segment::new(slots, occupied, space);
            }
            cols.run = cols.segment.split(&self.data, w, space).0;
        }
    }
}

impl BandCursor<'_> {
    pub(in crate::adaptive) fn begin(&mut self, rank: usize, w: &mut Work, space: &mut Space) {
        let ready = match &mut self.route {
            Route::Stripe => false,
            Route::Rows(rows) => self.grid.start_row(rows, rank, self.dims[0], w, space),
            Route::Columns(columns) => self.grid.start_column(columns, rank, w, space),
        };
        self.stripe = if ready {
            None
        } else {
            space.fallback += 1;
            Some(
                self.grid
                    .stripe(self.side, rank, 0..self.dims[1 - self.side], w),
            )
        };
    }

    pub(in crate::adaptive) fn next(&mut self, w: &mut Work, space: &mut Space) -> Option<usize> {
        if let Some(stripe) = &mut self.stripe {
            return stripe.next(w);
        }
        match &mut self.route {
            Route::Stripe => unreachable!(),
            Route::Rows(rows) => self.grid.next_target(rows, w),
            Route::Columns(columns) => self.grid.next_source(columns, self.dims[0], w, space),
        }
    }

    /// Only subject groups can be forgotten before advancing the
    /// predicate. Reverse counters describe interleaved future bands.
    pub(in crate::adaptive) fn retire(&mut self, next: usize, space: &mut Space) -> bool {
        if self.side == 0 && next.is_multiple_of(1 << self.grid.bits) {
            self.release(space);
            true
        } else {
            false
        }
    }

    pub(in crate::adaptive) fn release(&mut self, space: &mut Space) {
        match &mut self.route {
            Route::Stripe => (),
            Route::Rows(rows) => rows.release(space),
            Route::Columns(columns) => columns.carry.release(space),
        }
    }
}
