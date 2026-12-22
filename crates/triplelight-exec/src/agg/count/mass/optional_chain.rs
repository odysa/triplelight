//! Two separate OPTIONALs can assign a previously unbound variable.
//! Preserve the global second posting when the first edge is missing.
//! Otherwise each first edge contributes one plus a repeated-key excess.
mod proof;
mod reverse;
#[cfg(test)]
mod tests;

use super::{
    Ctx, GraphPattern, Mass, MemoryBudget, Slot, Snapshot, Spoke, Star, TermId, TriplePattern,
    Work, live,
};
use crate::plan_trace::Trace;
use proof::Shape;
use reverse::Reverse;
use triplelight_rdf::Variable;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Plan {
    Root,
    Reverse,
    Race,
}

#[derive(Default)]
struct Metrics {
    tail: u64,
    missing: u128,
    edges: u128,
    forward: u128,
    reverse: u128,
    owners: u128,
    heavy: u128,
    parents: u128,
    qualifying: u128,
    finished: bool,
}

impl Metrics {
    fn record(&self, work: &Work, trace: &mut Trace) {
        trace.note("seeks", work.seeks);
        trace.note("counts", work.counts);
        trace.note("root_requests", work.root_requests);
        trace.note("root_declines", work.root_declines);
        trace.note("root_keys", work.root_keys);
        trace.note("live", work.live);
        trace.note("missing", self.missing);
        trace.note("edges", self.edges);
        trace.note("tail", self.tail);
        trace.note("forward", self.forward);
        trace.note("reverse", self.reverse);
        trace.note("owners", self.owners);
        trace.note("heavy", self.heavy);
        trace.note("parents", self.parents);
        trace.note("qualified", self.qualifying);
        trace.note("reverse_finished", u8::from(self.finished));
    }
}

fn invalid() -> ! {
    crate::storage_failure(std::io::Error::other(
        "OPTIONAL degree disagrees with ordered support",
    ))
}

fn successor(key: TermId) -> Option<TermId> {
    key.0.checked_add(1).map(TermId)
}

struct Chain<'a, S: Snapshot + ?Sized> {
    star: Star<'a, S>,
    link: Spoke,
    tail: Spoke,
}

impl<S: Snapshot + ?Sized> Chain<'_, S> {
    /// The first edge degree was already counted. Exactly two probes
    /// per edge now suffice, including a last child equal to u64::MAX.
    fn forward(&self, root: TermId, degree: u64, work: &mut Work, check: &dyn Fn()) -> Mass {
        let mut lower = Some(TermId(1));
        let mut sum = Mass::ZERO;
        for _ in 0..degree {
            check();
            let child = self
                .link
                .neighbor(
                    self.star.graph,
                    root,
                    lower.unwrap_or_else(|| invalid()),
                    false,
                    work,
                )
                .unwrap_or_else(|| invalid());
            check();
            let n = self.tail.degree(self.star.graph, child, work);
            sum = sum.plus(Mass::from(n.saturating_sub(1)));
            lower = successor(child);
        }
        sum
    }
}

impl Plan {
    pub(super) fn parse(setting: &str) -> Option<Self> {
        match setting {
            "chain" => Some(Self::Root),
            "chain-reverse" => Some(Self::Reverse),
            "chain-race" => Some(Self::Race),
            _ => None,
        }
    }

