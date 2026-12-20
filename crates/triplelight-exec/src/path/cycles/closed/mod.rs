//! Early support for a chain of links with a returning closure on the same
//! predicate. Prefix witnesses are bag-valued. Each suffix is only a test.
//! In component mode every retained edge can be in a closed walk.
mod diagnostics;
use super::super::{
    Crj, Ctx, Endpoint, GraphPattern, PathBuffer, Perm, Ppe, Row, Slot, Snapshot, TermId,
    TermPattern, Walk, crj, cycles, storage_failure,
};
use crate::{
    Interrupt, MemoryBudget,
    sparql::TriplePattern,
    storage::{Probe, StorageError},
};
use diagnostics::Diagnostics;
use std::sync::OnceLock;

const LIMIT: usize = 32;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Policy {
    Domain,
    Vertices,
    Components,
    Count,
    Packed,
}

fn policy() -> Option<Policy> {
    static POLICY: OnceLock<Option<Policy>> = OnceLock::new();
    *POLICY.get_or_init(|| match std::env::var("TL_CRJ_CLOSED").as_deref() {
        Ok("domain") => Some(Policy::Domain),
        Ok("vertices") => Some(Policy::Vertices),
        Ok("components") => Some(Policy::Components),
        Ok("count") => Some(Policy::Count),
        Ok("packed") => Some(Policy::Packed),
        _ => None,
    })
}

struct Chain<'a> {
    predicate: TermId,
    slots: [usize; LIMIT + 1],
    links: usize,
    path: &'a Ppe,
    reverse: bool,
}

impl Chain<'_> {
    fn columns(&self) -> &[usize] {
        &self.slots[..=self.links]
    }
}

/// A buffer belongs solely to this speculation. Before growth reserve both
/// allocations. Any refusal drops the entire stage, including prior output.
impl<T> PathBuffer<'_, T> {
    fn stage_capacity(&mut self, capacity: usize) -> Option<()> {
        let old = self.values.capacity();
        if capacity <= old {
            return Some(());
        }
        let bytes = |n: usize| (n as u64).checked_mul(self.unit);
        if let Some(c) = &mut self.charge {
            c.try_resize(bytes(capacity.checked_add(old)?)?).ok()?;
        }
        self.values
            .try_reserve_exact(capacity - self.values.len())
            .ok()?;
        if let Some(c) = &mut self.charge {
            c.try_resize(bytes(self.values.capacity())?).ok()?;
        }
        Some(())
    }

    fn stage(&mut self, make: impl FnOnce() -> T) -> Option<()> {
        if self.values.len() == self.values.capacity() {
            self.stage_capacity(self.values.len().checked_mul(2)?.max(4))?;
        }
        self.values.push(make());
        Some(())
    }
}

/// Count calls at the index interface. A seek may touch many physical blocks.
struct Measured<'a> {
    inner: &'a mut dyn Probe,
    seeks: u64,
}

impl Probe for Measured<'_> {
    fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.inner.count(prefix)
    }
    fn seek(&mut self, prefix: &[TermId], key: TermId) -> Result<Option<TermId>, StorageError> {
        self.seeks += 1;
        self.inner.seek(prefix, key)
    }
}

/// Rows and targets remain in ascending ID order even when the component
/// partition interleaves their ranks. The graph owns all retained charges.
struct Support<'a> {
    ids: PathBuffer<'a, TermId>,
    starts: PathBuffer<'a, usize>,
    ends: PathBuffer<'a, usize>,
}

