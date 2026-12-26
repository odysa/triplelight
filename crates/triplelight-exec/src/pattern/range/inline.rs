//! A predicate's tag mask is a conservative set, never a cardinality.
//! Intersect bounds only within their own ordered tag. Keep the other
//! numeric tags, dictionary literals and WAL terms for SPARQL comparison.
//! No dictionary proof, distinct-object list or per-object seek is needed.
use super::{Ctx, Expression, Perm, Side, Snapshot, TermId, id_tag, storage_failure};
use crate::expr::Coverage;
use crate::model::TripleBatch;
use std::ops::{
    Bound::{Excluded, Included, Unbounded},
    Range,
};
use triplelight_core::value_id::{inline_range_bounds, try_encode_canonical};

const NUMERIC: u16 =
    (1 << id_tag::INLINE_INT) | (1 << id_tag::INLINE_DEC) | (1 << id_tag::INLINE_DBL);
const EXCEPTIONS: u16 = (1 << id_tag::LITERAL) | (1 << id_tag::DELTA) | (1 << id_tag::SCRATCH);

pub(crate) struct InlineRange {
    spans: Vec<Range<TermId>>,
    // The index identifies one specific conjunct in the BGP's pushed filters.
    checked: Vec<Coverage>,
}

impl InlineRange {
    /// Only the join that actually scanned the spans may use this proof.
    pub(crate) fn coverage(&self) -> &[Coverage] {
        &self.checked
    }

    pub(super) fn single_span(&self) -> Option<(TermId, TermId)> {
        let [span] = self.spans.as_slice() else {
            return None;
        };
        Some((span.start, span.end))
    }

    pub(super) fn is_empty(&self) -> bool {
        self.spans.is_empty()
    }

    /// Each span is half-open and disjoint, in ascending POS order.
    pub(crate) fn scan<S: Snapshot + ?Sized>(
        &self,
        snap: &S,
        predicate: TermId,
        mut emit: impl FnMut(TripleBatch),
    ) {
        for span in &self.spans {
            for batch in snap.scan_from(Perm::Pos, &[predicate], span.start) {
                let mut batch = batch.unwrap_or_else(|e| storage_failure(e));
                let end = batch.cols[1].partition_point(|&id| id < span.end);
                let done = end < batch.len();
                if end != 0 {
                    if done {
                        for col in &mut batch.cols {
                            col.truncate(end);
                        }
                    }
                    emit(batch);
                }
                if done {
                    break;
                }
            }
        }
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn inline_range(
        &self,
        p: TermId,
        column: usize,
        filters: &[(&Expression, Vec<usize>)],
        allow_numeric: bool,
    ) -> Option<InlineRange> {
        let mask = self.snap.object_tag_mask(p)?;
        let mut bounds = Vec::new();
        let mut candidates = mask;
        for (k, (expr, _)) in filters.iter().enumerate() {
            let Some((col, side, literal)) = self.range_constant(expr) else {
                continue;
            };
            if col != column {
                continue;
            }
            let Some(id) = try_encode_canonical(literal.as_ref()) else {
                continue;
            };
            let tag = id_tag::of(id);
            let compatible = match tag {
                id_tag::INLINE_INT..=id_tag::INLINE_DBL if allow_numeric => NUMERIC,
                id_tag::INLINE_DATE | id_tag::INLINE_DATETIME => 1 << tag,
                _ => continue,
            };
            let span = match side {
                Side::Lower { strict: true } => inline_range_bounds(Excluded(id), Unbounded),
                Side::Lower { strict: false } => inline_range_bounds(Included(id), Unbounded),
                Side::Upper { inclusive: true } => inline_range_bounds(Unbounded, Included(id)),
                Side::Upper { inclusive: false } => inline_range_bounds(Unbounded, Excluded(id)),
            }?;
            candidates &= compatible | EXCEPTIONS;
            bounds.push((k, tag, span));
        }
        if bounds.is_empty() {
            return None;
        }
        let mut spans = Vec::new();
        while candidates != 0 {
            let tag = u64::from(candidates.trailing_zeros());
            candidates &= candidates - 1;
            let mut span = TermId(tag << 60)..TermId((tag + 1) << 60);
            for (_, bound_tag, range) in &bounds {
                if *bound_tag == tag {
                    span.start = span.start.max(range.start);
                    span.end = span.end.min(range.end);
                }
            }
            if !span.is_empty() {
                spans.push(span)
            }
        }
        let mut checked = vec![Coverage::None; filters.len()];
        for (k, tag, _) in bounds {
            checked[k] = if spans.iter().all(|s| id_tag::of(s.start) == tag) {
                Coverage::All
            } else {
                Coverage::Tag { column, tag }
            };
        }
        Some(InlineRange { spans, checked })
    }

    /// Shared grouped counts consume distinct POS values, not triples.
    /// Jump over each duplicate run and check only the unproved conjuncts.
    pub(crate) fn inline_filtered_values(
        &self,
        p: TermId,
        column: usize,
        filters: &[(&Expression, Vec<usize>)],
    ) -> Option<Vec<TermId>> {
        let range = self.inline_range(p, column, filters, self.numeric_range_pushdown)?;
        let mut out = Vec::new();
        let mut probe = self.snap.probe(Perm::Pos);
        let mut row = self.empty_row();
        for span in &range.spans {
            let tag = id_tag::of(span.start);
            let residual: Vec<_> = filters
                .iter()
                .enumerate()
                .filter_map(|(k, (expr, _))| (!range.checked[k].covers_tag(tag)).then_some(*expr))
                .collect();
            let mut from = span.start;
            while let Some(id) = probe
                .seek(&[p], from)
                .unwrap_or_else(|e| storage_failure(e))
            {
                if id >= span.end {
                    break;
                }
                self.check();
                row[column] = id;
                if residual.iter().all(|expr| self.ebv(expr, &row)) {
                    out.push(id);
                }
                from = TermId(id.0 + 1);
            }
        }
        Some(out)
    }
}
