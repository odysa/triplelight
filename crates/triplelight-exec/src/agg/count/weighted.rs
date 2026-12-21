//! One sorted weighted relation feeds both grouped COUNT and a path's
//! independent endpoint domains. Eliminate unobserved variables before
//! materializing any result rows. Unsupported shapes and allocation refusals
//! leave the original input untouched for the normal physical plan.
mod decomposition;

use super::Count;
use crate::{
    Ctx, MemoryBudget, Reservation, Row,
    model::TermId,
    opt::{
        Stats,
        representation::{Decision, Operator, Outcome, Policy, Star},
    },
    plan_trace,
    sparql::{AggregateExpression, GraphPattern, TriplePattern},
    storage::Snapshot,
    storage_failure, triple_term_free,
};
use decomposition::{Evaluation, MAX_SLOTS, Relation};
use std::sync::OnceLock;
use triplelight_rdf::Variable;

fn policy() -> Policy {
    static POLICY: OnceLock<Policy> = OnceLock::new();
    *POLICY.get_or_init(|| {
        std::env::var("TL_FACTOR_COUNT")
            .ok()
            .and_then(|v| Policy::parse(&v))
            .unwrap_or(Policy::Off)
    })
}

/// A factor is a set of strictly ordered keys and their positive bag
/// multiplicities. A consumer can iterate repeatedly without expanding it.
/// Its query reservation stays live for the whole borrow.
pub(crate) struct WeightedFactor<'a> {
    values: Buffer<'a, (TermId, u64)>,
    mass: u128,
}

impl WeightedFactor<'_> {
    pub(crate) fn entries(&self) -> impl ExactSizeIterator<Item = (TermId, u64)> + Clone + '_ {
        self.values.iter()
    }

    /// The sum fits exactly because there are at most usize::MAX weights
    /// of at most u64::MAX each. Narrow only at a consumer that requires it.
    pub(crate) fn mass(&self) -> u128 {
        self.mass
    }
}

struct Buffer<'a, T> {
    items: Vec<T>,
    held: Option<Reservation<'a>>,
}

impl<'a, T> Buffer<'a, T> {
    fn new(budget: Option<&'a MemoryBudget>) -> Option<Self> {
        Some(Self {
            items: Vec::new(),
            held: budget.map(|b| b.try_charge(0)).transpose().ok()?,
        })
    }

    fn iter(&self) -> impl ExactSizeIterator<Item = T> + Clone + '_
    where
        T: Copy,
    {
        self.items.iter().copied()
    }

    fn push(&mut self, item: T) -> Option<()> {
        let old = self.items.capacity();
        if old == self.items.len() {
            // Include a simultaneous old and new allocation during growth.
            let cap = old.checked_mul(2)?.max(8);
            let bytes = |n: usize| n.checked_mul(size_of::<T>()).map(|x| x as u64);
            if let Some(r) = &mut self.held {
                r.try_resize(bytes(old.checked_add(cap)?)?).ok()?;
            }
            self.items.try_reserve_exact(cap - old).ok()?;
            if self.items.capacity() != cap {
                return None;
            }
            if let Some(r) = &mut self.held {
                r.try_resize(bytes(cap)?).ok()?;
            }
        }
        self.items.push(item);
        Some(())
    }
}

// A bounded-size plan does not depend on input cardinalities. Account
// separately for memo tables, factor buffers and aggregate output.
const MAX_PATTERNS: usize = 128;

fn planning_bytes(patterns: usize, vars: usize) -> Option<u64> {
    if vars > MAX_SLOTS || patterns == 0 || patterns > MAX_PATTERNS {
        return None;
    }
    Some((1024 * patterns + 128 * vars) as u64)
}

fn required(mut body: &GraphPattern) -> Option<(&[TriplePattern], usize)> {
    let mut total = 0usize;
    while let GraphPattern::LeftJoin {
        left,
        right,
        expression: None,
    } = body
    {
        let GraphPattern::Bgp { patterns } = &**right else {
            return None;
        };
        if patterns.is_empty() {
            return None;
        }
        total = total.checked_add(patterns.len())?;
        if total > MAX_PATTERNS {
            return None;
        }
        body = left;
    }
    let GraphPattern::Bgp { patterns } = body else {
        return None;
    };
    Some((patterns, total.checked_add(patterns.len())?))
}

struct Plan {
    mandatory: Relation,
    optional: Vec<Relation>,
    root: usize,
    product: Option<[usize; 2]>,
}

