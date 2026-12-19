//! GROUP BY straight over a BGP's flat result buffer (`Ctx::eval_bgp_filtered_flat`), e.g. BSBM BI q3's
//! `{ ?review bsbm:reviewFor ?product . ?review dc:date ?date FILTER(...) } GROUP BY ?product` with `COUNT(?review)`,
//! or LUBM `GROUP BY ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)`.
//! The general route turns every solution into its own `Row` (one allocation each) only for aggregation to read it
//! once; here the rows are read in place, in the same order, so the groups, their order and their values are the same.
use super::super::{conjuncts, phase, plan_trace, triple_term_free, Ctx, Row};
use crate::sparql::{AggregateExpression, GraphPattern};
use crate::storage::Snapshot;
use triplelight_rdf::Variable;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The grouped rows if `inner` is a BGP, or a FILTER over one whose conjuncts all run inside it, and
    /// `try_fast_group` supports `(keys, aggs)`; `Err(input)` (unchanged) otherwise.
    pub(crate) fn try_flat_count_group(&self, inner: &GraphPattern, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], input: Vec<Row>) -> Result<Vec<Row>, Vec<Row>> {
        if self.general_group || self.vars.is_empty() { return Err(input) }
        let Some(specs) = self.parse_fast_specs(aggs) else { return Err(input) };
        let (patterns, filter) = match inner {
            GraphPattern::Bgp { patterns } => (patterns, None),
            GraphPattern::Filter { expr, inner } => match inner.as_ref() {
                GraphPattern::Bgp { patterns } => (patterns, Some(expr)),
                _ => return Err(input),
            },
            _ => return Err(input),
        };
        if !triple_term_free(patterns) { return Err(input) }
        let early = match filter {
            None => Vec::new(),
            Some(expr) => {
                // `eval_filter` rewrites `?a = ?b` over non-literals into a join; leave those to it.
                if conjuncts(expr).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) { return Err(input) }
                let (early, late) = self.pushed_filters(expr, inner);
                if early.is_empty() || !late.is_empty() { return Err(input) }
                early
            }
        };
        let kidx: Vec<usize> = keys.iter().map(|v| self.var(v)).collect();
        let w = self.vars.len();
        self.check();
        // The flat route bypasses `eval` for both the Filter and BGP, so record those observed children here.
        let filter_operator = filter.map(|_| plan_trace::operator(inner, input.len()));
        let bgp_pattern = match inner { GraphPattern::Filter { inner, .. } => inner.as_ref(), _ => inner };
        let bgp_operator = plan_trace::operator(bgp_pattern, input.len());
        if filter.is_none()
            && let Some((key_col, value_col, out_cols)) = Self::single_key_count_spec(&kidx, &specs, aggs)
            && let Some(out) = phase::group(|| self.try_factorized_count_group(patterns, &input, key_col, value_col, &out_cols))
        {
            bgp_operator.finish(out.len());
            return Ok(out);
        }
        let flat = self.eval_bgp_filtered_flat(patterns, input, &early);
        let rows_out = flat.len() / w;
        bgp_operator.finish(rows_out);
        if let Some(operator) = filter_operator { operator.finish(rows_out); }
        // The same charge as the BGP's materialized rows (`Ctx::eval`).
        self.fits(rows_out as u64 * self.row_bytes());
        // Aggregated in memory unless that runs out of budget; then one key partition at a time from disk (#111).
        if (kidx.is_empty() || !self.forced_spill(rows_out))
            && let Some(out) = phase::group(|| {
                self.in_memory_or_spill(!kidx.is_empty(), || {
                    self.try_fast_group_flat(&flat, w, keys, aggs)
                        .expect("fast group specs already validated")
                })
            })
        {
            return Ok(out);
        }
        let spilled = self.spill_for_group(&kidx, rows_out, flat.chunks_exact(w));
        drop(flat);
        Ok(phase::group(|| {
            self.group_partitions(&spilled, &kidx, |part| {
                self.try_fast_group(&part, &kidx, aggs)
                    .expect("fast group specs already validated")
            })
        }))
    }
}
