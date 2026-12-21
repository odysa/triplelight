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

    fn next_start(&self, s: usize, w: &mut Work) -> usize {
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
}
