//! All public cuts and spans are in the root's units. Reverse occurrences
//! are always in final terminal units, one per actual distinct RDF edge.
use super::super::bits::Span;
use super::Bands;
use crate::contract::Work;

pub(super) type Sink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;
type Occurrences<'a> = dyn FnMut(usize, Span, &mut Work) -> bool + 'a;

impl Bands {
    pub(super) fn low(&self, code: usize) -> usize {
        code & ((1 << self.shift) - 1)
    }

    pub(in super::super) fn boundary(&self, source: usize, code: usize, w: &mut Work) -> usize {
        if let Some(clip) = self.clip() {
            return clip.boundary(source, code, w);
        }
        if let Some(split) = self.detached() {
            return split.boundary(source, code, w);
        }
        if let Some(tree) = self.branch() {
            return tree.boundary(source, code, w);
        }
        if let Some(reverse) = self.reverse_pair() {
            return reverse.boundary(source, code, w);
        }
        if let Some(axis) = self.transposed() {
            return axis.boundary(source, code, w);
        }
        let q = self.labels.boundary(source, code >> self.shift, w);
        match &self.child {
            Some(child) => child.boundary(child.starts.cut(q, w), self.low(code), w),
            None => q,
        }
    }

    pub(in super::super) fn map(&self, source: Span, code: usize, w: &mut Work) -> Span {
        if let Some(clip) = self.clip() {
            return clip.map(source, code, w);
        }
        if let Some(split) = self.detached() {
            return split.map(source, code, w);
        }
        if let Some(tree) = self.branch() {
            return tree.map(source, code, w);
        }
        if let Some(reverse) = self.reverse_pair() {
            return reverse.map(source, code, w);
        }
        if let Some(axis) = self.transposed() {
            return axis.map(source, code, w);
        }
        let terminal = self.labels.map(source, code >> self.shift, w);
        match &self.child {
            Some(child) => child.map(child.expand(terminal, w), self.low(code), w),
            None => terminal,
        }
    }

    /// Invert one final occurrence without assuming that the terminal
    /// alphabet is in lexicographic order. In a composed row-first band
    /// the child's row is exactly its parent's stable terminal position.
    /// Detached and reoriented subtrees have different layouts.
    pub(in super::super) fn row_object(
        &self,
        terminal: usize,
        w: &mut Work,
    ) -> Option<(usize, usize)> {
        if !self.rows_first() {
            return None;
        }
        let (slot, low) = match &self.child {
            Some(child) => child.row_object(terminal, w)?,
            None => (terminal, 0),
        };
        let (digit, source) = self.labels.back(slot, w);
        Some((self.starts.owner(source, w), (digit << self.shift) | low))
    }

    pub(in super::super) fn owner(&self, terminal: usize, w: &mut Work) -> usize {
        if let Some(clip) = self.clip() {
            return clip.owner(terminal, w);
        }
        if let Some(split) = self.detached() {
            return split.owner(terminal, w);
        }
        if let Some(tree) = self.branch() {
            return tree.owner(terminal, w);
        }
        if let Some(reverse) = self.reverse_pair() {
            return reverse.owner(terminal, w);
        }
        if self.is_transposed() {
            return self.labels.route(terminal, w).0;
        }
        let pos = match &self.child {
            Some(child) => child.owner(terminal, w),
            None => terminal,
        };
        let (_, source) = self.labels.back(pos, w);
        self.starts.owner(source, w)
    }

    /// Root callers provide entire adjacent PS groups. Account only for
    /// excess over the number of stored high digits in those groups.
    pub(in super::super) fn weight(&self, source: Span, w: &mut Work) -> usize {
        if let Some(split) = self.detached() {
            return split.weight(source, w);
        }
        if let Some(tree) = self.branch() {
            return tree.weight(source, w);
        }
        if let Some(axis) = self.transposed() {
            return axis.weight(source, w);
        }
        let Some(excess) = &self.excess else {
            return source.len();
        };
        if source.is_empty() {
            return 0;
        }
        let first = self.starts.rank(source.start, w);
        let last = self.starts.rank(source.end, w);
        source.len() + excess.get(last, w) - excess.get(first, w)
    }

    pub(in super::super) fn successor(
        &self,
        row: Span,
        code: usize,
        sigma: usize,
        w: &mut Work,
    ) -> Option<usize> {
        if let Some(clip) = self.clip() {
            return clip.successor(row, code, w);
        }
        if let Some(split) = self.detached() {
            let mut result = None;
            split.leaves(row, &(code..sigma), w, &mut |o, _, _| {
                result = Some(o);
                false
            });
            return result;
        }
        if let Some(tree) = self.branch() {
            let mut first = None;
            tree.row(row, code..sigma, w, &mut |o, _| {
                first = Some(o);
                false
            });
            return first;
        }
        if let Some(forward) = self.forward_pair() {
            let mut result = None;
            forward.row(row, code..sigma, w, &mut |o, _| {
                result = Some(o);
                false
            });
            return result;
        }
        if let Some(axis) = self.transposed() {
            return axis.successor(row, code, w);
        }
        if self.child.is_some() {
            if self.navigation.route {
                return self.seek_down(row, code, w);
            }
            let mut found = None;
            self.row(row, code..sigma, w, &mut |o, _| {
                found = Some(o);
                false
            });
            return found;
        }
        if row.len() == 1 || code == 0 {
            let first = self.labels.route(row.start, w).0;
            return (first >= code).then_some(first);
        }
        let (lower, hit) = self.labels.lower_rank(row.clone(), code, w);
        if hit {
            return Some(code);
        }
        let at = row.start + lower;
        (at < row.end).then(|| self.labels.route(at, w).0)
    }

