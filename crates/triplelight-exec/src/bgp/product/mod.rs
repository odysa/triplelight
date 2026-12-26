//! Cartesian products over disconnected BGP components. Test for an empty
//! mandatory factor before expanding the other components. For an isolated
//! triple pattern, reuse the first result group for every input binding.
mod diagonal;
mod shared;
use super::{Bgp, CHECK_ROWS, Perm, Slot, Snapshot, TermId, Trace, UNBOUND, choose_perm, storage_failure, unary_key};
use std::sync::OnceLock;

const MAX_PATTERNS: usize = 16;

enum Guard {
    Off,
    Star,
    StarLoopGuards,
    Shared(shared::Reuse),
    Diagonal(diagonal::Policy),
    Mandatory,
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Return a plan label only on a complete proof for this graph and input.
    pub(super) fn disconnected_empty(
        &self, pats: &[[Slot; 3]], rows: &[TermId], default_start: bool, trace: Option<&mut Trace>,
    ) -> Option<&'static str> {
        static GUARD: OnceLock<Guard> = OnceLock::new();
        if self.budget.is_none() || self.ranges.is_some() || !(2..=MAX_PATTERNS).contains(&pats.len()) {
            return None;
        }
        match GUARD.get_or_init(|| match std::env::var("TL_CRJ_DISJOINT").as_deref() {
            Ok("1") => Guard::Star,
            Ok("star-loop-guards") => Guard::StarLoopGuards,
            Ok("shared") => Guard::Shared(shared::Reuse::Exact),
            Ok("minimal") => Guard::Shared(shared::Reuse::Minimal),
            Ok("mandatory") => Guard::Mandatory,
            Ok("loop") => Guard::Diagonal(diagonal::Policy::Alone),
            Ok("loop-guards") => Guard::Diagonal(diagonal::Policy::Companions),
            _ => Guard::Off,
        }) {
            Guard::Mandatory if default_start => self.mandatory_empty(pats, rows, trace.is_some()).then_some("disjoint-mandatory"),
            Guard::Diagonal(policy) if default_start => self.diagonal_empty(pats, rows, trace, *policy),
            // Star eligibility excludes equal endpoints anywhere in the BGP,
            // even on a disconnected factor. Only that shape can have a loop
            // lead. A miss or refusal returns directly to ordinary evaluation.
            Guard::StarLoopGuards if default_start && pats.iter().any(|p| p[0] == p[2]) => {
                self.diagonal_empty(pats, rows, trace, diagonal::Policy::Companions)
            }
            Guard::Star | Guard::StarLoopGuards if default_start && self.empty_star_component(pats) => {
                Some("disjoint-star")
            }
            Guard::Shared(policy) if self.shared_empty(pats, rows, trace, *policy) => Some(match policy {
                shared::Reuse::Exact => "disjoint-shared",
                shared::Reuse::Minimal => "disjoint-minimal",
            }),
            _ => None,
        }
    }

    /// A fixed-predicate atom can constrain a subject or object even if
    /// the opposite variable participates in joins we have not evaluated.
    /// A fully bound atom supplies a witness only when the triple exists.
    fn projected_successor(
        &self, p: &[Slot; 3], row: &[TermId], object: bool, lower: TermId,
    ) -> Option<TermId> {
        let fixed = |slot| match slot {
            Slot::Const(id) => id,
            Slot::Var(v) => (row[v] != UNBOUND).then_some(row[v]),
        };
        let predicate = fixed(p[1]).expect("fixed predicate");
        let (perm, prefix, len, exact) = match (fixed(p[0]), fixed(p[2])) {
            (Some(s), o) => (Perm::Spo, [s, predicate], 2, o),
            (None, Some(o)) => (Perm::Pos, [predicate, o], 2, None),
            (None, None) => (
                if object { Perm::Pos } else { Perm::Pso },
                [predicate, UNBOUND],
                1,
                None,
            ),
        };
        self.snap
            .seek(perm, &prefix[..len], exact.unwrap_or(lower))
            .unwrap_or_else(|e| storage_failure(e))
            .filter(|&v| exact.is_none_or(|expected| v == expected))
    }

    fn empty_star_component(&self, pats: &[[Slot; 3]]) -> bool {
        if !(3..=MAX_PATTERNS).contains(&pats.len())
            || !pats
                .iter()
                .all(|p| matches!(p[1], Slot::Const(Some(_))) && p[0] != p[2])
        {
            return false;
        }
        // Visit each potential center once. A spoke's other endpoint must
        // be constant or occur nowhere else, including other components.
        let mut prefixes = [(Perm::Spo, [UNBOUND; 3], 0); MAX_PATTERNS];
        for (first, pat) in pats.iter().enumerate() {
            'center: for candidate in [pat[0], pat[2]] {
                let Slot::Var(center) = candidate else {
                    continue;
                };
                if pats[..first].iter().any(|p| p.contains(&candidate)) {
                    continue;
                }
                let mut len = 0;
                for (i, p) in pats.iter().enumerate().skip(first) {
                    if !p.contains(&candidate) {
                        continue;
                    }
                    prefixes[len] = if let Some((perm, [a, b])) = unary_key(p, center) {
                        (perm, [a, b, UNBOUND], 2)
                    } else {
                        let [
                            s @ Slot::Var(_),
                            Slot::Const(Some(predicate)),
                            o @ Slot::Var(_),
                        ] = *p
                        else {
                            continue 'center;
                        };
                        let (leaf, order) = if s == candidate {
                            (o, Perm::Pso)
                        } else {
                            (s, Perm::Pos)
                        };
                        if pats
                            .iter()
                            .enumerate()
                            .any(|(j, p)| i != j && p.contains(&leaf))
                        {
                            continue 'center;
                        }
                        (order, [predicate, UNBOUND, UNBOUND], 1)
                    };
                    len += 1;
                }
                // Simple stars have a unique shared variable, so two
                // sweeps of each component use at most 2 * pats.len() seeks.
                if (2..pats.len()).contains(&len) && self.disjoint_centers(&prefixes[..len]) {
                    return true;
                }
            }
        }
        false
    }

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

