//! Start-ordered rule spans. Laminar ranges follow their nearest active
//! parent. Otherwise an implicit interval tree prunes by largest end.
mod directory;
mod fold;
mod funded;
mod point;
use super::packed::{invalid, Body, Column, Scatter};
use crate::contract::Work;
use directory::Directory;
pub use directory::SpanIndex;
pub(super) use point::Point;
use std::cmp::Reverse;
use std::io;
use std::ops::Range;

pub(super) struct Spans {
    starts: Column,
    lengths: Column,
    links: Column,
    crossing: bool,
    directory: Option<Directory>,
}

fn maxima(
    block: Range<usize>,
    range: &mut impl FnMut(usize) -> Range<usize>,
    emit: &mut impl FnMut(usize, u64),
) -> usize {
    if block.is_empty() {
        return 0;
    }
    let mid = block.start + block.len() / 2;
    let end = range(mid).end;
    let left = maxima(block.start..mid, range, emit);
    let right = maxima(mid + 1..block.end, range, emit);
    let furthest = end.max(left).max(right);
    emit(mid, (furthest - end) as u64);
    furthest
}

fn laminar(
    n: usize,
    range: &mut impl FnMut(usize) -> Range<usize>,
    mut emit: impl FnMut(usize, u64),
) -> bool {
    let mut path: Vec<(usize, usize)> = Vec::new();
    for i in 0..n {
        let span = range(i);
        while path.last().is_some_and(|&(_, e)| e <= span.start) {
            path.pop();
        }
        if let Some(&(parent, end)) = path.last() {
            if span.end > end {
                return false;
            }
            emit(i, (i - parent) as u64);
        } else {
            emit(i, 0);
        }
        path.push((i, span.end));
    }
    true
}

fn navigation(n: usize, mut range: impl FnMut(usize) -> Range<usize>) -> (bool, Vec<u64>) {
    let mut links = vec![0; n];
    let mut set = |i: usize, v| links[i] = v;
    let crossing = !laminar(n, &mut range, &mut set);
    if crossing {
        maxima(0..n, &mut range, &mut set);
    }
    (crossing, links)
}

impl Spans {
    pub fn build(starts: &[u64], lengths: &[u64]) -> Self {
        let (starts, lengths) = if lengths.iter().all(|&l| l == 1) {
            (&[][..], &[][..])
        } else {
            (starts, lengths)
        };
        let (crossing, links) = navigation(starts.len(), |h| {
            starts[h] as usize..(starts[h] + lengths[h]) as usize
        });
        Self::open(
            Column::new(starts),
            Column::new(lengths),
            Column::new(&links),
            crossing,
        )
    }

    /// Assemble navigation from already packed nonimplicit intervals.
    /// Determine the exact width before writing links. Both navigators
    /// produce at least one zero on a nonempty input.
    pub fn indexed(starts: Column, lengths: Column) -> Self {
        let n = starts.len();
        let mut w = Work::default();
        let mut range = |i| {
            let start = starts.get(i, &mut w) as usize;
            start..start + lengths.get(i, &mut w) as usize
        };
        let mut high = 0;
        let crossing = !laminar(n, &mut range, |_, v| high = high.max(v));
        if crossing {
            high = 0;
            maxima(0..n, &mut range, &mut |_, v| high = high.max(v));
        }
        let mut links = Scatter::new(n, high);
        let mut place = |i, v| links.place(i, v);
        if crossing {
            maxima(0..n, &mut range, &mut place);
        } else {
            assert!(laminar(n, &mut range, place));
        }
        Self::open(starts, lengths, links.finish(), crossing)
    }

    pub fn open(starts: Column, lengths: Column, links: Column, crossing: bool) -> Self {
        Self {
            starts,
            lengths,
            links,
            crossing,
            directory: None,
        }
    }

