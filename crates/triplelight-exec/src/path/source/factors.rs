//! A two-column closure is a selection on the producing BGP. A path
//! with one witness per pair can consume a product before its bindings
//! become rows. Keep the left-to-right order of the chosen index scans.
//! All state here is speculative until the last pair has been decided.

mod labels;
mod masks;

use masks::{Masks, Reuse};
use crate::{
    Ctx, Row, UNBOUND,
    bgp::choose_perm,
    model::{Perm, TermId},
    path::{Crj, crj::rectangle},
    pattern::Slot,
    sparql::{GraphPattern, TermPattern, TriplePattern},
    storage::Snapshot,
    storage_failure,
};
use std::sync::OnceLock;

#[derive(Copy, Clone)]
enum Policy {
    Adaptive,
    Filter,
    Masked(Reuse),
    Prefix { share: bool, online: bool },
    Count(rectangle::Strategy),
}

fn policy() -> Option<Policy> {
    static POLICY: OnceLock<Option<Policy>> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_CRJ_FACTOR").as_deref() {
        Ok("1") => Some(Policy::Filter),
        Ok("fan-online") => Some(Policy::Prefix { share: true, online: true }),
        Ok("fan-bag") => Some(Policy::Prefix { share: false, online: false }),
        Ok("fan-prefix") => Some(Policy::Prefix { share: true, online: false }),
        Ok("fan-single") => Some(Policy::Masked(Reuse::Singleton)),
        Ok("fan-exact") => Some(Policy::Masked(Reuse::Exact)),
        Ok("fan-restrict") => Some(Policy::Masked(Reuse::Restrict)),
        Ok("retire") => Some(Policy::Count(rectangle::Strategy::Retire)),
        Ok("hub") => Some(Policy::Count(rectangle::Strategy::Hub)),
        Ok("matching") => Some(Policy::Count(rectangle::Strategy::Matching)),
        Ok("two") => Some(Policy::Count(rectangle::Strategy::Two)),
        Ok("two_matched") => Some(Policy::Count(rectangle::Strategy::TwoMatched)),
        Err(std::env::VarError::NotPresent) if crate::path::crj::adaptive() => Some(Policy::Adaptive),
        _ => None,
    })
}

struct Demands<'a> {
    crj: Crj<'a>,
    source: usize,
    target: usize,
    count: usize,
}

