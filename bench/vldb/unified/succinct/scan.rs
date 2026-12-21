//! Endpoint navigation stays in ordinal space. Only emission translates
//! selected columns back into external u64 IDs.
use super::bits::Span;
use super::Relation;
use crate::contract::{Order, Work};

pub(super) enum Tail {
    Objects(Span),
    Subjects(Span),
    Predicates { subject: usize, object: usize },
}

type RowSink<'a> = dyn FnMut([usize; 3], &mut Work) -> bool + 'a;
type IdSink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

impl Relation {
    /// Recover (s,p) without needing either label as a hint.
    fn endpoints(&self, terminal: usize, w: &mut Work) -> (usize, usize) {
        let (_, e) = self.objects.back(terminal, w);
        let r = self.edges.owner(e, w);
        self.label(r, w)
    }

    fn label(&self, r: usize, w: &mut Work) -> (usize, usize) {
        let (p, g) = self.predicates.back(r, w);
        (self.subjects.owner(g, w), p)
    }

    fn p_rows(&self, p: usize, w: &mut Work) -> Span {
        self.predicates.map(0..self.subjects.len(), p, w)
    }

    fn o_occurrences(&self, o: usize, w: &mut Work) -> Span {
        self.objects.map(0..self.edges.len(), o, w)
    }

    fn sp(&self, s: usize, p: usize, w: &mut Work) -> Option<Span> {
        let groups = self.subjects.group(s, w);
        let selected = self.predicates.map(groups, p, w);
        (!selected.is_empty()).then(|| self.edges.group(selected.start, w))
    }

    pub(super) fn contains(&self, [s, p, o]: [usize; 3], w: &mut Work) -> bool {
        self.sp(s, p, w)
            .is_some_and(|edges| !self.objects.map(edges, o, w).is_empty())
    }

    pub(super) fn degree(&self, col: usize, id: usize, w: &mut Work) -> usize {
        match col {
            0 => self
                .subjects
                .group(id, w)
                .map(|i| {
                    let (_, r) = self.predicates.route(i, w);
                    self.edges.group(r, w).len()
                })
                .sum(),
            1 => self.edges.expand(self.p_rows(id, w), w).len(),
            2 => self.o_occurrences(id, w).len(),
            _ => unreachable!(),
        }
    }

    pub(super) fn tail(&self, col: usize, [s, p, o]: [usize; 3], w: &mut Work) -> Option<Tail> {
        match col {
            0 => {
                let edges = self.edges.expand(self.p_rows(p, w), w);
                Some(Tail::Subjects(self.objects.map(edges, o, w)))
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
            Tail::Objects(r) | Tail::Subjects(r) => r.len(),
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
    fn predicates_between(
        &self,
        s: usize,
        o: usize,
        band: Span,
        w: &mut Work,
        emit: &mut IdSink,
    ) -> bool {
        let groups = self.subjects.group(s, w);
        let occurrences = self.o_occurrences(o, w);
        if groups.len() <= occurrences.len() {
            for g in groups {
                let (p, r) = self.predicates.route(g, w);
                if p >= band.end {
                    break;
                }
                if p < band.start {
                    continue;
                }
                let edges = self.edges.group(r, w);
                if !self.objects.map(edges, o, w).is_empty() && !emit(p, w) {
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
        // Every physical row is strictly increasing. A wavelet range count
        // is therefore also the exact source position of lower_bound.
        let start = r.start + self.objects.less(r.clone(), band.start, w);
        let end = if band.end == self.domain[2].len() {
            r.end
        } else {
            r.start + self.objects.less(r.clone(), band.end, w)
        };
        for e in start..end {
            if !emit(self.objects.route(e, w).0, w) {
                return false;
            }
        }
        true
    }

    pub(super) fn enumerate(&self, q: Tail, band: Span, w: &mut Work, emit: &mut IdSink) -> bool {
        match q {
            Tail::Objects(r) => self.object_row(r, band, w, emit),
            Tail::Subjects(r) => {
                // Terminal occurrences of O within one P have stable S order.
                for y in r {
                    let (s, _) = self.endpoints(y, w);
                    if s >= band.end {
                        break;
                    }
                    if s >= band.start && !emit(s, w) {
                        return false;
                    }
                }
                true
            }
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
            for g in self.subjects.group(id, w) {
                let (p, r) = self.predicates.route(g, w);
                self.object_row(self.edges.group(r, w), band.clone(), w, &mut |o, _| {
                    pairs.push((o, p));
                    true
                });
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

    pub(super) fn one(
        &self,
        order: Order,
        id: usize,
        band: Span,
        w: &mut Work,
        emit: &mut RowSink,
    ) -> bool {
        match order {
            [0, 1, 2] => {
                for g in self.subjects.group(id, w) {
                    let (p, r) = self.predicates.route(g, w);
                    if p >= band.end {
                        break;
                    }
                    if p < band.start {
                        continue;
                    }
                    for e in self.edges.group(r, w) {
                        if !emit([id, p, self.objects.route(e, w).0], w) {
                            return false;
                        }
                    }
                }
            }
            [1, 0, 2] => {
                let groups = self.subjects.expand(band, w);
                for r in self.predicates.map(groups, id, w) {
                    let (s, _) = self.label(r, w);
                    for e in self.edges.group(r, w) {
                        if !emit([s, id, self.objects.route(e, w).0], w) {
                            return false;
                        }
                    }
                }
            }
            [1, 2, 0] => {
                let edges = self.edges.expand(self.p_rows(id, w), w);
                return self.objects.leaves(edges, &band, w, &mut |o, occ, w| {
                    for y in occ {
                        let (s, _) = self.endpoints(y, w);
                        if !emit([s, id, o], w) {
                            return false;
                        }
                    }
                    true
                });
            }
            [2, 1, 0] => {
                let cut = |p: usize, w: &mut Work| {
                    if p == 0 {
                        0
                    } else if p == self.domain[1].len() {
                        self.edges.len()
                    } else {
                        self.edges.cut(self.p_rows(p, w).start, w)
                    }
                };
                let edges = cut(band.start, w)..cut(band.end, w);
                for y in self.objects.map(edges, id, w) {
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