    pub fn payload<'a>(&'a self, body: &mut Body<'a>) {
        body.payload([&self.starts, &self.lengths]);
    }

    pub fn links<'a>(&'a self, body: &mut Body<'a>) {
        body.navigation([&self.links]);
    }

    pub fn extension<'a>(&'a self, body: &mut Body<'a>) {
        if let Some(directory) = &self.directory {
            body.navigation(directory.columns());
        }
    }

    fn bytes(&self) -> u64 {
        let mut body = Body::default();
        self.payload(&mut body);
        self.links(&mut body);
        self.extension(&mut body);
        let size = body.size();
        size.framing + size.navigation + size.payload
    }

    pub fn implicit(&self) -> bool {
        self.starts.len() == 0
    }

    /// Call only on constructed or validated spans. A canonical parent
    /// column with no bits must be constant zero because the first is zero.
    pub fn partitioned(&self) -> bool {
        !self.crossing && self.links.bytes() == 0
    }

    pub fn crossing(&self) -> bool {
        self.crossing
    }

    pub fn validate(&self, subjects: usize, heads: usize) -> io::Result<()> {
        self.check_catalog(subjects, heads, true)
    }
    pub fn sparse(&self, subjects: usize, heads: usize) -> io::Result<()> {
        if self.implicit() {
            return Err(invalid());
        }
        self.check_catalog(subjects, heads, false)
    }
    fn check_catalog(&self, subjects: usize, heads: usize, full: bool) -> io::Result<()> {
        if self.starts.len() != self.lengths.len() || self.links.len() != self.starts.len() {
            return Err(invalid());
        }
        if let Some(d) = &self.directory {
            d.validate(self.starts.len(), heads)?;
        }
        if self.starts.len() == 0 {
            return if heads == subjects && !self.crossing {
                Ok(())
            } else {
                Err(invalid())
            };
        }
        if self.directory.is_none() && self.starts.len() != heads {
            return Err(invalid());
        }
        let mut w = Work::default();
        let mut previous = None;
        let mut covered = 0;
        let mut prior = None;
        for i in 0..self.starts.len() {
            let start = self.starts.get(i, &mut w) as usize;
            let len = self.lengths.get(i, &mut w) as usize;
            if (full && start > covered) || start >= subjects || len == 0 || len > subjects - start
            {
                return Err(invalid());
            }
            let end = start + len;
            let count = self
                .directory
                .as_ref()
                .map_or(1, |d| d.ids(i, &mut w).len());
            if !len.is_multiple_of(count) {
                return Err(invalid());
            }
            let width = len / count;
            if previous.is_some_and(|p| p >= (start, Reverse(start + width)))
                || (self.directory.is_some() && prior == Some((start, width)))
            {
                return Err(invalid());
            }
            previous = Some((end - width, Reverse(end)));
            prior = Some((end, width));
            covered = covered.max(end);
        }
        let (crossing, links) = navigation(self.starts.len(), |i| self.raw(i, &mut w));
        if (full && covered != subjects)
            || self.crossing != crossing
            || self.links != Column::new(&links)
        {
            return Err(invalid());
        }
        Ok(())
    }

    fn raw(&self, id: usize, w: &mut Work) -> Range<usize> {
        if self.starts.len() == 0 {
            return id..id + 1;
        }
        let start = self.starts.get(id, w) as usize;
        start..start + self.lengths.get(id, w) as usize
    }

    /// The boolean given to the visitor certifies a singleton result when
    /// known. Crossing ranges can require merging several label lists.
    fn locate(
        &self,
        rank: usize,
        w: &mut Work,
        mut emit: impl FnMut(usize, bool, &mut Work) -> bool,
    ) -> bool {
        if self.starts.len() == 0 {
            return emit(rank, true, w);
        }
        if self.crossing {
            return self.stab(0..self.starts.len(), rank, w, &mut emit);
        }
        let (mut low, mut high) = (0, self.starts.len());
        while high - low > 1 {
            let mid = low + (high - low) / 2;
            if self.starts.get(mid, w) <= rank as u64 {
                low = mid;
            } else {
                high = mid;
            }
        }
        let mut first = true;
        loop {
            let delta = self.links.get(low, w) as usize;
            if self.raw(low, w).contains(&rank) {
                if !emit(low, first && delta == 0, w) {
                    return false;
                }
                first = false;
            }
            if delta == 0 {
                return true;
            }
            low -= delta;
        }
    }

    /// Visit each overlapping interval once. Those beginning at the
    /// left boundary are already included by the point query.
    pub fn intersecting(
        &self,
        window: Range<usize>,
        w: &mut Work,
        mut emit: impl FnMut(usize, Range<usize>, &mut Work),
    ) {
        if window.is_empty() {
            return;
        }
        if self.implicit() {
            for i in window {
                emit(i, i..i + 1, w);
            }
            return;
        }
        self.covering(window.start, w, |i, _, w| {
            let end = self.span(i, w).end.min(window.end);
            emit(i, window.start..end, w);
            true
        });
        if let Some(d) = &self.directory {
            return self.later(d, window, w, emit);
        }
        let start = super::partition(0..self.starts.len(), |i| {
            self.starts.get(i, w) <= window.start as u64
        });
        for i in start..self.starts.len() {
            let span = self.span(i, w);
            if span.start >= window.end {
                break;
            }
            emit(i, span.start..span.end.min(window.end), w);
        }
    }

    fn stab(
        &self,
        block: Range<usize>,
        rank: usize,
        w: &mut Work,
        emit: &mut impl FnMut(usize, bool, &mut Work) -> bool,
    ) -> bool {
        if block.is_empty() {
            return true;
        }
        let mid = block.start + block.len() / 2;
        let here = self.raw(mid, w);
        if here.end + self.links.get(mid, w) as usize <= rank {
            return true;
        }
        if here.start > rank {
            return self.stab(block.start..mid, rank, w, emit);
        }
        if here.end > rank && !emit(mid, false, w) {
            return false;
        }
        self.stab(block.start..mid, rank, w, emit) && self.stab(mid + 1..block.end, rank, w, emit)
    }
}
