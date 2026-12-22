//! Test ordered streams and failure recovery through the same
//! snapshot interface for weighted factors and OPTIONAL products.
use super::*;
use crate::storage::{Encoding, PrefixProfile};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

// Fail only after a positive prefix of the source factor was read. The
// caller must drop staging buffers, report the interruption, and allow
// the same worker to execute another query with the original budget.
#[derive(Clone, Copy, PartialEq)]
pub(super) enum Access {
    RejectSeed,
    WideBounds,
    BadSeek,
    Duplicate,
    WrongCount,
    PartialRefusal,
    FailingSeek,
    FailingCount,
    FailingTail,
    NestedFailure,
    Unbound,
    Refused,
    Ordered,
}

pub(super) struct Reader<'a> {
    access: Access,
    graph: &'a MemSnap,
    calls: AtomicUsize,
    cancel: Option<&'a crate::Interrupt>,
}

impl<'a> Reader<'a> {
    pub(super) fn new(
        graph: &'a MemSnap,
        access: Access,
        cancel: Option<&'a crate::Interrupt>,
    ) -> Self {
        Self {
            graph,
            access,
            cancel,
            calls: AtomicUsize::new(0),
        }
    }

    pub(super) fn calls(&self) -> usize {
        self.calls.load(Relaxed)
    }
}

impl Dictionary for Reader<'_> {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        self.graph.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        self.graph.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        self.graph.with_term(id, f)
    }
}

impl Snapshot for Reader<'_> {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.graph.scan(perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        if self.access == Access::FailingCount && self.calls.fetch_add(1, Relaxed) == 3 {
            if let Some(i) = self.cancel {
                i.cancel();
            } else {
                return Err(StorageError::other("injected count failure"));
            }
        }
        if self.access == Access::RejectSeed && prefix.len() == 1 {
            return Err(StorageError::other("unexpected root seed count"));
        }
        if self.access == Access::NestedFailure && self.calls() > 0 {
            return Err(StorageError::other("injected callback failure"));
        }
        self.graph.count(perm, prefix)
    }
    fn prefix_profile(&self, perm: Perm, prefix: &[TermId]) -> Option<PrefixProfile> {
        let n = self.graph.range(perm, prefix).len() as u64;
        let bounds = if self.access == Access::WideBounds {
            (0, u64::MAX)
        } else {
            (n, n)
        };
        Some(PrefixProfile::new(
            Encoding::Packed,
            bounds,
            1,
            n,
            n * 2,
            0,
            false,
            false,
        ))
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        if self.access == Access::BadSeek {
            return Ok(Some(crate::UNBOUND));
        }
        if self.access == Access::FailingSeek && self.calls.fetch_add(1, Relaxed) == 3 {
            if let Some(i) = self.cancel {
                i.cancel();
            } else {
                return Err(StorageError::other("injected prefix failure"));
            }
        }
        self.graph.seek(perm, prefix, target)
    }

    fn intersect_tails(
        &self,
        lists: &[(Perm, [TermId; 2])],
        check: &dyn Fn(),
        mut emit: Option<&mut dyn FnMut(TermId)>,
    ) -> Result<Option<u64>, StorageError> {
        if matches!(self.access, Access::FailingSeek | Access::BadSeek) {
            return Ok(None);
        }
        self.calls.fetch_add(1, Relaxed);
        if self.access == Access::Refused {
            return Ok(None);
        }
        let [(perm, prefix), rest @ ..] = lists else {
            return Ok(None);
        };
        let mut delivered = 0;
        for row in self.graph.range(*perm, prefix) {
            check();
            let id = row[2];
            if rest
                .iter()
                .all(|(p, h)| self.graph.range(*p, h).iter().any(|r| r[2] == id))
            {
                if let Some(f) = &mut emit {
                    f(if self.access == Access::Unbound {
                        UNBOUND
                    } else {
                        id
                    });
                    if self.access == Access::Duplicate {
                        f(id);
                    }
                }
                if self.access == Access::PartialRefusal {
                    return Ok(None);
                }
                delivered += 1;
                if self.access == Access::FailingTail {
                    if let Some(i) = self.cancel {
                        i.cancel();
                        check();
                    }
                    return Err(StorageError::other("injected prefix failure"));
                }
            }
        }
        Ok(Some(
            delivered + u64::from(self.access == Access::WrongCount),
        ))
    }
}
