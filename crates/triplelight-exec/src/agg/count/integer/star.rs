//! Factorized numeric stars. Each leaf variable occurs once. The center
//! is the only shared variable, so the other arms contribute multiplicity.
use super::{
    Cut, Pair, bounds,
    fold::{self, Fold, Scalar},
    intervals, run_len,
};
use crate::{
    expr::{self, Num},
    model::{Perm, TermId, id_tag},
    plan_trace,
    sparql::{AggregateExpression, Expression, NamedNodePattern, TermPattern, TriplePattern},
    storage::Snapshot,
    storage_failure,
};
use rust_decimal::Decimal;
use triplelight_core::value_id::signed;
use triplelight_rdf::Variable;

struct Arm<'a> {
    leaf: &'a Variable,
    pos: &'a [Pair],
    rows: &'a [Pair],
    range: Option<Range>,
}

pub(super) fn state_bytes(n: usize) -> Option<u64> {
    n.checked_mul(size_of::<Arm>())?.try_into().ok()
}

struct Range {
    low: Cut,
    high: Cut,
    begin: TermId,
    end: TermId,
}

impl Range {
    fn new(low: Cut, high: Cut) -> Self {
        Self {
            low,
            high,
            begin: signed::cut(low.0, low.1),
            end: signed::cut(high.0, high.1),
        }
    }
    fn accepts(&self, id: TermId, snap: &(impl Snapshot + ?Sized)) -> Option<bool> {
        Some(match id_tag::of(id) {
            id_tag::SIGNED_DECIMAL => self.begin <= id && id < self.end,
            id_tag::INLINE_INT => {
                let key = (super::integer(id), false);
                self.low <= key && key < self.high
            }
            _ => {
                let x = match number(snap, id)? {
                    Num::Int(i) => Decimal::from(i),
                    Num::Dec(d) => d,
                    _ => return None,
                };
                // Cut sentinels are outside every encodable constant,
                // but a residual decimal can lie beyond either sentinel.
                (self.low.0 == i64::MIN || (Decimal::from(self.low.0), self.low.1) <= (x, false))
                    && (self.high.0 == i64::MAX
                        || (x, false) < (Decimal::from(self.high.0), self.high.1))
            }
        })
    }
}

fn number(snap: &(impl Snapshot + ?Sized), id: TermId) -> Option<Num> {
    fold::number(id).or_else(|| {
        let mut num = None;
        snap.with_term(id, &mut |t| num = expr::term_ref_num(t))
            .unwrap_or_else(|e| storage_failure(e));
        num
    })
}

fn restrict(arms: &mut [Arm<'_>], expr: &Expression) -> Option<()> {
    if let Expression::And(a, b) = expr {
        restrict(arms, a)?;
        return restrict(arms, b);
    }
    for arm in arms {
        if let Some((mut low, mut high)) = bounds(expr, arm.leaf) {
            if let Some(r) = &arm.range {
                low = low.max(r.low);
                high = high.min(r.high);
            }
            arm.range = Some(Range::new(low, high));
            return Some(());
        }
    }
    None
}

impl Arm<'_> {
    // Move monotonically. Skip contiguous short prefixes cheaply and
    // switch to binary search when the subject gap is large.
    fn seek(&mut self, s: TermId) {
        for _ in 0..4 {
            if self.rows.first().is_none_or(|r| r[0] >= s) {
                return;
            }
            self.rows = &self.rows[run_len(self.rows, self.rows[0][0])..];
        }
        self.rows = &self.rows[self.rows.partition_point(|r| r[0] < s)..]
    }
}

// Each ordered object run is also a subject stream. Union a bounded
// number of such streams only as a necessary condition. Multiplicity
// always comes from the PSO runs, including all residual spellings.
#[derive(Default)]
struct Candidates<'a> {
    runs: [&'a [Pair]; 8],
    used: usize,
    postings: usize,
}

impl<'a> Candidates<'a> {
    fn from_arm(arm: &Arm<'a>, limit: usize) -> Option<Self> {
        let r = arm.range.as_ref()?;
        let (parts, _, _) = intervals(arm.pos, r.low, r.high);
        let postings = parts.iter().map(|part| part.len()).sum();
        if postings > limit {
            return None;
        }
        let mut streams = Self {
            postings,
            ..Self::default()
        };
        for mut part in parts {
            while let Some(&[o, _]) = part.first() {
                let n = run_len(part, o);
                *streams.runs.get_mut(streams.used)? = &part[..n];
                streams.used += 1;
                part = &part[n..];
            }
        }
        Some(streams)
    }

