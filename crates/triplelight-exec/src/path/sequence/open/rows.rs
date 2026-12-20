//! Rows follow the ordinary closure's source order and first discovery
//! order. The suffix contributes one copy for every outgoing endpoint.
use super::super::super::{FastSet, Pair, UNBOUND};
use super::super::witness::{Witness, Witnesses};
use super::{Diagnostics, Perm, Plan, Row, Scope, Snapshot, Suffix, TermId, storage_failure};

impl Suffix {
    pub(super) fn rows<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        plan: Plan,
    ) -> Option<Vec<Row>> {
        let edges = ctx
            .graph
            .count(Perm::Pso, &[self.edge])
            .unwrap_or_else(|e| storage_failure(e));
        let mut trace = Diagnostics::open();
        if let Some(t) = trace.as_mut() {
            t.note("suffix_edges", edges)
        }
        let cap = ctx
            .budget
            .map_or(1 << 20, |b| (b.available() / 384).min(1 << 20) as usize);
        let disjoint = plan != Plan::Witness
            && self.overlap(ctx.graph, || ctx.check(), |_, _| Some(false))? == 0;
        // If a full suffix cannot be staged, certify a lower bound on the
        // actual result first. Do not mistake a large intermediate for an
        // oversized answer. A later slice or projection is a separate step.
        if !disjoint && plan != Plan::Witness && edges > cap as u64 && ctx.budget.is_some() {
            let lower = self.one_step(ctx, edges)?;
            if let Some(t) = trace.as_mut() {
                t.note("lower_rows", lower);
            }
            let bytes = lower.saturating_mul(self.unit);
            if let Some(b) = ctx.budget
                && let Err(limit) = b.try_charge(bytes)
            {
                if let Some(t) = trace.take() {
                    t.finish("open-lower", 0);
                }
                crate::limits::over_budget(limit);
            }
        }
        let result = if disjoint {
            self.identities(ctx, usize::try_from(edges).ok()?)
        } else {
            self.witnesses(ctx, usize::try_from(edges).ok()?, cap, trace.as_mut())
        };
        if let Some(mut t) = trace {
            t.note("fallback", result.is_none());
            let label = if disjoint {
                "open-empty"
            } else {
                "open-witness"
            };
            t.finish(label, result.as_ref().map_or(0, Vec::len));
        }
        result
    }

    fn row(&self, values: [TermId; 3]) -> Row {
        let mut row = vec![UNBOUND; self.width];
        for (slot, value) in self.columns.into_iter().zip(values) {
            row[slot] = value;
        }
        row
    }

    // Every key is a suffix subject. In the disjoint case, scanning PSO
    // visits those subjects and their neighbors in exactly the needed order.
    fn identities<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        edges: usize,
    ) -> Option<Vec<Row>> {
        let mut rows = ctx.list(self.unit);
        rows.stage_capacity(edges)?;
        for batch in ctx.graph.scan(Perm::Pso, &[self.edge]) {
            ctx.check();
            let [_, keys, values] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
            for (k, y) in keys.into_iter().zip(values) {
                rows.stage(|| self.row([k, k, y]))?;
            }
        }
        Some(rows.values)
    }

    /// Propagate suffix keys once, including isolates. Delaying expansion
    /// until after ordered replay keeps every witness span in units of
    /// (source, key) pairs even when different keys have different fanout.
    fn witnesses<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        edges: usize,
        cap: usize,
        trace: Option<&mut Diagnostics>,
    ) -> Option<Vec<Row>> {
        if edges > cap {
            return None;
        }
        let mut suffix = ctx.list::<Pair>(size_of::<Pair>() as u64);
        suffix.stage_capacity(edges)?;
        let info = {
            let _scratch = ctx
                .budget
                .map(|b| b.try_charge(256 * cap as u64))
                .transpose()
                .ok()?;
            let mut seeds = FastSet::default();
            for batch in ctx.graph.scan(Perm::Pso, &[self.edge]) {
                ctx.check();
                let [_, keys, values] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
                for (k, y) in keys.into_iter().zip(values) {
                    seeds.insert(k);
                    suffix.stage(|| (k, y))?;
                }
            }
            Witnesses::propagate(&self.walk, ctx.graph, seeds, cap, || ctx.check())?
        };
        let mut pairs = ctx.list::<Pair>(size_of::<Pair>() as u64);
        let mut fit = Some(());
        info.pairs(
            ctx.graph,
            &self.walk,
            ctx.budget,
            || ctx.check(),
            None,
            |s, witness| {
                if fit.is_none() {
                    return;
                }
                match witness {
                    Witness::Key(k) => fit = pairs.stage(|| (s, k)),
                    Witness::Earlier(span) => {
                        for i in span {
                            if i.is_multiple_of(4096) {
                                ctx.check()
                            }
                            let key = pairs[i].1;
                            fit = pairs.stage(|| (s, key));
                            if fit.is_none() {
                                break;
                            }
                        }
                    }
                }
            },
        )?;
        fit?;
        if let Some(t) = trace {
            t.note("witnesses", pairs.len());
        }
        let mut rows = ctx.list(self.unit);
        for (i, &(s, key)) in pairs.iter().enumerate() {
            if i.is_multiple_of(4096) {
                ctx.check()
            }
            let start = suffix.partition_point(|&(k, _)| k < key);
            for (j, &(k, y)) in suffix[start..].iter().enumerate() {
                if k != key {
                    break;
                }
                if j.is_multiple_of(4096) && j != 0 {
                    ctx.check()
                }
                rows.stage(|| self.row([s, k, y]))?;
            }
        }
        Some(rows.values)
    }
}
