//! Terminal integer range counts over a losslessly tagged POS snapshot.
use crate::{
    Ctx, Entailment, IdSolutions, Options,
    model::{TermId, id_tag},
    sparql::{Expression, GraphPattern, NamedNodePattern, TermPattern},
    storage::Snapshot,
};
use triplelight_core::value_id::{InlineNum, inline_num, try_encode_canonical};
use triplelight_rdf::Variable;

fn integer(id: TermId) -> i64 {
    let Some(InlineNum::Integer(n)) = inline_num(id) else {
        unreachable!("certified integer tag")
    };
    n
}

/// Closed bounds cover the whole evaluator integer domain, including
/// residual values outside the codec. Only inline constants may shift
/// an endpoint by one, so strict comparisons cannot overflow i64.
fn bounds(expr: &Expression, var: &Variable) -> Option<(i64, i64)> {
    use Expression::*;
    let (lhs, rhs) = match expr {
        And(a, b) => {
            let (l, r) = bounds(a, var)?;
            let (x, y) = bounds(b, var)?;
            return Some((l.max(x), r.min(y)));
        }
        Greater(a, b) | GreaterOrEqual(a, b) | Less(a, b) | LessOrEqual(a, b) | Equal(a, b) => {
            (a.as_ref(), b.as_ref())
        }
        _ => return None,
    };
    let (v, constant, reverse) = match (lhs, rhs) {
        (Variable(v), l) => (v, l, false),
        (l, Variable(v)) => (v, l, true),
        _ => return None,
    };
    if v != var {
        return None;
    }
    // The parser may represent a negative constant as negation of
    // a magnitude one above the largest positive inline integer.
    let (lit, negative) = match constant {
        Literal(l) => (l, false),
        UnaryMinus(e) => {
            let Literal(l) = e.as_ref() else { return None };
            (l, true)
        }
        _ => return None,
    };
    if lit.datatype() != triplelight_rdf::vocab::xsd::INTEGER {
        return None;
    }
    let n = if negative {
        let crate::expr::Num::Int(v) = crate::expr::literal_num(lit.as_ref())? else {
            return None;
        };
        let neg = triplelight_rdf::Literal::from(v.checked_neg()?);
        integer(try_encode_canonical(neg.as_ref())?)
    } else {
        integer(try_encode_canonical(lit.as_ref())?)
    };
    if matches!(expr, Equal(..)) {
        return Some((n, n));
    }
    let shift = i64::from(matches!(expr, Less(..) | Greater(..)));
    if matches!(expr, Less(..) | LessOrEqual(..)) != reverse {
        Some((i64::MIN, n - shift))
    } else {
        Some((n + shift, i64::MAX))
    }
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
        let (low, high) = bounds(expr, o)?;
        let canonical = &rows[start..end];
        let left = canonical.partition_point(|r| integer(r[0]) < low);
        let mut n = canonical[left..].partition_point(|r| integer(r[0]) <= high);
        let trace =
            crate::plan_trace::enabled().then(|| crate::plan_trace::Trace::new(patterns, 1));
        let mut residual_terms = 0usize;
        let mut general = 0usize;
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
                    // Borrow the original term. Parsing via the evaluator keeps
                    // its integer semantics without interning a normalized alias.
                    let mut matched = None;
                    self.snap
                        .with_term(id, &mut |term| {
                            if let Some(crate::expr::Num::Int(v)) = crate::expr::term_ref_num(term)
                            {
                                matched = Some(low <= v && v <= high);
                            }
                        })
                        .unwrap_or_else(|e| crate::storage_failure(e));
                    if matched.unwrap_or_else(|| {
                        general += 1;
                        row[col] = id;
                        self.ebv(expr, &row)
                    }) {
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
            tr.note("general", general);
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
