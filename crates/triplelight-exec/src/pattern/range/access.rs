//! POS owns the choice between probing individual objects, filtering one
//! scan, and reading a certified union of intervals. Only a completed
//! interval scan can certify a pushed conjunct for its consumer.
use super::{Perm, Snapshot, TermId, inline::InlineRange, storage_failure};
use crate::expr::Coverage;
use crate::model::TripleBatch;

pub(crate) struct ObjRange {
    access: Access,
    rows: u64,
}

enum Access {
    Objects(Vec<TermId>),
    Inline(InlineRange),
}

impl ObjRange {
    pub(crate) fn objects(objects: Vec<TermId>, rows: u64) -> Self {
        Self {
            access: Access::Objects(objects),
            rows,
        }
    }

    pub(super) fn inline(range: InlineRange, upper: u64) -> Self {
        Self {
            access: Access::Inline(range),
            rows: upper,
        }
    }

    /// The planning estimate is only an upper bound for inline ranges.
    pub(crate) fn rows(&self) -> u64 {
        self.rows
    }

    pub(crate) fn exact_rows(&self) -> Option<u64> {
        (self.rows == 0 || matches!(self.access, Access::Objects(_))).then_some(self.rows)
    }

    pub(crate) fn collect_pos<S: Snapshot + ?Sized>(
        &self,
        snap: &S,
        p: TermId,
        diagonal: bool,
        probe_rows: u64,
        budgeted: bool,
        mut check: impl FnMut(usize),
    ) -> (Vec<[TermId; 3]>, Option<&[Coverage]>) {
        let capacity = if !budgeted && matches!(self.access, Access::Objects(_)) {
            self.rows.min(1 << 24) as usize
        } else {
            0
        };
        let mut matches = Vec::with_capacity(capacity);
        let mut keep = |b: TripleBatch, subset: Option<&[TermId]>| {
            matches.extend(
                (0..b.len())
                    .filter(|&i| {
                        (!diagonal || b.cols[1][i] == b.cols[2][i])
                            && subset.is_none_or(|ids| ids.binary_search(&b.cols[1][i]).is_ok())
                    })
                    .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]),
            );
            check(matches.len());
        };
        match &self.access {
            Access::Inline(range) => {
                range.scan(snap, p, |batch| keep(batch, None));
                (matches, Some(range.coverage()))
            }
            Access::Objects(objects) => {
                let total = snap
                    .count(Perm::Pos, &[p])
                    .unwrap_or_else(|e| storage_failure(e));
                if objects.len() as u64 * probe_rows > total {
                    for b in snap.scan(Perm::Pos, &[p]) {
                        keep(b.unwrap_or_else(|e| storage_failure(e)), Some(objects));
                    }
                } else {
                    for &obj in objects {
                        for b in snap.scan(Perm::Pos, &[p, obj]) {
                            keep(b.unwrap_or_else(|e| storage_failure(e)), None);
                        }
                    }
                }
                (matches, None)
            }
        }
    }
}
