//! Left joins over the active graph. A single predicate can reuse a
//! probe across the whole left bag, even when bindings vary by row.
use super::merge_compatible;
use crate::model::{Perm, TermId};
use crate::sparql::{Expression, GraphPattern};
use crate::storage::Snapshot;
use crate::{phase, plan_trace, scope_safe, storage_failure, triple_term_free, Ctx, MemoryBudget, Reservation, Row, Slot, UNBOUND};
use std::ops::Range;

const HEADER: u64 = size_of::<Row>() as u64;

/// Every left mapping has at least one result. Reserve its payload once
/// (it moves into the output), plus both vectors of headers. Additional
/// matches and any spare output capacity must fit before we allocate.
struct ExpansionBudget<'a> {
    live: Option<(&'a MemoryBudget, Reservation<'a>)>,
    row_bytes: u64,
    minimum: usize,
}

impl<'a> ExpansionBudget<'a> {
    fn allocate(left: &Vec<Row>, row_bytes: u64, budget: Option<&'a MemoryBudget>) -> (Self, Vec<Row>) {
        let minimum = left.len();
        let bytes = (minimum as u64).saturating_mul(row_bytes);
        let bytes = bytes.saturating_add(left.capacity() as u64 * HEADER);
        let live = budget.map(|b| (b, b.try_charge(bytes).unwrap_or_else(|e| crate::limits::over_budget(e))));
        (Self { live, row_bytes, minimum }, Vec::with_capacity(minimum))
    }

