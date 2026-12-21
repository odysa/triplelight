//! Both storage classes produce one stable occurrence interval per object.
//! A masked column uses rank on PS ordinals, a retained column composes
//! the live-row rank with the projected interval. No terminal permutation
//! is materialized in either direction.
use super::{Column, Detached, Sink, Span, Work};

type Occurrences<'a> = dyn FnMut(usize, Span, &mut Work) -> bool + 'a;

impl Column {
    fn span(&self, rows: &Span, w: &mut Work) -> Span {
        let hits = self.hits.map(rows.clone(), w);
        self.base + hits.start..self.base + hits.end
    }
}

impl Detached {
    pub(super) fn direct(&self, rows: &Span, w: &mut Work) -> Span {
        if rows.len() == self.rows {
            return 0..self.support.universe(self.rows);
        }
        self.support.map(rows, &self.live, w)
    }
    pub(super) fn logical(&self, i: usize, w: &mut Work) -> usize {
        self.support.owner(i, &self.live, w)
    }
    fn lower(&self, code: usize, w: &mut Work) -> usize {
        self.columns.partition_point(|c| {
            w.read_bytes += 8;
            c.code < code
        })
    }

    fn find(&self, code: usize, w: &mut Work) -> Option<&Column> {
        self.columns
            .get(self.lower(code, w))
            .filter(|c| c.code == code)
    }

    fn owner_column(&self, ordinal: usize, w: &mut Work) -> Option<&Column> {
        let end = self.columns.partition_point(|c| {
            w.read_bytes += 8;
            c.base <= ordinal
        });
        end.checked_sub(1).map(|i| &self.columns[i])
    }

    pub(super) fn internal(&self, rows: &Span, w: &mut Work) -> Span {
        self.inner.axis().expand(self.live.map(rows, w), w)
    }

    pub(in super::super) fn map(&self, rows: Span, code: usize, w: &mut Work) -> Span {
        if let Some(c) = self.find(code, w) {
            return c.span(&self.direct(&rows, w), w);
        }
        self.inner.map(self.internal(&rows, w), code, w)
    }

    pub(in super::super) fn boundary(&self, row: usize, code: usize, w: &mut Work) -> usize {
        if let Some(c) = self.find(code, w) {
            let index = self.support.rank(row, &self.live, w);
            return c.base + c.hits.rank(index, w);
        }
        let slot = self.inner.axis().cut(self.live.rank(row, w), w);
        self.inner.boundary(slot, code, w)
    }

    pub(in super::super) fn owner(&self, ordinal: usize, w: &mut Work) -> usize {
        if ordinal >= self.columns[0].base {
            let c = self.owner_column(ordinal, w).unwrap();
            return self.logical(c.hits.owner(ordinal - c.base, w), w);
        }
        self.live.owner(self.inner.owner(ordinal, w), w)
    }

    pub(in super::super) fn weight(&self, rows: Span, w: &mut Work) -> usize {
        if rows.is_empty() {
            return 0;
        }
        if rows.len() == self.rows {
            return self.edges;
        }
        let mut count = self.inner.weight(self.internal(&rows, w), w);
        let rows = self.direct(&rows, w);
        if rows.is_empty() {
            return count;
        }
        if self.lanes.count() != 0 {
            return count + rows.len() * self.lanes.count();
        }
        for c in &self.columns {
            w.read_bytes += 8;
            count += if rows.len() == 1 {
                usize::from(c.hits.hit(rows.start, w))
            } else {
                c.hits.map(rows.clone(), w).len()
            };
        }
        count
    }