impl Support<'_> {
    /// Every walk in the retained relation admits the return suffix.
    /// Alternate between two lanes so a round sees only the previous
    /// length. The first length is the out-degree of each surviving ID.
    fn walk_count<S: Snapshot + ?Sized>(&self, ctx: &Scope<'_, S>, depth: usize) -> Option<u64> {
        let mut ways = ctx.list(size_of::<[u64; 2]>() as u64);
        ways.stage_capacity(self.ids.len())?;
        for (i, range) in self.starts.windows(2).enumerate() {
            if i.is_multiple_of(4096) {
                ctx.check()
            }
            ways.values.push([(range[1] - range[0]) as u64, 0]);
        }
        for step in 1..depth {
            let next = step % 2;
            for (source, range) in self.starts.windows(2).enumerate() {
                let mut n = 0u64;
                for i in range[0]..range[1] {
                    if i.is_multiple_of(4096) {
                        ctx.check()
                    }
                    n = n.checked_add(ways[self.ends[i]][1 - next])?;
                }
                ways.values[source][next] = n;
            }
        }
        ways.iter().enumerate().try_fold(0u64, |n, (i, lanes)| {
            if i.is_multiple_of(4096) {
                ctx.check()
            }
            n.checked_add(lanes[(depth - 1) % 2])
        })
    }

    fn paths(
        &self,
        depth: usize,
        check: impl Fn(),
        mut emit: impl FnMut(&[TermId]) -> Option<()>,
    ) -> Option<()> {
        let mut path = [TermId(0); LIMIT + 1];
        let mut rank = [0; LIMIT + 1];
        let mut next = [0; LIMIT];
        let mut steps = 0usize;
        for start in 0..self.ids.len() {
            path[0] = self.ids[start];
            rank[0] = start;
            next[0] = self.starts[start];
            let mut level = 0;
            loop {
                if steps.is_multiple_of(4096) {
                    check()
                }
                steps = steps.wrapping_add(1);
                if next[level] == self.starts[rank[level] + 1] {
                    if level == 0 {
                        break;
                    }
                    level -= 1;
                    continue;
                }
                rank[level + 1] = self.ends[next[level]];
                path[level + 1] = self.ids[rank[level + 1]];
                next[level] += 1;
                if level + 1 == depth {
                    emit(&path[..=depth])?;
                } else {
                    level += 1;
                    next[level] = self.starts[rank[level]];
                }
            }
        }
        Some(())
    }

    /// Intersect a sorted adjacency list with the sorted ranks in this
    /// component. Each mismatch advances strictly in at least one input.
    fn add_row(
        &mut self,
        p: TermId,
        source: usize,
        mut members: &[usize],
        edges: &mut dyn Probe,
        check: impl Fn(),
    ) -> Option<()> {
        let prefix = [p, self.ids[source]];
        while let Some(&first) = members.first() {
            check();
            let from = self.ids[first];
            let Some(key) = edges
                .seek(&prefix, from)
                .unwrap_or_else(|e| storage_failure(e))
            else {
                break;
            };
            if key != from {
                members = &members[members.partition_point(|&rank| self.ids[rank] < key)..];
                if members.first().is_none_or(|&rank| self.ids[rank] != key) {
                    continue;
                }
            }
            self.ends.stage(|| members[0])?;
            members = &members[1..];
        }
        Some(())
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Global COUNT(*) only. The caller checks grouping, multiplicity
    /// modifiers and the single unbound input before requesting a count.
    pub(crate) fn try_count_closed(&self, inner: &GraphPattern) -> Option<u64> {
        let policy = policy()?;
        if !matches!(policy, Policy::Count | Policy::Packed) {
            return None;
        }
        let GraphPattern::Join { left, right } = inner else {
            return None;
        };
        let GraphPattern::Bgp { patterns } = left.as_ref() else {
            return None;
        };
        if !crate::triple_term_free(patterns) {
            return None;
        }
        let chain = self.closed_chain(patterns, right)?;
        on_data!(self, |graph| {
            let scope = Scope {
                graph,
                budget: self.budget,
                interrupt: self.interrupt,
            };
            chain.aggregate(&scope, self.row_bytes(), policy)
        })
    }

    pub(in crate::path) fn closed_prefix(
        &self,
        patterns: &[TriplePattern],
        right: &GraphPattern,
        input: &Row,
    ) -> Option<Vec<Row>> {
        let policy = policy()?;
        let chain = self.closed_chain(patterns, right)?;
        let batch = match policy {
            Policy::Domain | Policy::Vertices => Some(self.crj_pairs(chain.path)?),
            Policy::Components | Policy::Count | Policy::Packed => None,
        };
        on_data!(self, |graph| {
            let scope = Scope {
                graph,
                budget: self.budget,
                interrupt: self.interrupt,
            };
            chain.produce(&scope, policy, input, batch)
        })
    }

    /// Greedy execution reads the first edge in PSO order. The only
    /// connected extension is always at least as selective as another
    /// unconstrained scan of the same predicate. Require a fresh slot on
    /// each extension, including hidden syntax-generated blank nodes.
    fn closed_chain<'q>(
        &self,
        patterns: &[TriplePattern],
        right: &'q GraphPattern,
    ) -> Option<Chain<'q>> {
        if patterns.is_empty()
            || patterns.len() > LIMIT
            || self.stats.is_some()
            || self.force_wide_tables
            || self.auto_wide_tables
            || crj::rectangle::strip_slots().is_some()
        {
            return None;
        }
        let GraphPattern::Path {
            subject,
            path,
            object,
        } = right
        else {
            return None;
        };
        let column = |term: &TermPattern| {
            if !matches!(term, TermPattern::BlankNode(_) | TermPattern::Variable(_)) {
                return None;
            }
            let Endpoint::Column(i) = self.endpoint(term)? else {
                return None;
            };
            Some(i)
        };
        let walk = Walk::from_path(&self.resolve_path(path), false)?;
        if walk.once {
            return None;
        }
        let predicate = walk.predicate?;
        let (a, b) = (column(subject)?, column(object)?);
        let (start, end) = if walk.reverse { (a, b) } else { (b, a) };
        let mut slots = [start; LIMIT + 1];
        for (i, t) in patterns.iter().enumerate() {
            let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = self.slots(t) else {
                return None;
            };
            if p != predicate || s != slots[i] || slots[..=i].contains(&o) {
                return None;
            }
            slots[i + 1] = o;
        }
        let links = patterns.len();
        (slots[links] == end).then_some(Chain {
            predicate,
            slots,
            links,
            path,
            reverse: walk.reverse,
        })
    }
}

