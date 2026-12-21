//! Adapt an infallible ordered relation to bounded, pull-based TripleBatch
//! scans. Each page resumes at at most three disjoint successor intervals.
mod window;
use crate::meter::{Action, Call, Meter};
use production::contract::{Index, Order, Triple, Work};
use std::io;
use triplelight::model::{Perm, TermId, TripleBatch};
pub use window::Windows;

const PAGE: usize = 4096;

/// Object-safe subset of the logical contract. The dictionary has no role
/// here. Every read is against exactly one attached experimental relation.
pub(crate) trait Relation: Send + Sync {
    fn range(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    );
    fn cardinality(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64;
    fn first(&self, order: Order, prefix: &[u64], lo: u64, work: &mut Work) -> Option<Triple>;
}
impl<T: Index + Send + Sync> Relation for T {
    fn range(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.visit(order, prefix, lo, None, work, emit);
    }
    fn cardinality(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64 {
        self.count(order, prefix, work)
    }
    fn first(&self, order: Order, prefix: &[u64], lo: u64, work: &mut Work) -> Option<Triple> {
        self.seek(order, prefix, lo, work)
    }
}

#[derive(Clone, Copy)]
struct Range {
    key: Triple,
    n: usize,
    lo: u64,
}
impl Range {
    fn new(keys: &[TermId], from: TermId) -> io::Result<Self> {
        if keys.len() > 3 {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        let mut key = [0; 3];
        for (k, id) in key.iter_mut().zip(keys) {
            *k = id.0;
        }
        Ok(Self {
            key,
            n: keys.len(),
            lo: if keys.len() == 3 { 0 } else { from.0 },
        })
    }

    fn prefix(&self) -> &[u64] {
        &self.key[..self.n]
    }

    fn accepts(&self, key: &Triple) -> bool {
        key.starts_with(self.prefix()) && (self.n == 3 || key[self.n] >= self.lo)
    }
}

#[derive(Clone, Copy)]
pub(crate) struct Read<'a> {
    pub(crate) source: &'a dyn Relation,
    pub(crate) meter: Option<&'a Meter>,
    pub(crate) rows: u64,
    pub(crate) order: Perm,
}

impl<'a> Read<'a> {
    fn invalid(&self) -> io::Error {
        if let Some(meter) = self.meter {
            meter.malformed();
        }
        io::Error::new(
            io::ErrorKind::InvalidData,
            "relation broke its ordered ID contract",
        )
    }

    pub(crate) fn count(&self, prefix: &[TermId]) -> io::Result<u64> {
        let span = Range::new(prefix, TermId(0))?;
        let mut call = Call::new(self.meter, Action::Count);
        let n = self
            .source
            .cardinality(self.order.order(), span.prefix(), &mut call.work);
        if n > self.rows || span.n == 3 && n > 1 {
            return Err(self.invalid());
        }
        Ok(n)
    }

    pub(crate) fn seek(&self, prefix: &[TermId], from: TermId) -> io::Result<Option<TermId>> {
        let span = Range::new(prefix, from)?;
        if span.n == 3 {
            return Ok(None);
        }
        let order = self.order.order();
        let mut call = Call::new(self.meter, Action::Seek);
        let Some(spo) = self
            .source
            .first(order, span.prefix(), span.lo, &mut call.work)
        else {
            return Ok(None);
        };
        let key = order.map(|i| spo[i]);
        if !span.accepts(&key) {
            return Err(self.invalid());
        }
        Ok(Some(TermId(key[span.n])))
    }

    fn visit(
        &self,
        span: Range,
        kind: Action,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<()> {
        let order = self.order.order();
        let mut call = Call::new(self.meter, kind);
        let mut previous = None;
        let mut invalid = false;
        let mut stopped = false;
        self.source
            .range(order, span.prefix(), span.lo, &mut call.work, &mut |spo| {
                let key = order.map(|i| spo[i]);
                if stopped || !span.accepts(&key) || previous.is_some_and(|k| k >= key) {
                    invalid = true;
                    return false;
                }
                previous = Some(key);
                call.streamed += 1;
                stopped = !emit(key);
                !stopped
            });
        if invalid {
            return Err(self.invalid());
        }
        Ok(())
    }

    pub(crate) fn tail(
        &self,
        prefix: &[TermId; 2],
        emit: &mut dyn FnMut(TermId),
    ) -> io::Result<()> {
        self.visit(Range::new(prefix, TermId(0))?, Action::Visit, &mut |key| {
            emit(TermId(key[2]));
            true
        })
    }

    pub(crate) fn scan(
        &self,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        match Range::new(prefix, from) {
            Ok(span) => Box::new(Pages {
                read: *self,
                fixed: prefix.len(),
                pending: [span; 3],
                len: 1,
                resumed: false,
            }),
            Err(err) => Box::new(std::iter::once(Err(err))),
        }
    }
}

struct Pages<'a> {
    read: Read<'a>,
    fixed: usize,
    pending: [Range; 3],
    len: usize,
    resumed: bool,
}

impl Pages<'_> {
    fn resume_after(&mut self, key: Triple) {
        // Partition the strict suffix by its first coordinate differing
        // from the previous key. The deepest change sorts first. Any
        // original lower bound still holds since that key already met it.
        self.len = 0;
        self.resumed = true;
        for n in self.fixed..3 {
            if let Some(lo) = key[n].checked_add(1) {
                self.pending[self.len] = Range { key, n, lo };
                self.len += 1;
            }
        }
    }

    fn fill(&mut self, batch: &mut TripleBatch) -> io::Result<()> {
        while self.len != 0 {
            self.len -= 1;
            let range = self.pending[self.len];
            let kind = if self.resumed {
                Action::Resume
            } else {
                Action::Visit
            };
            let mut boundary = None;
            self.read.visit(range, kind, &mut |key| {
                for (column, value) in batch.cols.iter_mut().zip(key) {
                    column.push(TermId(value));
                }
                if batch.len() == PAGE {
                    boundary = Some(key);
                    false
                } else {
                    true
                }
            })?;
            if let Some(key) = boundary {
                self.resume_after(key);
                break;
            }
        }
        Ok(())
    }
}

impl Iterator for Pages<'_> {
    type Item = io::Result<TripleBatch>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.len == 0 {
            return None;
        }
        let mut batch = TripleBatch::default();
        if let Err(err) = self.fill(&mut batch) {
            self.len = 0;
            return Some(Err(err));
        }
        if batch.is_empty() {
            return None;
        }
        if let Some(meter) = self.read.meter {
            let slots: usize = batch.cols.iter().map(Vec::capacity).sum();
            meter.page(batch.len(), slots * size_of::<TermId>());
        }
        Some(Ok(batch))
    }
}

#[cfg(test)]
mod tests;
