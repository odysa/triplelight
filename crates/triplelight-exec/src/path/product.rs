//! A fixed-endpoint closure selects one column of a Cartesian product.
//! Count the surviving edges before reading the independent factors. A
//! missing key can prove the product empty even if a single factor would
//! exceed the budget. Otherwise retain each factor once and generate the
//! original nested-loop order directly into the answer.
use super::{Ctx, Demand, FastSet, GraphPattern, Pair, Perm, Row, Slot, Snapshot, TermId};
use super::{phase, plan_trace, storage_failure};
use crate::bgp::choose_perm;
use crate::sparql::TriplePattern;

/// One axis per disjoint triple pattern. The selected edge is ordered by
/// (subject, object), regardless of which side supplies the lookup key.
enum Axis {
    Edge { s: usize, o: usize, pairs: Vec<Pair> },
    Interval { slots: Vec<usize>, ids: Vec<TermId> },
}

fn interval(pattern: &[Slot; 3]) -> (Perm, [TermId; 3], usize) {
    choose_perm(&pattern.map(|slot| match slot { Slot::Const(id) => id, Slot::Var(_) => None }))
}

impl Axis {
    fn read<G: Snapshot + ?Sized>(
        graph: &G, pat: &[Slot; 3], capacity: usize, check: impl Fn(),
    ) -> Self {
        let (perm, prefix, n) = interval(pat);
        let slots: Vec<_> = perm.order().into_iter().filter_map(|i| match pat[i] {
            Slot::Var(v) => Some(v), _ => None,
        }).collect();
        let mut ids = Vec::with_capacity(capacity * slots.len());
        for batch in graph.scan(perm, &prefix[..n]) {
            check();
            let b = batch.unwrap_or_else(|e| storage_failure(e));
            for i in 0..b.len() {
                for col in &b.cols[n..] { ids.push(col[i]) }
            }
        }
        Self::Interval { slots, ids }
    }

    fn bind(&self, row: &mut Row, i: usize) -> bool {
        match self {
            Self::Edge { s, o, pairs } => {
                let Some(&(a, b)) = pairs.get(i) else { return false };
                row[*s] = a;
                row[*o] = b;
            }
            Self::Interval { slots, ids } => {
                let start = i * slots.len();
                if start == ids.len() { return false }
                for (&v, &x) in slots.iter().zip(&ids[start..]) { row[v] = x }
            }
        }
        true
    }

    /// A mixed product crosses an existing star with one compact axis.
    /// Keep the two loop orders explicit, including equal projected rows.
    fn cross(&self, mut rows: Vec<Row>, count: usize, first: bool, capacity: usize, check: impl Fn()) -> Option<Vec<Row>> {
        if count == 1 {
            // A singleton only fills disjoint slots. Keep the original
            // row buffers and bind the same tuple into every one.
            for (i, row) in rows.iter_mut().enumerate() {
                if i.is_multiple_of(4096) { check() }
                if !self.bind(row, 0) { return None }
            }
            return Some(rows);
        }
        let mut out = Vec::with_capacity(capacity);
        let mut emit = |source: &Row, i| {
            if out.len().is_multiple_of(4096) { check() }
            let mut row = source.clone();
            if !self.bind(&mut row, i) { return None }
            out.push(row);
            Some(())
        };
        if first {
            for i in 0..count { for row in &rows { emit(row, i)? } }
        } else {
            for row in &rows { for i in 0..count { emit(row, i)? } }
        }
        Some(out)
    }

