//! A two-column closure is a selection on the producing BGP. A path
//! with one witness per pair can consume a product before its bindings
//! become rows. Keep the left-to-right order of the chosen index scans.
//! All state here is speculative until the last pair has been decided.

mod labels;

use crate::{
    Ctx, Row, UNBOUND,
    bgp::choose_perm,
    model::{Perm, TermId},
    path::{Crj, crj::{FanPlan, Reuse, rectangle}},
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
    Prefix(FanPlan),
    Rescan(bool),
    Count(rectangle::Strategy),
}

fn policy() -> Option<Policy> {
    static POLICY: OnceLock<Option<Policy>> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_CRJ_FACTOR").as_deref() {
        Ok("1") => Some(Policy::Filter),
        Ok("fan-rescan") => Some(Policy::Rescan(true)),
        Ok("fan-rescan-all") => Some(Policy::Rescan(false)),
        Ok("fan-online") => Some(Policy::Prefix(FanPlan::Online)),
        Ok("fan-bag") => Some(Policy::Prefix(FanPlan::Bag)),
        Ok("fan-prefix") => Some(Policy::Prefix(FanPlan::Prefix)),
        Ok("fan-single") => Some(Policy::Masked(Reuse::Singleton)),
        Ok("fan-exact") => Some(Policy::Masked(Reuse::Exact)),
        Ok("fan-restrict") => Some(Policy::Masked(Reuse::Restrict)),
        Ok("contact-frontier") => Some(Policy::Count(rectangle::Strategy::ContactFrontier)),
        Ok("contact-pivot") => Some(Policy::Count(rectangle::Strategy::ContactPivot)),
        Ok("contact-double") => Some(Policy::Count(rectangle::Strategy::ContactDouble)),
        Ok("contact-prefix") => Some(Policy::Count(rectangle::Strategy::ContactPrefix)),
        Ok("contact-universal") => Some(Policy::Count(rectangle::Strategy::ContactUniversal)),
        Ok("contact-dense") => Some(Policy::Count(rectangle::Strategy::ContactDense)),
        Ok("contact-runs") => Some(Policy::Count(rectangle::Strategy::ContactRuns)),
        Ok("contact-bits") => Some(Policy::Count(rectangle::Strategy::ContactBits)),
        Ok("contact-cache") => Some(Policy::Count(rectangle::Strategy::ContactCache)),
        Ok("contact-branch") => Some(Policy::Count(rectangle::Strategy::ContactBranch)),
        Ok("contact-fold") => Some(Policy::Count(rectangle::Strategy::ContactFold)),
        Ok("contact-switch") => Some(Policy::Count(rectangle::Strategy::ContactSwitch)),
        Ok("contact-retire") => Some(Policy::Count(rectangle::Strategy::ContactRetire)),
        Ok("contact-forecast") => Some(Policy::Count(rectangle::Strategy::ContactForecast)),
        Ok("contact-rent") => Some(Policy::Count(rectangle::Strategy::ContactRent)),
        Ok("contact-paid") => Some(Policy::Count(rectangle::Strategy::ContactPaid)),
        Ok("contact-replay") => Some(Policy::Count(rectangle::Strategy::ContactReplay)),
        Ok("contact-full") => Some(Policy::Count(rectangle::Strategy::ContactFull)),
        Ok("contact-restore") => Some(Policy::Count(rectangle::Strategy::ContactRestore)),
        Ok("contact-sorted") => Some(Policy::Count(rectangle::Strategy::ContactSorted)),
        Ok("contact-window") => Some(Policy::Count(rectangle::Strategy::ContactWindow)),
        Ok("contact-compact") => Some(Policy::Count(rectangle::Strategy::ContactCompact)),
        Ok("contact-reclaim") => Some(Policy::Count(rectangle::Strategy::ContactReclaim)),
        Ok("contact-stream") => Some(Policy::Count(rectangle::Strategy::ContactStream)),
        Ok("contact-trim") => Some(Policy::Count(rectangle::Strategy::ContactTrim)),
        Ok("contact-robin") => Some(Policy::Count(rectangle::Strategy::ContactRobin)),
        Ok("contact-saturate") => Some(Policy::Count(rectangle::Strategy::ContactSaturate)),
        Ok("contact-points") => Some(Policy::Count(rectangle::Strategy::ContactPoints)),
        Ok("contact-labels") => Some(Policy::Count(rectangle::Strategy::ContactLabels)),
        Ok("contact-mixed") => Some(Policy::Count(rectangle::Strategy::ContactMixed)),
        Ok("contact-park") => Some(Policy::Count(rectangle::Strategy::ContactPark)),
        Ok("contact-thread") => Some(Policy::Count(rectangle::Strategy::ContactThread)),
        Ok("contact-wide") => Some(Policy::Count(rectangle::Strategy::ContactWide)),
        Ok("contact-twin") => Some(Policy::Count(rectangle::Strategy::ContactTwin)),
        Ok("contact-recover") => Some(Policy::Count(rectangle::Strategy::ContactRecover)),
        Ok("contact-groups") => Some(Policy::Count(rectangle::Strategy::ContactGroups)),
        Ok("contact-live") => Some(Policy::Count(rectangle::Strategy::ContactLive)),
        Ok("contact") => Some(Policy::Count(rectangle::Strategy::Contact)),
        Ok("cells") => Some(Policy::Count(rectangle::Strategy::Cells)),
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
        if let [a,b] = patterns
            && self.stats.is_none()
            && !self.force_wide_tables
            && !self.auto_wide_tables
            && let (
                [Slot::Var(c), Slot::Const(Some(p)), Slot::Var(x)],
                [Slot::Var(d), Slot::Const(Some(q)), Slot::Var(y)],
            ) = (self.slots(a), self.slots(b))
            && c == d && p == q && c != x && c != y
            && ((x == source && y == target) || (x == target && y == source))
        {
            return self.filtered_fan(p, [c,x,y], &input[0], batch)
        }
        let result = if let Some(plan) = self.domain_plan(patterns, [source, target]) {
            self.domain_filter(plan, &input[0], &mut batch)
        } else {
            self.produce_demands(patterns, input, &mut batch)
        };
        batch.crj.finish_producer(batch.count, result.is_some());
        result
    }

    fn filtered_fan(
        &self,
        predicate: TermId,
        [c,x,y]: [usize;3],
        initial: &Row,
        mut batch: Demands<'_>,
    ) -> Option<Vec<Row>> {
        let limit = self.budget.map_or(65536, |b| (b.available() / 128).min(65536)) as usize;
        let _held = self.reserve(limit as u64 * 8);
        let mut group = Vec::with_capacity(limit);
        let mut out = self.list(self.row_bytes());
        let mut row = initial.clone();
        let normal = x == batch.source;
        let mut emit = |center, first, second| {
            row[c] = center;
            row[x] = first;
            row[y] = second;
            out.push_with(|| row.clone());
        };
        let scan = |scratch: &mut Vec<TermId>, visit: &mut dyn FnMut(TermId, &[TermId]) -> Option<()>| {
            on_data!(self, |g| fan(g, predicate, scratch, visit, || self.check()))
        };
        let result = match policy()? {
            Policy::Rescan(share) => {
                batch.crj.rescan_fan(share, normal, |visit| {
                    group.clear();
                    scan(&mut group, visit)
                }, emit)?;
                return Some(out.values);
            }
            Policy::Prefix(plan) => batch.crj.prefixed_fan(plan, normal, &mut group, scan, emit),
            Policy::Masked(reuse) => batch.crj.masked_fan(reuse, self.budget, normal,
                |visit| scan(&mut group, visit), emit),
            _ => {
                let result = scan(&mut group, &mut |center, members| {
                    for &a in members {
                        for &b in members {
                            let (s,t) = if normal { (a,b) } else { (b,a) };
                            if batch.test(s,t)? { emit(center, a, b) }
                        }
                    }
                    Some(())
                });
                result.map(|_| batch.count)
            }
        };
        batch.crj.finish_producer(result.unwrap_or(batch.count), result.is_some());
        result.map(|_| out.values)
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
    pub(crate) fn try_count_rectangle<E: crate::path::EndpointFactor>(
        &self,
        inner: &GraphPattern,
        produce: impl FnOnce(&[TriplePattern], [usize; 2]) -> Option<[E; 2]>,
    ) -> Option<u64> {
        let GraphPattern::Join { left, right } = inner else {
            return None;
        };
        let policy = policy()?;
        if matches!(policy, Policy::Filter | Policy::Masked(_) | Policy::Prefix(_) | Policy::Rescan(_)) { return None; }
        let GraphPattern::Bgp { patterns } = &**left else {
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
        let slots = rectangle::strip_slots();
        let plan = |lengths| match policy {
            Policy::Count(strategy) => Some((strategy, slots)),
            Policy::Adaptive => Some(rectangle::select(lengths, self.budget.map_or(u64::MAX, |b| b.available()), slots)),
            _ => None,
        };
        if let Some(sweep) = rectangle::sweep() {
            let batch = self.crj_pairs(path)?;
            let input = rectangle::Weighted::new(produce(patterns, [s, t])?)?;
            let (strategy, slots) = plan(input.lengths())?;
            let available = self.budget.map(|b| b.available());
            return on_data!(self, |g| input.count(g, batch, sweep, strategy, slots, available));
        }
        let [a, b] = patterns.as_slice() else { return None; };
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
        let (strategy, slots) = plan([n, m])?;
        rectangle::count_product(batch, [n, m], strategy, slots, || {
            let sources = self.read_axis(p, k, n.try_into().ok()?)?;
            let targets = self.read_axis(q, h, m.try_into().ok()?)?;
            Some([sources, targets])
        })
    }
}
