//! A unary selection belongs to the producer as soon as its order is
//! fixed. A key bound by a previous pattern can filter an entire group
//! of future extensions. The final flat buffer is always a fallback.
use super::{Bgp, CHECK_ROWS, Consumer, Perm, Slot, Snapshot, TermId, Trace, storage_failure};
use std::time::Instant;
use crate::{MemoryBudget, OverBudget, Reservation, limits::over_budget};
use std::collections::HashSet;

pub(super) type Selection<'a> = (usize, Box<dyn FnMut(TermId) -> bool + 'a>);

pub(super) fn bound_enabled() -> bool {
    static ENABLED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ENABLED.get_or_init(|| std::env::var("TL_CRJ_SELECT").as_deref() == Ok("bound"))
}

/// Stable in-place compaction preserves each successful witness and its
/// position relative to all other survivors. The test owns its proof state
/// until this function returns, including on interruption.
pub(super) fn retain_selected(
    rows: &mut Vec<TermId>,
    width: usize,
    (slot, mut test): Selection<'_>,
    check: impl Fn(),
) {
    let mut end = 0;
    for (i, at) in (0..rows.len()).step_by(width).enumerate() {
        if i.is_multiple_of(CHECK_ROWS) {
            check();
        }
        if test(rows[at + slot]) {
            if end != at {
                rows.copy_within(at..at + width, end);
            }
            end += width;
        }
    }
    rows.truncate(end);
}

/// Shared by single-step and two-step producers. Keep the live input and
/// the entire growing output charged while the independent membership
/// proof is live. A refused initial charge consumes no predicate.
struct Selected<'a, 'q> {
    test: Selection<'a>,
    input: u64,
    live: Option<(&'q MemoryBudget, Reservation<'q>)>,
    rows: Vec<TermId>,
}

impl<'a, 'q> Selected<'a, 'q> {
    fn open(
        selection: &mut Option<Selection<'a>>,
        budget: Option<&'q MemoryBudget>,
        input: u64,
    ) -> Result<Self, OverBudget> {
        let live = match budget {
            Some(b) => Some((b, b.try_charge(input)?)),
            None => None,
        };
        Ok(Self {
            test: selection.take().expect("admitted unary selection"),
            input,
            live,
            rows: Vec::new(),
        })
    }

    fn emit(&mut self, row: &[TermId], value: TermId, extra: Option<(usize, TermId)>) {
        let (key, keep) = &mut self.test;
        if !keep(value) {
            return;
        }
        let dest = self.rows.len();
        let needed = dest + row.len();
        if let Some((budget, held)) = &mut self.live
            && needed > self.rows.capacity()
        {
            // Leave room for membership to grow even on a selective scan.
            let cap = self.rows.capacity();
            let growth = usize::try_from(budget.available() / 16).unwrap_or(usize::MAX);
            let next = cap.saturating_add(cap.min(growth)).max(needed);
            let total = self.input.saturating_add((next as u64).saturating_mul(8));
            held.try_resize(total).unwrap_or_else(|e| over_budget(e));
            self.rows.reserve_exact(next - dest);
        }
        self.rows.extend_from_slice(row);
        self.rows[dest + *key] = value;
        if let Some((v, id)) = extra {
            self.rows[dest + v] = id;
        }
    }

    fn finish(self) -> Vec<TermId> {
        self.rows
    }
}

