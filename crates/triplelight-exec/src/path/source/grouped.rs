//! Seek distinct y in POS(p), test its q endpoints once and expand
//! the incoming subjects only for surviving groups. Restore the original
//! (x,y,z) order before any projection or slice.
use super::{Ctx, GraphPattern, Row, Slot, Snapshot, UNBOUND};
use crate::{
    model::{Perm, TermId},
    path::{PathBuffer, physical::Scope},
    plan_trace,
    sparql::TriplePattern,
    storage::StorageError,
    storage_failure,
};

const MAX_STAGED_BYTES: u64 = 8 << 20;
const MAX_STAGED_ROWS: u64 = 1 << 16;

struct Chain {
    outer: TermId,
    inner: TermId,
    slots: [usize; 3],
}

struct Work {
    remaining: usize,
    prefixes: usize,
    groups: usize,
    tests: usize,
}

impl Default for Work {
    fn default() -> Self {
        Self {
            remaining: 1 << 23,
            prefixes: 0,
            groups: 0,
            tests: 0,
        }
    }
}

impl Chain {
    fn recognize(pats: [[Slot; 3]; 2], key: usize) -> Option<(usize, Self)> {
        for lead in 0..2 {
            let [Slot::Var(x), Slot::Const(Some(outer)), Slot::Var(y)] = pats[lead] else {
                return None;
            };
            let [Slot::Var(join), Slot::Const(Some(inner)), Slot::Var(z)] = pats[1 - lead] else {
                return None;
            };
            if join == y && z == key && x != y && x != z && y != z {
                return Some((
                    lead,
                    Self {
                        outer,
                        inner,
                        slots: [x, y, z],
                    },
                ));
            }
        }
        None
    }

    fn select<S: Snapshot + ?Sized>(
        &self,
        scope: &Scope<'_, S>,
        template: &[TermId],
        row_bytes: u64,
        mut keeps: impl FnMut(TermId) -> bool,
        work: &mut Work,
    ) -> Option<Vec<Row>> {
        // Cap staged witnesses even on an unbudgeted query. On a budgeted
        // query stage also reserves both allocations during each resize.
        let max_rows = MAX_STAGED_ROWS.min(MAX_STAGED_BYTES / row_bytes) as usize;
        let [x, y, z] = self.slots;
        let mut rows = scope.list::<Row>(row_bytes);
        let mut keys = scope.graph.probe(Perm::Pos);
        let mut subjects = scope.graph.probe(Perm::Pos);
        let mut objects = scope.graph.probe(Perm::Pso);
        let mut from = TermId(1);
        scope.check();
        loop {
            // Seek past the whole previous group. Even an empty result
            // consumes a credit. No subject list is expanded speculatively.
            work.remaining = work.remaining.checked_sub(1)?;
            work.prefixes += 1;
            if work.groups.is_multiple_of(128) {
                scope.check();
            }
            let Some(b) = keys
                .seek(&[self.outer], from)
                .unwrap_or_else(|e| storage_failure(e))
            else {
                break;
            };
            if b < from {
                storage_failure(StorageError::other("nonmonotone grouped posting"));
            }
            work.groups += 1;
            let start = rows.len();
            let emit = |out: &mut PathBuffer<'_, Row>, a, c| {
                if out.len().is_multiple_of(4096) {
                    scope.check();
                }
                out.stage_bounded(max_rows, || {
                    let mut row = template.to_vec();
                    row[x] = a;
                    row[y] = b;
                    row[z] = c;
                    row
                })
            };
            // Stage one row per surviving endpoint. These same rows
            // will become the first subject's contribution to the bag.
            super::anchor::posting(
                scope,
                &mut *objects,
                [self.inner, b],
                &mut work.remaining,
                |c| {
                    work.tests += 1;
                    if keeps(c) {
                        emit(&mut rows, UNBOUND, c)?;
                    }
                    Some(())
                },
            )?;
            let end = rows.len();
            if start != end {
                let mut first = true;
                let before = work.remaining;
                let result = super::anchor::posting(
                    scope,
                    &mut *subjects,
                    [self.outer, b],
                    &mut work.remaining,
                    |a| {
                        if first {
                            first = false;
                            for (i, row) in rows.values[start..end].iter_mut().enumerate() {
                                if i.is_multiple_of(4096) {
                                    scope.check();
                                }
                                row[x] = a;
                            }
                        } else {
                            for i in start..end {
                                let c = rows[i][z];
                                emit(&mut rows, a, c)?;
                            }
                        }
                        Some(())
                    },
                );
                work.prefixes += before - work.remaining;
                result?;
                if first {
                    storage_failure(StorageError::other("missing subjects for grouped key"));
                }
            }
            let Some(next) = b.0.checked_add(1) else {
                break;
            };
            from = TermId(next);
        }
        // The ordinary producer visits PSO(p), then PSO(q,y). Equal
        // keys have identical bindings because only these slots changed.
        let mut comparisons = 0usize;
        rows.values.sort_unstable_by_key(|row| {
            comparisons += 1;
            if comparisons.is_multiple_of(4096) {
                scope.check();
            }
            [row[x], row[y], row[z]]
        });
        scope.check();
        Some(rows.values)
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn grouped_anchor(
        &self,
        patterns: &[TriplePattern],
        paths: [Option<&GraphPattern>; 2],
        input: &[Row],
    ) -> Option<Vec<Row>> {
        let [a, b] = patterns else { return None };
        let [
            Some(GraphPattern::Path {
                subject,
                path,
                object,
            }),
            None,
        ] = paths
        else {
            return None;
        };
        let mut trace = None;
        let mut work = Work::default();
        let result = self.path_attempt(|| {
            // Reuse the ordinary unary proof. It admits only a fixed anchor
            // with Boolean membership, so internal path witnesses cannot multiply z.
            let local = crate::MemoryBudget::new(64 << 20);
            let budget = self.budget.unwrap_or(&local);
            let (key, keeps) = self.membership_with_budget(
                subject,
                path,
                object,
                Some(budget),
                super::proof_meter(super::PROOF_SEEKS),
            )?;
            let pats = [self.slots(a), self.slots(b)];
            let (lead, chain) = Chain::recognize(pats, key)?;
            // Mirror the ordinary two-edge producer. Greedy ties retain the
            // first textual edge. A plan led by the other edge has another order.
            let first = self
                .planned_order(&pats, input, &Default::default())
                .map_or_else(
                    || {
                        let mut cost = [0.0; 2];
                        cost[lead] = self.count(Perm::Pso, &[chain.outer]) as f64;
                        cost[1 - lead] = self.count(Perm::Pso, &[chain.inner]) as f64;
                        usize::from(cost[1] < cost[0])
                    },
                    |order| order[0],
                );
            if first != lead {
                return None;
            }
            if plan_trace::enabled() {
                let mut t = plan_trace::Trace::new(patterns, 1);
                t.planned(&[first, 1 - first], None);
                trace = Some(t);
            }
            // The attempt owns the proof and staged rows together.
            on_data!(self, |graph| {
                let scope = Scope {
                    graph,
                    budget: Some(budget),
                    interrupt: self.interrupt,
                };
                chain.select(&scope, &input[0], self.row_bytes(), keeps, &mut work)
            })
        });
        if let Some(mut tr) = trace {
            tr.note("prefixes", work.prefixes);
            tr.note("groups", work.groups);
            tr.note("tests", work.tests);
            match &result {
                Some(rows) => tr.finish("path-grouped", rows.len()),
                None => tr.finish("path-grouped-decline", 0),
            }
        }
        result
    }
}

#[cfg(test)]
mod tests;
