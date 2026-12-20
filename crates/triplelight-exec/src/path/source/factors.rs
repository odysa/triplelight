//! A two-column closure is a selection on the producing BGP. A path
//! with one witness per pair can consume a product before its bindings
//! become rows. Keep the left-to-right order of the chosen index scans.
//! All state here is speculative until the last pair has been decided.
use crate::{
    Ctx, Row, UNBOUND,
    bgp::choose_perm,
    model::{Perm, TermId},
    path::Crj,
    pattern::Slot,
    sparql::{GraphPattern, TermPattern, TriplePattern},
    storage::Snapshot,
    storage_failure,
};
use std::sync::OnceLock;

fn enabled() -> bool {
    static ON: OnceLock<bool> = OnceLock::new();
    *ON.get_or_init(|| std::env::var("TL_CRJ_FACTOR").as_deref() == Ok("1"))
}

struct Demands<'a> {
    crj: Crj<'a>,
    source: usize,
    target: usize,
    count: usize,
    failed: bool,
}

impl Demands<'_> {
    fn test(&mut self, s: TermId, t: TermId) -> Option<bool> {
        self.count = self.count.checked_add(1)?;
        let result = self.crj.test(s, t);
        self.failed |= result.is_none();
        result
    }

    fn product(
        &mut self,
        row: &mut Row,
        outer: usize,
        first: &[TermId],
        second: &[TermId],
        emit: &mut impl FnMut(&Row),
    ) -> Option<()> {
        let inner = if outer == self.source {
            self.target
        } else {
            self.source
        };
        for &a in first {
            row[outer] = a;
            for &b in second {
                row[inner] = b;
                if self.test(row[self.source], row[self.target])? {
                    emit(row)
                }
            }
        }
        Some(())
    }
}

/// A two-arm fan with the same predicate in both roles uses one PSO scan.
/// Each group of k neighbors produces k² demands, including the diagonal.
/// No template is sorted by its object. The index already supplies that order.
fn fan<G: Snapshot + ?Sized>(
    g: &G,
    predicate: TermId,
    group: &mut Vec<TermId>,
    mut emit: impl FnMut(TermId, &[TermId]) -> Option<()>,
    check: impl Fn(),
) -> Option<()> {
    let mut center = UNBOUND;
    for batch in g.scan(Perm::Pso, &[predicate]) {
        check();
        let b = batch.unwrap_or_else(|e| storage_failure(e));
        for i in 0..b.len() {
            let key = b.cols[1][i];
            if key != center {
                if !group.is_empty() {
                    emit(center, group)?
                }
                group.clear();
                center = key;
            }
            if group.len() == group.capacity() {
                return None;
            }
            group.push(b.cols[2][i]);
        }
    }
    if !group.is_empty() {
        emit(center, group)?
    }
    Some(())
}

fn axis(pattern: &[Slot; 3]) -> Option<(usize, Perm, [TermId; 2])> {
    let (perm, prefix, n) = choose_perm(&pattern.map(|s| match s {
        Slot::Const(v) => v,
        _ => None,
    }));
    if n != 2 {
        return None;
    }
    let Slot::Var(slot) = pattern[perm.order()[2]] else {
        return None;
    };
    Some((slot, perm, [prefix[0], prefix[1]]))
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn demand_bgp(
        &self,
        patterns: &[TriplePattern],
        path: &GraphPattern,
        input: &[Row],
    ) -> Option<Vec<Row>> {
        if !enabled() || patterns.len() < 2 {
            return None;
        }
        let GraphPattern::Path {
            subject: TermPattern::Variable(s),
            path,
            object: TermPattern::Variable(t),
        } = path
        else {
            return None;
        };
        let (source, target) = (self.var(s), self.var(t));
        if source == target {
            return None;
        }
        let binds = |slot| {
            patterns
                .iter()
                .any(|p| self.slots(p).contains(&Slot::Var(slot)))
        };
        if !binds(source) || !binds(target) {
            return None;
        }
        let mut batch = Demands {
            crj: self.crj_pairs(path)?,
            source,
            target,
            count: 0,
            failed: false,
        };
        let result = self.produce_demands(patterns, input, &mut batch);
        batch.crj.finish(batch.count);
        result
    }

    fn produce_demands(
        &self,
        patterns: &[TriplePattern],
        input: &[Row],
        batch: &mut Demands<'_>,
    ) -> Option<Vec<Row>> {
        let (s, t) = (batch.source, batch.target);
        if let [a, b] = patterns
            && self.stats.is_none()
            && !self.force_wide_tables
            && !self.auto_wide_tables
        {
            let (a, b) = (self.slots(a), self.slots(b));
            let endpoints = |x, y| (x == s && y == t) || (x == t && y == s);
            let mut out = self.list(self.row_bytes());
            let mut row = input[0].clone();
            let mut emit = |r: &Row| out.push_with(|| r.clone());
            if let (
                [Slot::Var(c), Slot::Const(Some(p)), Slot::Var(x)],
                [Slot::Var(d), Slot::Const(Some(q)), Slot::Var(y)],
            ) = (a, b)
                && c == d
                && p == q
                && c != x
                && c != y
                && endpoints(x, y)
            {
                let limit = self
                    .budget
                    .map_or(65536, |b| (b.available() / 128).min(65536))
                    as usize;
                let _held = self.reserve(limit as u64 * 8);
                let mut group = Vec::with_capacity(limit);
                let mut replay = |center: TermId, members: &[TermId]| {
                    row[c] = center;
                    batch.product(&mut row, x, members, members, &mut emit)
                };
                on_data!(self, |g| fan(g, p, &mut group, &mut replay, || self
                    .check()))?;
                return Some(out.values);
            }
            if let (Some((x, px, kx)), Some((y, py, ky))) = (axis(&a), axis(&b))
                && endpoints(x, y)
            {
                let sizes = [self.count(px, &kx), self.count(py, &ky)];
                let total = sizes[0].checked_add(sizes[1])?;
                if total > 1 << 24 || self.budget.is_some_and(|b| total > b.available() / 16) {
                    return None;
                }
                let _held = self.reserve(total * 8);
                let read = |perm, key, n| {
                    let mut ids = Vec::with_capacity(n);
                    on_data!(self, |g| g.probe(perm))
                        .visit(&key, &mut |v| {
                            if ids.len().is_multiple_of(4096) {
                                self.check()
                            }
                            ids.push(v)
                        })
                        .unwrap_or_else(|e| storage_failure(e));
                    ids
                };
                let left = read(px, kx, sizes[0] as usize);
                let right = read(py, ky, sizes[1] as usize);
                if sizes[0] <= sizes[1] {
                    batch.product(&mut row, x, &left, &right, &mut emit)?
                } else {
                    batch.product(&mut row, y, &right, &left, &mut emit)?
                }
                return Some(out.values);
            }
        }
        let flat =
            self.select_bgp_pairs(patterns, [s, t], |a, b| batch.test(a, b).unwrap_or(false));
        if batch.failed {
            return None;
        }
        let _input = self.reserve(flat.capacity() as u64 * 8);
        let mut out = self.list(self.row_bytes());
        for (i, row) in flat.chunks_exact(self.vars.len()).enumerate() {
            if i.is_multiple_of(4096) {
                self.check()
            }
            out.push_with(|| row.to_vec());
        }
        Some(out.values)
    }
}