/// The physical operator needs only the active snapshot, a query budget
/// and an interrupt. Parsing, variable resolution and dispatch stay in Ctx.
struct Scope<'a, S: Snapshot + ?Sized> {
    graph: &'a S,
    budget: Option<&'a MemoryBudget>,
    interrupt: Option<&'a Interrupt>,
}

impl<'a, S: Snapshot + ?Sized> Scope<'a, S> {
    fn check(&self) {
        if let Some(i) = self.interrupt {
            i.check()
        }
    }
    fn list<T>(&self, unit: u64) -> PathBuffer<'a, T> {
        PathBuffer {
            values: Vec::new(),
            charge: self
                .budget
                .map(|b| b.try_charge(0).expect("zero bytes fit every budget")),
            unit,
        }
    }
}

impl Chain<'_> {
    fn aggregate<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        row_bytes: u64,
        policy: Policy,
    ) -> Option<u64> {
        let mut trace = Diagnostics::begin();
        let result = (|| {
            let _input = ctx
                .budget
                .map(|b| b.try_charge(row_bytes))
                .transpose()
                .ok()?;
            let graph = Support::build(ctx, self.predicate, policy, trace.as_mut())?;
            graph.walk_count(ctx, self.links)
        })();
        if let Some(mut t) = trace {
            t.note("links", self.links);
            t.note("prefixes", 0);
            t.note("fallback", result.is_none());
            t.note("multiplicity", result.unwrap_or(0));
            let strategy = if policy == Policy::Packed {
                "closed-packed-count"
            } else {
                "closed-count"
            };
            t.finish(strategy, usize::from(result.is_some()));
        }
        ctx.check();
        result
    }

    fn produce<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        policy: Policy,
        input: &Row,
        mut batch: Option<Crj<'_>>,
    ) -> Option<Vec<Row>> {
        let mut trace = Diagnostics::begin();
        let mut calls = 0usize;
        let row_bytes = (size_of::<Row>() + input.len() * size_of::<TermId>()) as u64;
        let result = (|| {
            let _input = ctx
                .budget
                .map(|b| b.try_charge(row_bytes))
                .transpose()
                .ok()?;
            let graph = Support::build(ctx, self.predicate, policy, trace.as_mut())?;
            let mut rows = ctx.list(row_bytes);
            graph.paths(
                self.links,
                || ctx.check(),
                |path| {
                    calls = calls.checked_add(1)?;
                    if let Some(b) = batch.as_mut() {
                        let from = path[self.links];
                        let to = path[0];
                        let keep = if self.reverse {
                            b.test(to, from)?
                        } else {
                            b.test(from, to)?
                        };
                        if !keep {
                            return Some(());
                        }
                    }
                    rows.stage(|| {
                        let mut row = input.clone();
                        for (&slot, &v) in self.columns().iter().zip(path) {
                            row[slot] = v
                        }
                        row
                    })
                },
            )?;
            Some(rows.values)
        })();
        if let Some(b) = batch {
            b.finish(calls)
        }
        if let Some(mut t) = trace {
            t.note("links", self.links);
            t.note("prefixes", calls);
            t.note("fallback", result.is_none());
            let strategy = match policy {
                Policy::Domain => "closed-domain",
                Policy::Vertices => "closed-vertices",
                Policy::Components | Policy::Count => "closed-components",
                Policy::Packed => "closed-packed",
            };
            t.finish(strategy, result.as_ref().map_or(0, Vec::len));
        }
        ctx.check();
        result
    }
}

