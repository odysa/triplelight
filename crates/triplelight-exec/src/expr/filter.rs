//! Pushed FILTER conjuncts over a BGP's flat rows (`eval_bgp_flat`): each one runs as soon as its variables are
//! bound, through an ID comparison where the conjunct allows one and the memoized evaluator otherwise.
use crate::{expr, id_hash, impure, phase, Ctx, Row, UNBOUND};
use crate::model::TermId;
use crate::sparql::{Expression, GraphPattern};
use crate::storage::Snapshot;
use std::collections::HashSet;
use triplelight_rdf::Term;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Applies each not-yet-applied filter whose variables are all bound, keeping rows whose filter is true.
    pub(crate) fn apply_filters(&self, rows: &mut Vec<TermId>, w: usize, filters: &[(&Expression, Vec<usize>)], bound: &HashSet<usize>, applied: &mut [bool], numeric_memo: &mut id_hash::IdMap<Option<expr::Num>>) {
        phase::filter(|| for (k, (e, vs)) in filters.iter().enumerate() {
            if applied[k] || !vs.iter().all(|v| bound.contains(v)) { continue }
            applied[k] = true;
            if w == 0 || rows.is_empty() { continue }
            if let Some(kept) = self.filter_text_literals(e, rows, w) {
                *rows = kept;
                continue;
            }
            let len = rows.len() - rows.len() % w;
            let mut row: Row = Vec::new();
            let mut eval_ebv = |r: &[TermId]| {
                row.clear();
                row.extend_from_slice(r);
                self.ebv(e, &row)
            };
            if let Some((col, c, eq)) = self.id_equality(e) {
                // `?x = <iri>` / `?x != <iri>` (also sameTerm) on stored terms is ID (in)equality: the dictionary maps
                // each IRI/blank node to one ID, and an IRI never equals a literal or another IRI. Scratch IDs
                // (computed terms) take the general path.
                let mut write = 0;
                for read in (0..len).step_by(w) {
                    let x = rows[read + col];
                    let keep = if x == UNBOUND { false } else if x.0 >> 60 == 0xe {
                        eval_ebv(&rows[read..read + w])
                    } else { (Some(x) == c) == eq };
                    if keep {
                        if write != read { rows.copy_within(read..read + w, write); }
                        write += w;
                    }
                }
                rows.truncate(write);
                continue;
            }
            let fast = expr::NumFilter::compile(e, &self.vars);
            let mut val = |id: TermId| *numeric_memo.entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
            // A filter over one variable (and no EXISTS) depends only on that column's term: memoize its result per
            // term ID, so e.g. a date range over many reviews decodes each distinct date once.
            let single = match vs.as_slice() { [c] if !impure(e) => Some(*c), _ => None };
            let mut by_id: id_hash::IdMap<bool> = id_hash::IdMap::default();
            let mut write = 0;
            for (n, read) in (0..len).step_by(w).enumerate() {
                if n.is_multiple_of(4096) { self.check() }
                let keep = {
                    let r = &rows[read..read + w];
                    match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                        Some(Ok(b)) => b == Some(true),
                        _ => match single {
                            Some(c) => *by_id.entry(r[c]).or_insert_with(|| eval_ebv(r)),
                            None => eval_ebv(r),
                        },
                    }
                };
                if keep {
                    if write != read { rows.copy_within(read..read + w, write); }
                    write += w;
                }
            }
            rows.truncate(write);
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

    pub(crate) fn exists_batch_distributive(&self, p: &GraphPattern, neg: bool, rows: &[Row], key: &[usize]) -> Vec<Row> {
        match key {
            [] => {
                let matched = !self.eval(p, vec![self.empty_row()]).is_empty();
                if matched != neg { rows.to_vec() } else { Vec::new() }
            }
            &[c0] => {
                let mut reps: Vec<Row> = Vec::new();
                let mut seen: id_hash::FastSet<TermId> = id_hash::FastSet::default();
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    let k = r[c0];
                    if seen.insert(k) {
                        let mut x = self.empty_row();
                        x[c0] = k;
                        reps.push(x);
                    }
                }
                let hits: id_hash::FastSet<TermId> = self.eval(p, reps).iter().map(|r| r[c0]).collect();
                rows.iter().filter(|r| hits.contains(&r[c0]) != neg).cloned().collect()
            }
            &[c0, c1] => {
                let mut reps: Vec<Row> = Vec::new();
                let mut seen: id_hash::FastSet<[TermId; 2]> = id_hash::FastSet::default();
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    let k = [r[c0], r[c1]];
                    if seen.insert(k) {
                        let mut x = self.empty_row();
                        x[c0] = k[0];
                        x[c1] = k[1];
                        reps.push(x);
                    }
                }
                let hits: id_hash::FastSet<[TermId; 2]> = self.eval(p, reps).iter().map(|r| [r[c0], r[c1]]).collect();
                rows.iter().filter(|r| hits.contains(&[r[c0], r[c1]]) != neg).cloned().collect()
            }
            cols => {
                let mut reps: Vec<Row> = Vec::new();
                let mut seen: id_hash::FastSet<Vec<TermId>> = id_hash::FastSet::default();
                let mut buf = vec![UNBOUND; cols.len()];
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    for (dst, &c) in buf.iter_mut().zip(cols) { *dst = r[c]; }
                    if !seen.contains(&buf) {
                        seen.insert(buf.clone());
                        let mut x = self.empty_row();
                        for (&c, &v) in cols.iter().zip(&buf) { x[c] = v; }
                        reps.push(x);
                    }
                }
                let hits: id_hash::FastSet<Vec<TermId>> = self.eval(p, reps).iter().map(|r| cols.iter().map(|&c| r[c]).collect()).collect();
                let mut out = Vec::new();
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    for (dst, &c) in buf.iter_mut().zip(cols) { *dst = r[c]; }
                    if hits.contains(&buf) != neg { out.push(r.clone()); }
                }
                out
            }
        }
    }

    pub(crate) fn exists_batch_dedup(&self, p: &GraphPattern, neg: bool, rows: &[Row], needed_slots: &[usize]) -> Vec<Row> {
        let mut out = Vec::new();
        match needed_slots {
            &[c0] => {
                let mut cache: id_hash::IdMap<bool> = id_hash::IdMap::default();
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    let k = r[c0];
                    let matched = *cache.entry(k).or_insert_with(|| {
                        let mut rep = self.empty_row();
                        rep[c0] = k;
                        !self.eval(p, vec![rep]).is_empty()
                    });
                    if matched != neg { out.push(r.clone()); }
                }
            }
            &[c0, c1] => {
                let mut cache: id_hash::FastMap<[TermId; 2], bool> = id_hash::FastMap::default();
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    let k = [r[c0], r[c1]];
                    let matched = *cache.entry(k).or_insert_with(|| {
                        let mut rep = self.empty_row();
                        rep[c0] = k[0];
                        rep[c1] = k[1];
                        !self.eval(p, vec![rep]).is_empty()
                    });
                    if matched != neg { out.push(r.clone()); }
                }
            }
            cols => {
                let mut cache: id_hash::FastMap<Vec<TermId>, bool> = id_hash::FastMap::default();
                let mut buf = vec![UNBOUND; cols.len()];
                for (n, r) in rows.iter().enumerate() {
                    if n & 4095 == 0 { self.check(); }
                    for (dst, &c) in buf.iter_mut().zip(cols) { *dst = r[c]; }
                    let matched = if let Some(&b) = cache.get(&buf) {
                        b
                    } else {
                        let mut rep = self.empty_row();
                        for (&c, &v) in cols.iter().zip(&buf) { rep[c] = v; }
                        let b = !self.eval(p, vec![rep]).is_empty();
                        cache.insert(buf.clone(), b);
                        b
                    };
                    if matched != neg { out.push(r.clone()); }
                }
            }
        }
        out
    }
}