    fn seek(&mut self, s: TermId) -> Option<TermId> {
        self.runs[..self.used]
            .iter_mut()
            .filter_map(|run| {
                if run.first().is_some_and(|r| r[1] < s) {
                    *run = &run[run.partition_point(|r| r[1] < s)..];
                }
                run.first().map(|r| r[1])
            })
            .min()
    }
}

pub(super) fn evaluate(
    snap: &(impl Snapshot + ?Sized),
    patterns: &[TriplePattern],
    agg: &AggregateExpression,
    filter: Option<&Expression>,
    check: impl Fn(),
) -> Option<Scalar> {
    let TermPattern::Variable(center) = &patterns.first()?.subject else {
        return None;
    };
    let mut arms: Vec<Arm> = Vec::with_capacity(patterns.len());
    for t in patterns {
        check();
        let (TermPattern::Variable(s), NamedNodePattern::NamedNode(p), TermPattern::Variable(v)) =
            (&t.subject, &t.predicate, &t.object)
        else {
            return None;
        };
        if s != center || s == v || arms.iter().any(|a| a.leaf == v) {
            return None;
        }
        let id = snap
            .lookup(&p.clone().into())
            .unwrap_or_else(|e| storage_failure(e))?;
        let pos = snap.integer_pos(id)?;
        arms.push(Arm {
            leaf: v,
            pos,
            rows: snap.matching_tail(Perm::Pso, &[id])?,
            range: None,
        });
    }
    if let Some(expr) = filter {
        restrict(&mut arms, expr)?;
    }
    let (index, mut fold) = arms
        .iter()
        .enumerate()
        .find_map(|(i, a)| Some((i, Fold::new(agg, a.leaf)?)))?;
    arms.swap(0, index);
    let trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
    let limit = arms.iter().map(|arm| arm.rows.len()).min()? / 32;
    let mut candidates = arms
        .iter()
        .filter_map(|arm| Candidates::from_arm(arm, limit))
        .min_by_key(|c| c.postings);
    let mut n = 0usize;
    let mut common = 0usize;
    let mut s = arms[0].rows.first().map_or(crate::UNBOUND, |r| r[0]);
    'merge: loop {
        check();
        if let Some(ref mut streams) = candidates {
            let Some(next) = streams.seek(s) else { break };
            s = next;
        }
        for arm in &mut arms {
            arm.seek(s);
            let Some(&[next, _]) = arm.rows.first() else {
                break 'merge;
            };
            if next > s {
                s = next;
                continue 'merge;
            }
        }
        common += 1;
        let (target, others) = arms.split_first_mut()?;
        let mut product = 1usize;
        for arm in others {
            let (run, rest) = arm.rows.split_at(run_len(arm.rows, s));
            arm.rows = rest;
            let mut degree = run.len();
            if let Some(range) = &arm.range {
                degree = 0;
                for &[_, o] in run {
                    check();
                    degree += usize::from(range.accepts(o, snap)?);
                }
            }
            product = product.checked_mul(degree)?;
        }
        let (run, rest) = target.rows.split_at(run_len(target.rows, s));
        target.rows = rest;
        if target.range.is_none() && matches!(fold, Fold::Count) {
            n = n.checked_add(run.len().checked_mul(product)?)?;
        } else if product != 0 {
            for &[_, o] in run {
                check();
                if let Some(range) = &target.range
                    && !range.accepts(o, snap)?
                {
                    continue;
                }
                if !matches!(fold, Fold::Count) {
                    fold.weighted(o, s, number(snap, o)?, product)?;
                }
                n = n.checked_add(product)?;
            }
        }
        let Some(&[next, _]) = rest.first() else {
            break;
        };
        s = next;
    }
    check();
    let result = fold.finish(n, false)?;
    if let Some(mut tr) = trace {
        tr.note("centers", common);
        tr.note("matches", n);
        if let Some(streams) = candidates {
            tr.note("candidate_rows", streams.postings);
            tr.note("streams", streams.used);
            tr.finish("numeric-star-seek", 1);
        } else {
            tr.finish("numeric-star-merge", 1);
        }
    }
    Some(result)
}
