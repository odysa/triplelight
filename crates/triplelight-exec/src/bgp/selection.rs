//! A unary selection belongs to the producer as soon as its order is
//! fixed. A key bound by a previous pattern can filter an entire group
//! of future extensions. The final flat buffer is always a fallback.
use super::{Bgp, CHECK_ROWS, Perm, Slot, Snapshot, TermId, storage_failure};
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
        let (_, mut keep) = selection.take().unwrap();
        let w = self.w;
        let mut out = Vec::new();
        let mut slots = [key; 2];
        let mut free = 1;
        let input_bytes = rows.len() as u64 * 8;
        let mut live = self.budget.map(|b| b.try_charge(input_bytes).unwrap_or_else(|e| crate::limits::over_budget(e)));
        let mut emit = |row: &[TermId], value, extra: Option<(usize, TermId)>| {
            if !keep(value) { return }
            let dest = out.len();
            if let (Some(live), Some(b)) = (&mut live, self.budget)
                && dest + w > out.capacity()
            {
                // Limit speculative growth to half the remaining bytes.
                // The selection's own state can still grow as we scan.
                let cap = out.capacity();
                let growth = usize::try_from(b.available() / 16).unwrap_or(usize::MAX);
                let next = cap.saturating_add(cap.min(growth)).max(dest + w);
                live.try_resize(input_bytes.saturating_add((next as u64).saturating_mul(8)))
                    .unwrap_or_else(|e| crate::limits::over_budget(e));
                out.reserve_exact(next - dest);
            }
            out.extend_from_slice(row);
            out[dest + key] = value;
            if let Some((v, id)) = extra { out[dest + v] = id }
        };
        let mut product = true;
        match other {
            Slot::Var(v) if !bound.contains(&v) => {
                slots[1] = v;
                free = 2;
                for batch in self.snap.scan(Perm::Pso, &[p]) {
                    self.check();
                    let b = batch.unwrap_or_else(|e| storage_failure(e));
                    for i in 0..b.len() {
                        emit(&rows[..w], b.cols[col][i], Some((v, b.cols[3 - col][i])));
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
                    cursor.visit(&[p,id], &mut |value| emit(row, value, None))
                        .unwrap_or_else(|e| storage_failure(e));
                }
            }
        }
        self.check();
        // The proof state can be released before sizing the product.
        drop(keep);
        drop(live);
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
