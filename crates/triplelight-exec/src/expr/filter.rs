//! Pushed FILTER conjuncts over a BGP's flat rows (`eval_bgp_flat`): each one runs as soon as its variables are
//! bound, through an ID comparison where the conjunct allows one and the memoized evaluator otherwise.
use crate::{expr, id_hash, impure, phase, Ctx, UNBOUND};
use crate::model::TermId;
use crate::sparql::Expression;
use crate::storage::Snapshot;
use std::collections::HashSet;
use triplelight_rdf::Term;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Applies each not-yet-applied filter whose variables are all bound, keeping rows whose filter is true.
    pub(crate) fn apply_filters(&self, rows: &mut Vec<TermId>, w: usize, filters: &[(&Expression, Vec<usize>)], bound: &HashSet<usize>, applied: &mut [bool], numeric_memo: &mut id_hash::IdMap<Option<expr::Num>>) {
        phase::filter(|| for (k, (e, vs)) in filters.iter().enumerate() {
            if applied[k] || !vs.iter().all(|v| bound.contains(v)) { continue }
            applied[k] = true;
            if let Some(kept) = self.filter_text_literals(e, rows, w) {
                *rows = kept;
                continue;
            }
            if let Some((col, c, eq)) = self.id_equality(e) {
                // `?x = <iri>` / `?x != <iri>` (also sameTerm) on stored terms is ID (in)equality: the dictionary maps
                // each IRI/blank node to one ID, and an IRI never equals a literal or another IRI. Scratch IDs
                // (computed terms) take the general path.
                retain_rows(rows, w, |r| {
                    let x = r[col];
                    if x == UNBOUND { false } else if x.0 >> 60 == 0xe {
                        self.ebv(e, r)
                    } else { (Some(x) == c) == eq }
                });
                continue;
            }
            let fast = expr::NumFilter::compile(e, &self.vars);
            let mut val = |id: TermId| *numeric_memo.entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
            // A filter over one variable (and no EXISTS) depends only on that column's term: memoize its result per
            // term ID, so e.g. a date range over many reviews decodes each distinct date once.
            let single = match vs.as_slice() { [c] if !impure(e) => Some(*c), _ => None };
            let mut by_id: id_hash::IdMap<bool> = id_hash::IdMap::default();
            // A one-variable filter's verdict per term ID, in a small direct-mapped table in front of `by_id` (and of
            // the numeric path's memo): a date range over millions of rows with a few thousand distinct dates then
            // costs one array probe per row instead of a hash lookup.
            const SLOTS: usize = 1 << 13;
            let mut direct: Vec<(TermId, bool)> = if single.is_some() { vec![(UNBOUND, false); SLOTS] } else { Vec::new() };
            let mut n = 0usize;
            retain_rows(rows, w, |r| {
                if n.is_multiple_of(4096) { self.check() }
                n += 1;
                // A one-variable filter's result is a function of that column's ID, whichever path computes it.
                let slot = single.map(|c| (r[c].0 as usize ^ (r[c].0 >> 13) as usize) & (SLOTS - 1));
                if let (Some(c), Some(s)) = (single, slot) && r[c] != UNBOUND && direct[s].0 == r[c] { return direct[s].1 }
                let b = match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                    Some(Ok(b)) => b == Some(true),
                    _ => match single {
                        Some(c) => *by_id.entry(r[c]).or_insert_with(|| self.ebv(e, r)),
                        None => self.ebv(e, r),
                    },
                };
                if let (Some(c), Some(s)) = (single, slot) && r[c] != UNBOUND { direct[s] = (r[c], b) }
                b
            });
        })
    }

    /// `(column, constant's stored ID, is_equality)` for `?x = <iri>`, `?x != <iri>`, `sameTerm(?x, <iri>)` and their
    /// mirrored forms, where the constant is an IRI (blank nodes cannot appear as query constants).
    fn id_equality(&self, e: &Expression) -> Option<(usize, Option<TermId>, bool)> {
        let (a, b, eq) = match e {
            Expression::Equal(a, b) | Expression::SameTerm(a, b) => (a, b, true),
            Expression::Not(inner) => match inner.as_ref() { Expression::Equal(a, b) => (a, b, false), _ => return None },
            _ => return None,
        };
        let (v, n) = match (a.as_ref(), b.as_ref()) {
            (Expression::Variable(v), Expression::NamedNode(n)) | (Expression::NamedNode(n), Expression::Variable(v)) => (v, n),
            _ => return None,
        };
        let col = *self.vars.get(v.as_str())?;
        Some((col, self.lookup(&Term::NamedNode(n.clone())), eq))
    }
}

/// Keeps the rows of the flat buffer `rows` (`w` IDs each) for which `keep` is true, in order, compacting them in place
/// so the buffer is never copied.
pub(crate) fn retain_rows(rows: &mut Vec<TermId>, w: usize, mut keep: impl FnMut(&[TermId]) -> bool) {
    if w == 0 { return }
    let n = rows.len() / w;
    let mut kept = 0;
    for i in 0..n {
        if keep(&rows[i * w..(i + 1) * w]) {
            if kept != i { rows.copy_within(i * w..(i + 1) * w, kept * w) }
            kept += 1;
        }
    }
    rows.truncate(kept * w);
}
