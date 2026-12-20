//! An unbound star before one open edge. Every suffix key belongs to the
//! graph domain, so every suffix triple has an identity witness. Nonempty
//! incoming postings are necessary for any extra witnesses.
mod orbit;
mod pivot;
mod rows;
mod transpose;

use super::super::{
    Ctx, Demand, Endpoint, GraphPattern, Perm, Ppe, Row, Slot, Snapshot, TermId, TermPattern,
    UNBOUND, Walk, crj, storage_failure,
};
use super::{Scope, diagnostics::Diagnostics};
use crate::storage::Probe;
use std::sync::OnceLock;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Plan {
    Witness,
    Overlap,
    Count,
    Pivot,
    Lazy,
    Compact,
    Orbit(orbit::Method),
    Transpose(transpose::Mode),
}

fn policy() -> Option<Plan> {
    static PLAN: OnceLock<Option<Plan>> = OnceLock::new();
    *PLAN.get_or_init(|| match std::env::var("TL_CRJ_OPEN").as_deref() {
        Ok("witness") => Some(Plan::Witness),
        Ok("overlap") => Some(Plan::Overlap),
        Ok("count") => Some(Plan::Count),
        Ok("pivot") => Some(Plan::Pivot),
        Ok("lazy") => Some(Plan::Lazy),
        Ok("compact") => Some(Plan::Compact),
        Ok("transpose") => Some(Plan::Transpose(transpose::Mode::Transpose)),
        Ok("selective") => Some(Plan::Transpose(transpose::Mode::Selective)),
        Ok("hybrid") => Some(Plan::Transpose(transpose::Mode::Hybrid)),
        Ok(mode) => orbit::Method::named(mode).map(Plan::Orbit),
        _ => None,
    })
}

struct Suffix {
    walk: Walk,
    edge: TermId,
    columns: [usize; 3],
    width: usize,
    unit: u64,
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    fn open_suffix(&self, left: &GraphPattern, right: &GraphPattern) -> Option<Suffix> {
        if self.stats.is_some()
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
        } = left
        else {
            return None;
        };
        let GraphPattern::Bgp { patterns } = right else {
            return None;
        };
        let [edge] = patterns.as_slice() else {
            return None;
        };
        if !crate::triple_term_free(patterns)
            || !matches!(path, Ppe::ZeroOrMore(_))
            || !matches!(
                subject,
                TermPattern::Variable(_) | TermPattern::BlankNode(_)
            )
            || !matches!(object, TermPattern::Variable(_) | TermPattern::BlankNode(_))
        {
            return None;
        }
        let (Endpoint::Column(s), Endpoint::Column(k)) =
            (self.endpoint(subject)?, self.endpoint(object)?)
        else {
            return None;
        };
        let [Slot::Var(key), Slot::Const(Some(q)), Slot::Var(y)] = self.slots(edge) else {
            return None;
        };
        if key != k || s == k || y == s || y == k {
            return None;
        }
        Some(Suffix {
            walk: Walk::from_path(&self.resolve_path(path), false)?,
            edge: q,
            columns: [s, k, y],
            width: self.vars.len(),
            unit: self.row_bytes(),
        })
    }

    pub(super) fn try_open_rows(
        &self,
        left: &GraphPattern,
        right: &GraphPattern,
        input: &[Row],
    ) -> Option<Vec<Row>> {
        let plan = policy()?;
        let [row] = input else { return None };
        if row.iter().any(|&v| v != UNBOUND) {
            return None;
        }
        let suffix = self.open_suffix(left, right)?;
        on_data!(self, |g| suffix.rows(
            &Scope {
                graph: g,
                budget: self.budget,
                interrupt: self.interrupt
            },
            plan
        ))
    }

    // The aggregate caller checks the sole COUNT(*), grouping and input.
    pub(crate) fn try_count_open(&self, inner: &GraphPattern) -> Option<u64> {
        let plan = policy()?;
        if matches!(plan, Plan::Witness | Plan::Overlap) {
            return None;
        }
        let GraphPattern::Join { left, right } = inner else {
            return None;
        };
        let suffix = self.open_suffix(left, right)?;
        let _output = self
            .budget
            .map(|b| b.try_charge(self.row_bytes()))
            .transpose()
            .ok()?;
        on_data!(self, |g| suffix.aggregate(
            &Scope {
                graph: g,
                budget: self.budget,
                interrupt: self.interrupt
            },
            plan
        ))
    }
}

