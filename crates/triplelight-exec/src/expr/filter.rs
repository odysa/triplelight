//! Pushed FILTER conjuncts over a BGP's flat rows (`eval_bgp_flat`): each one runs as soon as its variables are
//! bound, through an ID comparison where the conjunct allows one and the memoized evaluator otherwise.
use crate::{expr, id_hash, impure, phase, Ctx, UNBOUND};
use crate::model::{id_tag, TermId};
use crate::sparql::Expression;
use crate::storage::Snapshot;
use std::collections::HashSet;
use triplelight_rdf::Term;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// For a conjunct `?v op c` (or `c op ?v`) whose constant is a canonical `xsd:date` on a typed base, the column of
    /// `?v` and a test deciding the conjunct for a tag-5 ID by comparing IDs: a typed base's date IDs are day counts, in
    /// date order, and `lookup` answers a canonical date's ID whether or not it is stored. `None` on any other base or
    /// conjunct. Other values (dictionary or delta literals, any non-date term) are the caller's to evaluate.
    fn typed_date_test(&self, e: &Expression) -> Option<(usize, impl Fn(TermId) -> bool + use<S>)> {
        let (a, b, greater, or_equal) = match e {
            Expression::Greater(a, b) => (a, b, true, false),
            Expression::GreaterOrEqual(a, b) => (a, b, true, true),
            Expression::Less(a, b) => (a, b, false, false),
            Expression::LessOrEqual(a, b) => (a, b, false, true),
            _ => return None,
        };
        // Normalize to `?v op c`: a mirrored comparison flips the direction.
        let (v, l, greater) = match (a.as_ref(), b.as_ref()) {
            (Expression::Variable(v), Expression::Literal(l)) => (v, l, greater),
            (Expression::Literal(l), Expression::Variable(v)) => (v, l, !greater),
            _ => return None,
        };
        if l.datatype() != triplelight_rdf::vocab::xsd::DATE { return None }
        let col = *self.vars.get(v.as_str())?;
        let c = self.snap.lookup(&Term::from(l.clone())).ok()??;
        if id_tag::of(c) != id_tag::DATE { return None }
        Some((col, move |x: TermId| match (greater, or_equal) {
            (true, true) => x >= c,
            (true, false) => x > c,
            (false, true) => x <= c,
            (false, false) => x < c,
        }))
    }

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
            // A date bound on a typed base: canonical dates are tag-5 IDs in date order, so they are decided by one
            // integer comparison, with no term decoded. Any other value takes the general path below.
            if let Some((col, holds)) = self.typed_date_test(e) {
                retain_rows(rows, w, |r| {
                    let x = r[col];
                    if id_tag::of(x) == id_tag::DATE { holds(x) } else { x != UNBOUND && self.ebv(e, r) }
                });
                continue;
            }
            let fast = expr::NumFilter::compile(e, &self.vars);
            let mut val = |id: TermId| *numeric_memo.entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
            // A filter over one variable (and no EXISTS) depends only on that column's term: memoize its result per
            // term ID, so e.g. a date range over many reviews decodes each distinct date once.
            let single = match vs.as_slice() { [c] if !impure(e) => Some(*c), _ => None };
            let mut by_id: id_hash::IdMap<bool> = id_hash::IdMap::default();
            let mut n = 0usize;
            retain_rows(rows, w, |r| {
                if n.is_multiple_of(4096) { self.check() }
                n += 1;
                match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                    Some(Ok(b)) => b == Some(true),
                    _ => match single {
                        Some(c) => *by_id.entry(r[c]).or_insert_with(|| self.ebv(e, r)),
                        None => self.ebv(e, r),
                    },
                }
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