    /// Schedule two independent traversals on the same compiled graph.
    /// The reverse cursor retains its own resume state. Neither traversal
    /// knows which policy is running or what the other one has observed.
    fn count<S: Snapshot + ?Sized>(
        self,
        chain: &Chain<'_, S>,
        packed: bool,
        work: &mut Work,
        metrics: &mut Metrics,
        check: &dyn Fn(),
    ) -> Mass {
        let mut counts = [0; super::MAX_ATOMS];
        let required = &mut counts[..chain.star.mandatory.len()];
        for (n, spoke) in required.iter_mut().zip(chain.star.mandatory) {
            check();
            *n = spoke.total(chain.star.graph, work);
            if *n == 0 {
                return Mass::ZERO;
            }
        }
        let first = (0..required.len())
            .min_by_key(|&i| required[i])
            .expect("mandatory star");
        check();
        let total = chain.tail.total(chain.star.graph, work);
        metrics.tail = total;
        let mut reverse = Reverse::new(total);
        let mut forward_sum = Mass::ZERO;
        let mut reverse_sum = None;
        let source = live::Source::new(first, required, packed);
        let baseline = source.sum(&chain.star, work, check, |key, weight, work| {
            check();
            let weight = weight.times(chain.star.multiplier(key, None, work));
            let degree = chain.link.degree(chain.star.graph, key, work);
            if degree == 0 {
                metrics.missing += 1;
                return weight.times(total.max(1).into());
            }
            metrics.edges += u128::from(degree);
            if total > 1 && self != Plan::Reverse && reverse_sum.is_none() {
                // The entire root contribution has a known forward
                // price. Spend that amount on the reverse correction
                // before deciding whether to read any of these edges.
                if self == Plan::Race {
                    reverse_sum = reverse.run(chain, 2 * metrics.edges, work, metrics, check);
                }
                if reverse_sum.is_none() {
                    let start = work.probes();
                    let extra = chain.forward(key, degree, work, check);
                    let cost = work.probes() - start;
                    debug_assert_eq!(cost, 2 * u128::from(degree));
                    metrics.forward += cost;
                    forward_sum = forward_sum.plus(weight.times(extra));
                }
            }
            weight.times(degree.into())
        });
        if self == Plan::Reverse && total > 1 && metrics.edges > 0 {
            reverse_sum = reverse.run(chain, u128::MAX, work, metrics, check);
        }
        metrics.finished = reverse_sum.is_some();
        baseline.plus(reverse_sum.unwrap_or(forward_sum))
    }
}

fn execute<S: Snapshot + ?Sized>(
    shape: &Shape<'_>,
    plan: Plan,
    packed: bool,
    graph: &S,
    budget: Option<&MemoryBudget>,
    column: impl Fn(&Variable) -> usize,
    compile: impl Fn(&TriplePattern) -> [Slot; 3],
    check: &dyn Fn(),
    trace: &mut Option<Trace>,
) -> Option<Mass> {
    let bytes = (shape.width() * size_of::<Spoke>()) as u64;
    if let Some(t) = trace {
        t.note("descriptor_bytes", bytes);
    }
    let _held = budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
    let mut buffer = Vec::with_capacity(shape.width());
    if buffer.capacity() > shape.width() {
        return None;
    }
    check();
    let (n, link, tail) = shape.compile(column, compile, &mut buffer);
    let (mandatory, optional) = buffer.split_at(n);
    let star = Star {
        graph,
        mandatory,
        optional,
    };
    let mut work = Work::default();
    let mut metrics = Metrics::default();
    let chain = Chain { star, link, tail };
    let value = plan.count(&chain, packed, &mut work, &mut metrics, check);
    check();
    if let Some(t) = trace {
        metrics.record(&work, t);
    }
    Some(value)
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn try_optional_chain(
        &self,
        inner: &GraphPattern,
        plan: Plan,
        packed: bool,
    ) -> Option<u64> {
        let shape = Shape::recognize(inner)?;
        let mut trace = crate::plan_trace::enabled().then(|| Trace::new(&[], 1));
        let result = on_data!(self, |graph| execute(
            &shape,
            plan,
            packed,
            graph,
            self.budget,
            |v| self.var(v),
            |p| self.slots(p),
            &|| self.check(),
            &mut trace
        ));
        if let Some(mut t) = trace {
            t.note("policy", format_args!("{plan:?}"));
            t.note("packed", u8::from(packed));
            let outcome = match result {
                Some(value) if value.fits() => "accepted",
                Some(_) => "overflow",
                None => "budget",
            };
            t.note("outcome", outcome);
            t.finish("optional-chain", usize::from(outcome == "accepted"));
        }
        result.map(Mass::exact)
    }
}
