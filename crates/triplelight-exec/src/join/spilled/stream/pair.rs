//! Orchestrate a partition pair. All index and read allocations belong
//! to a single pass and are dropped before any rollback or replacement.
use super::{Candidate, Index, Ordered, reader, retained};
use crate::limits::spill::{Replay, Spill, packed::Plan, scan_rows};
use crate::{MemoryBudget, storage_failure};

struct Pair<'a> {
    budget: &'a MemoryBudget,
    width: usize,
    key: &'a [usize],
    part: usize,
    build: &'a Spill,
    probe: &'a Spill,
    packed: Option<Plan<'a>>,
    count: u64,
    flipped: bool,
    protect: bool,
}

pub(super) fn probe(
    budget: &MemoryBudget,
    width: usize,
    key: &[usize],
    left: &Spill,
    right: &Spill,
    part: usize,
    protect: bool,
    output: &mut Ordered<'_>,
    check: &impl Fn(),
) {
    let flipped = left.rows(part) < right.rows(part);
    let (build, probe) = if flipped {
        (left, right)
    } else {
        (right, left)
    };
    let count = build.rows(part);
    if count == 0 {
        return;
    }
    let packed = if budget.try_packed_index() {
        let plan = Plan::measure(build, probe, part).unwrap_or_else(|e| storage_failure(e));
        budget.index_decision(plan.is_some());
        plan
    } else {
        None
    };
    Pair {
        budget,
        width,
        key,
        part,
        build,
        probe,
        packed,
        count,
        flipped,
        protect,
    }
    .append(output, check)
}

impl Pair<'_> {
    fn append(&self, output: &mut Ordered<'_>, check: &impl Fn()) {
        let current = (
            self.count,
            self.probe.rows(self.part),
            self.packed.as_ref().map(Plan::bytes),
        );
        let remaining = (self.part + 1..self.build.files()).map(|part| {
            // Equal counts always select the original right side.
            let (left, right) = if self.flipped {
                (self.build, self.probe)
            } else {
                (self.probe, self.build)
            };
            let a = left.extent(part);
            let b = right.extent(part);
            if a.0 < b.0 { a } else { b }
        });
        let mut pinned = None;
        if let Some((mark, keep, weight, price)) =
            output.begin_pair(self.width, current, remaining, check)
        {
            let free = self.budget.available();
            let mut covered = 0;
            pinned = Replay::pin(
                self.budget,
                self.build,
                self.probe,
                self.part,
                weight,
                price,
                keep - mark,
            )
            .unwrap_or_else(|e| storage_failure(e));
            if let Some(files) = &mut pinned {
                check();
                files.validate().unwrap_or_else(|e| storage_failure(e));
                let complete = self.execute::<true>(Some(files), output, check);
                files.validate().unwrap_or_else(|e| storage_failure(e));
                if complete {
                    check();
                    return;
                }
                covered = keep - mark;
                let rows = output.rollback(keep, check);
                files.restart(rows).unwrap_or_else(|e| storage_failure(e));
                // No transient payload or scratch from the first pass
                // survives here. Cancellation precedes any new charge.
                check();
                files.validate().unwrap_or_else(|e| storage_failure(e));
                // The checkpoint was priced with the original free
                // bytes. Return to a full restart if that quota moved.
                if self.budget.spill_growth().checkpoint().is_some()
                    && self.budget.available() != free
                {
                    files.invalidate(output.rollback(mark, check));
                    covered = 0;
                }
            }
            output.replace(self.width, current, covered, check);
            if let Some(files) = &pinned {
                check();
                files.validate().unwrap_or_else(|e| storage_failure(e));
                if self.budget.try_packed_index() {
                    self.budget.index_decision(self.packed.is_some());
                }
            }
        }
        let complete = self.execute::<false>(pinned.as_ref(), output, check);
        debug_assert!(complete);
        if let Some(files) = &pinned {
            files.finish().unwrap_or_else(|e| storage_failure(e));
            check();
        }
    }

    fn execute<const TRIAL: bool>(
        &self,
        replay: Option<&Replay<'_>>,
        output: &mut Ordered<'_>,
        check: &impl Fn(),
    ) -> bool {
        if let Some(plan) = &self.packed {
            return retained::join::<TRIAL>(
                self.budget,
                self.key,
                self.width,
                self.count,
                plan,
                replay,
                self.flipped,
                self.protect,
                output,
                check,
            );
        }
        let (reuse_reader, reuse_merge) = self.budget.join_scratch();
        let mut index = Index::new(self.budget, self.key, self.count, self.width);
        // One buffered reader + record bytes, one decoded row, one
        // transient compatible mapping. The two readers never overlap.
        let (read, _reader) = reader(self.budget, self.width);
        scan_rows(
            self.build,
            self.part,
            read,
            reuse_reader,
            replay,
            check,
            |seq, ids| {
                index.insert(seq, ids);
                true
            },
        )
        .unwrap_or_else(|e| storage_failure(e));
        let mut candidate = Candidate::new(reuse_merge);
        let mut visits = 0usize;
        scan_rows(
            self.probe,
            self.part,
            read,
            reuse_reader,
            replay,
            check,
            |seq, a| {
                for (other, b) in index.chain(a) {
                    if visits.is_multiple_of(4096) {
                        check()
                    }
                    visits = visits.wrapping_add(1);
                    if !self.key.iter().all(|&i| a[i] == b[i]) {
                        continue;
                    }
                    let (left, right) = if self.flipped {
                        ((other, b), (seq, a))
                    } else {
                        ((seq, a), (other, b))
                    };
                    if let Some(row) = candidate.merge(left.1, right.1)
                        && !output.append::<TRIAL>(
                            left.0,
                            right.0,
                            row,
                            self.protect.then_some(0),
                            replay,
                        )
                    {
                        return false;
                    }
                }
                true
            },
        )
        .unwrap_or_else(|e| storage_failure(e))
    }
}