fn seek(index: &mut dyn Probe, prefix: &[TermId], from: TermId) -> Option<TermId> {
    index
        .seek(prefix, from)
        .unwrap_or_else(|e| storage_failure(e))
}

fn count(index: &mut dyn Probe, prefix: &[TermId]) -> u64 {
    index.count(prefix).unwrap_or_else(|e| storage_failure(e))
}

fn intersect<S: Snapshot + ?Sized>(
    graph: &S,
    (incoming, p): (Perm, TermId),
    (outgoing, q): (Perm, TermId),
    check: impl Fn(),
    mut on_seek: impl FnMut(),
    mut visit: impl FnMut(TermId, &mut dyn Probe) -> Option<bool>,
) -> Option<usize> {
    let mut step = graph.probe(incoming);
    let mut edge = graph.probe(outgoing);
    let mut hits = 0;
    let mut target = UNBOUND;
    loop {
        on_seek();
        let Some(k) = seek(&mut *step, &[p], target) else {
            break;
        };
        check();
        on_seek();
        let Some(next) = seek(&mut *edge, &[q], k) else {
            break;
        };
        if next == k {
            hits += 1;
            if !visit(k, &mut *edge)? {
                break;
            }
            let Some(after) = k.0.checked_add(1) else {
                break;
            };
            target = TermId(after);
        } else {
            target = next;
        }
    }
    Some(hits)
}

impl Suffix {
    fn incoming(&self) -> Perm {
        if self.walk.reverse {
            Perm::Pso
        } else {
            Perm::Pos
        }
    }

    /// Seek directly between the step's target keys and the suffix's source
    /// keys. Stopping at the first hit is enough to rule out disjointness.
    fn overlap<S: Snapshot + ?Sized>(
        &self,
        graph: &S,
        check: impl Fn(),
        visit: impl FnMut(TermId, &mut dyn Probe) -> Option<bool>,
    ) -> Option<usize> {
        let Some(p) = self.walk.predicate else {
            return Some(0);
        };
        intersect(
            graph,
            (self.incoming(), p),
            (Perm::Pso, self.edge),
            check,
            || {},
            visit,
        )
    }

    /// Every direct predecessor other than the key itself supplies an
    /// additional start. A loop already contributes through identity.
    fn one_step<S: Snapshot + ?Sized>(&self, ctx: &Scope<'_, S>, mut lower: u64) -> Option<u64> {
        let p = self.walk.predicate?;
        let mut incoming = ctx.graph.probe(self.incoming());
        self.overlap(
            ctx.graph,
            || ctx.check(),
            |k, suffix| {
                let prefix = [p, k];
                let d = count(&mut *incoming, &prefix);
                let repeated = seek(&mut *incoming, &prefix, k) == Some(k);
                let extra = d.checked_sub(u64::from(repeated))?;
                lower = lower.checked_add(extra.checked_mul(count(suffix, &[self.edge, k]))?)?;
                Some(true)
            },
        )?;
        Some(lower)
    }