impl Plan {
    fn compile(
        mut body: &GraphPattern,
        base: &[TriplePattern],
        mut root: Option<usize>,
        requests: &[(usize, Count)],
        relation: impl Fn(&[TriplePattern]) -> Option<Relation>,
    ) -> Option<Self> {
        let mandatory = relation(base)?;
        let mut optional = Vec::new();
        let mut used = mandatory.variables();
        // The right arms must be mutually independent once a single
        // mandatory key is fixed. Reusing a nullable variable, correlating
        // two keys, or applying a left-join expression needs normal evaluation.
        while let GraphPattern::LeftJoin {
            left,
            right,
            expression: None,
        } = body
        {
            let GraphPattern::Bgp { patterns } = &**right else {
                return None;
            };
            let arm = relation(patterns)?;
            let common = arm.variables() & used;
            if common.count_ones() != 1 || common & mandatory.variables() == 0 || !arm.connected() {
                return None;
            }
            let slot = common.trailing_zeros() as usize;
            if root.is_some_and(|r| r != slot) {
                return None;
            }
            root = Some(slot);
            used |= arm.variables();
            optional.push(arm);
            body = left;
        }

        // A distinct root contributes once per surviving binding. Every
        // other DISTINCT count needs a separate value set.
        for (_, count) in requests {
            if let Count::Variable {
                index,
                distinct: true,
            } = *count
            {
                let slot = index?;
                if root.is_some_and(|r| r != slot) {
                    return None;
                }
                root = Some(slot);
            }
        }
        if root.is_some_and(|r| mandatory.variables() & (1 << r) == 0) {
            return None;
        }
        let product = if mandatory.connected() {
            None
        } else if root.is_none() {
            Some(mandatory.roots()?)
        } else {
            return None;
        };
        let root = root.unwrap_or_else(|| mandatory.root(mandatory.variables()));
        Some(Self {
            mandatory,
            optional,
            root,
            product,
        })
    }

    /// Estimate the common domain by the smallest mandatory prefix,
    /// optionally refined by directional root counts. Spread each private
    /// witness over this domain. Neither independence nor uniformity is
    /// guaranteed. No estimate is used to compute an answer.
    fn estimate(
        &self,
        graph: &(impl Snapshot + ?Sized),
        grouped: bool,
        row_bytes: u64,
        stats: Option<&Stats>,
        trace: Option<&mut plan_trace::Trace>,
    ) -> Option<Star> {
        let mut arms = Vec::new();
        let mut roots = u64::MAX;
        for (i, rel) in std::iter::once(&self.mandatory)
            .chain(&self.optional)
            .enumerate()
        {
            rel.star_profiles(self.root, graph, |binary, profile| {
                let rows = profile.map_or(0, |p| {
                    let (lo, hi) = p.row_bounds();
                    lo.midpoint(hi)
                });
                if i == 0 {
                    roots = roots.min(rows);
                }
                arms.push((binary, rows, profile));
            })?;
        }
        // Keep the same directory midpoint numerators and admission
        // checks for both policies. Only the predicted domain changes.
        // A marginal may be exact but its overlap with another is unknown.
        let degrees = stats
            .and_then(|s| self.mandatory.root_degrees(self.root, s))
            .filter(|degrees| {
                degrees.iter().zip(&arms).all(|(d, (_, _, profile))| {
                    profile.is_some_and(|p| {
                        let (lo, hi) = p.row_bounds();
                        (lo..=hi).contains(&d.rows())
                    })
                })
            });
        if let Some(minimum) = degrees
            .as_ref()
            .and_then(|ds| ds.iter().map(|d| d.roots()).min())
        {
            roots = roots.min(minimum);
        }
        if let Some(tr) = trace {
            if let Some(ds) = &degrees {
                tr.note("root_estimator", "stats");
                tr.note(
                    "root_domains",
                    ds.iter()
                        .map(|d| d.roots().to_string())
                        .collect::<Vec<_>>()
                        .join(","),
                );
                tr.note(
                    "root_exact",
                    ds.iter()
                        .map(|d| u8::from(d.exact()).to_string())
                        .collect::<Vec<_>>()
                        .join(","),
                );
            } else {
                tr.note("root_estimator", "directory");
            }
            tr.note("estimated_roots", roots);
        }
        let mut unfolded = roots;
        for &(binary, rows, _) in &arms {
            if binary {
                unfolded = unfolded.saturating_mul((rows / roots.max(1)).max(1));
            }
        }
        let scratch = if grouped {
            // Output plus a conservative allowance for overlapping the old
            // and new group buffers on growth. Check every real allocation.
            roots
                .saturating_mul(row_bytes)
                .saturating_add(roots.max(8).saturating_mul(3 * size_of::<Group>() as u64))
        } else {
            row_bytes
        };
        let mut star = Star::new(roots, unfolded, scratch);
        for (_, rows, profile) in arms {
            star = star.arm(rows, profile);
        }
        Some(star)
    }
}

