//! Left joins over the active graph. A single predicate can reuse a
//! probe across the whole left bag, even when bindings vary by row.
mod extrema;
mod replay;
mod star;
use super::merge_compatible;
use crate::model::{Perm, TermId};
use crate::sparql::{Expression, GraphPattern};
use crate::storage::Snapshot;
use crate::{phase, plan_trace, storage_failure, triple_term_free, Ctx, MemoryBudget, Reservation, Row, Slot, UNBOUND};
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
        self.extend_optional(self.eval(left, input), right, expression)
    }

    // Also resumes a declined anti-join after its left side has been read.
    fn extend_optional(&self, l: Vec<Row>, right: &GraphPattern, expression: &Option<Expression>) -> Vec<Row> {
        if l.is_empty() { return l }
        self.check();
        if expression.is_none()
            && let GraphPattern::Bgp { patterns } = right
            && let [pattern] = patterns.as_slice()
            && triple_term_free(patterns)
        {
            let slots = self.slots(pattern);
            if let [Slot::Var(s), Slot::Const(predicate), Slot::Var(o)] = slots && s != o {
                // A fully bound triple has at most one match. Only plan
                // tracing observes whether the identical row was a hit.
                if !plan_trace::enabled() && l.iter().enumerate().all(|(i, row)| {
                    if i.is_multiple_of(4096) { self.check() }
                    row[s] != UNBOUND && row[o] != UNBOUND
                }) { return l }
                let op = plan_trace::operator(right, l.len());
                let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, l.len()));
                let order = self.scan_order(patterns, &l);
                let (out, matched) = match predicate {
                    None => (l, 0),
                    Some(p) => phase::bgp(|| self.optional_probe(l, s, o, p)),
                };
                if let Some(tr) = trace { tr.finish("optional-probe", matched) }
                op.finish(matched);
                return self.ordered_scan_rows(order, out);
            }
            // With at most one variable, a bound row is unchanged on both
            // a hit and a miss. All free rows have the same right domain.
            let mut column = None;
            let mut fixed = [None; 3];
            let mut unary = true;
            for (i, slot) in slots.into_iter().enumerate() {
                match slot {
                    Slot::Const(None) => return l,
                    Slot::Const(id) => fixed[i] = id,
                    Slot::Var(v) => unary &= *column.get_or_insert(v) == v,
                }
            }
            if unary {
                let Some(v) = column else { return l };
                let order = self.scan_order(patterns, &l);
                let out = phase::bgp(|| self.optional_column(l, v, fixed));
                return self.ordered_scan_rows(order, out);
            }
        }
        let mut projection = None;
        let mut l = if expression.is_none()
            && let GraphPattern::Bgp { patterns } = right
            && patterns.len() > 1 && triple_term_free(patterns)
        {
            match phase::bgp(|| self.optional_conjunction(l, patterns)) {
                Ok(out) => return out,
                Err((rows, columns)) => {
                    projection = Some(columns);
                    rows
                }
            }
        } else { l };
        let (mut budget, mut out) = ExpansionBudget::allocate(&l, self.row_bytes(), self.budget);
        let accept = |r: &Row| expression.as_ref().is_none_or(|e| self.ebv(e, r));
        if !self.can_bind(right, &l) {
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
            let mut replay = projection.and_then(|cols| {
                replay::Runs::detect(&l, cols, self.budget, || self.check())
            });
            for i in 0..l.len() {
                self.check();
                let row = std::mem::take(&mut l[i]);
                let row = if let Some(runs) = &mut replay {
                    let Some(row) = runs.advance(i, row, &l, &mut out, &mut budget, || self.check()) else {
                        continue
                    };
                    row
                } else { row };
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

    /// A graph is a set, so binding the only variable in a triple
    /// leaves at most one match. Only holes can change. Two equal
    /// positions (or three) must agree on the same RDF term.
    fn optional_column(&self, mut rows: Vec<Row>, v: usize, fixed: [Option<TermId>; 3]) -> Vec<Row> {
        let mut free = 0;
        let mut first = rows.len();
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if row[v] == UNBOUND {
                first = first.min(i);
                free += 1;
            }
        }
        if free == 0 { return rows }
        let (perm, prefix, n) = crate::bgp::choose_perm(&fixed);
        // With two constants the count is exact. With a repeated
        // variable even a huge interval can contain just one self-loop.
        if n == 2 && self.budget.is_some() {
            let count = self.count(perm, &prefix[..n]);
            self.check();
            if count == 0 { return rows }
            if count > 1 { self.check_optional_product(&rows, free, count); }
        }
        // Constants occupy the prefix. Every remaining slot is v.
        let mut hits = on_data!(self, |g| g.scan(perm, &prefix[..n])).flat_map(|batch| {
            self.check();
            let [a, b, c] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
            c.into_iter().enumerate().filter_map(move |(i, x)| {
                if i.is_multiple_of(4096) { self.check() }
                ((n >= 2 || b[i] == x) && (n >= 1 || a[i] == x)).then_some(x)
            })
        });
        let Some(one) = hits.next() else { return rows };
        let Some(two) = hits.next() else {
            for (i, row) in rows[first..].iter_mut().enumerate() {
                if i.is_multiple_of(4096) { self.check() }
                if row[v] == UNBOUND { row[v] = one }
            }
            return rows;
        };

        // Keep the first expanded group as the replay source. Each new
        // witness proves one more output for *every* free input, so
        // reserve that entire increment before retaining the next row.
        let (mut budget, mut out) = ExpansionBudget::allocate(&rows, self.row_bytes(), self.budget);
        let mut rows = rows.into_iter();
        for (i, row) in rows.by_ref().take(first).enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            out.push(row);
        }
        let mut template = rows.next().unwrap();
        template[v] = one;
        for x in std::iter::once(two).chain(hits) {
            budget.extra(&mut out, free);
            out.push(template.clone());
            template[v] = x;
        }
        out.push(template);
        let end = out.len();
        for (i, mut row) in rows.enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if row[v] == UNBOUND {
                for j in first..end - 1 {
                    if out.len().is_multiple_of(4096) { self.check() }
                    row[v] = out[j][v];
                    out.push(row.clone());
                }
                row[v] = out[end - 1][v];
            }
            out.push(row);
        }
        self.check();
        out
    }

    /// For an unbound pair each row expands to the entire predicate (or
    /// survives once on a miss). Reject an impossible cross product before
    /// the first scan. Count against the active graph, never catalog stats.
    fn check_unbound_pairs(&self, rows: &Vec<Row>, s: usize, o: usize, p: TermId) {
        if self.budget.is_none() { return }
        let mut free = 0;
        for (i, row) in rows.iter().enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if row[s] == UNBOUND && row[o] == UNBOUND { free += 1 }
        }
        if free != 0 {
            let count = self.count(Perm::Pso, &[p]);
            self.check();
            self.check_optional_product(rows, free, count);
        }
    }

    fn check_optional_product(&self, rows: &Vec<Row>, free: usize, count: u64) {
        let extra = (free as u64).saturating_mul(count.saturating_sub(1));
        let minimum = (rows.len() as u64).saturating_add(extra);
        let bytes = minimum.saturating_mul(self.row_bytes());
        self.fits(bytes.saturating_add(rows.capacity() as u64 * HEADER));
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
