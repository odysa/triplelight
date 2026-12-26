//! A predicate's tag mask is a conservative set, never a cardinality.
//! Intersect bounds only within their own ordered tag. Keep the other
//! unproved numeric tags, dictionary literals and WAL terms for SPARQL
//! comparison. Fixed-point cuts include exact integer/decimal promotion.
//! No dictionary proof, distinct-object list or per-object seek is needed.
use super::{HashMap, Planner, Expression, Perm, Side, Snapshot, TermId, id_tag, storage_failure};
use crate::expr::Coverage;
use crate::model::TripleBatch;
use std::ops::{
    Bound::{Excluded, Included, Unbounded},
    Range,
};
use triplelight_core::value_id::{fixed_cut, inline_range_bounds, try_encode_canonical};

const NUMERIC: u16 =
    (1 << id_tag::INLINE_INT) | (1 << id_tag::INLINE_DEC) | (1 << id_tag::INLINE_DBL);
const EXCEPTIONS: u16 = (1 << id_tag::LITERAL) | (1 << id_tag::DELTA) | (1 << id_tag::SCRATCH);

/// A bound is licensed only on the tags where it has a proved preimage.
/// `eligible` includes potentially matching tags needing a residual test.
struct Cut {
    filter: usize,
    side: Side,
    id: TermId,
    eligible: u16,
}

impl Cut {
    fn new(filter: usize, side: Side, id: TermId, numeric: bool) -> Option<Self> {
        let tag = id_tag::of(id);
        let compatible = match tag {
            id_tag::INLINE_INT..=id_tag::INLINE_DBL if numeric => NUMERIC,
            id_tag::INLINE_DATE | id_tag::INLINE_DATETIME => 1 << tag,
            _ => return None,
        };
        Some(Self {
            filter,
            side,
            id,
            eligible: compatible | EXCEPTIONS,
        })
    }

    /// Intersect in the tag's own coordinate system. A declined projection
    /// leaves both the candidate span and this filter's proof unchanged.
    fn intersect(&self, tag: u64, span: &mut Range<TermId>) -> bool {
        let edge = if id_tag::of(self.id) == tag {
            let bound = match self.side {
                Side::Lower { strict: true } => inline_range_bounds(Excluded(self.id), Unbounded),
                Side::Lower { strict: false } => inline_range_bounds(Included(self.id), Unbounded),
                Side::Upper { inclusive: true } => {
                    inline_range_bounds(Unbounded, Included(self.id))
                }
                Side::Upper { inclusive: false } => {
                    inline_range_bounds(Unbounded, Excluded(self.id))
                }
            };
            bound.map(|range| match self.side {
                Side::Lower { .. } => range.start,
                Side::Upper { .. } => range.end,
            })
        } else {
            let after = matches!(
                self.side,
                Side::Lower { strict: true } | Side::Upper { inclusive: true }
            );
            fixed_cut(self.id, tag, after)
        };
        let Some(edge) = edge else { return false };
        match self.side {
            Side::Lower { .. } => span.start = span.start.max(edge),
            Side::Upper { .. } => span.end = span.end.min(edge),
        }
        true
    }
}

pub(super) struct InlineRange {
    spans: Vec<Range<TermId>>,
    // The index identifies one specific conjunct in the BGP's pushed filters.
    checked: Vec<Coverage>,
}

impl InlineRange {
    fn from_cuts(mask: u16, column: usize, filter_count: usize, cuts: &[Cut]) -> Option<Self> {
        if cuts.is_empty() {
            return None;
        }
        let mut candidates = cuts.iter().fold(mask, |m, cut| m & cut.eligible);
        let mut licensed = vec![0u16; filter_count];
        let mut spans = Vec::new();
        let mut live = 0u16;
        while candidates != 0 {
            let tag = u64::from(candidates.trailing_zeros());
            candidates &= candidates - 1;
            let mut span = TermId(tag << 60)..TermId((tag + 1) << 60);
            for cut in cuts {
                if cut.intersect(tag, &mut span) {
                    licensed[cut.filter] |= 1 << tag;
                }
            }
            if !span.is_empty() {
                live |= 1 << tag;
                spans.push(span);
            }
        }
        let checked = licensed
            .into_iter()
            .map(|tags| {
                if tags & live == 0 {
                    Coverage::None
                } else if tags & live == live {
                    Coverage::All
                } else {
                    Coverage::Tags { column, tags }
                }
            })
            .collect();
        Some(Self { spans, checked })
    }

    /// Only the join that actually scanned the spans may use this proof.
    pub(super) fn coverage(&self) -> &[Coverage] {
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
    pub(super) fn scan<S: Snapshot + ?Sized>(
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

impl<S: Snapshot + ?Sized> Planner<'_, S> {
    pub(super) fn inline_range(
        &self,
        vars: &HashMap<String, usize>,
        p: TermId,
        column: usize,
        filters: &[(&Expression, Vec<usize>)],
        allow_numeric: bool,
    ) -> Option<InlineRange> {
        let mask = self.snap.object_tag_mask(p)?;
        let cuts: Vec<_> = filters
            .iter()
            .enumerate()
            .filter_map(|(k, (expr, _))| {
                let (col, side, literal) = self.range_constant(vars, expr)?;
                if col != column {
                    return None;
                }
                Cut::new(
                    k,
                    side,
                    try_encode_canonical(literal.as_ref())?,
                    allow_numeric,
                )
            })
            .collect();
        InlineRange::from_cuts(mask, column, filters.len(), &cuts)
    }

    /// Shared grouped counts consume distinct POS values, not triples.
    /// Jump over each duplicate run and check only the unproved conjuncts.
    pub(crate) fn inline_filtered_values(
        &self,
        vars: &HashMap<String, usize>,
        p: TermId,
        column: usize,
        filters: &[(&Expression, Vec<usize>)],
        check: impl Fn(),
        evaluate: impl Fn(&Expression, &crate::Row) -> bool,
    ) -> Option<Vec<TermId>> {
        let range = self.inline_range(vars, p, column, filters, self.numeric)?;
        let mut out = Vec::new();
        let mut probe = self.snap.probe(Perm::Pos);
        let mut row = vec![super::UNBOUND; vars.len()];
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
                check();
                row[column] = id;
                if residual.iter().all(|expr| evaluate(expr, &row)) {
                    out.push(id);
                }
                from = TermId(id.0 + 1);
            }
        }
        Some(out)
    }
}