/// Distinguish a model decision from the operator that ran. The executor
/// unwinds on cancellation or a storage failure, so finalize in Drop too.
struct Selection {
    decision: Decision<Operator>,
    outcome: Outcome,
}

impl Selection {
    fn new(star: Star, budget: Option<&MemoryBudget>) -> Self {
        Self {
            decision: star.choose(Policy::Auto, budget.map(MemoryBudget::available)),
            outcome: Outcome::Error,
        }
    }

    fn current(&self) -> bool {
        self.decision.operator() == Operator::Current
    }

    fn finish(&mut self, accepted: bool, trace: Option<&mut plan_trace::Trace>) {
        self.outcome = if self.current() {
            Outcome::Planned
        } else if accepted {
            Outcome::Accepted
        } else {
            Outcome::Declined
        };
        if let Some(tr) = trace {
            tr.note(
                "factor_reason",
                format_args!("{:?}", self.decision.reason()),
            );
            tr.note("estimated_rows", self.decision.rows());
        }
    }
}

impl Drop for Selection {
    fn drop(&mut self) {
        self.decision.record_outcome(self.outcome);
    }
}

/// All solutions at this key bind exactly the same slots. Each independent
/// OPTIONAL either contributes all of its matches or one unbound extension.
#[derive(Clone, Copy)]
struct Group {
    key: TermId,
    weight: u128,
    bound: u64,
}

impl Group {
    fn count(self, request: Count) -> u128 {
        match request {
            Count::All => self.weight,
            Count::Variable {
                index: Some(i),
                distinct,
            } if self.bound & (1 << i) != 0 => {
                if distinct {
                    1
                } else {
                    self.weight
                }
            }
            Count::Variable { .. } => 0,
        }
    }
}

fn literal_count(n: u128, grouped: bool) -> u64 {
    let limit = if grouped {
        i64::MAX as u128
    } else {
        u64::MAX as u128
    };
    if n > limit {
        storage_failure(std::io::Error::other("aggregate count overflow"))
    }
    n as u64
}

/// All speculation occurs inside this query-local execution. It gets the
/// active graph and the resources it can use, without owning dictionary,
/// projection or SPARQL row state.
struct Execution<'a, S: Snapshot + ?Sized> {
    graph: &'a S,
    budget: Option<&'a MemoryBudget>,
    width: usize,
    row_bytes: u64,
    run: Evaluation<'a>,
}

