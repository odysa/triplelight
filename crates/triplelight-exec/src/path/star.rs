//! An anchored test selects a sparse run of (center, leaf) pairs. The
//! other edges are read only for surviving centers. Preserve the ordinary
//! plan's nested-loop order, including duplicate projected witnesses and
//! greedy plans whose first sample disappears after applying the test.
mod mixed;

use super::{Ctx, Demand, GraphPattern, Pair, PathBuffer, Perm, Row, Slot, Snapshot, TermId, Walk};
use super::{first_edges, phase, plan_trace, storage_failure};
use crate::sparql::TriplePattern;
use crate::{UNBOUND, opt, pattern};

struct Spoke {
    order: Perm,
    p: TermId,
    leaf: Slot,
}

impl Spoke {
    /// Fix the center as the first key after the predicate. The star
    /// check has already excluded any shared leaves.
    fn compile(pat: [Slot; 3], center: usize) -> Option<Self> {
        let [s, Slot::Const(Some(p)), o] = pat else { return None };
        let (order, leaf) = if s == Slot::Var(center) { (Perm::Pso, o) }
            else if o == Slot::Var(center) { (Perm::Pos, s) }
            else { return None };
        if leaf == Slot::Var(center) || leaf == Slot::Const(None) { return None }
        Some(Self { order, p, leaf })
    }

    /// Ordered domain of centers. A constant leaf precedes the center in
    /// the prefix, while free leaves follow it and may repeat the center.
    fn centers(&self) -> (Perm, [TermId; 2], usize) {
        match self.leaf {
            Slot::Var(_) => (self.order, [self.p, UNBOUND], 1),
            Slot::Const(Some(x)) => {
                let reverse = if self.order == Perm::Pso { Perm::Pos } else { Perm::Pso };
                (reverse, [self.p, x], 2)
            }
            Slot::Const(None) => unreachable!(),
        }
    }

    fn starts_with_center(&self) -> bool {
        self.order == Perm::Pso || matches!(self.leaf, Slot::Const(_))
    }
}

struct Column<'a> {
    index: usize,
    slot: usize,
    ids: PathBuffer<'a, TermId>,
}

/// Each recursive step binds one independent leaf. Depth is bounded by
/// the small-plan cutoff, even when a center has enormous multiplicity.
fn replay(columns: &[Column<'_>], row: &mut Row, emit: &mut impl FnMut(&Row)) {
    if let Some((head, rest)) = columns.split_first() {
        for &x in head.ids.iter() {
            row[head.slot] = x;
            replay(rest, row, emit);
        }
    } else { emit(row) }
}

/// A single reverse lookup, costed against the shortest unrestricted arm.
struct Lookup {
    path: usize,
    predicate: TermId,
    anchor: TermId,
    walk: Walk,
    rows: u64,
}

/// One physical plan shared by the streaming pair and wider replay. The
/// selected edge controls access. Only the unfiltered plan controls order.
struct Star<'a> {
    center: usize,
    key: usize,
    selected: usize,
    spokes: Vec<Spoke>,
    order: Vec<usize>,
    row: Row,
    out: PathBuffer<'a, Row>,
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
        // Forced tables may have their own traversal order. Automatic
        // tables require a range filter, absent in this producer.
        if self.force_wide_tables || !(2..=opt::planner::MAX_RUNTIME_DP_PATTERNS).contains(&patterns.len()) { return None }
        let pats: Vec<_> = patterns.iter().map(|p| self.slots(p)).collect();
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let (star, lookup) = on_data!(self, |g| Star::plan(
            g, &pats, |i, k| self.suffix(paths[i]?, k),
            || self.planned_order(&pats, input, &Default::default()), || self.check(),
            || (input[0].clone(), self.list(self.row_bytes())),
        ))?;
        let mut test = if let Some(path) = paths[1 - lookup.path] {
            let GraphPattern::Path { subject, path, object } = path else { return None };
            let (slot, test) = self.membership_test(subject, path, object)?;
            if !pats.iter().any(|p| p.contains(&Slot::Var(slot))) { return None }
            Some((slot, test))
        } else { None };
        if star.is_empty() { return Some(Vec::new()) }
        let mut pairs = self.center_edges(lookup.predicate, lookup.anchor, lookup.walk, lookup.rows)?;
        if let Some(tr) = &mut trace {
            star.explain(tr);
            tr.note("tests", 1 + usize::from(test.is_some()));
            tr.note("edges", pairs.len());
        }
        let second = test.as_ref().map(|(slot, _)| *slot);
        let keep = |slot, id| test.as_mut().is_none_or(|(v, accept)| slot != *v || accept(id));
        let guard = |rows: u64| {
            self.check();
            if rows != 0 { self.fits(rows.saturating_mul(self.row_bytes())) }
        };
        let (out, strategy) = on_data!(self, |g| {
            star.run(g, &mut pairs.values, second, keep, || self.terms(), guard)
        });
        self.check();
        if let Some(tr) = trace { tr.finish(strategy, out.len()) }
        Some(out)
    }
}

