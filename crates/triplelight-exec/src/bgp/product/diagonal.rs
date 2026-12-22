//! A mandatory self-loop must occur literally in one predicate slice.
//! A successful support test can still fail a later join. Only absence can
//! settle the BGP, so every other outcome preserves the original input.
use super::{Bgp, Perm, Slot, Snapshot, TermId, Trace, UNBOUND, storage_failure};
use crate::storage::StorageError;

const MAX_ROWS: u64 = 1 << 24;
const MAX_SEEKS: u64 = 4096;
const BATCH_BYTES: u64 = 4096 * size_of::<[TermId; 3]>() as u64;

#[derive(Clone, Copy)]
pub(super) enum Policy {
    Alone,
    Companions,
}

struct Lead {
    variable: Slot,
    predicate: TermId,
    rows: u64,
}

#[derive(Default)]
struct Work {
    counts: u64,
    loaded: u64,
    examined: u64,
    loops: u64,
    skipped: u64,
    seeks: u64,
    peak: u64,
}

#[derive(PartialEq, Eq, Debug)]
enum Outcome {
    Exhausted,
    NoSuccessor,
    Candidate,
    RowLimit,
    SeekLimit,
    Budget,
}

impl Outcome {
    fn empty(&self) -> bool {
        matches!(self, Self::Exhausted | Self::NoSuccessor)
    }
}

impl Work {
    fn record(&self, trace: &mut Trace, rows: u64, outcome: &Outcome) {
        trace.note("loop_outcome", format_args!("{outcome:?}"));
        trace.note("loop_counts", self.counts);
        trace.note("loop_rows", rows);
        trace.note("loop_loaded", self.loaded);
        trace.note("loop_examined", self.examined);
        trace.note("loop_hits", self.loops);
        trace.note("loop_skipped", self.skipped);
        trace.note("loop_seeks", self.seeks);
        trace.note("loop_bytes", self.peak);
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    pub(super) fn diagonal_empty(
        &self,
        patterns: &[[Slot; 3]],
        row: &[TermId],
        trace: Option<&mut Trace>,
        policy: Policy,
    ) -> Option<&'static str> {
        if row.len() != self.w || row.iter().any(|&id| id != UNBOUND) {
            return None;
        }
        let mut work = Work::default();
        let lead = self.shortest_loop(patterns, &mut work)?;
        let guards = match policy {
            Policy::Alone => &[][..],
            Policy::Companions => patterns,
        };
        let outcome = self.loop_support(&lead, guards, row, &mut work);
        self.check();
        if let Some(trace) = trace {
            work.record(trace, lead.rows, &outcome);
        }
        outcome.empty().then_some(match policy {
            Policy::Alone => "disjoint-loop",
            Policy::Companions => "disjoint-loop-guards",
        })
    }

    fn shortest_loop(&self, patterns: &[[Slot; 3]], work: &mut Work) -> Option<Lead> {
        patterns
            .iter()
            .filter_map(|pattern| {
                let [
                    variable @ Slot::Var(_),
                    Slot::Const(Some(predicate)),
                    object,
                ] = *pattern
                else {
                    return None;
                };
                if object != variable {
                    return None;
                }
                self.check();
                work.counts += 1;
                Some(Lead {
                    variable,
                    predicate,
                    rows: self.count(Perm::Pso, &[predicate]),
                })
            })
            .min_by_key(|lead| lead.rows)
    }

    fn loop_support(
        &self,
        lead: &Lead,
        guards: &[[Slot; 3]],
        row: &[TermId],
        work: &mut Work,
    ) -> Outcome {
        if lead.rows > MAX_ROWS {
            return Outcome::RowLimit;
        }
        if lead.rows == 0 {
            return Outcome::Exhausted;
        }
        let seed = size_of_val(row) as u64;
        let Some(mut hold) = self
            .budget
            .and_then(|b| b.try_charge(BATCH_BYTES + seed).ok())
        else {
            return Outcome::Budget;
        };
        work.peak = hold.bytes();
        self.check();
        let mut input = self.snap.scan(Perm::Pso, &[lead.predicate]);
        let mut lower = TermId(0);
        loop {
            self.check();
            let Some(batch) = input.next() else { break };
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            let bytes = batch
                .cols
                .iter()
                .map(|col| col.capacity() as u64 * size_of::<TermId>() as u64)
                .fold(seed, u64::saturating_add);
            if bytes > hold.bytes() {
                if hold.try_resize(bytes).is_err() {
                    return Outcome::Budget;
                }
                work.peak = hold.bytes();
            }
            if batch.cols.iter().any(|col| col.len() != batch.len())
                || batch.len() as u64 > lead.rows - work.loaded
            {
                storage_failure(StorageError::other("inconsistent diagonal batch"));
            }
            work.loaded += batch.len() as u64;
            'candidate: for (&subject, &object) in batch.cols[1].iter().zip(&batch.cols[2]) {
                if work.examined.is_multiple_of(4096) {
                    self.check();
                }
                work.examined += 1;
                if subject != object {
                    continue;
                }
                work.loops += 1;
                if subject < lower {
                    work.skipped += 1;
                    continue;
                }
                for p in guards {
                    if p[0] == p[2]
                        || (p[0] != lead.variable && p[2] != lead.variable)
                        || !matches!(p[1], Slot::Const(Some(_)))
                        || p.contains(&Slot::Const(None))
                    {
                        continue;
                    }
                    if work.seeks == MAX_SEEKS {
                        return Outcome::SeekLimit;
                    }
                    self.check();
                    work.seeks += 1;
                    let Some(id) = self.projected_successor(p, row, p[2] == lead.variable, subject)
                    else {
                        return Outcome::NoSuccessor;
                    };
                    if id > subject {
                        // Every earlier diagonal has already failed. Sorted
                        // successors exclude this entire interval, even
                        // when the other endpoint is a shared variable.
                        lower = id;
                        continue 'candidate;
                    }
                }
                return Outcome::Candidate;
            }
        }
        if work.loaded != lead.rows {
            storage_failure(StorageError::other("short diagonal scan"));
        }
        Outcome::Exhausted
    }
}

#[cfg(test)]
mod tests;