impl<'a, S: Snapshot + ?Sized> Execution<'a, S> {
    fn reserve_plan(&self, patterns: usize) -> Option<Option<Reservation<'a>>> {
        let bytes = planning_bytes(patterns, self.width)?;
        self.budget.map(|b| b.try_charge(bytes)).transpose().ok()
    }

    fn factor(&mut self, relation: &Relation, root: usize) -> Option<WeightedFactor<'a>> {
        let mut values = Buffer::new(self.budget)?;
        let mut mass = 0;
        let mut tree = relation.enumerate(self.graph, root, self.budget);
        self.run.roots(self.graph, &mut tree, &mut |_, key, n| {
            values.push((key, u64::try_from(n).ok()?))?;
            mass += n;
            Some(())
        })?;
        Some(WeightedFactor { values, mass })
    }

    fn endpoints(
        &mut self,
        patterns: &[TriplePattern],
        endpoints: [usize; 2],
        relation: impl Fn(&[TriplePattern]) -> Option<Relation>,
    ) -> Option<[WeightedFactor<'a>; 2]> {
        let _plan = self.reserve_plan(patterns.len())?;
        let relation = relation(patterns)?;
        if !relation.independent(endpoints) {
            return None;
        }
        let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
        let result = self
            .factor(&relation, endpoints[0])
            .and_then(|left| Some([left, self.factor(&relation, endpoints[1])?]));
        self.run.poll();
        if let Some(mut tr) = trace {
            self.run.report(&mut tr);
            tr.note("materialized_rows", 0);
            if let Some([s, t]) = &result {
                tr.note("source_keys", s.entries().len());
                tr.note("target_keys", t.entries().len());
                tr.note("source_mass", s.mass());
                tr.note("target_mass", t.mass());
                tr.finish("weighted-endpoints", s.entries().len() + t.entries().len());
            } else {
                tr.finish("weighted-endpoints-fallback", 0);
            }
        }
        result
    }

    fn groups(&mut self, plan: &Plan, visit: &mut dyn FnMut(Group) -> Option<()>) -> Option<()> {
        let mut tree = plan.mandatory.enumerate(self.graph, plan.root, self.budget);
        let mut arms: Vec<_> = plan
            .optional
            .iter()
            .map(|arm| arm.bound(self.graph, plan.root, self.budget))
            .collect();
        self.run
            .roots(self.graph, &mut tree, &mut |state, id, mut weight| {
                let mut bound = plan.mandatory.variables();
                for (arm, rel) in arms.iter_mut().zip(&plan.optional) {
                    let n = state.at(arm, id);
                    if n != 0 {
                        bound |= rel.variables();
                        weight = weight.saturating_mul(n);
                    }
                }
                visit(Group {
                    key: id,
                    weight,
                    bound,
                })
            })
    }

    fn output(
        &self,
        groups: impl ExactSizeIterator<Item = Group>,
        key: Option<usize>,
        requests: &[(usize, Count)],
        totals: &[u128],
        literal: &dyn Fn(u64) -> TermId,
    ) -> Option<Vec<Row>> {
        self.run.poll();
        let rows = if key.is_some() { groups.len() } else { 1 };
        let output_bytes = (rows as u64).checked_mul(self.row_bytes)?;
        let _output = self
            .budget
            .map(|b| b.try_charge(output_bytes))
            .transpose()
            .ok()?;
        let mut out = Vec::new();
        out.try_reserve_exact(rows).ok()?;
        if let Some(slot) = key {
            for (i, group) in groups.enumerate() {
                if i.is_multiple_of(4096) {
                    self.run.poll();
                }
                let mut row = vec![crate::UNBOUND; self.width];
                row[slot] = group.key;
                for &(column, request) in requests {
                    row[column] = literal(literal_count(group.count(request), true));
                }
                out.push(row);
            }
        } else {
            let mut row = vec![crate::UNBOUND; self.width];
            for (&(column, _), &count) in requests.iter().zip(totals) {
                row[column] = literal(literal_count(count, false));
            }
            out.push(row);
        }
        Some(out)
    }

    fn aggregate(
        &mut self,
        mode: Policy,
        query: Aggregate<'_>,
        relation: impl Fn(&[TriplePattern]) -> Option<Relation>,
        endpoints: impl Fn([usize; 2]) -> Option<[WeightedFactor<'a>; 2]>,
        rows: impl FnOnce() -> (Vec<Row>, usize),
        literal: &dyn Fn(u64) -> TermId,
    ) -> Option<Vec<Row>> {
        let Aggregate {
            body,
            key,
            requests,
            stats,
        } = query;
        let (base, patterns) = required(body)?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(base, 1));
        let mut selection = None;
        let mut materialized = 0;
        let mut implicit = 0u128;
        let result = (|| {
            let held = self.reserve_plan(patterns)?;
            let plan = Plan::compile(body, base, key, requests, relation)?;
            if mode == Policy::Auto {
                let star = plan.estimate(
                    self.graph,
                    key.is_some(),
                    self.row_bytes,
                    stats,
                    trace.as_mut(),
                )?;
                if selection
                    .insert(Selection::new(star, self.budget))
                    .current()
                {
                    return None;
                }
            }
            if mode == Policy::Rows {
                drop((plan, held));
                let (out, n) = rows();
                materialized = n;
                return Some(out);
            }
            let mut totals = vec![0u128; requests.len()];
            let mut groups = Buffer::new(self.budget)?;
            let mut visit = |group: Group| {
                implicit = implicit.saturating_add(group.weight);
                if key.is_some() {
                    groups.push(group)
                } else {
                    for (total, (_, request)) in totals.iter_mut().zip(requests) {
                        *total = total.saturating_add(group.count(*request));
                    }
                    Some(())
                }
            };
            if let Some(roots) = plan.product {
                let bound = plan.mandatory.variables();
                // The endpoint consumer owns its own plan and reservations.
                drop((plan, held));
                let axes = endpoints(roots)?;
                visit(Group {
                    key: crate::UNBOUND,
                    weight: axes[0].mass().saturating_mul(axes[1].mass()),
                    bound,
                })?;
            } else {
                self.groups(&plan, &mut visit)?;
            }
            self.output(groups.iter(), key, requests, &totals, literal)
        })();
        if let Some(choice) = &mut selection {
            choice.finish(result.is_some(), trace.as_mut());
        }
        if let Some(mut tr) = trace {
            self.run.report(&mut tr);
            tr.note("factor_policy", format_args!("{mode:?}"));
            tr.note("materialized_rows", materialized);
            tr.note("implicit_rows", implicit);
            tr.note("factor_patterns", patterns);
            let strategy = if selection.as_ref().is_some_and(Selection::current) {
                "weighted-current"
            } else if result.is_none() {
                "weighted-fallback"
            } else if mode == Policy::Rows {
                "count-rows"
            } else {
                "weighted-count"
            };
            tr.finish(strategy, result.as_ref().map_or(0, Vec::len));
        }
        result
    }
}