    fn expand(axes: &[Self], mut row: Row, size: usize, check: impl Fn()) -> Vec<Row> {
        let mut positions = vec![0; axes.len()];
        let mut out = Vec::with_capacity(size);
        for axis in axes {
            if !axis.bind(&mut row, 0) { return out }
        }
        loop {
            if out.len().is_multiple_of(4096) { check() }
            out.push(row.clone());
            let advanced = axes.iter().zip(&mut positions).rev().any(|(axis, i)| {
                *i += 1;
                if axis.bind(&mut row, *i) { return true }
                *i = 0;
                axis.bind(&mut row, 0);
                false
            });
            if !advanced { break }
        }
        out
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The star has already been restricted. Read its disjoint interval
    /// once, replaying both factors in their original nested-loop order.
    pub(super) fn attach_interval(
        &self, pattern: &[Slot; 3], count: u64, rows: Vec<Row>, first: bool,
    ) -> Option<Vec<Row>> {
        let size = usize::try_from(count).ok()?.checked_mul(rows.len())?;
        if size > isize::MAX as usize / size_of::<Row>() { return None }
        let width = 3 - interval(pattern).2;
        let axis_bytes = count.saturating_mul(8 * width as u64);
        let additional = if count == 1 { 0 } else { size as u64 };
        let bytes = (rows.capacity() as u64).saturating_add(additional).saturating_mul(self.row_bytes());
        let _live = self.reserve(bytes.saturating_add(axis_bytes));
        let reserve = |n: usize| if self.budget.is_some() { n } else { n.min(4096) };
        let n = count as usize;
        let axis = on_data!(self, |g| Axis::read(g, pattern, reserve(n), || self.check()));
        axis.cross(rows, n, first, reserve(size), || self.check())
    }

    pub(super) fn path_product(
        &self, patterns: &[TriplePattern], input: &[Row], key: usize, right: &GraphPattern,
    ) -> Option<Vec<Row>> {
        // The caller has checked for one empty input and no triple terms.
        // Repeated variables would turn an axis into a join or an equality.
        if patterns.len() < 2 || self.vars.len() <= patterns.len() { return None }
        let pats: Vec<_> = patterns.iter().map(|p| self.slots(p)).collect();
        let mut vars = FastSet::default();
        for pat in &pats {
            let before = vars.len();
            for &slot in pat {
                match slot {
                    Slot::Var(v) if vars.insert(v) => {}
                    Slot::Const(Some(_)) => {}
                    _ => return None,
                }
            }
            if vars.len() == before { return None }
        }
        let edge = pats.iter().position(|p| p.contains(&Slot::Var(key)))?;
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = pats[edge] else { return None };
        let (anchor, tail) = self.suffix(right, key)?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let counts: Vec<_> = pats.iter().map(|pat| {
            let (perm, prefix, n) = interval(pat);
            self.count(perm, &prefix[..n])
        }).collect();
        if counts.contains(&0) { return Some(Vec::new()) }

        // Use the same sparse-probe threshold as the one-edge semijoin.
        let mut cap = (counts[edge] / 64).min(1 << 18);
        if let Some(b) = self.budget { cap = cap.min(b.available() / 128) }
        if cap < 4 { return None }
        let mut live = self.reserve(64 * cap);
        let (mut keys, _) = on_data!(self, |g| tail.reachable(g, anchor, Demand::Complete(cap as usize), || self.check()))?;
        keys.sort_unstable();
        let perm = if key == s { Perm::Pso } else { Perm::Pos };
        let mut index = on_data!(self, |g| g.probe(perm));
        let mut hits = 0u64;
        for &x in &keys {
            self.check();
            hits = hits.saturating_add(index.count(&[p, x]).unwrap_or_else(|e| storage_failure(e)));
        }
        if let Some(tr) = &mut trace {
            tr.note("keys", keys.len());
            tr.note("edges", counts[edge]);
            tr.note("accepted", hits);
        }
        if hits == 0 {
            if let Some(tr) = trace { tr.finish("path-product", 0) }
            return Some(Vec::new());
        }

        let mut size = hits;
        let mut work = hits.saturating_mul(16);
        for (i, &n) in counts.iter().enumerate() {
            if i == edge { continue }
            size = size.saturating_mul(n);
            work = work.saturating_add(n.saturating_mul(8 * (3 - interval(&pats[i]).2) as u64));
        }
        let bytes = work.saturating_add(size.saturating_mul(self.row_bytes()));
        // The key vector is released before reading any other factor.
        Self::resize(&mut live, bytes.max(hits.saturating_add(keys.len() as u64).saturating_mul(16)));
        if hits > (counts[edge] / 8).min(1 << 18) { return None }
        let size = usize::try_from(size).ok()?;
        if size > isize::MAX as usize / size_of::<Row>() { return None }

        // The cost planner sees the original cardinalities. Greedy
        // selection on disjoint variables uses only exact prefix counts,
        // with the same cross-product penalty for all remaining patterns.
        let order = self.planned_order(&pats, input, &Default::default()).unwrap_or_else(|| {
            let mut order: Vec<_> = (0..pats.len()).collect();
            let score = |i: usize| counts[i] as f64;
            let first = order.iter().copied().min_by(|&a, &b| score(a).total_cmp(&score(b))).unwrap();
            order[..=first].rotate_right(1);
            order[1..].sort_by(|&a, &b| (score(a) * 1e6).total_cmp(&(score(b) * 1e6)));
            order
        });
        // Without a reservation start with at most one scan batch. A
        // cancellation can arrive long before all combinations are read.
        let capacity = |n: usize| if self.budget.is_some() { n } else { n.min(4096) };
        let rows = phase::bgp(|| {
            let mut pairs = Vec::with_capacity(hits as usize);
            for &x in &keys {
                self.check();
                index.visit(&[p, x], &mut |y| {
                    if pairs.len().is_multiple_of(4096) { self.check() }
                    pairs.push(if key == s { (x, y) } else { (y, x) });
                }).unwrap_or_else(|e| storage_failure(e));
            }
            drop(keys);
            if key == o { pairs.sort_unstable() }
            let axes: Vec<_> = order.into_iter().map(|i| if i == edge {
                Axis::Edge { s, o, pairs: std::mem::take(&mut pairs) }
            } else {
                on_data!(self, |g| Axis::read(g, &pats[i], capacity(counts[i] as usize), || self.check()))
            }).collect();
            Axis::expand(&axes, input[0].clone(), capacity(size), || self.check())
        });
        self.check();
        if let Some(tr) = trace { tr.finish("path-product", rows.len()) }
        Some(rows)
    }
}
