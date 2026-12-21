//! Two ordered binary joins carry only a single template between them.
//! Wide batches can decline before a selection, or switch to a cursor
//! after a prefix has committed. Never retry a path verdict.
use super::{Bgp, Consumer, Selection, Slot, Snapshot, TermId, Trace};
use crate::{
    UNBOUND,
    bgp::{
        CHECK_ROWS, Perm,
        selection::{Selected, bound_enabled},
    },
    storage::StorageError,
    storage_failure,
};
use std::time::Instant;

/// Start at the first unvisited PSO triple, even inside a subject.
/// A graph is a set, so strict ID successors enumerate every witness
/// exactly once. Both IDs may be the maximum representable value.
fn resume(
    snap: &(impl Snapshot + ?Sized),
    predicate: TermId,
    [mut subject, mut next]: [TermId; 2],
    check: impl Fn(),
    mut visit: impl FnMut(TermId, TermId),
) -> Result<(), StorageError> {
    let mut subjects = snap.probe(Perm::Pso);
    let mut objects = snap.probe(Perm::Pso);
    loop {
        check();
        let mut first = true;
        while let Some(object) = objects.seek(&[predicate, subject], next)? {
            if object < next || object == UNBOUND || (first && next != UNBOUND && object != next) {
                return Err(StorageError::other("invalid PSO continuation"));
            }
            first = false;
            visit(subject, object);
            let Some(after) = object.0.checked_add(1) else {
                break;
            };
            next = TermId(after);
        }
        if first {
            return Err(StorageError::other("missing PSO continuation"));
        }
        let Some(after) = subject.0.checked_add(1) else {
            break;
        };
        let Some(value) = subjects.seek(&[predicate], TermId(after))? else {
            break;
        };
        if value <= subject {
            return Err(StorageError::other("invalid PSO subject order"));
        }
        subject = value;
        next = UNBOUND;
    }
    Ok(())
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Stream two fixed-predicate edges with a single binding. Keep the
    /// original mapping and predicate untouched until all shape
    /// checks and the template charge succeed. Once the scan starts, an
    /// error discards the whole result, even after successful emissions.
    pub(in crate::bgp) fn select_pair(
        &self,
        pats: &[[Slot; 3]],
        order: [usize; 2],
        row: &mut Vec<TermId>,
        post: &Consumer<'_>,
        selection: &mut Option<Selection<'_>>,
        trace: Option<&mut Trace>,
    ) -> Option<Vec<TermId>> {
        if pats.len() != 2
            || self.w < 3
            || !bound_enabled()
            || self.ranges.is_some()
            || post.filter.is_some()
            || post.distinct.is_some()
            || row.len() != self.w
            || row.iter().any(|&v| v != crate::UNBOUND)
        {
            return None;
        }
        let key = selection.as_ref()?.0;
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = pats[order[0]] else {
            return None;
        };
        if s == o || key == s || key == o {
            return None;
        }
        let [Slot::Var(x), Slot::Const(Some(q)), Slot::Var(y)] = pats[order[1]] else {
            return None;
        };
        let (join, perm) = if key == y {
            (x, Perm::Pso)
        } else if key == x {
            (y, Perm::Pos)
        } else {
            return None;
        };
        if join != s && join != o {
            return None;
        }

        let start = trace.is_some().then(Instant::now);
        let template = row.capacity() as u64 * size_of::<TermId>() as u64;
        self.check();
        // The unfused producer holds this many live bytes during testing.
        // Use an exact count for budgeted queries only. The first returned
        // batch says nothing about the capacity of any subsequent batch.
        let expected = self.budget.map(|_| self.count(Perm::Pso, &[p]));
        let allowance = expected.map(|n| {
            n.saturating_mul(std::mem::size_of_val(row.as_slice()) as u64)
                .saturating_sub(template)
        });
        if allowance == Some(0) {
            return None;
        }

        let mut inner = self.snap.probe(perm);
        let mut prefixes = 0usize;
        let mut tests = 0usize;
        let mut visit = |writer: &mut Selected<'_, '_>, a: TermId, b: TermId| {
            if prefixes.is_multiple_of(CHECK_ROWS) {
                self.check()
            }
            prefixes = prefixes.saturating_add(1);
            row[s] = a;
            row[o] = b;
            inner
                .visit(&[q, row[join]], &mut |value| {
                    if tests.is_multiple_of(CHECK_ROWS) {
                        self.check()
                    }
                    tests = tests.saturating_add(1);
                    writer.emit(row, value, None);
                })
                .unwrap_or_else(|e| storage_failure(e));
        };
        let mut writer = None;
        let mut largest = 0u64;
        let mut pending = None;
        // The first step has only the predicate bound. Retain PSO order
        // and charge each returned batch, including unused column slots.
        for batch in self.snap.scan(Perm::Pso, &[p]) {
            self.check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            if batch.is_empty() {
                continue;
            }
            let bytes = batch.cols.iter().fold(0u64, |n, col| {
                n.saturating_add(col.capacity() as u64 * size_of::<TermId>() as u64)
            });
            let oversized = allowance.is_some_and(|limit| bytes >= limit);
            if writer.is_none() {
                if oversized {
                    return None;
                }
                writer = Some(Selected::open(selection, self.budget, template).ok()?);
            }
            let hold = self
                .budget
                .filter(|_| !oversized)
                .map(|b| b.try_charge(bytes));
            if oversized || matches!(hold, Some(Err(_))) {
                pending = Some([batch.cols[1][0], batch.cols[2][0]]);
                break;
            }
            largest = largest.max(bytes);
            for i in 0..batch.len() {
                visit(writer.as_mut().unwrap(), batch.cols[1][i], batch.cols[2][i]);
            }
        }
        let mut writer = writer?;
        // The suspended scan and its uncharged batch are gone. Resume
        // inclusively at the recorded key, without re-reading a prefix.
        let mut resumed = 0usize;
        if let Some(start) = pending {
            resume(
                self.snap,
                p,
                start,
                || self.check(),
                |a, b| {
                    resumed = resumed.saturating_add(1);
                    visit(&mut writer, a, b);
                },
            )
            .unwrap_or_else(|e| storage_failure(e));
        }
        self.check();
        if expected.is_some_and(|count| count != prefixes as u64) {
            storage_failure(StorageError::other("unexpected PSO prefix count"));
        }
        let out = writer.finish();
        if let (Some(tr), Some(start)) = (trace, start) {
            tr.note("path_selection", "pair");
            tr.note("selection_prefixes", prefixes);
            tr.note("selection_tests", tests);
            tr.note("selection_template_bytes", template);
            tr.note("selection_batch_bytes", largest);
            tr.note("selection_resumed", resumed);
            // A fused step has one duration and two original pattern
            // indices. A joint estimate is unavailable.
            tr.planned(&order, None);
            let count = out.len() / self.w;
            tr.step(None, "path-pair", 1, count, count, start);
        }
        Some(out)
    }
}