impl<'a> Support<'a> {
    fn build<S: Snapshot + ?Sized>(
        ctx: &Scope<'a, S>,
        p: TermId,
        policy: Policy,
        mut trace: Option<&mut Diagnostics>,
    ) -> Option<Support<'a>> {
        let (mut f, mut r) = (ctx.graph.probe(Perm::Pso), ctx.graph.probe(Perm::Pos));
        let mut forward = Measured {
            inner: &mut *f,
            seeks: 0,
        };
        let mut reverse = Measured {
            inner: &mut *r,
            seeks: 0,
        };
        let mut ids = ctx.list(size_of::<TermId>() as u64);
        cycles::candidates(
            p,
            &mut forward,
            &mut reverse,
            |x| ids.stage(|| x),
            || ctx.check(),
        )?;
        if let Some(t) = trace.as_deref_mut() {
            t.note("candidates", ids.len());
            t.note("domain_seeks", forward.seeks + reverse.seeks);
        }
        forward.seeks = 0;
        let mut labels = ctx.list(size_of::<usize>() as u64);
        if policy != Policy::Domain {
            let components = policy != Policy::Vertices;
            let layout = if policy == Policy::Packed {
                cycles::Layout::packed(ids.len())
            } else {
                cycles::Layout::Native
            };
            if let Some(t) = trace.as_deref_mut() {
                let (rank_bytes, scratch) = layout.costs(ids.len());
                t.note("rank_bytes", rank_bytes);
                t.note("scc_bytes", scratch);
            }
            if components {
                labels.stage_capacity(ids.len())?
            }
            layout.retain(
                &mut ids.values,
                p,
                &mut forward,
                ctx.budget,
                |label| {
                    if components {
                        labels.values.push(label)
                    }
                },
                || ctx.check(),
            )?;
        }
        if let Some(t) = trace.as_deref_mut() {
            t.note("vertices", ids.len());
            t.note("scc_seeks", forward.seeks);
        }
        forward.seeks = 0;
        let mut order = ctx.list(size_of::<usize>() as u64);
        order.stage_capacity(ids.len())?;
        for i in 0..ids.len() {
            if i.is_multiple_of(4096) {
                ctx.check()
            }
            order.values.push(i);
        }
        // Group vertices by component only for the probe side. Traverse
        // sources separately by the original sorted ID order.
        if !labels.is_empty() {
            let mut comparisons = 0usize;
            order.values.sort_unstable_by_key(|&i| {
                comparisons += 1;
                if comparisons.is_multiple_of(4096) {
                    ctx.check()
                }
                (labels[i], i)
            });
        }
        let mut graph = Support {
            ids,
            starts: ctx.list(size_of::<usize>() as u64),
            ends: ctx.list(size_of::<usize>() as u64),
        };
        graph
            .starts
            .stage_capacity(graph.ids.len().checked_add(1)?)?;
        for source in 0..graph.ids.len() {
            ctx.check();
            graph.starts.values.push(graph.ends.len());
            let members = if labels.is_empty() {
                &order[..]
            } else {
                let a = order.partition_point(|&v| labels[v] < labels[source]);
                let b = order.partition_point(|&v| labels[v] <= labels[source]);
                // A retained singleton necessarily has its own self-loop.
                if b - a == 1 {
                    graph.ends.stage(|| source)?;
                    continue;
                }
                &order[a..b]
            };
            graph.add_row(p, source, members, &mut forward, || ctx.check())?;
        }
        graph.starts.values.push(graph.ends.len());
        if let Some(t) = trace {
            t.note("edges", graph.ends.len());
            t.note(
                "support_bytes",
                graph.ids.values.capacity() * size_of::<TermId>()
                    + (graph.starts.values.capacity() + graph.ends.values.capacity())
                        * size_of::<usize>(),
            );

            t.note("support_seeks", forward.seeks);
        }
        Some(graph)
    }
}

#[cfg(test)]
mod tests;