    pub(in super::super) fn leaves(
        &self,
        rows: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut Occurrences,
    ) -> bool {
        if rows.is_empty() || band.is_empty() {
            return true;
        }
        let direct = self.direct(&rows, w);
        let one = direct.len() == 1 && self.lanes.count() > 0;
        let single = if one {
            self.single(direct.start, w)
        } else {
            Vec::new()
        };
        let mut at = single.partition_point(|&(o, _)| o < band.start);
        let mut i = if direct.is_empty() || one {
            self.columns.len()
        } else {
            self.lower(band.start, w)
        };
        let mut advance = |stop: usize, w: &mut Work, visit: &mut Occurrences| {
            while let Some(&(code, pos)) = single.get(at) {
                if code >= stop {
                    break;
                }
                at += 1;
                if !visit(code, pos..pos + 1, w) {
                    return false;
                }
            }
            while let Some(c) = self.columns.get(i) {
                w.read_bytes += 8;
                if c.code >= stop {
                    break;
                }
                i += 1;
                let span = c.span(&direct, w);
                if !span.is_empty() && !visit(c.code, span, w) {
                    return false;
                }
            }
            true
        };
        let kept = self.internal(&rows, w);
        if !kept.is_empty()
            && !self.inner.leaves(kept, band, w, &mut |code, span, w| {
                advance(code, w, emit) && emit(code, span, w)
            })
        {
            return false;
        }
        advance(band.end, w, emit)
    }

    pub(in super::super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        mut emit: Option<&mut Sink>,
    ) -> u64 {
        debug_assert_eq!((a.len(), b.len()), (1, 1));
        let (x, y) = (self.internal(&a, w), self.internal(&b, w));
        let a = self.direct(&a, w);
        let b = self.direct(&b, w);
        let striped = self.lanes.count() > 0;
        let (total, codes) = if striped && !a.is_empty() && !b.is_empty() {
            self.common(a.start, b.start, emit.is_some(), w)
        } else {
            (0, Vec::new())
        };
        let mut at = 0;
        let mut i = if a.is_empty() || b.is_empty() || striped {
            self.columns.len()
        } else {
            0
        };
        let mut count = if emit.is_none() { total } else { 0 };
        let mut advance = |stop: usize, w: &mut Work, visit: &mut Option<&mut Sink>| {
            while let Some(&code) = codes.get(at) {
                if code >= stop {
                    break;
                }
                at += 1;
                count += 1;
                if visit.as_mut().is_some_and(|f| !f(code, w)) {
                    return false;
                }
            }
            while let Some(c) = self.columns.get(i) {
                w.read_bytes += 8;
                if c.code >= stop {
                    break;
                }
                i += 1;
                if c.hits.hit(a.start, w) && c.hits.hit(b.start, w) {
                    count += 1;
                    if visit.as_mut().is_some_and(|f| !f(c.code, w)) {
                        return false;
                    }
                }
            }
            true
        };
        let mut joint = 0;
        let mut more = true;
        if !x.is_empty() && !y.is_empty() {
            if emit.is_none() {
                joint = self.inner.intersect(x, y, w, None, None);
            } else {
                self.inner.intersect(
                    x,
                    y,
                    w,
                    Some(&mut |code, w| {
                        more = advance(code, w, &mut emit);
                        if more {
                            joint += 1;
                            more = emit.as_mut().unwrap()(code, w);
                        }
                        more
                    }),
                    None,
                );
            }
        }
        if more {
            advance(usize::MAX, w, &mut emit);
        }
        count + joint
    }

    pub(in super::super) fn intersect_reverse(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: Option<&mut Sink>,
    ) -> Option<u64> {
        if a.is_empty() || b.is_empty() {
            return Some(0);
        }
        let x = self.owner_column(a.start, w)?;
        let y = self.owner_column(b.start, w)?;
        let left = a.start - x.base..a.end - x.base;
        let right = b.start - y.base..b.end - y.base;
        if let Some(sink) = emit {
            x.hits.intersect(
                left,
                &y.hits,
                right,
                w,
                Some(&mut |i, w| sink(self.logical(i, w), w)),
            )
        } else {
            x.hits.intersect(left, &y.hits, right, w, None)
        }
    }

    pub(in super::super) fn fork_count(
        &self,
        mode: super::super::Pull,
        rows: Span,
        objects: [usize; 2],
        counts: [usize; 2],
        w: &mut Work,
    ) -> Option<u64> {
        if objects.iter().any(|&o| self.find(o, w).is_some()) {
            return None;
        }
        self.inner
            .fork_count(mode, self.live.map(&rows, w), objects, counts, w)
    }
}
