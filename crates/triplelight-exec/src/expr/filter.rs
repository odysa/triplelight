//! Pushed FILTER conjuncts over a BGP's flat rows (`eval_bgp_flat`): each one runs as soon as its variables are
//! bound, through an ID comparison where the conjunct allows one and the memoized evaluator otherwise.
use crate::{expr, id_hash, impure, phase, Ctx, UNBOUND};
use crate::model::TermId;
use crate::sparql::Expression;
use crate::storage::Snapshot;
use std::collections::HashSet;
use triplelight_rdf::Term;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Applies each not-yet-applied filter whose variables are all bound, keeping rows whose filter is true. With
    /// `mark`, records those filters as applied; without it (one batch of a step's output, `Bgp::join_step`) they stay
    /// pending, so the step's other batches and its final call apply them too.
    pub(crate) fn apply_filters(&self, rows: &mut Vec<TermId>, w: usize, filters: &[(&Expression, Vec<usize>)], bound: &HashSet<usize>, applied: &mut [bool], mark: bool, numeric_memo: &mut id_hash::IdMap<Option<expr::Num>>) {
        phase::filter(|| for (k, (e, vs)) in filters.iter().enumerate() {
            if applied[k] || !vs.iter().all(|v| bound.contains(v)) { continue }
            if mark { applied[k] = true }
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
    /// One pushed filter over narrow rows (#159): each row holds the query slots `cols`, `k = cols.len()` IDs, and the
    /// filter reads its variables through the column map instead of a widened copy. ID equality and the compiled
    /// numeric filter read the narrow row directly; a filter over one variable memoizes per term ID as in
    /// `apply_filters`; only rows that need the general evaluator are copied into one reused wide scratch row.
    /// Returns `None` for a filter this path doesn't cover (the text-index shortcut), which the caller widens instead.
    pub(crate) fn filter_narrow(&self, rows: &[TermId], cols: &[usize], e: &Expression, vs: &[usize], numeric_memo: &mut id_hash::IdMap<Option<expr::Num>>) -> Option<Vec<TermId>> {
        if let Expression::FunctionCall(crate::sparql::Function::Custom(name), _) = e
            && name.as_str() == expr::text::MATCHES_IRI { return None }
        let k = cols.len();
        let local = |g: usize| cols.iter().position(|&c| c == g);
        let mut row: Vec<TermId> = vec![UNBOUND; self.vars.len()];
        let widen = |r: &[TermId], row: &mut Vec<TermId>| { for (&id, &c) in r.iter().zip(cols) { row[c] = id } };
        let mut kept = Vec::with_capacity(rows.len());
        if let Some((col, c, eq)) = self.id_equality(e) {
            let l = local(col)?;
            for r in rows.chunks_exact(k) {
                let x = r[l];
                let keep = if x == UNBOUND { false } else if x.0 >> 60 == 0xe {
                    widen(r, &mut row); self.ebv(e, &row)
                } else { (Some(x) == c) == eq };
                if keep { kept.extend_from_slice(r) }
            }
            return Some(kept);
        }
        let local_vars: std::collections::HashMap<String, usize> = self.vars.iter()
            .filter_map(|(name, &g)| local(g).map(|l| (name.clone(), l)))
            .collect();
        let fast = expr::NumFilter::compile(e, &local_vars);
        let mut val = |id: TermId| *numeric_memo.entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
        let single = match vs { [c] if !impure(e) => Some(local(*c)?), _ => None };
        let mut by_id: id_hash::IdMap<bool> = id_hash::IdMap::default();
        for (n, r) in rows.chunks_exact(k).enumerate() {
            if n.is_multiple_of(4096) { self.check() }
            let keep = match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                Some(Ok(b)) => b == Some(true),
                _ => match single {
                    Some(c) => *by_id.entry(r[c]).or_insert_with(|| { widen(r, &mut row); self.ebv(e, &row) }),
                    None => { widen(r, &mut row); self.ebv(e, &row) }
                },
            };
            if keep { kept.extend_from_slice(r) }
        }
        Some(kept)
    }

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