impl<'a> Star<'a> {
    /// Compile the independent indexes and choose the cheaper restriction.
    /// Path resolution and the optional statistics order belong to the caller.
    fn plan<S: Snapshot + ?Sized>(
        g: &S, pats: &[[Slot; 3]], suffix: impl Fn(usize, usize) -> Option<(TermId, Walk)>,
        planned: impl FnOnce() -> Option<Vec<usize>>, check: impl Fn(),
        output: impl FnOnce() -> (Row, PathBuffer<'a, Row>),
    ) -> Option<(Self, Lookup)> {
        let count = |perm, prefix: &[TermId]| g.count(perm, prefix).unwrap_or_else(|e| storage_failure(e));
        let center = pattern::star_center(pats)?;
        let spokes: Vec<_> = pats.iter().map(|&pat| Spoke::compile(pat, center)).collect::<Option<_>>()?;
        // Either tested leaf can drive the probe. The first-hop degree
        // is an exact lower bound on the number of reachable keys.
        let mut best = None;
        let mut degree = u64::MAX;
        for (i, s) in spokes.iter().enumerate() {
            let (Perm::Pso, Slot::Var(k)) = (s.order, s.leaf) else { continue };
            for j in 0..2 {
                let Some((anchor, walk)) = suffix(j, k) else { continue };
                let direction = if walk.reverse { Perm::Pos } else { Perm::Pso };
                let n = walk.predicate.map_or(0, |q| count(direction, &[q, anchor]));
                if n < degree {
                    degree = n;
                    best = Some((i, j, k, anchor, walk));
                }
            }
        }
        let (selected, j, key, anchor, walk) = best?;
        let counts: Vec<_> = spokes.iter().map(|s| {
            let (perm, prefix, n) = s.centers();
            count(perm, &prefix[..n])
        }).collect();
        let rows = *counts.iter().min()?;
        if rows < 256 || degree > rows / 64 { return None }
        let order = match planned() {
            Some(order) if spokes[order[0]].starts_with_center() => order,
            Some(_) => return None,
            None => Self::prefix_order(g, &spokes, &counts, (rows / 64).min(4096), check)?,
        };
        let (row, out) = output();
        let lookup = Lookup { path: j, predicate: spokes[selected].p, anchor, walk, rows };
        let star = Self { center, key, selected, spokes, order, row, out };
        Some((star, lookup))
    }

    /// Reconstruct greedy tie breaks without evaluating any join. The
    /// first center still present after a prefix is the minimum of the
    /// intersection of its center domains. All later estimates use just
    /// that center, because the leaves are disjoint. An empty intersection
    /// proves the whole join empty. A depleted seek allowance declines.
    fn prefix_order<S: Snapshot + ?Sized>(
        g: &S, spokes: &[Spoke], counts: &[u64], mut allowance: u64, check: impl Fn(),
    ) -> Option<Vec<usize>> {
        let mut rest: Vec<_> = (0..spokes.len()).collect();
        let first = rest.iter().copied().min_by(|&a, &b| (counts[a] as f64).total_cmp(&(counts[b] as f64)))?;
        if !spokes[first].starts_with_center() { return None }
        let mut order = vec![rest.remove(first)];
        let mut center = UNBOUND;
        while rest.len() > 1 {
            // The previous center satisfies all but the newly added spoke.
            // Each jump invalidates earlier hits, then the probes cycle.
            let mut matched = order.len() - 1;
            for &i in order.iter().rev().cycle() {
                allowance = allowance.checked_sub(1)?;
                check();
                let (perm, prefix, n) = spokes[i].centers();
                let hit = g.seek(perm, &prefix[..n], center).unwrap_or_else(|e| storage_failure(e));
                let Some(next) = hit else { return Some(Vec::new()) };
                if next != center {
                    center = next;
                    matched = 0;
                }
                matched += 1;
                if matched == order.len() { break }
            }
            allowance = allowance.checked_sub(rest.len() as u64)?;
            let mut best = (0, f64::INFINITY);
            for (position, &i) in rest.iter().enumerate() {
                let s = &spokes[i];
                let degree = match s.leaf {
                    Slot::Var(_) => g.count(s.order, &[s.p, center]),
                    Slot::Const(Some(x)) => g.count(s.order, &[s.p, center, x]),
                    Slot::Const(None) => unreachable!(),
                }.unwrap_or_else(|e| storage_failure(e));
                if (degree as f64) < best.1 { best = (position, degree as f64) }
            }
            order.push(rest.remove(best.0));
        }
        order.extend(rest);
        Some(order)
    }

    /// An empty order is a proof that an unrestricted prefix is empty.
    fn is_empty(&self) -> bool { self.order.is_empty() }

    fn explain(&self, tr: &mut plan_trace::Trace) {
        tr.planned(&self.order, None);
        tr.note("first", self.order[0]);
        tr.note("probe", self.selected);
    }

    /// Filter a repeated test on the restricted key before partitioning the
    /// sorted pairs into centers. Only wider stars need a full product.
    fn run<S: Snapshot + ?Sized>(
        self, g: &S, pairs: &mut Vec<Pair>, second: Option<usize>, mut keep: impl FnMut(usize, TermId) -> bool,
        terms: impl Fn() -> PathBuffer<'a, TermId>, guard: impl Fn(u64),
    ) -> (Vec<Row>, &'static str) {
        if second == Some(self.key) { pairs.retain(|&(_, x)| keep(self.key, x)) }
        if self.spokes.len() == 2 {
            (self.stream_companion(g, pairs, keep, terms, || guard(0)), "path-star")
        } else {
            (self.replay_spokes(g, pairs, second, keep, terms, guard), "path-spokes")
        }
    }

    /// For two edges a single group cursor suffices. Stream a wide
    /// companion directly unless several outer keys require replay.
    fn stream_companion<S: Snapshot + ?Sized>(
        self, g: &S, pairs: &[Pair], mut keep: impl FnMut(usize, TermId) -> bool,
        terms: impl Fn() -> PathBuffer<'a, TermId>, check: impl Fn(),
    ) -> Vec<Row> {
        let (c, k) = (self.center, self.key);
        let spoke = &self.spokes[1 - self.selected];
        let outer = self.order[0] == self.selected;
        let (mut out, mut row) = (self.out, self.row);
        let mut cursor = g.probe(spoke.order);
        phase::bgp(|| for group in pairs.chunk_by(|a, b| a.0 == b.0) {
            check();
            let center = group[0].0;
            if !keep(c, center) { continue }
            row[c] = center;
            let mut emit = |key, value| {
                if out.len().is_multiple_of(4096) { check() }
                row[k] = key;
                if let Slot::Var(v) = spoke.leaf { row[v] = value }
                out.push(row.clone());
            };
            let prefix = [spoke.p, center];
            match spoke.leaf {
                Slot::Const(Some(x)) => {
                    if cursor.seek(&prefix, x).unwrap_or_else(|e| storage_failure(e)) == Some(x) {
                        for &(_, key) in group { emit(key, x) }
                    }
                }
                Slot::Var(v) if outer && group.len() > 1 => {
                    // The selected edge is outermost. Buffer only this
                    // center's accepted neighbors for the repeated keys.
                    let mut values = terms();
                    cursor.visit(&prefix, &mut |y| {
                        if values.len().is_multiple_of(4096) { check() }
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
        out.values
    }

    /// Buffer each distinct leaf run once for the current center. The
    /// relative position of the selected leaf still comes from the plan.
    fn replay_spokes<S: Snapshot + ?Sized>(
        self, g: &S, pairs: &[Pair], second: Option<usize>, mut keep: impl FnMut(usize, TermId) -> bool,
        terms: impl Fn() -> PathBuffer<'a, TermId>, guard: impl Fn(u64),
    ) -> Vec<Row> {
        let (center, selected) = (self.center, self.selected);
        let (spokes, order) = (&self.spokes, &self.order);
        let mut probes: Vec<_> = spokes.iter().map(|s| g.probe(s.order)).collect();
        let mut columns: Vec<_> = order.iter().filter_map(|&i| {
            let Slot::Var(slot) = spokes[i].leaf else { return None };
            Some(Column { index: i, slot, ids: terms() })
        }).collect();
        // Read a second restricted leaf before its siblings, but replay
        // its values at the original position in the nested-loop order.
        let mut reads: Vec<_> = (0..columns.len()).collect();
        if let Some(i) = columns.iter().position(|col| Some(col.slot) == second) { reads.swap(0, i) }
        let (mut out, mut row) = (self.out, self.row);
        phase::bgp(|| 'groups: for group in pairs.chunk_by(|a, b| a.0 == b.0) {
            guard(0);
            let c = group[0].0;
            if !keep(center, c) { continue }
            row[center] = c;
            // Reject a missing leaf before reading a potentially huge
            // neighboring run. A constant leaf contributes no column.
            for (i, s) in spokes.iter().enumerate() {
                if i == selected { continue }
                let from = match s.leaf { Slot::Const(Some(x)) => x, _ => UNBOUND };
                let y = probes[i].seek(&[s.p, c], from).unwrap_or_else(|e| storage_failure(e));
                if y.is_none() || (from != UNBOUND && y != Some(from)) { continue 'groups }
            }
            for &j in &reads {
                let col = &mut columns[j];
                col.ids.values.clear();
                if col.index == selected {
                    col.ids.extend(group.iter().map(|&(_, k)| k));
                } else {
                    let prefix = [spokes[col.index].p, c];
                    probes[col.index].visit(&prefix, &mut |x| {
                        if col.ids.len().is_multiple_of(4096) { guard(0) }
                        if keep(col.slot, x) { col.ids.push(x) }
                    }).unwrap_or_else(|e| storage_failure(e));
                }
                if col.ids.is_empty() { continue 'groups }
            }
            if out.charge.is_some() {
                let size = columns.iter().fold(1u64, |n, col| n.saturating_mul(col.ids.len() as u64));
                let spare = (out.values.capacity() - out.len()) as u64;
                guard(size.saturating_sub(spare));
            }
            replay(&columns, &mut row, &mut |answer| {
                if out.len().is_multiple_of(4096) { guard(0) }
                out.push(answer.clone());
            });
        });
        out.values
    }
}
