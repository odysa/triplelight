//! Terminal integer range counts over a losslessly tagged POS snapshot.
use crate::{
    Ctx, Entailment, IdSolutions, Options,
    model::{TermId, id_tag},
    sparql::{Expression, GraphPattern, NamedNodePattern, TermPattern},
    storage::Snapshot,
};
use triplelight_core::value_id::try_encode_canonical;
use triplelight_rdf::Variable;

type Posting = [TermId; 2];

/// Restrict only the canonical interval. Validate every conjunct, even if
/// the intersection becomes empty, before evaluating any residual runs.
fn restrict<'a>(rows: &'a [Posting], expr: &Expression, var: &Variable) -> Option<&'a [Posting]> {
    use Expression::*;
    let (lhs, rhs) = match expr {
        And(a, b) => return restrict(restrict(rows, a, var)?, b, var),
        Greater(a, b) | GreaterOrEqual(a, b) | Less(a, b) | LessOrEqual(a, b) | Equal(a, b) => {
            (a.as_ref(), b.as_ref())
        }
        _ => return None,
    };
    let (v, lit, reverse) = match (lhs, rhs) {
        (Variable(v), Literal(l)) => (v, l, false),
        (Literal(l), Variable(v)) => (v, l, true),
        _ => return None,
    };
    if v != var || lit.datatype() != triplelight_rdf::vocab::xsd::INTEGER {
        return None;
    }
    let id = try_encode_canonical(lit.as_ref())?;
    let lower = || rows.partition_point(|r| r[0] < id);
    let upper = || rows.partition_point(|r| r[0] <= id);
    if matches!(expr, Equal(..)) {
        return Some(&rows[lower()..upper()]);
    }
    let inclusive = matches!(expr, LessOrEqual(..) | GreaterOrEqual(..));
    let prefix = matches!(expr, Less(..) | LessOrEqual(..)) != reverse;
    let at = if inclusive == prefix {
        upper()
    } else {
        lower()
    };
    Some(if prefix { &rows[..at] } else { &rows[at..] })
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_integer_count(
        &self,
        pattern: &GraphPattern,
        opts: &Options<'_>,
    ) -> Option<IdSolutions> {
        if !opts.numeric_range_pushdown
            || !opts.range_pushdown
            || opts.general_group
            || opts.entailment != Entailment::Simple
            || self.dataset.is_some()
            || self.data.get().is_some()
        {
            return None;
        }
        let (projected, GraphPattern::Filter { expr, inner }) = self.terminal_count(pattern)?
        else {
            return None;
        };
        let GraphPattern::Bgp { patterns } = inner.as_ref() else {
            return None;
        };
        let [t] = patterns.as_slice() else {
            return None;
        };
        let (TermPattern::Variable(s), NamedNodePattern::NamedNode(p), TermPattern::Variable(o)) =
            (&t.subject, &t.predicate, &t.object)
        else {
            return None;
        };
        if s == o {
            return None;
        }
        self.check();
        let rows = self.snap.integer_pos(self.lookup(&p.clone().into())?)?;
        let start = rows.partition_point(|r| id_tag::of(r[0]) < id_tag::INLINE_INT);
        let end = rows.partition_point(|r| id_tag::of(r[0]) <= id_tag::INLINE_INT);
        if start == end {
            return None;
        }
        let mut n = restrict(&rows[start..end], expr, o)?.len();
        let trace =
            crate::plan_trace::enabled().then(|| crate::plan_trace::Trace::new(patterns, 1));
        let mut residual_terms = 0usize;
        if start != 0 || end != rows.len() {
            let _held = self.reserve(self.row_bytes());
            let mut row = self.empty_row();
            let col = self.var(o);
            // Only the object can affect this deterministic comparison.
            // Evaluate each exceptional term once, preserving bag multiplicity.
            for mut tail in [&rows[..start], &rows[end..]] {
                while let Some(&[id, _]) = tail.first() {
                    self.check();
                    let size = if tail.get(1).is_some_and(|r| r[0] == id) {
                        tail.partition_point(|r| r[0] == id)
                    } else {
                        1
                    };
                    residual_terms += 1;
                    row[col] = id;
                    if self.ebv(expr, &row) {
                        n += size
                    }
                    tail = &tail[size..];
                }
            }
        }
        self.check();
        let _held = self.reserve(size_of::<TermId>() as u64);
        let ids = vec![self.count_literal(n)];
        if let Some(mut tr) = trace {
            tr.note("canonical", end - start);
            tr.note("residual_rows", rows.len() - (end - start));
            tr.note("residual_terms", residual_terms);
            tr.note("matches", n);
            tr.finish("integer-range-count", 1);
        }
        Some(IdSolutions {
            vars: vec![projected.clone()],
            scratch: self.collect_scratch(&ids),
            ids,
            rows: 1,
        })
    }
}
