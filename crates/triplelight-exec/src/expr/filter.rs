//! Pushed FILTER conjuncts over a BGP's flat rows (`eval_bgp_flat`): each one runs as soon as its variables are
//! bound, through an ID comparison where the conjunct allows one and the memoized evaluator otherwise.
use crate::{conjuncts, expr, expr_vars, id_hash, impure, phase, rename_var, scope_safe, walk_vars, Ctx, IdTable, UNBOUND};
use crate::model::TermId;
use crate::sparql::{Expression, GraphPattern, TriplePattern};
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

/// FILTER over a pattern: pushdown into BGPs (including a sideways join's right BGP), the unify-by-renaming case, and
/// the general evaluator (moved from `lib.rs`, which outgrew deslop's `long-file` limit).
impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    pub(crate) fn eval_filter(&self, expr: &Expression, inner: &GraphPattern, input: IdTable) -> IdTable {
        // Filter pushdown: conjuncts over variables the BGP binds are applied inside it, right after the
        // join step that binds their last variable, so failing rows are never extended further.
        if let GraphPattern::Bgp { patterns } = inner {
            // `FILTER(?a = ?b)` (or sameTerm) where neither variable can be bound to a literal: equality is term
            // identity, so evaluate the BGP with ?b renamed to ?a (a join instead of a cross product) and copy
            // ?a into ?b afterwards. Literals are excluded because `=` on literals is value equality.
            let all = conjuncts(expr);
            let unify = all.iter().enumerate().find_map(|(k, c)| self.unifiable_equality(c, patterns).map(|(a, b)| (k, a, b)))
                // Other conjuncts must not read ?b: it is only filled in after the renamed BGP.
                .filter(|(k, _, b)| all.iter().enumerate().all(|(i, c)| i == *k || !expr_vars(c).iter().any(|n| n == b.as_str())));
            // Only when no incoming row binds either variable: an outer binding of ?b (VALUES, OPTIONAL, a
            // nested evaluation) must still be checked, not overwritten.
            let unify = unify.filter(|(_, a, b)| {
                let (ai, bi) = (self.var(a), self.var(b));
                input.iter().all(|r| r[ai] == UNBOUND && r[bi] == UNBOUND)
            });
            if let Some((k, a, b)) = unify {
                let renamed: Vec<TriplePattern> = patterns.iter().map(|t| rename_var(t, &b, &a)).collect();
                let rest: Vec<&Expression> = all.iter().enumerate().filter(|(i, _)| *i != k).map(|(_, c)| *c).collect();
                let inner2 = GraphPattern::Bgp { patterns: renamed };
                let (ai, bi) = (self.var(&a), self.var(&b));
                let mut rows = match rest.split_first() {
                    None => self.eval(&inner2, input),
                    Some((first, more)) => {
                        let e = more.iter().fold((*first).clone(), |acc, c| Expression::And(Box::new(acc), Box::new((*c).clone())));
                        self.eval(&GraphPattern::Filter { expr: e, inner: Box::new(inner2) }, input)
                    }
                };
                phase::filter(|| for r in rows.iter_mut() { r[bi] = r[ai] });
                return rows;
            }
            let (early, late) = self.pushed_filters(expr, inner);
            if !early.is_empty() {
                // Pushdown bypasses `eval(inner)`, so install the BGP's observed-tree node explicitly.
                let mut rows = self.eval_bgp_filtered_traced(inner, patterns, input, &early);
                if late.is_empty() { return rows }
                phase::filter(|| rows.retain(|r| late.iter().all(|c| self.ebv(c, r))));
                return rows;
            }
        }
        // FILTER over a join whose right group is a BGP evaluated sideways (`eval_op`'s Join): the join's result is
        // exactly the BGP evaluated from the left solutions, so the conjuncts can be pushed into that BGP, where a
        // variable the left side binds in every row counts as bound from the start (bi100 q4's NOT EXISTS then
        // drops products before their offers are joined).
        if let GraphPattern::Join { left, right } = inner
            && let GraphPattern::Bgp { patterns } = right.as_ref()
            && scope_safe(right)
        {
            let l = self.eval(left, input);
            let given: HashSet<usize> = (0..l.width()).filter(|&i| !l.is_empty() && l.iter().all(|r| r[i] != UNBOUND)).collect();
            let (mut early, mut late) = self.pushed_filters_with(expr, right, &given);
            // A plain [NOT] EXISTS reads only its variables' bindings: it may run inside the BGP once every one of
            // them the outer rows can bind (the BGP's or the left side's) is bound, which is what its variable list
            // below waits for. Other impure conjuncts (RAND, BNODE, …) stay after the join.
            let mut scope: HashSet<usize> = given.clone();
            { let mut v = Vec::new(); walk_vars(right, &mut v); scope.extend(v.iter().filter_map(|n| self.vars.get(n).copied())); }
            late.retain(|c| {
                let plain_exists = matches!(c, Expression::Exists(_))
                    || matches!(c, Expression::Not(e) if matches!(e.as_ref(), Expression::Exists(_)));
                if !plain_exists { return true }
                let vs: Vec<usize> = expr_vars(c).iter().filter_map(|n| self.vars.get(n).copied()).filter(|i| scope.contains(i)).collect();
                if vs.is_empty() { return true }
                early.push((*c, vs));
                false
            });
            if !early.is_empty() {
                let mut rows = self.eval_bgp_filtered_traced(right, patterns, l, &early);
                if late.is_empty() { return rows }
                phase::filter(|| rows.retain(|r| late.iter().all(|c| self.ebv(c, r))));
                return rows;
            }
            let mut rows = self.eval(right, l);
            if let Some(out) = self.exists_batch(expr, &rows) { return out }
            phase::filter(|| rows.retain(|r| self.ebv(expr, r)));
            return rows;
        }
        let mut rows = self.eval(inner, input);
        if let Some(out) = self.exists_batch(expr, &rows) { return out }
        // Numeric comparisons (a HAVING over aggregate results, #121) on numbers, each distinct ID decoded once; a row
        // the numeric path cannot evaluate takes `ebv`.
        let fast = expr::NumFilter::compile(expr, &self.vars);
        let mut nums: id_hash::IdMap<Option<expr::Num>> = id_hash::IdMap::default();
        let mut val = |id: TermId| *nums.entry(id).or_insert_with(|| expr::term_num(&self.resolve(id)));
        phase::filter(|| rows.retain(|r| match fast.as_ref().map(|f| f.eval(r, &mut val)) {
            Some(Ok(b)) => b == Some(true),
            _ => self.ebv(expr, r),
        }));
        rows
    }

    /// The conjuncts of `expr` over `inner`'s BGP split into those applied inside the BGP (`eval_bgp_filtered`), with
    /// their variables, and those left for after it.
    pub(crate) fn pushed_filters<'e>(&self, expr: &'e Expression, inner: &GraphPattern) -> (Vec<(&'e Expression, Vec<usize>)>, Vec<&'e Expression>) {
        self.pushed_filters_with(expr, inner, &HashSet::new())
    }

    /// `pushed_filters`, where `given` are variables every input row already binds (a join passing its left
    /// solutions in): a conjunct over the BGP's variables and those is applied inside the BGP too.
    pub(crate) fn pushed_filters_with<'e>(&self, expr: &'e Expression, inner: &GraphPattern, given: &HashSet<usize>) -> (Vec<(&'e Expression, Vec<usize>)>, Vec<&'e Expression>) {
        let mut bgp_vars: HashSet<usize> = { let mut v = Vec::new(); walk_vars(inner, &mut v); v.iter().filter_map(|n| self.vars.get(n).copied()).collect() };
        bgp_vars.extend(given.iter().copied());
        let (early, late): (Vec<&Expression>, Vec<&Expression>) = conjuncts(expr).into_iter().partition(|c| {
            let vs = expr_vars(c);
            !vs.is_empty() && !impure(c) && vs.iter().all(|n| self.vars.get(n).is_some_and(|i| bgp_vars.contains(i)))
        });
        (early.into_iter().map(|c| (c, expr_vars(c).iter().map(|n| self.vars[n]).collect())).collect(), late)
    }
}
