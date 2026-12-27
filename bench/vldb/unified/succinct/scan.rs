//! Endpoint navigation stays in ordinal space. Only emission translates
//! selected columns back into external u64 IDs.
use super::bits::Span;
use super::{reverse::Reverse, Relation};
use crate::contract::{Order, Triple, Work};

pub(super) fn want_pair_seek() -> bool {
    static PAIR: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *PAIR.get_or_init(|| std::env::var("TL_SUCCINCT_SEEK").as_deref() == Ok("pair"))
}

pub(super) enum Tail {
    Objects(Span),
    Subjects(Reverse),
    Predicates { subject: usize, object: usize },
}

type RowSink<'a> = dyn FnMut([usize; 3], &mut Work) -> bool + 'a;
type IdSink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

#[cfg(feature = "fiber")]
impl Relation {
    /// A flat Y source has exactly one object per position. A reverse
    /// terminal occurrence always identifies one edge. Other forward
    /// spans can be weighted and must use the general successor.
    pub(super) fn has_positions(&self, col: usize) -> bool {
        self.terminals.is_none() && (col == 0 || col == 2 && self.bands.flat().is_some())
    }

    /// One wavelet step identifies both the destination and the
    /// reciprocal occurrence. Only directly routed, unit edges qualify.
    pub(super) fn flat_link(&self, out: usize, pos: usize, w: &mut Work) -> (u64, usize) {
        let map = self.bands.flat().expect("flat link");
        let (ordinal, mate) = if out == 2 {
            map.route(pos, w)
        } else {
            let (_, edge) = map.back(pos, w);
            let (subject, _) = self.label(self.bands.starts().owner(edge, w), w);
            (subject, edge)
        };
        w.decoded += 1;
        (self.domain[out].get(ordinal, w), mate)
    }

    pub(super) fn link_positions(&self, tail: Tail) -> Span {
        debug_assert!(self.has_positions(2));
        match tail {
            Tail::Objects(edges) => edges,
            Tail::Subjects(rows) => rows.into_positions(),
            Tail::Predicates { .. } => unreachable!("fixed predicate"),
        }
    }

    pub(super) fn next_position(&self, cursor: &mut Tail, w: &mut Work) -> Option<usize> {
        match cursor {
            Tail::Objects(edges) => Some(
                self.bands
                    .flat()
                    .expect("flat cursor")
                    .route(edges.next()?, w)
                    .0,
            ),
            Tail::Subjects(rows) => rows.next_subject(self, w),
            Tail::Predicates { .. } => unreachable!("fixed predicate"),
        }
    }
}

impl Relation {
    /// Recover (s,p) without needing either label as a hint.
    pub(super) fn endpoints(&self, terminal: usize, w: &mut Work) -> (usize, usize) {
        let r = self.bands.owner(terminal, w);
        self.label(r, w)
    }

    pub(super) fn label(&self, r: usize, w: &mut Work) -> (usize, usize) {
        if let Some(f) = &self.forest {
            return f.label(self, r, w);
        }
        let (p, g) = self.predicates.back(r, w);
        (self.subjects.owner(g, w), p)
    }

    pub(super) fn p_rows(&self, p: usize, w: &mut Work) -> Span {
        if let Some(f) = &self.forest {
            return f.rows(p, self.bands.axis().ones(), w);
        }
        self.predicates.map(0..self.subjects.len(), p, w)
    }

    pub(super) fn p_cut(&self, p: usize, s: usize, w: &mut Work) -> usize {
        if let Some(f) = &self.forest {
            return f.cut(self, p, s, w);
        }
        self.predicates.boundary(self.subjects.cut(s, w), p, w)
    }

    fn p_band(&self, p: usize, band: Span, w: &mut Work) -> Span {
        if let Some(f) = &self.forest {
            return f.range(self, p, band, w);
        }
        self.predicates.map(self.subjects.expand(band, w), p, w)
    }

    /// Ordinary ordinals address SP rows. Program ordinals are predicate
    /// candidates whose membership is decided by two adjacent cuts.
    fn candidates(&self, s: usize, w: &mut Work) -> Span {
        if self.forest.is_some() {
            0..self.domain[1].len()
        } else {
            self.subjects.group(s, w)
        }
    }

    fn candidate(&self, s: usize, id: usize, w: &mut Work) -> Option<(usize, usize)> {
        if let Some(f) = &self.forest {
            let range = f.range(self, id, s..s + 1, w);
            return (!range.is_empty()).then_some((id, range.start));
        }
        Some(self.predicates.route(id, w))
    }

    fn o_occurrences(&self, o: usize, w: &mut Work) -> Span {
        self.bands.map(0..self.bands.axis().len(), o, w)
    }

