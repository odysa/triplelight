//! A disconnected triple pattern has one index interval for the entire input.
//! Read it once and use the first result group as the template for later rows.
use super::{Bgp, CHECK_ROWS, Slot, Snapshot, TermId, UNBOUND, choose_perm};

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// The scan cardinality is exact only if no equality between free columns
    /// can discard a match. A pushed object range is handled before this step.
    pub(super) fn extend_product(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 || rows.is_empty() || (rows.len() == w && self.budget.is_none()) {
            return None;
        }
        let mut slots = [0; 3];
        let mut free = 0;
        let mut fixed = [None; 3];
        for (i, &slot) in pat.iter().enumerate() {
            match slot {
                Slot::Const(Some(id)) => fixed[i] = Some(id),
                Slot::Const(None) => return Some(Vec::new()),
                Slot::Var(v) => {
                    if rows[v] != UNBOUND || slots[..free].contains(&v) { return None }
                    slots[free] = v;
                    free += 1;
                }
            }
        }
        if free == 0 { return None }
        let slots = &slots[..free];
        for (i, row) in rows.chunks_exact(w).enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if slots.iter().any(|&v| row[v] != UNBOUND) { return None }
        }

        // Validate the full product before growing even the first group. An
        // unrestricted pattern can cover the entire database. Avoid reserving
        // from a count alone when there is no working memory budget.
        if self.budget.is_some() {
            let (perm, prefix, n) = choose_perm(&fixed);
            let count = self.count(perm, &prefix[..n]);
            let copies = usize::try_from(count).unwrap_or(usize::MAX);
            self.check_budget(rows.len().saturating_mul(copies.saturating_add(1)));
            if count == 0 { return Some(Vec::new()) }
            if rows.len() == w { return None }
        }

        let mut out = Vec::new();
        self.probe_row(pat, &rows[..w], &mut out);
        Some(self.repeat_group(rows, out, slots))
    }

    /// Copy the accepted first group in probe order, replacing only
    /// newly bound slots for each subsequent input row.
    pub(super) fn repeat_group(&self, rows: &[TermId], mut out: Vec<TermId>, slots: &[usize]) -> Vec<TermId> {
        if out.is_empty() { return out }
        let w = self.w;
        let group = out.len();
        let more = group.saturating_mul(rows.len() / w - 1);
        self.check_budget(rows.len().saturating_add(group).saturating_add(more));
        out.reserve_exact(more);
        for (i, row) in rows[w..].chunks_exact(w).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) { self.check() }
            for (j, source) in (0..group).step_by(w).enumerate() {
                if j != 0 && j.is_multiple_of(4096) { self.check() }
                let dest = out.len();
                out.extend_from_slice(row);
                for &v in slots { out[dest + v] = out[source + v] }
            }
        }
        out
    }
}
