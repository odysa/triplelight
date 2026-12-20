//! A fixed-endpoint path at a star leaf can restrict both edges of a
//! two-edge star. Merge the matching leaf intervals in (center, leaf)
//! order, then read the other edge only for centers that survived.
//! A second anchored test can remove centers or leaves before expansion.
use super::{Ctx, Demand, GraphPattern, Pair, PathBuffer, Perm, Row, Slot, Snapshot, TermId, Walk};
use super::{first_edges, phase, plan_trace, storage_failure};
use crate::sparql::TriplePattern;

/// Index the other edge by the center. The leaf being tested must occur
/// only on its own edge. Each remaining slot is fixed or genuinely fresh.
fn companion(pat: [Slot; 3], center: usize, key: usize) -> Option<(Perm, TermId, Slot)> {
    let [s, Slot::Const(Some(q)), o] = pat else { return None };
    let (perm, other) = if s == Slot::Var(center) { (Perm::Pso, o) }
        else if o == Slot::Var(center) { (Perm::Pos, s) }
        else { return None };
    if other == Slot::Var(center) || other == Slot::Var(key) || other == Slot::Const(None) {
        return None;
    }
    Some((perm, q, other))
}

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    /// Bound both reverse search and edge probes by the smaller ordinary
    /// access path. A high-degree key can exhaust the probe allowance even
    /// when the reverse closure contains only one term.
    fn center_edges(
        &self, p: TermId, anchor: TermId, walk: Walk, rows: u64,
    ) -> Option<PathBuffer<'a, Pair>> {
        let mut keys = (rows / 64).min(1 << 18);
        let mut edges = (rows / 8).min(1 << 18);
        if let Some(b) = self.budget {
            keys = keys.min(b.available() / 128);
            edges = edges.min(b.available() / 128);
        }
        if keys < 4 { return None }
        let _work = self.reserve(keys * 64);
        let mut pairs = self.list(16);
        on_data!(self, |g| {
            let (mut ids, _) = walk.reachable(g, anchor, Demand::Complete(keys as usize), || self.check())?;
            // One popular key can cover most of the predicate. Decline
            // before opening a merge that would seek once per output.
            let mut index = g.probe(Perm::Pos);
            for &id in &ids {
                self.check();
                let n = index.count(&[p, id]).unwrap_or_else(|e| storage_failure(e));
                edges = edges.checked_sub(n)?;
            }
            first_edges(g, p, &mut ids, false, || self.check(), |s, k| {
                pairs.push((s, k));
                false
            });
        });
        Some(pairs)
    }

    pub(super) fn path_star(
        &self, patterns: &[TriplePattern], paths: [Option<&GraphPattern>; 2], input: &[Row],
    ) -> Option<Vec<Row>> {
        let [a, b] = patterns else { return None };
        // A forced table may choose a different traversal order. Automatic
        // table plans require a range filter, absent in this producer.
        if self.force_wide_tables { return None }
        let pats = [self.slots(a), self.slots(b)];
        // Either leaf can drive a doubly restricted star. A first-hop
        // degree is an exact lower bound on a simple closure's key count.
        let mut selected = None;
        let mut best = u64::MAX;
        for i in 0..2 {
            let [Slot::Var(c), Slot::Const(Some(_)), Slot::Var(k)] = pats[i] else { continue };
            if c == k || companion(pats[1 - i], c, k).is_none() { continue }
            for (j, &path) in paths.iter().enumerate() {
                let Some(path) = path else { continue };
                let Some((anchor, walk)) = self.suffix(path, k) else { continue };
                let direction = if walk.reverse { Perm::Pos } else { Perm::Pso };
                let degree = walk.predicate.map_or(0, |q| self.count(direction, &[q, anchor]));
                if degree < best {
                    selected = Some((i, j, anchor, walk));
                    best = degree;
                }
            }
        }
        let (i, j, anchor, walk) = selected?;
        let [Slot::Var(c), Slot::Const(Some(p)), Slot::Var(k)] = pats[i] else { unreachable!() };
        let (perm, q, other) = companion(pats[1 - i], c, k)?;
        let mut test = if let Some(other_path) = paths[1 - j] {
            let GraphPattern::Path { subject, path, object } = other_path else { return None };
            let (slot, keep) = self.membership_test(subject, path, object)?;
            if slot != c && slot != k && other != Slot::Var(slot) { return None }
            Some((slot, keep))
        } else { None };
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let mut counts = [0; 2];
        counts[i] = self.count(Perm::Pso, &[p]);
        counts[1 - i] = match other {
            Slot::Const(Some(x)) => self.count(if perm == Perm::Pso { Perm::Pos } else { Perm::Pso }, &[q, x]),
            Slot::Var(_) => self.count(Perm::Pso, &[q]),
            Slot::Const(None) => unreachable!(),
        };
        let rows = counts[0].min(counts[1]);
        if best > rows / 64 { return None }
        // Only two patterns, so the greedy planner needs no bound sample.
        let first = self.planned_order(&pats, input, &Default::default())
            .map_or_else(|| usize::from((counts[1] as f64) < counts[0] as f64), |order| order[0]);
        // An object center on a free leading edge would be in leaf order.
        if first != i && perm == Perm::Pos && matches!(other, Slot::Var(_)) { return None }
        let mut pairs = self.center_edges(p, anchor, walk, rows)?;
        if let Some(tr) = &mut trace {
            tr.note("first", first);
            tr.note("probe", i);
            tr.note("edges", pairs.len());
            tr.note("tests", 1 + usize::from(test.is_some()));
        }

        let mut keep = |slot, id| test.as_mut().is_none_or(|(v, accept)| slot != *v || accept(id));
        pairs.values.retain(|&(_, x)| keep(k, x));
        let mut out = self.list(self.row_bytes());
        let mut row = input[0].clone();
        let mut cursor = on_data!(self, |g| g.probe(perm));
        phase::bgp(|| for group in pairs.chunk_by(|a, b| a.0 == b.0) {
            self.check();
            let center = group[0].0;
            if !keep(c, center) { continue }
            row[c] = center;
            let mut emit = |key, value| {
                if out.len().is_multiple_of(4096) { self.check() }
                row[k] = key;
                if let Slot::Var(v) = other { row[v] = value }
                out.push(row.clone());
            };
            let prefix = [q, center];
            match other {
                Slot::Const(Some(x)) => {
                    if cursor.seek(&prefix, x).unwrap_or_else(|e| storage_failure(e)) == Some(x) {
                        for &(_, key) in group { emit(key, x) }
                    }
                }
                Slot::Var(v) if first == i && group.len() > 1 => {
                    // The selected edge is outermost. Buffer only this
                    // center's accepted neighbors for the repeated keys.
                    let mut values = self.terms();
                    cursor.visit(&prefix, &mut |y| {
                        if values.len().is_multiple_of(4096) { self.check() }
                        if keep(v, y) { values.push(y) }
                    }).unwrap_or_else(|e| storage_failure(e));
                    for &(_, key) in group {
                        for &y in values.iter() { emit(key, y) }
                    }
                }
                Slot::Var(v) => {
                    cursor.visit(&prefix, &mut |y| {
                        if keep(v, y) { for &(_, key) in group { emit(key, y) } }
                    }).unwrap_or_else(|e| storage_failure(e));
                }
                Slot::Const(None) => unreachable!(),
            }
        });
        self.check();
        if let Some(tr) = trace { tr.finish("path-star", out.len()) }
        Some(out.values)
    }
}