#[cfg(test)]
mod tests {
    use super::super::sorted_probe_tests::Triples;
    use super::*;
    use Slot::{Const, Var};

    fn fixed(value: u64) -> Slot {
        Const(Some(TermId(value)))
    }

    fn test_plan(snap: &Triples) -> Bgp<'_, Triples> {
        Bgp {
            snap,
            w: 6,
            ranges: None,
            sorted_probe: false,
            interrupt: None,
            budget: None,
        }
    }

    fn spoke(predicate: u64, incoming: bool, anchored: bool, leaf: usize) -> [Slot; 3] {
        let end = if anchored { fixed(7) } else { Var(leaf) };
        if incoming {
            [end, fixed(predicate), Var(0)]
        } else {
            [Var(0), fixed(predicate), end]
        }
    }

    #[test]
    fn exhaustive_stars_never_prune_a_common_center() {
        // All ordered pairs of support sets on three keys, all orientations,
        // fixed and free leaves, and a nonempty disconnected factor.
        let mut pruned = 0;
        for a in 0..8 {
            for b in 0..8 {
                for flags in 0..16 {
                    let mut data = vec![[8, 30, 9]];
                    for (mask, incoming, predicate) in
                        [(a, flags & 1 != 0, 10), (b, flags & 2 != 0, 20)]
                    {
                        for key in 1..=3 {
                            if mask & (1 << (key - 1)) != 0 {
                                data.push(if incoming {
                                    [7, predicate, key]
                                } else {
                                    [key, predicate, 7]
                                });
                            }
                        }
                    }
                    let graph = Triples::new(&data);
                    let pats = [
                        spoke(10, flags & 1 != 0, flags & 4 != 0, 1),
                        [Var(3), fixed(30), Var(4)],
                        spoke(20, flags & 2 != 0, flags & 8 != 0, 2),
                    ];
                    let plan = test_plan(&graph);
                    let empty = plan.empty_star_component(&pats);
                    assert!(!empty || a & b == 0);
                    if a == 0 || b == 0 || a == 1 && b == 4 {
                        assert!(empty);
                    }
                    pruned += usize::from(empty);
                }
            }
        }
        assert!(pruned > 0);
    }

    #[test]
    fn misses_fall_back_for_dense_holes_and_nonstars() {
        let triples: Vec<_> = (1..=5)
            .flat_map(|i| [[2 * i, 10, 7], [7, 20, 2 * i + 1]])
            .collect();
        let graph = Triples::new(&triples);
        let plan = test_plan(&graph);
        let first = [Var(0), fixed(10), Var(1)];
        let second = [Var(2), fixed(20), Var(0)];
        let free = [Var(3), fixed(30), Var(4)];
        assert!(!plan.empty_star_component(&[first, second, free]));
        let absent = [Var(2), fixed(21), Var(0)];
        assert!(plan.empty_star_component(&[free, first, absent]));
        assert!(!plan.empty_star_component(&[first, absent]));
        assert!(!plan.empty_star_component(&[first, absent, [Var(0), fixed(40), Var(4)]]));
        assert!(!plan.empty_star_component(&[first, absent, [Var(1), fixed(40), Var(4)]]));
        assert!(!plan.empty_star_component(&[first, [Var(0), Var(2), Var(4)], free]));
        assert!(!plan.empty_star_component(&[first, [Var(0), fixed(21), Var(0)], free]));
        let mut too_many = vec![free; MAX_PATTERNS];
        too_many.extend([first, absent]);
        assert!(!plan.empty_star_component(&too_many));
    }

    #[test]
    fn interrupted_seek_does_not_certify_emptiness() {
        let graph = Triples::new(&[]);
        let stop = crate::Interrupt::new();
        stop.cancel();
        let plan = Bgp {
            interrupt: Some(&stop),
            ..test_plan(&graph)
        };
        let pats = [
            [Var(0), fixed(10), Var(1)],
            [Var(2), fixed(20), Var(0)],
            [Var(3), fixed(30), Var(4)],
        ];
        let error = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            plan.empty_star_component(&pats)
        }))
        .unwrap_err();
        assert!(error.is::<crate::Interrupted>());
    }
}
