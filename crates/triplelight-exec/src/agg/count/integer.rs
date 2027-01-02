//! Terminal aggregates over losslessly tagged POS intervals.
mod fold;
mod star;
use fold::{Fold, Scalar};

fn run_len(rows: &[[TermId; 2]], id: TermId) -> usize {
    if rows.get(1).is_some_and(|r| r[0] == id) {
        rows.partition_point(|r| r[0] == id)
    } else {
        1
    }
}

use crate::{
    Ctx, Entailment, IdSolutions, Options,
    model::{TermId, id_tag},
    sparql::{Expression, GraphPattern, NamedNodePattern, TermPattern},
    storage::Snapshot,
};
use triplelight_core::value_id::{InlineNum, inline_num, signed, try_encode_canonical};
use triplelight_rdf::Variable;

fn integer(id: TermId) -> i64 {
    let Some(InlineNum::Integer(n)) = inline_num(id) else {
        unreachable!("certified integer tag")
    };
    n
}

/// A cut lies immediately before (false) or after (true) an integer.
/// Preserve open ends so decimal values between consecutive integers survive.
type Cut = (i64, bool);
fn bounds(expr: &Expression, var: &Variable) -> Option<(Cut, Cut)> {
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
        return Some(((n, false), (n, true)));
    }
    let strict = matches!(expr, Less(..) | Greater(..));
    if matches!(expr, Less(..) | LessOrEqual(..)) != reverse {
        Some(((i64::MIN, false), (n, !strict)))
    } else {
        Some(((n, strict), (i64::MAX, true)))
    }
}

type Pair = [TermId; 2];

