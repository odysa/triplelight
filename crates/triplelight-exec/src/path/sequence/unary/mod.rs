//! A path with a BGP-bound endpoint and a constant contributes a
//! multiplicity, never new columns. Filter by its support while producing
//! the BGP. Restore its multiplicity only on complete bindings.
mod exceptions;
mod plan;
mod sparse;
mod support;

use super::super::{
    FastSet, Links, P, PathBuffer, Perm, Slot, TermId, TermPattern, UNBOUND, oriented,
    storage_failure,
};
use super::{Ctx, Endpoint, Ppe, Row, Scope, Snapshot, diagnostics::Diagnostics};
use crate::{sparql::TriplePattern, storage::Probe};
use plan::Plan;
use std::sync::OnceLock;
use support::{Edges, Support};

#[derive(Clone, Copy, PartialEq)]
enum Mode {
    Point,
    Tail,
    Bag,
    Both,
    Compact,
}

fn mode() -> Option<Mode> {
    static MODE: OnceLock<Option<Mode>> = OnceLock::new();
    *MODE.get_or_init(|| match std::env::var("TL_FACTOR_PATH").as_deref() {
        Ok("point") => Some(Mode::Point),
        Ok("tail") => Some(Mode::Tail),
        Ok("bag") => Some(Mode::Bag),
        Ok("both") => Some(Mode::Both),
        Ok("compact") => Some(Mode::Compact),
        _ => None,
    })
}

struct Factors<'a> {
    plan: Plan,
    support: Support<'a>,
    prefix: Edges<'a>,
    memo: PathBuffer<'a, (TermId, u128)>,
    calls: u64,
    hits: u64,
    traversed: u64,
}

impl<'a> Factors<'a> {
    fn new<S: Snapshot + ?Sized>(scope: &Scope<'a, S>, plan: Plan, target: TermId) -> Option<Self> {
        scope.check();
        let support = Support::build(scope, target, &plan)?;
        let mut memo = scope.list(size_of::<(TermId, u128)>() as u64);
        let n = scope
            .budget
            .map_or(2048, |b| (b.available() / 4096).min(2048) as usize);
        memo.stage_capacity(n)?;
        memo.values.resize(n, (UNBOUND, 0));
        Some(Self {
            plan,
            support,
            prefix: Edges::new(scope.graph),
            memo,
            calls: 0,
            hits: 0,
            traversed: 0,
        })
    }

    /// At most eight summands, each bounded by the number of distinct
    /// neighbors in one directed posting. This fits u128 for 64-bit IDs.
    fn weight(&mut self, x: TermId, check: impl Fn()) -> u128 {
        if self.calls.is_multiple_of(256) {
            check()
        }
        self.calls = self.calls.saturating_add(1);
        let slot = (x.0 ^ (x.0 >> 32)) as usize % self.memo.len().max(1);
        if let Some(&(id, weight)) = self.memo.get(slot)
            && id == x
        {
            self.hits = self.hits.saturating_add(1);
            return weight;
        }
        let mut weight = 0u128;
        for (link, test) in self.plan.terms() {
            let mut add = |y| {
                self.traversed = self.traversed.saturating_add(1);
                if self.traversed.is_multiple_of(256) {
                    check()
                }
                if self.support.accepts(y, test, &check) {
                    weight += 1
                }
            };
            if let Some(link) = link {
                self.prefix.visit(link, x, &mut add);
            } else {
                add(x);
            }
        }
        if let Some(entry) = self.memo.values.get_mut(slot) {
            *entry = (x, weight)
        }
        weight
    }