    /// Keep geometric growth when there is room, clipping spare headers
    /// to the remaining budget. Unbudgeted vectors grow via Vec::push.
    fn extra(&mut self, out: &mut Vec<Row>, n: usize) {
        if n == 0 { return }
        let Some((budget, live)) = &mut self.live else { return };
        self.minimum += n;
        let payload = (n as u64).saturating_mul(self.row_bytes - HEADER);
        let capacity = out.capacity();
        let grow = if self.minimum > capacity {
            // The batch may fill old spare slots and cross capacity.
            // Charge all payloads and only the missing headers first.
            let missing = self.minimum - capacity;
            let required = payload.saturating_add(missing as u64 * HEADER);
            let spare = (budget.available().saturating_sub(required) / self.row_bytes) as usize;
            missing + capacity.saturating_sub(missing).min(spare)
        } else { 0 };
        let bytes = live.bytes().saturating_add(payload).saturating_add(grow as u64 * HEADER);
        live.try_resize(bytes).unwrap_or_else(|e| crate::limits::over_budget(e));
        if grow != 0 { out.reserve_exact(capacity + grow - out.len()); }
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn eval_left_join(&self, left: &GraphPattern, right: &GraphPattern, expression: &Option<Expression>, input: Vec<Row>) -> Vec<Row> {
        let l = self.eval(left, input);
        if l.is_empty() { return l }
        self.check();
        if expression.is_none()
            && let GraphPattern::Bgp { patterns } = right
            && let [pattern] = patterns.as_slice()
            && triple_term_free(patterns)
            && let [Slot::Var(s), Slot::Const(predicate), Slot::Var(o)] = self.slots(pattern)
            && s != o
        {
            let op = plan_trace::operator(right, l.len());
            let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, l.len()));
            let (out, matched) = match predicate {
                None => (l, 0),
                Some(p) => phase::bgp(|| self.optional_probe(l, s, o, p)),
            };
            if let Some(tr) = trace { tr.finish("optional-probe", matched) }
            op.finish(matched);
            return out;
        }
        let (mut budget, mut out) = ExpansionBudget::allocate(&l, self.row_bytes(), self.budget);
        let accept = |r: &Row| expression.as_ref().is_none_or(|e| self.ebv(e, r));
        if !scope_safe(right) {
            // Evaluate independently once. Join one compatible pair at a
            // time, never cloning the right bag or buffering all pairs.
            self.fits(self.row_bytes());
            let rhs = self.eval(right, vec![self.empty_row()]);
            let bytes = (rhs.len() as u64).saturating_mul(self.row_bytes() - HEADER);
            let _right = self.reserve(bytes.saturating_add(rhs.capacity() as u64 * HEADER));
            // Keep the original mapping while emitting its matches. After
            // the first, the next merged candidate also needs scratch.
            let _scratch = self.reserve(self.row_bytes() * rhs.len().min(2) as u64);
            phase::join(|| {
                for row in l {
                    self.check();
                    let start = out.len();
                    for (j, r) in rhs.iter().enumerate() {
                        if j.is_multiple_of(4096) { self.check() }
                        if let Some(merged) = merge_compatible(&row, r) && accept(&merged) {
                            if out.len() != start { budget.extra(&mut out, 1) }
                            out.push(merged);
                        }
                    }
                    if out.len() == start { out.push(row) }
                }
            });
        } else {
            for row in l {
                self.check();
                self.fits(self.row_bytes());
                let mut merged = self.eval(right, vec![row.clone()]);
                let _headers = self.reserve(merged.capacity() as u64 * HEADER);
                let payload = self.reserve((merged.len() as u64).saturating_mul(self.row_bytes() - HEADER));
                if expression.is_some() {
                    let mut i = 0usize;
                    phase::filter(|| merged.retain(|r| {
                        if i.is_multiple_of(4096) { self.check() }
                        i += 1;
                        accept(r)
                    }));
                }
                drop(payload);
                if merged.is_empty() { out.push(row) } else {
                    drop(row);
                    budget.extra(&mut out, merged.len() - 1);
                    out.append(&mut merged);
                }
            }
        }
        self.check();
        out
    }

    /// For an unbound pair each row expands to the entire predicate (or
    /// survives once on a miss). Reject an impossible cross product before
    /// the first scan. Count against the active graph, never catalog stats.
    fn check_unbound_pairs(&self, rows: &Vec<Row>, s: usize, o: usize, p: TermId) {
        if self.budget.is_none() { return }
        let mut free = 0u64;
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if row[s] == UNBOUND && row[o] == UNBOUND { free += 1 }
        }
        if free != 0 {
            let extra = self.count(Perm::Pso, &[p]).saturating_sub(1);
            self.check();
            let minimum = (rows.len() as u64).saturating_add(free.saturating_mul(extra));
            let bytes = minimum.saturating_mul(self.row_bytes());
            self.fits(bytes.saturating_add(rows.capacity() as u64 * HEADER));
        }
    }

    /// Replay an adjacent binding from the output in index order. The
    /// entire predicate, when needed, also has a reusable range. A miss is
    /// an empty range. No second list of matching IDs is retained.
    fn optional_probe(&self, rows: Vec<Row>, s: usize, o: usize, p: TermId) -> (Vec<Row>, usize) {
        self.check_unbound_pairs(&rows, s, o, p);
        let (mut budget, mut out) = ExpansionBudget::allocate(&rows, self.row_bytes(), self.budget);
        let mut forward = on_data!(self, |g| g.probe(Perm::Pso));
        let mut reverse = None;
        let mut previous = None;
        let mut range = 0usize..0;
        let mut free: Option<Range<usize>> = None;
        let mut matched = 0;
        for (i, mut row) in rows.into_iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            let pair = (row[s], row[o]);
            if pair.0 != UNBOUND && pair.1 != UNBOUND {
                // A graph set has at most one match. A hit and a miss
                // preserve the same row, but the trace records RHS hits.
                let found = forward.seek(&[p, pair.0], pair.1).unwrap_or_else(|e| storage_failure(e));
                matched += usize::from(found == Some(pair.1));
                out.push(row);
                continue;
            }
            let start = out.len();
            let mut hit = false;
            let mut append = |out: &mut Vec<Row>, a, b| {
                if hit {
                    if out.len().is_multiple_of(4096) { self.check() }
                    budget.extra(out, 1);
                    out.push(row.clone());
                }
                row[s] = a;
                row[o] = b;
                hit = true;
            };
            let unbound = pair == (UNBOUND, UNBOUND);
            let reuse = if unbound { free.as_ref() } else { (previous == Some(pair)).then_some(&range) };
            if let Some(hits) = reuse {
                for j in hits.clone() {
                    let (a, b) = (out[j][s], out[j][o]);
                    append(&mut out, a, b);
                }
            } else if unbound {
                for batch in on_data!(self, |g| g.scan(Perm::Pso, &[p])) {
                    self.check();
                    let batch = batch.unwrap_or_else(|e| storage_failure(e));
                    for (&a, &b) in batch.cols[1].iter().zip(&batch.cols[2]) {
                        append(&mut out, a, b);
                    }
                }
            } else if pair.0 != UNBOUND {
                forward.visit(&[p, pair.0], &mut |b| append(&mut out, pair.0, b)).unwrap_or_else(|e| storage_failure(e));
            } else {
                let probe = reverse.get_or_insert_with(|| on_data!(self, |g| g.probe(Perm::Pos)));
                probe.visit(&[p, pair.1], &mut |a| append(&mut out, a, pair.1)).unwrap_or_else(|e| storage_failure(e));
            }
            out.push(row);
            previous = Some(pair);
            range = start..if hit { out.len() } else { start };
            if unbound { free = Some(range.clone()) }
            matched += range.len();
        }
        self.check();
        (out, matched)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_batch_can_fill_spare_headers_and_cross_capacity_at_the_limit() {
        let left = vec![vec![UNBOUND; 2]; 4];
        let row_bytes = HEADER + 2 * size_of::<TermId>() as u64;
        let bytes = 9 * row_bytes + left.capacity() as u64 * HEADER;
        let memory = MemoryBudget::new(bytes);
        {
            let (mut budget, mut out) = ExpansionBudget::allocate(&left, row_bytes, Some(&memory));
            // Four required rows. The next one doubles capacity to eight.
            budget.extra(&mut out, 1);
            assert_eq!(out.capacity(), 8);
            // Four new payloads need only one more header. The nine rows
            // plus input headers fit exactly, without optional spare slots.
            budget.extra(&mut out, 4);
            assert_eq!(out.capacity(), 9);
            assert_eq!(memory.used(), bytes);
        }
        assert_eq!(memory.used(), 0);
    }
}
