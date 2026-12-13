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
            // In front of `by_id` and the numeric path's memo: a date range over millions of rows with a few thousand
            // distinct dates then costs one array probe per row instead of a hash lookup.
            let mut direct = single.map(|_| VerdictCache::new());
            let mut n = 0usize;
            retain_rows(rows, w, |r| {
                if n.is_multiple_of(4096) { self.check() }
                n += 1;
                // A one-variable filter's result is a function of that column's ID, whichever path computes it.
                if let (Some(c), Some(d)) = (single, &direct) && let Some(b) = d.get(r[c]) { return b }
                let b = match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                    Some(Ok(b)) => b == Some(true),
                    _ => match single {
                        Some(c) => *by_id.entry(r[c]).or_insert_with(|| self.ebv(e, r)),
                        None => self.ebv(e, r),
                    },
                };
                if let (Some(c), Some(d)) = (single, &mut direct) { d.put(r[c], b) }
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

/// A one-variable filter's verdict per term ID in a direct-mapped table. Each slot is tagged with the full ID it holds,
/// so two IDs that share a slot never see each other's verdict: the later one evicts the earlier, which then misses.
/// `UNBOUND` is never stored, and doubles as the empty tag.
struct VerdictCache { slots: Vec<(TermId, bool)> }

impl VerdictCache {
    const SLOTS: usize = 1 << 13;
    fn new() -> Self { Self { slots: vec![(UNBOUND, false); Self::SLOTS] } }
    fn slot(id: TermId) -> usize { (id.0 as usize ^ (id.0 >> 13) as usize) & (Self::SLOTS - 1) }
    fn get(&self, id: TermId) -> Option<bool> {
        let (tag, b) = self.slots[Self::slot(id)];
        (id != UNBOUND && tag == id).then_some(b)
    }
    fn put(&mut self, id: TermId, b: bool) { if id != UNBOUND { self.slots[Self::slot(id)] = (id, b) } }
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

#[cfg(test)]
mod verdict_cache_test {
    use super::VerdictCache;
    use crate::model::TermId;
    use crate::UNBOUND;

    #[test]
    fn colliding_ids_never_share_a_verdict() {
        let a = TermId(5);
        // Search for another ID that lands in a's slot, so the test does not depend on the hash's details.
        let b = (a.0 + 1..1u64 << 40).map(TermId).find(|&x| VerdictCache::slot(x) == VerdictCache::slot(a)).unwrap();
        assert_ne!(a, b);
        let mut c = VerdictCache::new();
        c.put(a, true);
        assert_eq!(c.get(a), Some(true));
        assert_eq!(c.get(b), None, "b must miss, not reuse a's verdict");
        c.put(b, false);
        assert_eq!(c.get(b), Some(false));
        assert_eq!(c.get(a), None, "a was evicted and must miss");
        c.put(UNBOUND, true);
        assert_eq!(c.get(UNBOUND), None);
    }
}
