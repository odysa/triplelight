//! A subject boundary has an exact image in the stable reverse stream.
//! Two predicate/object tails can therefore meet by sampling *subject*
//! boundaries, without enumerating either inverse permutation.
use super::{bits::Span, Relation};
use crate::contract::Work;
mod aligned;
pub(super) use aligned::Alignment;

#[derive(Clone)]
pub(super) struct Reverse {
    p: usize,
    o: usize,
    span: Span,
}

impl Reverse {
    pub fn new(p: usize, o: usize, span: Span) -> Self {
        Self { p, o, span }
    }

    #[cfg(feature = "fiber")]
    pub(super) fn next_subject(&mut self, index: &Relation, w: &mut Work) -> Option<usize> {
        self.span
            .next()
            .map(|terminal| index.endpoints(terminal, w).0)
    }

    pub fn len(&self) -> usize {
        self.span.len()
    }

    /// X_p maps SP group cuts to PS group cuts. The expansion B must
    /// occur between X_p and Y_o. Ranks count groups before B, edges after.
    fn boundary(&self, index: &Relation, s: usize, w: &mut Work) -> usize {
        let row = index.p_cut(self.p, s, w);
        let edge = index.bands.axis().cut(row, w);
        index.bands.boundary(edge, self.o, w)
    }

    fn bisect(&self, index: &Relation, mid: usize, w: &mut Work) -> [Self; 2] {
        let cut = self.boundary(index, mid, w);
        debug_assert!(self.span.start <= cut && cut <= self.span.end);
        [
            Self::new(self.p, self.o, self.span.start..cut),
            Self::new(self.p, self.o, cut..self.span.end),
        ]
    }
}

type SubjectSink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

/// COUNT and ordered enumeration use the same partitioning invariant. Only
/// COUNT may replace a certified answer interval by its cardinality.
struct Matches<'a> {
    sink: Option<&'a mut dyn FnMut(u64) -> bool>,
    count: u64,
}

impl Matches<'_> {
    fn accept(&mut self, index: &Relation, s: usize, w: &mut Work) -> bool {
        self.count += 1;
        self.sink
            .as_mut()
            .is_none_or(|f| f(index.domain[0].get(s, w)))
    }
}

impl Relation {
    pub(super) fn reverse_band(
        &self,
        mut q: Reverse,
        band: Span,
        w: &mut Work,
        emit: &mut SubjectSink,
    ) -> bool {
        if q.len() == 0 {
            return true;
        }
        if band.start > 0 {
            q.span.start = q.boundary(self, band.start, w);
        }
        if band.end < self.domain[0].len() {
            q.span.end = q.boundary(self, band.end, w);
        }
        self.reverse_run(&q, band, w, emit)
    }

    fn reverse_run(&self, q: &Reverse, band: Span, w: &mut Work, emit: &mut SubjectSink) -> bool {
        if q.len() == 0 {
            return true;
        }
        debug_assert!(q.len() <= band.len());
        if q.len() == band.len() {
            // Distinct triples imply no missing or repeated subject here.
            for s in band {
                if !emit(s, w) {
                    return false;
                }
            }
            return true;
        }
        if q.len() >= 16 && q.len() >= band.len().div_ceil(4) {
            let mid = band.start + band.len() / 2;
            let [a, b] = q.bisect(self, mid, w);
            return self.reverse_run(&a, band.start..mid, w, emit)
                && self.reverse_run(&b, mid..band.end, w, emit);
        }
        for y in q.span.clone() {
            let (s, _) = self.endpoints(y, w);
            if !emit(s, w) {
                return false;
            }
        }
        true
    }

    pub(super) fn reverse_meet(
        &self,
        a: &Reverse,
        b: &Reverse,
        w: &mut Work,
        mut sink: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        if a.p == b.p && matches!(self.alignment, Alignment::Direct | Alignment::Fork(_)) {
            if let Alignment::Fork(policy) = self.alignment {
                if !self.bands.is_clipped()
                    && (self.bands.is_forked() || self.bands.is_detached())
                    && sink.is_none()
                    && a.o != b.o
                    && a.len().min(b.len()) > 0
                {
                    if let Some(n) = self.bands.fork_count(
                        policy,
                        self.p_rows(a.p, w),
                        [a.o, b.o],
                        [a.len(), b.len()],
                        w,
                    ) {
                        return n;
                    }
                }
            }
            let count = match sink.as_mut() {
                Some(out) => self.bands.intersect_reverse(
                    a.span.clone(),
                    b.span.clone(),
                    w,
                    Some(&mut |r, w| {
                        let (s, _) = self.label(r, w);
                        out(self.domain[0].get(s, w))
                    }),
                ),
                None => self
                    .bands
                    .intersect_reverse(a.span.clone(), b.span.clone(), w, None),
            };
            if let Some(n) = count {
                return n;
            }
        }
        // Optional single-copy wordwise experiment. Preserve the ordinal
        // implementation for enumeration and out-of-budget masks.
        if sink.is_none() && a.span != b.span && self.want_lift(a.len(), b.len()) {
            return self.lifted_count((a.p, a.o), (b.p, b.o), w);
        }
        let mut result = Matches { sink, count: 0 };
        let subjects = self.domain[0].len();
        let bypass = a.span == b.span || a.len().max(b.len()) == subjects;
        if !bypass
            && self.alignment != Alignment::Off
            && a.len().min(b.len()) != 0
            && self.try_aligned(a, b, w, &mut result)
        {
            return result.count;
        }
        match &self.quotients {
            Some(map) if !bypass => {
                map.intersect(a.span.clone(), b.span.clone(), w, |left, right, band, w| {
                    let l = Reverse::new(a.p, a.o, left);
                    let r = Reverse::new(b.p, b.o, right);
                    // Two singleton occurrences in an aligned pair agree iff
                    // both select the lower member or both select the upper.
                    if band.len() == 2 && l.len() == 1 && r.len() == 1 {
                        let first = self.contains([band.start, a.p, a.o], w);
                        let same = first == self.contains([band.start, b.p, b.o], w);
                        !same || result.accept(self, band.start + usize::from(!first), w)
                    } else {
                        self.subject_join(&l, &r, band, w, &mut result)
                    }
                })
            }
            _ => {
                self.subject_join(a, b, 0..subjects, w, &mut result);
            }
        }
        result.count
    }

    fn subject_join(
        &self,
        left: &Reverse,
        right: &Reverse,
        band: Span,
        w: &mut Work,
        out: &mut Matches,
    ) -> bool {
        let (a, b) = if left.len() > right.len() {
            (right, left)
        } else {
            (left, right)
        };
        if a.len() == 0 {
            return true;
        }
        debug_assert!(b.len() <= band.len());
        if b.len() == band.len() || a.span == b.span {
            // A nonempty terminal interval determines the unique (P,O)
            // label of each occurrence. Equal intervals imply equal sets.
            if out.sink.is_none() {
                out.count += a.len() as u64;
                return true;
            }
            return self.reverse_run(a, band, w, &mut |s, w| out.accept(self, s, w));
        }
        if a.len() <= 8 {
            for y in a.span.clone() {
                let (s, _) = self.endpoints(y, w);
                if self.contains([s, b.p, b.o], w) && !out.accept(self, s, w) {
                    return false;
                }
            }
            return true;
        }
        let mid = band.start + band.len() / 2;
        let [al, ar] = a.bisect(self, mid, w);
        let [bl, br] = b.bisect(self, mid, w);
        self.subject_join(&al, &bl, band.start..mid, w, out)
            && self.subject_join(&ar, &br, mid..band.end, w, out)
    }
}