    pub(in super::super) fn row(&self, r: Span, band: Span, w: &mut Work, emit: &mut Sink) -> bool {
        if let Some(clip) = self.clip() {
            return clip.row(r, band, w, emit);
        }
        if let Some(split) = self.detached() {
            return split.leaves(r, &band, w, &mut |o, _, w| emit(o, w));
        }
        if let Some(tree) = self.branch() {
            return tree.row(r, band, w, emit);
        }
        if band.is_empty() {
            return true;
        }
        if let Some(forward) = self.forward_pair() {
            return forward.row(r, band, w, emit);
        }
        if let Some(axis) = self.transposed() {
            return axis.row(r, band, w, emit);
        }
        self.row_from(r, &band, 0, w, emit)
    }

    fn digit_range(&self, band: &Span, base: usize) -> Span {
        let lo = band.start.saturating_sub(base) >> self.shift;
        let hi = ((band.end - 1 - base) >> self.shift) + 1;
        lo..hi
    }

    fn row_from(&self, r: Span, band: &Span, base: usize, w: &mut Work, emit: &mut Sink) -> bool {
        let range = self.digit_range(band, base);
        let lo = r.start + self.labels.less(r.clone(), range.start, w);
        let hi = r.start + self.labels.less(r.clone(), range.end, w);
        for i in lo..hi {
            let (value, terminal) = self.labels.route(i, w);
            let prefix = base + (value << self.shift);
            let more = if let Some(child) = &self.child {
                child.row_from(child.group(terminal, w), band, prefix, w, emit)
            } else {
                emit(prefix, w)
            };
            if !more {
                return false;
            }
        }
        true
    }

    pub(in super::super) fn leaves(
        &self,
        r: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut Occurrences,
    ) -> bool {
        if let Some(clip) = self.clip() {
            return clip.leaves(r, band, w, emit);
        }
        if let Some(split) = self.detached() {
            return split.leaves(r, band, w, emit);
        }
        if let Some(tree) = self.branch() {
            return tree.leaves(r, band, w, emit);
        }
        if band.is_empty() {
            return true;
        }
        if let Some(reverse) = self.reverse_pair() {
            return reverse.leaves(r, band, w, emit);
        }
        if let Some(axis) = self.transposed() {
            return band.clone().all(|o| {
                let positions = axis.map(r.clone(), o, w);
                positions.is_empty() || emit(o, positions, w)
            });
        }
        self.leaves_from(r, band, 0, w, emit)
    }

    fn leaves_from(
        &self,
        r: Span,
        band: &Span,
        base: usize,
        w: &mut Work,
        emit: &mut Occurrences,
    ) -> bool {
        let range = self.digit_range(band, base);
        self.labels.leaves(r, &range, w, &mut |digit, terminal, w| {
            let prefix = base + (digit << self.shift);
            if let Some(child) = &self.child {
                child.leaves_from(child.expand(terminal, w), band, prefix, w, emit)
            } else {
                emit(prefix, terminal, w)
            }
        })
    }

    pub(in super::super) fn intersect_reverse(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: Option<&mut Sink>,
    ) -> Option<u64> {
        if let Some(split) = self.detached() {
            return split.intersect_reverse(a, b, w, emit);
        }
        if let Some(reverse) = self.reverse_pair() {
            return Some(reverse.intersect(a, b, w, emit));
        }
        self.is_transposed()
            .then(|| self.labels.intersect(a, b, w, emit))
    }

    pub(in super::super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: Option<&mut Sink>,
        coverage: Option<usize>,
    ) -> u64 {
        if let Some(clip) = self.clip() {
            return clip.intersect(a, b, w, emit);
        }
        if let Some(split) = self.detached() {
            return split.intersect(a, b, w, emit);
        }
        if let Some(tree) = self.branch() {
            return tree.intersect(a, b, w, emit);
        }
        if let Some(forward) = self.forward_pair() {
            return forward.intersect(a, b, w, emit);
        }
        if let Some(axis) = self.transposed() {
            return axis.intersect(a, b, w, emit);
        }
        if let (None, Some(sigma)) = (&emit, coverage) {
            if a == b {
                return self.weight(a, w) as u64;
            }
            // Vacant codes can be scattered. A complete row may occupy
            // more digits than this necessary minimum. Only exact weight
            // equality certifies it, because a row contains no duplicates.
            let minimum = sigma.div_ceil(1 << self.shift);
            if a.len() >= minimum && self.weight(a.clone(), w) == sigma {
                return self.weight(b, w) as u64;
            }
            if b.len() >= minimum && self.weight(b.clone(), w) == sigma {
                return self.weight(a, w) as u64;
            }
        }
        if self.child.is_none() {
            return self.labels.intersect(a, b, w, emit);
        }
        let mut state = Matches { emit, count: 0 };
        self.meet(a, b, 0, w, &mut state);
        state.count
    }

    fn meet(&self, a: Span, b: Span, base: usize, w: &mut Work, state: &mut Matches) -> bool {
        if let Some(child) = &self.child {
            self.labels.paired(a, b, w, &mut |digit, l, r, w| {
                let left = child.group(l, w);
                let right = child.group(r, w);
                child.meet(left, right, base + (digit << self.shift), w, state)
            })
        } else {
            let mut more = true;
            state.count += match &mut state.emit {
                None => self.labels.intersect(a, b, w, None),
                Some(out) => self.labels.intersect(
                    a,
                    b,
                    w,
                    Some(&mut |digit, w| {
                        more = out(base + digit, w);
                        more
                    }),
                ),
            };
            more
        }
    }
}

struct Matches<'a, 'b> {
    emit: Option<&'a mut Sink<'b>>,
    count: u64,
}
