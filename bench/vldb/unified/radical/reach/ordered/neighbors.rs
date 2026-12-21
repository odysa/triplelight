//! Implicit head transitions. All outgoing bridges inside a slab with
//! constant subject coverage lead to the same exact set of successors.
use super::super::{partition, run, Relation};
use crate::contract::Work;
use std::ops::Range;

#[derive(Debug, Default)]
pub struct Exploration {
    /// Terminals inspected as possible bridges, including absent subjects.
    pub probes: u64,
    /// Number of transitions offered, prior to the visited filter.
    pub transitions: u64,
    /// Nontrivial constant-support jumps over consecutive subject ranks.
    pub jumps: u64,
}

impl Relation {
    pub(super) fn predicate_terms(&self, p: u64, w: &mut Work) -> Range<usize> {
        let start = partition(0..self.p.len(), |i| self.p.get(i, w) < p);
        let end = partition(start..self.p.len(), |i| self.p.get(i, w) == p);
        start..end
    }

    pub(super) fn source_signature(
        &self,
        terms: &Range<usize>,
        s: u64,
        emit: &mut dyn FnMut(usize) -> bool,
        w: &mut Work,
    ) {
        if terms.is_empty() {
            return;
        }
        if let Some(i) = self.subject(s, w) {
            self.subject_heads(i, w, |h, _, w| {
                self.first_local(h, terms.clone(), w).is_none() || emit(h)
            });
        }
    }
    pub(super) fn object_signature(
        &self,
        p: u64,
        o: u64,
        emit: &mut dyn FnMut(usize) -> bool,
        w: &mut Work,
    ) {
        if let Some(t) = self.terminal([p, o], w) {
            self.receivers.covering(t, w, |g, _, w| {
                run(&self.by_label, g, w).all(|i| emit(self.mapping.owner(i, &self.by_subject, w)))
            });
        }
    }

    /// Keep order exactly as in direct head enumeration. Absence of
    /// the subject role yields an empty successor list.
    pub(super) fn successors(
        &self,
        t: usize,
        mut emit: impl FnMut(usize) -> bool,
        w: &mut Work,
    ) -> u64 {
        let x = self.o.get(t, w);
        if let Some(rank) = self.subject(x, w) {
            self.subject_heads(rank, w, |h, _, _| emit(h));
        }
        x
    }

    pub(super) fn next_start(&self, s: usize, w: &mut Work) -> usize {
        let k = partition(0..self.heads(), |h| self.ranges.span(h, w).start <= s);
        if k == self.heads() {
            self.subjects.len()
        } else {
            self.ranges.span(k, w).start
        }
    }

    pub(super) fn head_links(
        &self,
        h: usize,
        terms: &Range<usize>,
        compress: bool,
        emit: &mut dyn FnMut(usize, u64) -> bool,
        observed: &mut Exploration,
        w: &mut Work,
    ) {
        let mut window = terms.clone();
        while let Some(t) = self.first_local(h, window.clone(), w) {
            observed.probes += 1;
            let x = self.o.get(t, w);
            let rank = self.rank(x, w);
            if rank == self.subjects.len() {
                if compress {
                    break;
                }
                window.start = t + 1;
                if window.is_empty() {
                    break;
                }
                continue;
            }
            let mut upper = rank;
            if self.subjects.at(rank, w) == x {
                let contiguous = compress && self.stride().is_none();
                upper = if contiguous {
                    self.subjects.len()
                } else {
                    rank + 1
                };
                let complete = self.subject_heads(rank, w, |next, _, w| {
                    if upper > rank + 1 {
                        upper = upper.min(self.series(next, w).end);
                    }
                    observed.transitions += 1;
                    emit(next, x)
                });
                if !complete {
                    break;
                }
                if upper > rank + 1 {
                    upper = upper.min(self.next_start(rank, w));
                    observed.jumps += u64::from(upper > rank + 1);
                }
            }
            if !compress {
                window.start = t + 1;
            } else if upper == self.subjects.len() {
                break;
            } else {
                // Every object smaller than this ID has either no
                // subject role or the same successors as the first hit.
                let floor = self.subjects.at(upper, w);
                window.start = partition(t + 1..window.end, |k| self.o.get(k, w) < floor);
            }
            if window.is_empty() {
                break;
            }
        }
    }

    /// Iterate physical bridge IDs common to this owner series and
    /// the requested predicate. A matched receiver group supplies all
    /// of its incoming heads at its first hit. Only a later opening can
    /// produce new predecessors. Span ends never add them.
    pub(super) fn head_predecessors(
        &self,
        head: usize,
        terms: &Range<usize>,
        emit: &mut dyn FnMut(usize, u64) -> bool,
        observed: &mut Exploration,
        work: &mut Work,
    ) {
        let mut prior = None;
        let owners = self.series(head, work);
        let length = owners.len();
        let rank = |i| owners.start + i * owners.step;
        let (mut i, mut t) = (0, terms.start);
        while i < length && t < terms.end {
            let s = self.subjects.at(rank(i), work);
            let o = self.o.get(t, work);
            observed.probes += 1;
            if s < o {
                let next = partition(i + 1..length, |j| self.subjects.at(rank(j), work) < o);
                observed.jumps += u64::from(next > i + 1);
                i = next;
            } else if s > o {
                let next = partition(t + 1..terms.end, |j| self.o.get(j, work) < s);
                observed.jumps += u64::from(next > t + 1);
                t = next;
            } else {
                // Several disjoint owner groups can include the terminal.
                // Its fixed ordering is the receiver reader's traversal.
                let done = self.receivers.covering(t, work, |group, _, work| {
                    if !self.receivers.implicit()
                        && prior.is_some_and(|r| self.receivers.span(group, work).start <= r)
                    {
                        return true;
                    }
                    run(&self.by_label, group, work).all(|j| {
                        observed.transitions += 1;
                        emit(self.mapping.owner(j, &self.by_subject, work), s)
                    })
                });
                if !done {
                    return;
                }
                prior = Some(t);
                i += 1;
                if !self.receivers.implicit() && i < length {
                    let q = partition(0..self.by_label.len() - 1, |g| {
                        self.receivers.span(g, work).start <= t
                    });
                    let next = if q + 1 == self.by_label.len() {
                        terms.end
                    } else {
                        self.receivers.span(q, work).start.min(terms.end)
                    };
                    observed.jumps += u64::from(next > t + 1);
                    t = next;
                } else {
                    t += 1;
                }
            }
        }
    }
}