    fn sp(&self, s: usize, p: usize, w: &mut Work) -> Option<Span> {
        let selected = self.p_band(p, s..s + 1, w);
        (!selected.is_empty()).then(|| self.bands.axis().group(selected.start, w))
    }

    /// The two adjacent weighted cuts test the candidate without an
    /// inverse walk. Only an actual greater successor needs selection.
    fn subject_successor(&self, s: usize, p: usize, o: usize, w: &mut Work) -> Option<usize> {
        let selected = self.p_band(p, s..s + 1, w);
        let start = if selected.is_empty() {
            self.bands
                .boundary(self.bands.axis().cut(selected.start, w), o, w)
        } else {
            let edges = self.bands.axis().group(selected.start, w);
            let span = self.bands.map(edges, o, w);
            if !span.is_empty() {
                return Some(s);
            }
            span.start
        };
        if s + 1 == self.domain[0].len() {
            return None;
        }
        let end = self.p_cut(p, self.domain[0].len(), w);
        let last = self.bands.boundary(self.bands.axis().cut(end, w), o, w);
        (start < last).then(|| self.endpoints(start, w).0)
    }

    fn object_successor(&self, s: usize, p: usize, o: usize, w: &mut Work) -> Option<usize> {
        let row = self.sp(s, p, w)?;
        self.bands.successor(row, o, self.domain[2].len(), w)
    }

    pub(super) fn pair_seek(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        w: &mut Work,
    ) -> Option<Triple> {
        let col = order[2];
        let mut ids = self.fixed(order, prefix, w)?;
        let start = self.domain[col].lower(lo, w);
        if start == self.domain[col].len() {
            return None;
        }
        ids[col] = start;
        let [s, p, o] = ids;
        let tail = match col {
            0 => self.subject_successor(s, p, o, w)?,
            2 => self.object_successor(s, p, o, w)?,
            _ => unreachable!(),
        };
        let mut row = [0; 3];
        row[order[0]] = prefix[0];
        row[order[1]] = prefix[1];
        row[col] = self.domain[col].get(tail, w);
        w.decoded += 1;
        Some(row)
    }

    pub(super) fn contains(&self, [s, p, o]: [usize; 3], w: &mut Work) -> bool {
        self.sp(s, p, w)
            .is_some_and(|edges| !self.bands.map(edges, o, w).is_empty())
    }

    pub(super) fn degree(&self, col: usize, id: usize, w: &mut Work) -> usize {
        match col {
            0 => self
                .candidates(id, w)
                .filter_map(|i| {
                    let (_, r) = self.candidate(id, i, w)?;
                    Some(self.bands.weight(self.bands.axis().group(r, w), w))
                })
                .sum(),
            1 => self
                .bands
                .weight(self.bands.axis().expand(self.p_rows(id, w), w), w),
            2 => self.o_occurrences(id, w).len(),
            _ => unreachable!(),
        }
    }

    pub(super) fn tail(&self, col: usize, [s, p, o]: [usize; 3], w: &mut Work) -> Option<Tail> {
        match col {
            0 => {
                let edges = self.bands.axis().expand(self.p_rows(p, w), w);
                Some(Tail::Subjects(Reverse::new(
                    p,
                    o,
                    self.bands.map(edges, o, w),
                )))
            }
            1 => Some(Tail::Predicates {
                subject: s,
                object: o,
            }),
            2 => self.sp(s, p, w).map(Tail::Objects),
            _ => unreachable!(),
        }
    }

    pub(super) fn cardinality(&self, query: Tail, w: &mut Work) -> usize {
        match query {
            Tail::Objects(r) => self.bands.weight(r, w),
            Tail::Subjects(r) => r.len(),
            Tail::Predicates { .. } => {
                let mut n = 0;
                self.enumerate(query, 0..self.domain[1].len(), w, &mut |_, _| {
                    n += 1;
                    true
                });
                n
            }
        }
    }

    /// A (s,o) query can travel from either end. Both sides are monotone
    /// in p and each matching p occurs exactly once.
    pub(super) fn predicates_between(
        &self,
        s: usize,
        o: usize,
        band: Span,
        w: &mut Work,
        emit: &mut IdSink,
    ) -> bool {
        let groups = self.candidates(s, w);
        let occurrences = self.o_occurrences(o, w);
        if groups.len() <= occurrences.len() {
            for g in groups {
                let Some((p, r)) = self.candidate(s, g, w) else {
                    continue;
                };
                if p >= band.end {
                    break;
                }
                if p < band.start {
                    continue;
                }
                let edges = self.bands.axis().group(r, w);
                if !self.bands.map(edges, o, w).is_empty() && !emit(p, w) {
                    return false;
                }
            }
        } else {
            for y in occurrences {
                let (subject, p) = self.endpoints(y, w);
                if p >= band.end {
                    break;
                }
                if subject == s && p >= band.start && !emit(p, w) {
                    return false;
                }
            }
        }
        true
    }

