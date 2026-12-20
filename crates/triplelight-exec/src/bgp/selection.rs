//! A selection on one BGP variable. Apply it in the producer when that
//! order is fixed. Otherwise compact the flat rows at the end of the BGP.
use super::{Bgp, CHECK_ROWS, Perm, Slot, Snapshot, TermId, storage_failure};
use std::collections::HashSet;

pub(super) enum Selection<'a> {
    Unary(usize, Box<dyn FnMut(TermId) -> bool + 'a>),
    Pair([usize; 2], Box<dyn FnMut(TermId, TermId) -> bool + 'a>),
}

impl Selection<'_> {
    fn next(&self, bound: &HashSet<usize>) -> Option<usize> {
        match self {
            Self::Unary(x, _) => Some(*x),
            Self::Pair([x,y], _) => match (bound.contains(x),bound.contains(y)) {
                (true,false) => Some(*y),
                (false,true) => Some(*x),
                _ => None,
            },
        }
    }

    pub(super) fn keep(&mut self, row: &[TermId], added: Option<(usize,TermId)>) -> bool {
        let read = |slot: usize| match added { Some((x,v)) if slot==x => v, _ => row[slot] };
        match self {
            Self::Unary(x,test) => test(read(*x)),
            Self::Pair([x,y],test) => test(read(*x),read(*y)),
        }
    }
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Stream a fixed-predicate producer through a unary selection. A
    /// disconnected pattern needs a single filtered template, no matter
    /// how many rows are already bound. The caller starts with one empty
    /// mapping, so each variable is either bound everywhere or nowhere.
    pub(super) fn extend_selected(
        &self, pat: &[Slot; 3], rows: &[TermId], bound: &HashSet<usize>,
        selection: &mut Option<Selection<'_>>,
    ) -> Option<Vec<TermId>> {
        let key = selection.as_ref()?.next(bound)?;
        let [s, Slot::Const(Some(p)), o] = *pat else { return None };
        if bound.contains(&key) || s == o { return None }
        let (other, order, col) = if s == Slot::Var(key) {
            (o, Perm::Pos, 1)
        } else if o == Slot::Var(key) {
            (s, Perm::Pso, 2)
        } else { return None };
        // A template shared by every input row cannot encode a
        // row-dependent pair filter. Keep that selection for the final pass.
        if matches!(selection, Some(Selection::Pair(..))) &&
            !matches!(other,Slot::Var(x) if bound.contains(&x)) { return None }
        let mut keep = selection.take().unwrap();
        let w = self.w;
        let mut out = Vec::new();
        let mut slots = [key; 2];
        let mut free = 1;
        let input_bytes = rows.len() as u64 * 8;
        let mut live = self.budget.map(|b| b.try_charge(input_bytes).unwrap_or_else(|e| crate::limits::over_budget(e)));
        let mut emit = |row: &[TermId], value, extra: Option<(usize, TermId)>| {
            if !keep.keep(row,Some((key,value))) { return }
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
                let mut selection: Option<Selection<'_>> = Some(Selection::Unary(key, Box::new(keep)));
                let bound = bgp.bound_in_every_row(&rows);
                let got = bgp.extend_selected(&pat, &rows, &bound, &mut selection).unwrap();
                assert!(selection.is_none());
                assert_eq!(got, reference, "key={key}, fixed={fixed:?}");
            }
        }
    }
}