struct Aggregate<'a> {
    body: &'a GraphPattern,
    key: Option<usize>,
    requests: &'a [(usize, Count)],
    stats: Option<&'a Stats>,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// As with the ordinary BGP planner, Options::stats describes the
    /// original snapshot only. Never reuse it in FROM, GRAPH or entailed
    /// views. Read the opt-in once per process and never gather statistics
    /// during a query.
    fn factor_stats(&self, policy: Policy) -> Option<&Stats> {
        static ENABLED: OnceLock<bool> = OnceLock::new();
        if policy != Policy::Auto
            || self.data.get().is_some()
            || !*ENABLED.get_or_init(|| std::env::var("TL_FACTOR_ROOTS").as_deref() == Ok("stats"))
        {
            return None;
        }
        self.stats.map(|(stats, _)| stats)
    }

    fn factor_relation(&self, patterns: &[TriplePattern]) -> Option<Relation> {
        if !triple_term_free(patterns) {
            return None;
        }
        Relation::new(patterns.iter().map(|p| self.slots(p)))
    }

    fn factor_execution<'a, G: Snapshot + ?Sized>(&'a self, graph: &'a G) -> Execution<'a, G> {
        self.check();
        Execution {
            graph,
            budget: self.budget,
            width: self.vars.len(),
            row_bytes: self.row_bytes(),
            run: Evaluation::new(self.interrupt),
        }
    }

    /// The caller controls the path policy. A pair of factors is returned
    /// only when both are complete and all endpoint weights fit exactly.
    pub(crate) fn try_endpoint_factors(
        &self,
        patterns: &[TriplePattern],
        endpoints: [usize; 2],
    ) -> Option<[crate::agg::WeightedFactor<'_>; 2]> {
        on_data!(self, |g| self.factor_execution(g).endpoints(
            patterns,
            endpoints,
            |p| self.factor_relation(p)
        ))
    }

    pub(super) fn try_weighted_count(
        &self,
        inner: &GraphPattern,
        keys: &[Variable],
        aggs: &[(Variable, AggregateExpression)],
        input: &[Row],
        requests: &[(usize, Count)],
    ) -> Option<Vec<Row>> {
        let mode = policy();
        if mode == Policy::Off
            || keys.len() > 1
            || self.forced_spill(usize::MAX)
            || aggs
                .iter()
                .any(|(_, a)| matches!(a, AggregateExpression::CountSolutions { distinct: true }))
        {
            return None;
        }
        let (base, _) = required(inner)?;
        // A plain global BGP already has count pushdown. A grouped BGP
        // with three or more patterns and identical non-distinct requests
        // may already have the existing tree operator. Do not price either
        // shortcut as though it needed to materialize all member rows.
        if mode == Policy::Auto
            && matches!(inner, GraphPattern::Bgp { .. })
            && (keys.is_empty()
                || base.len() == 1
                || (base.len() >= 3
                    && !matches!(requests[0].1, Count::Variable { distinct: true, .. })
                    && aggs.iter().all(|(_, agg)| *agg == aggs[0].1)))
        {
            return None;
        }
        // Preserve physical encounter order when a surrounding slice or a
        // noncommutative aggregate can observe it.
        if !keys.is_empty() && !self.range_reorderable.contains(&(base.as_ptr() as usize)) {
            return None;
        }
        let key = keys.first().map(|v| self.var(v));
        on_data!(self, |g| self.factor_execution(g).aggregate(
            mode,
            Aggregate {
                body: inner,
                key,
                requests,
                stats: self.factor_stats(mode),
            },
            |p| self.factor_relation(p),
            |roots| self.try_endpoint_factors(base, roots),
            || {
                let members = self.eval(inner, input.to_vec());
                let n = members.len();
                (self.group_rows(keys, aggs, members), n)
            },
            &|n| self.count_literal(n),
        ))
    }
}
