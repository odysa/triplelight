//! The transpose of the head graph on demand. A predecessor is any
//! head that owns (p,x) for a subject x of the expanded head.
use super::super::{funded::Reader, steps::Stream, Budget, Exploration, Failure};
use super::Relation;
use crate::contract::Work;

use std::ops::Range;

pub(super) struct Graph<'a> {
    db: &'a Relation,
    terms: Range<usize>,
}
impl<'a> Graph<'a> {
    pub fn new(db: &'a Relation, terms: Range<usize>) -> Self {
        Self { db, terms }
    }
    pub fn len(&self) -> usize {
        self.db.heads()
    }
    pub fn resumable(&self) -> bool {
        self.db.interruptible()
    }
    pub fn reader(&self, backward: bool, budget: &mut Budget) -> Result<Reader<'a>, Failure> {
        Reader::new(self.db, self.terms.clone(), backward, budget)
    }
    pub fn step(
        &self,
        st: &mut Stream,
        head: usize,
        backward: bool,
        seen: &mut Exploration,
        w: &mut Work,
    ) -> Option<(usize, u64)> {
        if backward {
            self.db.reverse_step(st, head, &self.terms, seen, w)
        } else {
            self.db.forward_step(st, head, &self.terms, seen, w)
        }
    }
    pub fn expand(
        &self,
        head: usize,
        backward: bool,
        emit: &mut dyn FnMut(usize, u64) -> bool,
        observed: &mut Exploration,
        work: &mut Work,
    ) {
        if backward {
            self.db
                .head_predecessors(head, &self.terms, emit, observed, work);
        } else {
            self.db
                .head_links(head, &self.terms, true, emit, observed, work);
        }
    }
}