    fn counters(&self) -> [(&'static str, u64); 7] {
        [
            ("branches", self.plan.terms().len() as u64),
            ("support", self.support.size() as u64),
            ("support_probes", self.support.probes() as u64),
            ("slots", self.memo.len() as u64),
            ("calls", self.calls),
            ("hits", self.hits),
            ("terminal_tests", self.traversed),
        ]
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn expand_unary(
        &self,
        flat: &[TermId],
        key: usize,
        capacity: usize,
        mut weight: impl FnMut(TermId) -> u128,
    ) -> Option<Vec<Row>> {
        let mut out = self.list(self.row_bytes());
        out.stage_capacity(capacity)?;
        for row in flat.chunks_exact(self.vars.len()) {
            for _ in 0..weight(row[key]) {
                if out.len().is_multiple_of(4096) {
                    self.check()
                }
                out.stage(|| row.to_vec())?;
            }
        }
        self.check();
        Some(out.values)
    }

    // The caller proved an unbound singleton input and triple-term-free
    // patterns, and already tried the sparse star and support producers.
    pub(in crate::path) fn factor_unary(
        &self,
        patterns: &[TriplePattern],
        subject: &TermPattern,
        path: &Ppe,
        object: &TermPattern,
    ) -> Option<Vec<Row>> {
        let mode = mode()?;
        if patterns.len() > 2 {
            return None;
        }
        #[cfg(feature = "rdf-12")]
        if matches!(subject, TermPattern::Triple(_)) || matches!(object, TermPattern::Triple(_)) {
            return None;
        }
        let (key, target, reverse) = match (self.endpoint(subject)?, self.endpoint(object)?) {
            (Endpoint::Column(k), Endpoint::Term(t)) => (k, t, false),
            (Endpoint::Term(t), Endpoint::Column(k)) => (k, t, true),
            _ => return None,
        };
        if !patterns
            .iter()
            .any(|t| self.slots(t).contains(&Slot::Var(key)))
        {
            return None;
        }
        let p = self.resolve_path(path);
        let plan = Plan::compile(&p, reverse, mode)?;
        if !matches!(oriented(&p, reverse).0, P::Alt(..)) {
            // Retain the existing independent-product access path.
            match patterns {
                [_] => {}
                [a, b]
                    if self
                        .slots(a)
                        .iter()
                        .any(|v| matches!(v, Slot::Var(_)) && self.slots(b).contains(v)) => {}
                _ => return None,
            }
        }
        let mut trace = Diagnostics::factor();
        let check = || self.check();
        let boolean = plan.boolean();
        let attempt = || {
            on_data!(self, |graph| {
                let scope = Scope {
                    graph,
                    budget: self.budget,
                    interrupt: self.interrupt,
                };
                if mode != Mode::Point
                    && self.stats.is_none()
                    && !self.force_wide_tables
                    && !self.auto_wide_tables
                    && plan
                        .terms()
                        .all(|(_, end)| matches!(end, plan::Test::Edge(_)))
                {
                    let mut pats = [[Slot::Var(0); 3]; 2];
                    for (dest, t) in pats.iter_mut().zip(patterns) {
                        *dest = self.slots(t)
                    }
                    let template = self
                        .budget
                        .map(|b| b.try_charge((self.vars.len() as u64) * 8))
                        .transpose()
                        .ok()?;
                    if let Some(rows) = sparse::rows(
                        &scope,
                        &plan,
                        target,
                        key,
                        &pats[..patterns.len()],
                        &self.empty_row(),
                        &mut trace,
                    ) {
                        return Some(rows);
                    }
                    drop(template);
                }
                let mut factors = Factors::new(&scope, plan, target)?;
                let mut extra = exceptions::Capture::new(&scope, mode == Mode::Compact && !boolean);
                let flat = self.select_bgp_keys(patterns, key, |id| {
                    let weight = factors.weight(id, check);
                    extra.observe(id, weight);
                    weight != 0
                });
                let _flat = self
                    .budget
                    .map(|b| b.try_charge(flat.capacity() as u64 * 8))
                    .transpose()
                    .ok()?;
                let w = self.vars.len();
                let kept = flat.len() / w;
                let (rows, counters) = if let Some(index) = extra.finish(check) {
                    let counters = factors.counters();
                    drop(factors);
                    let total = index.total(&flat, w, key, check)?;
                    let rows =
                        self.expand_unary(&flat, key, total, |id| index.weight(id) as u128)?;
                    if let Some(tr) = &mut trace {
                        tr.note("exception_keys", index.keys());
                    }
                    (rows, counters)
                } else {
                    let rows = self.expand_unary(&flat, key, kept, |id| {
                        if boolean {
                            1
                        } else {
                            factors.weight(id, check)
                        }
                    })?;
                    if mode == Mode::Compact
                        && !boolean
                        && let Some(tr) = &mut trace
                    {
                        tr.note("exception_refused", true);
                    }
                    (rows, factors.counters())
                };
                if let Some(tr) = &mut trace {
                    for (name, value) in counters {
                        tr.note(name, value);
                    }
                    tr.note("survivors", kept);
                }
                Some(rows)
            })
        };
        // Only this attempt holds proof and memo space during production.
        // The BGP may have reached its ordinary memory guard while that
        // space was live. Its input is still the pristine empty binding.
        // Cancellation and storage failures always propagate.
        let result = if self.budget.is_some() {
            match std::panic::catch_unwind(std::panic::AssertUnwindSafe(attempt)) {
                Ok(rows) => rows,
                Err(stop) if stop.is::<crate::OverBudgetStop>() => None,
                Err(stop) => std::panic::resume_unwind(stop),
            }
        } else {
            attempt()
        };
        if let Some(tr) = trace {
            match &result {
                Some(rows) => tr.finish("path-factor", rows.len()),
                None => tr.finish("path-factor-decline", 0),
            }
        }
        result
    }
}

#[cfg(test)]
mod tests;