/// Split POS in tag order. Clip only the two certified numeric bands.
/// The three remaining bands must be checked even for an empty interval.
/// Report the untrimmed numeric cardinalities for tracing.
fn intervals(rows: &[Pair], low: Cut, high: Cut) -> ([&[Pair]; 5], usize, usize) {
    let start = rows.partition_point(|r| id_tag::of(r[0]) < id_tag::INLINE_INT);
    let end = rows.partition_point(|r| id_tag::of(r[0]) <= id_tag::INLINE_INT);
    let canonical = &rows[start..end];
    let left = canonical.partition_point(|r| (integer(r[0]), false) < low);
    let n = canonical[left..].partition_point(|r| (integer(r[0]), false) < high);
    let a = rows.partition_point(|r| id_tag::of(r[0]) < id_tag::SIGNED_DECIMAL);
    let b = rows.partition_point(|r| id_tag::of(r[0]) <= id_tag::SIGNED_DECIMAL);
    let decimals = &rows[a..b];
    let lo = signed::cut(low.0, low.1);
    let hi = signed::cut(high.0, high.1);
    let skip = decimals.partition_point(|r| r[0] < lo);
    let take = decimals[skip..].partition_point(|r| r[0] < hi);

    (
        [
            &rows[..start],
            &canonical[left..left + n],
            &rows[end..a],
            &decimals[skip..skip + take],
            &rows[b..],
        ],
        canonical.len(),
        decimals.len(),
    )
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn try_numeric_aggregate(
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
        let (projected, body, agg) = self.terminal_scalar(pattern)?;
        let (filter, inner) = match body {
            GraphPattern::Filter { expr, inner } => (Some(expr), inner.as_ref()),
            _ => (None, body),
        };
        let GraphPattern::Bgp { patterns } = inner else {
            return None;
        };
        if patterns.len() > 1 {
            let bytes = star::state_bytes(patterns.len())?;
            if self.budget.is_some_and(|b| b.check_fit(bytes).is_err()) {
                return None;
            }
            let held = self.reserve(bytes);
            let scalar = star::evaluate(self.snap, patterns, agg, filter, || self.check())?;
            drop(held);
            return Some(self.numeric_result(projected, scalar));
        }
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
        let mut fold = Fold::new(agg, o)?;
        let count = matches!(fold, Fold::Count);
        if count && filter.is_none() {
            return None;
        }
        let trace =
            crate::plan_trace::enabled().then(|| crate::plan_trace::Trace::new(patterns, 1));
        self.check();
        let predicate = self.lookup(&p.clone().into())?;
        let rows = self.snap.integer_pos(predicate)?;
        let (low, high) = match filter {
            Some(expr) => bounds(expr, o)?,
            None => ((i64::MIN, false), (i64::MAX, true)),
        };
        if filter.is_some()
            && let Some((value, n)) = fold.subtotals(self.snap, predicate, low..high)
        {
            self.check();
            if let Some(mut tr) = trace {
                tr.note("matches", n);
                if matches!(value, Scalar::Existing(crate::UNBOUND)) {
                    tr.note("sum_overflow", 1);
                }
                tr.finish("decimal-cut-subtotals", 1);
            }
            return Some(self.numeric_result(projected, value));
        }
        let ([before, ints, between, decimals, after], int_rows, decimal_rows) =
            intervals(rows, low, high);
        fold.interval(ints, || self.check())?;
        fold.interval(decimals, || self.check())?;
        let mut n = ints.len() + decimals.len();
        let residual = rows.len() - int_rows - decimal_rows;
        let mut residual_terms = 0usize;
        let mut general = 0usize;
        let ranked = if count && residual != 0 {
            self.snap.integer_residual_count(predicate, low..high)
        } else {
            None
        };
        if let Some(matches) = ranked {
            n += matches;
        } else if residual != 0 {
            let _held = self.reserve(self.row_bytes());
            let mut row = self.empty_row();
            let col = self.var(o);
            // Only the object can affect this deterministic comparison.
            // Evaluate each exceptional term once, preserving bag multiplicity.
            for mut tail in [before, between, after] {
                while let Some(&[id, _]) = tail.first() {
                    self.check();
                    let size = run_len(tail, id);
                    residual_terms += 1;
                    // Borrow the original term. Parsing via the evaluator keeps
                    // its integer semantics without interning a normalized alias.
                    let mut number = None;
                    self.snap
                        .with_term(id, &mut |term| number = crate::expr::term_ref_num(term))
                        .unwrap_or_else(|e| crate::storage_failure(e));
                    let matched = match (filter, number) {
                        (None, _) => true,
                        (_, Some(crate::expr::Num::Int(v))) => {
                            low <= (v, false) && (v, false) < high
                        }
                        (Some(expr), _) => {
                            general += 1;
                            row[col] = id;
                            self.ebv(expr, &row)
                        }
                    };
                    if matched {
                        if !count {
                            fold.observe(&tail[..size], number?)?;
                        }
                        n += size;
                    }
                    tail = &tail[size..];
                }
            }
        }
        self.check();
        let value = fold.finish(n, self.snap.numeric_pso_order())?;
        if let Some(mut tr) = trace {
            tr.note("canonical", int_rows);
            tr.note("residual_rows", residual);
            tr.note("residual_terms", residual_terms);
            tr.note("matches", n);
            tr.note("general", general);
            tr.note("signed_decimals", decimal_rows);
            if ranked.is_some() {
                tr.note("ranked_rows", residual);
            }
            tr.finish(
                if count {
                    "integer-range-count"
                } else {
                    "numeric-interval-fold"
                },
                1,
            );
        }
        Some(self.numeric_result(projected, value))
    }

    fn numeric_result(&self, projected: &Variable, value: Scalar) -> IdSolutions {
        let _held = self.reserve(size_of::<TermId>() as u64);
        let ids = vec![match value {
            Scalar::Count(n) => self.count_literal(n),
            Scalar::Existing(id) => id,
            Scalar::Computed(num) => self.intern(&num.term()),
        }];
        IdSolutions {
            vars: vec![projected.clone()],
            scratch: self.collect_scratch(&ids),
            ids,
            rows: 1,
        }
    }
}