impl<'a, S: Snapshot + ?Sized> Bgp<'a, S> {
    /// The caller has fixed the suffix order. A later join cannot change
    /// a bound column, so a rejected prefix loses exactly its own group of
    /// extensions. A refusal before the first test leaves the late route
    /// untouched. Test failures and cancellation propagate normally.
    pub(super) fn select_bound(
        &self,
        rows: &mut Vec<TermId>,
        bound: &HashSet<usize>,
        selection: &mut Option<Selection<'_>>,
        trace: Option<&mut super::Trace>,
    ) -> Option<crate::Reservation<'a>> {
        let key = selection.as_ref()?.0;
        if !bound.contains(&key) || !bound_enabled() || self.ranges.is_some() {
            return None;
        }
        let bytes = (rows.capacity() as u64).saturating_mul(size_of::<TermId>() as u64);
        let mut held = self.budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
        let before = rows.len();
        retain_selected(rows, self.w, selection.take().unwrap(), || self.check());
        self.check();
        if let Some(tr) = trace {
            tr.note("path_selection", "bound");
            tr.note("selection_in", before / self.w);
            tr.note("selection_kept", rows.len() / self.w);
            tr.note("selection_bytes", bytes);
        }
        // Expansion counts the live input length. Keep the unused capacity
        // charged through that step too, without counting any ID twice.
        if let Some(r) = &mut held {
            r.try_resize(bytes - std::mem::size_of_val(rows.as_slice()) as u64)
                .expect("shrinking an existing reservation");
        }
        held
    }

    /// Stream two fixed-predicate edges with a single binding. Keep the
    /// original mapping and predicate untouched until all shape
    /// checks and the template charge succeed. Once the scan starts, an
    /// error discards the whole result, even after successful emissions.
    pub(super) fn select_pair(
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
        let mut writer = Selected::open(selection, self.budget, template).ok()?;
        self.check();
        let mut inner = self.snap.probe(perm);
        let (mut prefixes, mut tests, mut largest) = (0usize, 0usize, 0u64);
        // Only the predicate is bound on the first step. Use the same
        // subject-major PSO encounter order as an ordinary extension.
        for batch in self.snap.scan(Perm::Pso, &[p]) {
            self.check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            // Storage owns scan creation. Hold the full returned column
            // capacities, including slack, through every nested callback.
            let bytes = batch.cols.iter().fold(0u64, |n, col| {
                n.saturating_add(col.capacity() as u64 * size_of::<TermId>() as u64)
            });
            let _scan = self
                .budget
                .map(|b| b.try_charge(bytes).unwrap_or_else(|e| over_budget(e)));
            largest = largest.max(bytes);
            for i in 0..batch.len() {
                if prefixes.is_multiple_of(CHECK_ROWS) {
                    self.check()
                }
                prefixes = prefixes.saturating_add(1);
                row[s] = batch.cols[1][i];
                row[o] = batch.cols[2][i];
                inner
                    .visit(&[q, row[join]], &mut |value| {
                        if tests.is_multiple_of(CHECK_ROWS) {
                            self.check()
                        }
                        tests = tests.saturating_add(1);
                        writer.emit(row, value, None);
                    })
                    .unwrap_or_else(|e| storage_failure(e));
            }
        }
        self.check();
        let out = writer.finish();
        if let (Some(tr), Some(start)) = (trace, start) {
            tr.note("path_selection", "pair");
            tr.note("selection_prefixes", prefixes);
            tr.note("selection_tests", tests);
            tr.note("selection_template_bytes", template);
            tr.note("selection_batch_bytes", largest);
            // A fused step has one duration and two original pattern
            // indices. A joint estimate is unavailable.
            tr.planned(&order, None);
            let count = out.len() / self.w;
            tr.step(None, "path-pair", 1, count, count, start);
        }
        Some(out)
    }

    /// Stream a fixed-predicate producer through a unary selection. A
    /// disconnected pattern needs a single filtered template, no matter
    /// how many rows are already bound. The caller starts with one empty
    /// mapping, so each variable is either bound everywhere or nowhere.
    pub(super) fn extend_selected(
        &self, pat: &[Slot; 3], rows: &[TermId], bound: &HashSet<usize>,
        selection: &mut Option<Selection<'_>>,
    ) -> Option<Vec<TermId>> {
        let key = selection.as_ref()?.0;
        let [s, Slot::Const(Some(p)), o] = *pat else { return None };
        if bound.contains(&key) || s == o { return None }
        let (other, order, col) = if s == Slot::Var(key) {
            (o, Perm::Pos, 1)
        } else if o == Slot::Var(key) {
            (s, Perm::Pso, 2)
        } else { return None };
        let w = self.w;
        let mut slots = [key; 2];
        let mut free = 1;
        let mut writer = Selected::open(selection, self.budget, std::mem::size_of_val(rows) as u64)
            .unwrap_or_else(|e| over_budget(e));
        let mut product = true;
        match other {
            Slot::Var(v) if !bound.contains(&v) => {
                slots[1] = v;
                free = 2;
                for batch in self.snap.scan(Perm::Pso, &[p]) {
                    self.check();
                    let b = batch.unwrap_or_else(|e| storage_failure(e));
                    for i in 0..b.len() {
                        writer.emit(&rows[..w], b.cols[col][i], Some((v, b.cols[3 - col][i])));
                    }
                }
            }
            Slot::Const(None) => return Some(Vec::new()),
            _ => {
                let mut cursor = self.snap.probe(order);
                product = matches!(other, Slot::Const(_));
                let input = if product { &rows[..w] } else { rows };
                for (i, row) in input.chunks_exact(w).enumerate() {
                    if i.is_multiple_of(CHECK_ROWS) { self.check() }
                    let id = match other {
                        Slot::Var(v) => row[v],
                        Slot::Const(x) => x.unwrap(),
                    };
                    cursor.visit(&[p,id], &mut |value| writer.emit(row, value, None))
                        .unwrap_or_else(|e| storage_failure(e));
                }
            }
        }
        self.check();
        // The proof state can be released before sizing the product.
        let out = writer.finish();
        Some(if product { self.repeat_group(rows, out, &slots[..free]) } else { out })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::UNBOUND;
    use crate::bgp::sorted_probe_tests::Triples;

    #[test]
    fn filtered_scans_have_probe_order_for_repeated_and_free_keys() {
        let edges: Vec<_> = (1..16).flat_map(|x| {
            (0..(x % 5) + 1).map(move |j| [x, 42, 100 + (j + 3 * x) % 7])
        }).collect();
        let snap = Triples::new(&edges);
        let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let keep = |x: TermId| x.0 % 3 == 1;
        for key in [0, 1] {
            let other = 1 - key;
            let anchor = if key == 0 { 102 } else { 4 };
            for fixed in [None, Some(false), Some(true)] {
                let mut pat = [Slot::Var(0), Slot::Const(Some(TermId(42))), Slot::Var(1)];
                let mut rows = Vec::new();
                for (i, value) in [anchor, anchor - 1, anchor, anchor + 2].into_iter().enumerate() {
                    let mut row = [UNBOUND, UNBOUND, TermId(i as u64 + 1)];
                    match fixed {
                        Some(true) => pat[2 * other] = Slot::Const(Some(TermId(anchor))),
                        Some(false) => row[other] = TermId(value),
                        None => {}
                    }
                    rows.extend(row);
                }
                let full = bgp.extend_seq(&pat, &rows);
                let reference: Vec<_> = full.as_chunks::<3>().0.iter().filter(|r| keep(r[key])).flatten().copied().collect();
                let mut selection: Option<Selection<'_>> = Some((key, Box::new(keep)));
                let bound = bgp.bound_in_every_row(&rows);
                let got = bgp.extend_selected(&pat, &rows, &bound, &mut selection).unwrap();
                assert!(selection.is_none());
                assert_eq!(got, reference, "key={key}, fixed={fixed:?}");
            }
        }
    }
}