impl Demands<'_> {
    fn test(&mut self, s: TermId, t: TermId) -> Option<bool> {
        self.count = self.count.checked_add(1)?;
        self.crj.test(s, t)
    }

    /// Replay the current center's own bindings in index order.
    /// A hit skips only identical Boolean decisions. No row, duplicate
    /// or center identifier is shared with an earlier group.
    fn square(
        &mut self, row: &mut Row, outer: usize, group: &[TermId],
        directory: Option<&mut Masks<'_>>, emit: &mut impl FnMut(&Row),
    ) -> Option<()> {
        let Some(cache) = directory.filter(|c| c.accepts(group.len())) else {
            return self.product(row, outer, group, group, emit);
        };
        let normal = outer == self.source;
        let inner = if normal { self.target } else { self.source };
        let count = self.count.checked_add(group.len() * group.len())?;
        let matches = cache.resolve(group, |x, y| {
            if normal { self.test(x, y) } else { self.test(y, x) }
        })?;
        self.count = count;
        for (i, j) in matches {
            row[outer] = group[i];
            row[inner] = group[j];
            emit(row);
        }
        Some(())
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

pub(super) fn axis(pattern: &[Slot; 3]) -> Option<(usize, Perm, [TermId; 2])> {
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
    pub(super) fn read_axis(&self, perm: Perm, key: [TermId; 2], n: usize) -> Option<Vec<TermId>> {
        let mut ids = Vec::new();
        ids.try_reserve_exact(n).ok()?;
        let mut valid = true;
        on_data!(self, |g| g.probe(perm))
            .visit(&key, &mut |v| {
                if ids.len().is_multiple_of(4096) {
                    self.check()
                }
                if ids.len() == n {
                    valid = false
                } else {
                    ids.push(v)
                }
            })
            .unwrap_or_else(|e| storage_failure(e));
        (valid && ids.len() == n).then_some(ids)
    }

    pub(super) fn demand_bgp(
        &self,
        patterns: &[TriplePattern],
        path: &GraphPattern,
        input: &[Row],
    ) -> Option<Vec<Row>> {
        if policy().is_none() || patterns.len() < 2 || rectangle::strip_slots().is_some() {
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
        };
        let result = if let Some(plan) = self.domain_plan(patterns, [source, target]) {
            self.domain_filter(plan, &input[0], &mut batch)
        } else {
            self.produce_demands(patterns, input, &mut batch)
        };
        batch.crj.finish_producer(batch.count, result.is_some());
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
                if let Some(Policy::Prefix { share, online }) = policy() {
                    let mut pending = batch.crj.factor_fan(x == s, share);
                    let mut project = |center, first, second| {
                        row[c] = center;
                        row[x] = first;
                        row[y] = second;
                        emit(&row);
                    };
                    on_data!(self, |g| fan(g, p, &mut group, |center, members| {
                        if online { pending.stream(center, members, &mut project) }
                        else { pending.append(center, members) }
                    }, || self.check()))?;
                    batch.count = pending.finish(&mut group, project)?;
                    return Some(out.values);
                }
                let mut masks = match policy() {
                    Some(Policy::Masked(reuse)) => Masks::new(reuse, self.budget),
                    _ => None,
                };
                let mut replay = |center: TermId, members: &[TermId]| {
                    row[c] = center;
                    batch.square(&mut row, x, members, masks.as_mut(), &mut emit)
                };
                let result = on_data!(self, |g| fan(g, p, &mut group, &mut replay, || self.check()));
                if let Some(masks) = masks {
                    batch.crj.record_masks(masks.summary());
                }
                result?;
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
                let left = self.read_axis(px, kx, sizes[0] as usize)?;
                let right = self.read_axis(py, ky, sizes[1] as usize)?;
                if sizes[0] <= sizes[1] {
                    batch.product(&mut row, x, &left, &right, &mut emit)?
                } else {
                    batch.product(&mut row, y, &right, &left, &mut emit)?
                }
                return Some(out.values);
            }
        }
        // Keep the regular parallel BGP producer intact. The predicate only
        // sees final candidates. Rejected rows never become owned bindings.
        let flat = self.eval_bgp_flat(patterns, vec![self.empty_row()], &[]);
        let _input = match self.budget {
            Some(b) => Some(b.try_charge(flat.capacity() as u64 * 8).ok()?),
            None => None,
        };
        let mut out = self.list(self.row_bytes());
        for (i, row) in flat.chunks_exact(self.vars.len()).enumerate() {
            if i.is_multiple_of(4096) {
                self.check()
            }
            if batch.test(row[s], row[t])? {
                out.push_with(|| row.to_vec());
            }
        }
        Some(out.values)
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Only a global, non-distinct COUNT(*) over an independent product
    /// can consume a cardinality certificate instead of individual rows.
    pub(crate) fn try_count_rectangle(&self, inner: &GraphPattern) -> Option<u64> {
        let GraphPattern::Join { left, right } = inner else {
            return None;
        };
        let policy = policy()?;
        if matches!(policy, Policy::Filter | Policy::Masked(_) | Policy::Prefix { .. }) { return None; }
        let GraphPattern::Bgp { patterns } = &**left else {
            return None;
        };
        let [a, b] = patterns.as_slice() else {
            return None;
        };
        if !crate::triple_term_free(patterns) {
            return None;
        }
        let GraphPattern::Path {
            subject: TermPattern::Variable(s),
            path,
            object: TermPattern::Variable(t),
        } = &**right
        else {
            return None;
        };
        let (s, t) = (self.var(s), self.var(t));
        if s == t {
            return None;
        }
        let x = axis(&self.slots(a))?;
        let y = axis(&self.slots(b))?;
        let [(_, p, k), (_, q, h)] = if (x.0, y.0) == (s, t) {
            [x, y]
        } else if (x.0, y.0) == (t, s) {
            [y, x]
        } else {
            return None;
        };
        let batch = self.crj_pairs(path)?;
        let (n, m) = (self.count(p, &k), self.count(q, &h));
        let slots = rectangle::strip_slots();
        let (strategy, slots) = match policy {
            Policy::Filter | Policy::Masked(_) | Policy::Prefix { .. } => return None,
            Policy::Count(strategy) => (strategy, slots),
            Policy::Adaptive => rectangle::select([n, m], self.budget.map_or(u64::MAX, |b| b.available()), slots),
        };
        rectangle::count_product(batch, [n, m], strategy, slots, || {
            let sources = self.read_axis(p, k, n.try_into().ok()?)?;
            let targets = self.read_axis(q, h, m.try_into().ok()?)?;
            Some([sources, targets])
        })
    }
}