    fn object_row(&self, r: Span, band: Span, w: &mut Work, emit: &mut IdSink) -> bool {
        let mut band = band;
        if band.end == self.domain[2].len() {
            band.end = 1 << super::bits::width(band.end);
        }
        self.bands.row(r, band, w, emit)
    }

    pub(super) fn enumerate(&self, q: Tail, band: Span, w: &mut Work, emit: &mut IdSink) -> bool {
        match q {
            Tail::Objects(r) => self.object_row(r, band, w, emit),
            Tail::Subjects(r) => self.reverse_band(r, band, w, emit),
            Tail::Predicates { subject, object } => {
                self.predicates_between(subject, object, band, w, emit)
            }
        }
    }

    /// Produce sorted (outer_key,p) pairs for SOP and OSP. The leading ID
    /// is fixed and is never stored in the materialization.
    fn transpose(
        &self,
        leading: usize,
        id: usize,
        band: Span,
        w: &mut Work,
        emit: &mut RowSink,
    ) -> bool {
        let mut pairs = Vec::new();
        if leading == 0 {
            for g in self.candidates(id, w) {
                let Some((p, r)) = self.candidate(id, g, w) else {
                    continue;
                };
                self.object_row(
                    self.bands.axis().group(r, w),
                    band.clone(),
                    w,
                    &mut |o, _| {
                        pairs.push((o, p));
                        true
                    },
                );
            }
        } else {
            for y in self.o_occurrences(id, w) {
                let (s, p) = self.endpoints(y, w);
                if band.contains(&s) {
                    pairs.push((s, p));
                }
            }
        }
        w.buffered += pairs.len() as u64;
        w.sorted += pairs.len() as u64;
        pairs.sort_unstable();
        for (other, p) in pairs {
            if !emit(
                if leading == 0 {
                    [id, p, other]
                } else {
                    [other, p, id]
                },
                w,
            ) {
                return false;
            }
        }
        true
    }

    /// Both source orders visit contiguous PS rows within each
    /// predicate. SPO interleaves these streams in increasing S order.
    pub(super) fn source_groups(
        &self,
        order: Order,
        id: usize,
        band: Span,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, usize, usize, &mut Work) -> bool,
    ) -> bool {
        match order {
            [0, 1, 2] => {
                for g in self.candidates(id, w) {
                    let Some((p, r)) = self.candidate(id, g, w) else {
                        continue;
                    };
                    if p >= band.end {
                        break;
                    }
                    if p < band.start {
                        continue;
                    }
                    if !emit(id, p, r, w) {
                        return false;
                    }
                }
            }
            [1, 0, 2] => {
                for r in self.p_band(id, band, w) {
                    let s = if let Some(f) = &self.forest {
                        f.select(self, id, r, w)
                    } else {
                        self.label(r, w).0
                    };
                    if !emit(s, id, r, w) {
                        return false;
                    }
                }
            }
            _ => unreachable!(),
        }
        true
    }

    pub(super) fn one(
        &self,
        order: Order,
        id: usize,
        band: Span,
        w: &mut Work,
        emit: &mut RowSink,
    ) -> bool {
        match order {
            [0, 1, 2] | [1, 0, 2] => {
                return self.source_groups(order, id, band, w, &mut |s, p, r, w| {
                    self.object_row(
                        self.bands.axis().group(r, w),
                        0..self.domain[2].len(),
                        w,
                        &mut |o, w| emit([s, p, o], w),
                    )
                });
            }
            [1, 2, 0] => {
                let edges = self.bands.axis().expand(self.p_rows(id, w), w);
                return self.bands.leaves(edges, &band, w, &mut |o, occ, w| {
                    self.reverse_band(
                        Reverse::new(id, o, occ),
                        0..self.domain[0].len(),
                        w,
                        &mut |s, w| emit([s, id, o], w),
                    )
                });
            }
            [2, 1, 0] => {
                let cut = |p: usize, w: &mut Work| {
                    if p == 0 {
                        0
                    } else if p == self.domain[1].len() {
                        self.bands.axis().len()
                    } else {
                        self.bands.axis().cut(self.p_rows(p, w).start, w)
                    }
                };
                let edges = cut(band.start, w)..cut(band.end, w);
                for y in self.bands.map(edges, id, w) {
                    let (s, p) = self.endpoints(y, w);
                    if !emit([s, p, id], w) {
                        return false;
                    }
                }
            }
            [0, 2, 1] | [2, 0, 1] => return self.transpose(order[0], id, band, w, emit),
            _ => unreachable!(),
        }
        true
    }
}
