//! A disconnected triple pattern has one index interval for the entire input.
//! Read it once and use the first result group as the template for later rows.
use super::{Bgp, CHECK_ROWS, Slot, Snapshot, TermId, UNBOUND, choose_perm, storage_failure};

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
        let mut repeated = None;
        let mut fixed = [None; 3];
        for (i, &slot) in pat.iter().enumerate() {
            match slot {
                Slot::Const(Some(id)) => fixed[i] = Some(id),
                Slot::Const(None) => return Some(Vec::new()),
                Slot::Var(v) => {
                    if rows[v] != UNBOUND { return None }
                    if slots[..free].contains(&v) {
                        repeated = Some(v);
                        continue;
                    }
                    slots[free] = v;
                    free += 1;
                }
            }
        }
        if free == 0 || (repeated.is_some() && rows.len() == w) { return None }
        let slots = &slots[..free];
        for (i, row) in rows.chunks_exact(w).enumerate() {
            if i.is_multiple_of(4096) { self.check() }
            if slots.iter().any(|&v| row[v] != UNBOUND) { return None }
        }

        // With distinct free slots, validate the full product before scanning. An
        // unrestricted pattern can cover the entire database. Avoid reserving
        // from a count alone when there is no working memory budget.
        if repeated.is_none() && self.budget.is_some() {
            let (perm, prefix, n) = choose_perm(&fixed);
            let count = self.count(perm, &prefix[..n]);
            let copies = usize::try_from(count).unwrap_or(usize::MAX);
            self.check_budget(rows.len().saturating_mul(copies.saturating_add(1)));
            if count == 0 { return Some(Vec::new()) }
            if rows.len() == w { return None }
        }

        let mut out = Vec::new();
        if let Some(v) = repeated {
            // Each surviving equality match contributes one output row per
            // input. The raw prefix count can vastly overstate that product.
            let (perm, prefix, n) = choose_perm(&fixed);
            let key = perm.order().map(|i| pat[i]);
            let mut equal = (n..3).filter(|&i| key[i] == Slot::Var(v));
            let (a, b) = (equal.next().unwrap(), equal.next().unwrap());
            let other = 3 - a - b;
            let mut needed = rows.len();
            for batch in self.snap.scan(perm, &prefix[..n]) {
                self.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for (i, &id) in batch.cols[a].iter().enumerate() {
                    if id != batch.cols[b][i] { continue }
                    if key[other] == Slot::Var(v) && id != batch.cols[other][i] { continue }
                    needed = needed.saturating_add(rows.len());
                    self.check_budget(needed);
                    let at = out.len();
                    out.extend_from_slice(&rows[..w]);
                    out[at + v] = id;
                    if let Slot::Var(u) = key[other] { out[at + u] = batch.cols[other][i] }
                }
            }
        } else {
            self.probe_row(pat, &rows[..w], &mut out, &super::Expansion::new(None, 0));
        }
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