    fn lazy<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        total: u64,
        compact: bool,
        trace: Option<&mut Diagnostics>,
    ) -> Option<u64> {
        let cover = pivot::Lazy::new(ctx, self.incoming(), self.walk.predicate?, compact)?;
        self.union(ctx, total, cover, trace)
    }

    fn union<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        mut total: u64,
        mut cover: pivot::Lazy<'_>,
        trace: Option<&mut Diagnostics>,
    ) -> Option<u64> {
        let hits = self.overlap(
            ctx.graph,
            || ctx.check(),
            |key, suffix| {
                let n = cover.extra(key, || ctx.check())?;
                let degree = count(suffix, &[self.edge, key]);
                total = total.checked_add(degree.checked_mul(n)?)?;
                Some(true)
            },
        );
        if let Some(t) = trace {
            cover.report_projection(t);
            if let Some(hits) = hits {
                t.note("overlap_keys", hits);
                cover.report(t);
            }
        }
        hits.map(|_| total)
    }

    fn aggregate<S: Snapshot + ?Sized>(&self, ctx: &Scope<'_, S>, plan: Plan) -> Option<u64> {
        let edges = ctx
            .graph
            .count(Perm::Pso, &[self.edge])
            .unwrap_or_else(|e| storage_failure(e));
        let mut trace = Diagnostics::open();
        let mut plan = plan;
        let mut projection = transpose::Projection::default();
        let transposed = if let Plan::Transpose(mode) = plan {
            let attempt = self.walk.predicate.and_then(|p| {
                let cover =
                    pivot::Lazy::project(ctx, self.incoming(), p, edges, mode, &mut projection)?;
                self.union(ctx, edges, cover, trace.as_mut())
            });
            if let Some(t) = trace.as_mut() {
                projection.report(t, attempt.is_none());
            }
            plan = if mode == transpose::Mode::Hybrid {
                Plan::Orbit(orbit::Method::Orbit)
            } else {
                Plan::Compact
            };
            attempt
        } else {
            None
        };
        let pivot = if transposed.is_some() {
            transposed
        } else if let Plan::Orbit(method) = plan {
            self.orbit(ctx, edges, method, trace.as_mut())
        } else if matches!(plan, Plan::Lazy | Plan::Compact) {
            self.lazy(ctx, edges, plan == Plan::Compact, trace.as_mut())
        } else if plan == Plan::Pivot {
            self.walk.predicate.and_then(|p| {
                pivot::count_union(ctx, self.incoming(), p, self.edge, edges, trace.as_mut())
            })
        } else {
            None
        };
        let result = pivot.or_else(|| self.backwards(ctx, edges, trace.as_mut()));
        if let Some(mut t) = trace {
            t.note("suffix_edges", edges);
            t.note("multiplicity", result.unwrap_or(0));
            t.note("fallback", result.is_none());
            t.note("pivot_declined", plan != Plan::Count && pivot.is_none());
            let label = if transposed.is_some() {
                "open-transpose"
            } else if let (Plan::Orbit(method), Some(_)) = (plan, pivot) {
                method.label()
            } else if plan == Plan::Compact && pivot.is_some() {
                "open-compact"
            } else if plan == Plan::Lazy && pivot.is_some() {
                "open-lazy"
            } else if pivot.is_some() {
                "open-pivot"
            } else {
                "open-count"
            };
            t.finish(label, usize::from(result.is_some()));
        }
        result
    }

    /// Count the reflexive witness with the suffix itself. For an overlapping
    /// key add one copy of each suffix edge per distinct nonidentity source.
    fn backwards<S: Snapshot + ?Sized>(
        &self,
        ctx: &Scope<'_, S>,
        mut total: u64,
        trace: Option<&mut Diagnostics>,
    ) -> Option<u64> {
        let walk = Walk {
            predicate: self.walk.predicate,
            reverse: !self.walk.reverse,
            zero: true,
            once: false,
        };
        let cap = ctx
            .budget
            .map_or(1 << 20, |b| (b.available() / 128).min(1 << 20) as usize);
        let mut visited = 0u64;
        let hits = self.overlap(
            ctx.graph,
            || ctx.check(),
            |k, edge| {
                if cap == 0 {
                    return None;
                }
                let _scratch = ctx
                    .budget
                    .map(|b| b.try_charge(128 * cap as u64))
                    .transpose()
                    .ok()?;
                let degree = count(edge, &[self.edge, k]);
                let (queue, _) =
                    walk.reachable(ctx.graph, k, Demand::Complete(cap), || ctx.check())?;
                let extra = queue.len() as u64 - 1;
                visited = visited.checked_add(extra + 1)?;
                total = total.checked_add(degree.checked_mul(extra)?)?;
                Some(true)
            },
        )?;
        if let Some(t) = trace {
            t.note("overlap_keys", hits);
            t.note("visited", visited);
        }
        Some(total)
    }
}

#[cfg(test)]
mod tests;
