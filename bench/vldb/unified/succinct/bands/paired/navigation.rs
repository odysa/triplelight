//! One rank algorithm for both directions. Each individual endpoint
//! interval is sorted by opposing edge position, even if its endpoint
//! or its requested tail crosses any number of block boundaries.
use super::super::super::bits::Span;
use super::{Bands, Bits, Matrix, Paired, Work};

type Emit<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

pub(in super::super) struct View<'a> {
    source: &'a Matrix,
    target: &'a Matrix,
    starts: &'a Bits,
    ends: &'a Bits,
    pair: &'a Paired,
    inverse: bool,
}

impl Bands {
    pub(in super::super) fn forward_pair(&self) -> Option<View<'_>> {
        self.paired.as_ref().map(|pair| View {
            source: &self.labels,
            target: &pair.columns,
            starts: &self.starts,
            ends: &pair.objects,
            pair,
            inverse: false,
        })
    }

    pub(in super::super) fn reverse_pair(&self) -> Option<View<'_>> {
        self.paired.as_ref().map(|pair| View {
            source: &pair.columns,
            target: &self.labels,
            starts: &pair.objects,
            ends: &self.starts,
            pair,
            inverse: true,
        })
    }
}

impl View<'_> {
    pub(in super::super) fn boundary(&self, source: usize, code: usize, w: &mut Work) -> usize {
        let items = self.starts.group(code, w);
        self.cut(items, source, w)
    }

    pub(in super::super) fn map(&self, rows: Span, code: usize, w: &mut Work) -> Span {
        let items = self.starts.group(code, w);
        self.cut(items.clone(), rows.start, w)..self.cut(items, rows.end, w)
    }

    pub(in super::super) fn leaves(
        &self,
        rows: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, Span, &mut Work) -> bool,
    ) -> bool {
        let end = self.starts.ones().min(band.end);
        (band.start..end).all(|o| {
            let positions = self.map(rows.clone(), o, w);
            positions.is_empty() || emit(o, positions, w)
        })
    }

    /// Convert a terminal slot to its partner without decoding the
    /// opposing edge ordinal. The wire coordinates always use the PS
    /// projection's terminal order, including for an inverse traversal.
    fn mate(&self, slot: usize, src: usize, dst: usize, w: &mut Work) -> usize {
        let d = self.pair.shift;
        let x = self.source.boundary(src << d, dst, w);
        let y = self.target.boundary(dst << d, src, w);
        if self.inverse {
            self.pair.wires.translate(y + (slot - x), true, w)
        } else {
            y + (self.pair.wires.translate(slot, false, w) - x)
        }
    }

    /// Count opposing positions before a given threshold inside a single
    /// source list. Equal labels may repeat. Only the target block
    /// containing the threshold needs its matching permutation.
    pub(in super::super) fn cut(&self, items: Span, bound: usize, w: &mut Work) -> usize {
        if bound == 0 {
            return items.start;
        }
        if bound == self.ends.len() {
            return items.end;
        }
        let d = self.pair.shift;
        let dst = bound >> d;
        let first = items.start;
        let (before, hits) = self.source.lower_span(items, dst, w);
        let at = first + before;
        if hits.is_empty() || bound.is_multiple_of(1 << d) {
            return at;
        }
        let (mut lo, mut hi) = (0, hits.len());
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            let src = (at + mid) >> d;
            let partner = self.mate(hits.start + mid, src, dst, w);
            if partner < self.target.boundary(bound, src, w) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        at + lo
    }

    fn restrict(&self, items: Span, range: Span, w: &mut Work) -> Span {
        let end = range.end.min(self.ends.ones());
        if range.start >= end {
            return items.start..items.start;
        }
        let cut = self.ends.expand(range.start..end, w);
        self.cut(items.clone(), cut.start, w)..self.cut(items, cut.end, w)
    }

    pub(in super::super) fn owner(&self, i: usize, w: &mut Work) -> usize {
        let (dst, slot) = self.source.route(i, w);
        let mate = self.mate(slot, i >> self.pair.shift, dst, w);
        self.ends.owner(self.target.back(mate, w).1, w)
    }

    pub(in super::super) fn row(&self, r: Span, band: Span, w: &mut Work, emit: &mut Emit) -> bool {
        self.restrict(r, band, w).all(|i| emit(self.owner(i, w), w))
    }

    pub(in super::super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut Emit>,
    ) -> u64 {
        let (short, other) = if a.len() <= b.len() { (a, b) } else { (b, a) };
        let universal = short == other || other.len() == self.ends.ones();
        if universal && emit.is_none() {
            return short.len() as u64;
        }
        let mut n = 0;
        for i in short {
            let endpoint = self.owner(i, w);
            if universal
                || !self
                    .restrict(other.clone(), endpoint..endpoint + 1, w)
                    .is_empty()
            {
                n += 1;
                if emit.as_mut().is_some_and(|f| !f(endpoint, w)) {
                    break;
                }
            }
        }
        n
    }
}
