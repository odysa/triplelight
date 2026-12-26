//! FILTER execution for materialized solutions and pushed BGP conjuncts.
//! The caller provides the row layout. This module selects the predicate
//! evaluator and owns the batch-local caches and correlated EXISTS plans.
use crate::{distributive, memo_safe, walk_sort_and_aggregate_exprs, walk_vars};
use crate::{expr, id_hash, impure, phase, Ctx, Row, UNBOUND};
use crate::model::{TermId, id_tag};
use crate::sparql::{Expression, GraphPattern};
use crate::storage::Snapshot;
use std::collections::HashSet;
use std::hash::BuildHasher;
use triplelight_rdf::Term;

/// Which input rows the access path has already checked for one conjunct.
/// Other variables and other comparisons retain their ordinary evaluator.
#[derive(Clone, Copy)]
pub(crate) enum Coverage {
    None,
    All,
    Tags { column: usize, tags: u16 },
}

impl Coverage {
    pub(crate) fn covers_tag(self, tag: u64) -> bool {
        match self {
            Self::All => true,
            Self::Tags { tags, .. } => tags & (1 << tag) != 0,
            Self::None => false,
        }
    }
}

/// A short bounded probe per key, scoped to a single pure conjunct. A full-key
/// comparison covers collisions and unbound terms. The seed disperses
/// inline strings as well as sequential IDs. Eviction only costs work.
struct Verdicts<const N: usize> {
    seed: id_hash::IdState,
    slots: Vec<([TermId; N], Option<bool>)>,
}

impl<const N: usize> Verdicts<N> {
    /// Build a fresh cache for one conjunct. Only these columns determine
    /// its result. Never reuse a verdict across expressions or batches.
    fn retain(
        rows: &mut Vec<TermId>, width: usize, columns: [usize; N],
        mut evaluate: impl FnMut(&[TermId]) -> bool, check: impl FnMut(),
    ) {
        let mut memo = Self::new(rows.len() / width);
        retain_rows(rows, width, |row| {
            memo.test(columns.map(|col| row[col]), || evaluate(row))
        }, check);
    }

    fn new(rows: usize) -> Self {
        // A two-column verdict occupies 24 bytes on a 64-bit host.
        let size = rows.div_ceil(2).clamp(1, 8192).next_power_of_two();
        Self { seed: Default::default(), slots: vec![([UNBOUND; N], None); size] }
    }

    #[inline]
    fn test(&mut self, ids: [TermId; N], evaluate: impl FnOnce() -> bool) -> bool {
        let mask = self.slots.len() - 1;
        let start = self.seed.hash_one(ids) as usize & mask;
        let mut target = start;
        // Cycling through a small vocabulary can make even a few direct
        // collisions expensive. Try adjacent entries, stopping at an empty
        // slot (we never remove entries). On saturation replace the first.
        for offset in 0..4 {
            let index = (start + offset) & mask;
            let (key, verdict) = &self.slots[index];
            let Some(result) = *verdict else { target = index; break };
            if *key == ids { return result }
        }
        let result = evaluate();
        self.slots[target] = (ids, Some(result));
        result
    }
}

/// Keep the original order and multiplicity, compacting in place.
fn retain_rows(rows: &mut Vec<TermId>, w: usize, mut keep: impl FnMut(&[TermId]) -> bool, mut check: impl FnMut()) {
    let mut write = 0;
    for n in 0..rows.len() / w {
        if n.is_multiple_of(4096) { check() }
        let read = n * w;
        if keep(&rows[read..read + w]) {
            if write != read { rows.copy_within(read..read + w, write); }
            write += w;
        }
    }
    rows.truncate(write);
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Evaluate an expression over a batch, evaluating volatile operands
    /// separately for every occurrence on the scalar path.
    pub(crate) fn filter_solutions(&self, expr: &Expression, rows: Vec<Row>) -> Vec<Row> {
        if let Some(out) = self.exists_batch(expr, &rows) { return out }
        if let Some(accepts) = self.lexical_test(expr) {
            return phase::filter(|| rows.into_iter().filter(|row| accepts(row)).collect());
        }
        // Numeric comparisons (a HAVING over aggregate results, #121) on numbers, each distinct ID decoded once; a row
        // the numeric path cannot evaluate takes `ebv`.
        let fast = expr::NumFilter::compile(expr, &self.vars);
        let mut nums: id_hash::IdMap<Option<expr::Num>> = id_hash::IdMap::default();
        let mut val = |id| self.memo_number(id, &mut nums);
        phase::filter(|| rows.into_iter().filter(|r| match fast.as_ref().map(|f| f.eval(r, &mut val)) {
            Some(Ok(b)) => b == Some(true),
            _ => self.ebv(expr, r),
        }).collect())
    }

    /// Applies each not-yet-applied filter whose variables are all bound, keeping rows whose filter is true.
    pub(crate) fn apply_filters(
        &self, rows: &mut Vec<TermId>, w: usize, filters: &[(&Expression, Vec<usize>)],
        bound: &HashSet<usize>, applied: &mut [bool],
        numeric_memo: &mut id_hash::IdMap<Option<expr::Num>>, checked: &[Coverage],
    ) {
        phase::filter(|| for (k, (e, vs)) in filters.iter().enumerate() {
            if applied[k] || !vs.iter().all(|v| bound.contains(v)) { continue }
            applied[k] = true;
            if w == 0 || rows.is_empty() { continue }
            let proven = match checked.get(k).copied().unwrap_or(Coverage::None) {
                Coverage::All => continue,
                Coverage::Tags { column, tags } => Some((column, tags)),
                Coverage::None => None,
            };
            if let Some(kept) = self.filter_text_literals(e, rows, w) {
                *rows = kept;
                continue;
            }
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
                retain_rows(rows, w, |r| {
                    let x = r[col];
                    if x == UNBOUND { false } else if x.0 >> 60 == 0xe { eval_ebv(r) } else { (Some(x) == c) == eq }
                }, || self.check());
                continue;
            }
            let lexical = self.lexical_test(e);
            let fast = expr::NumFilter::compile(e, &self.vars);
            let mut val = |id: TermId| {
                if let Some(n) = expr::inline_number(id) { return Some(n) }
                if let Some(&n) = numeric_memo.get(&id) { return n }
                let n = self.decode_num_id(id);
                if self.budget.is_none() && numeric_memo.len() < 8192 { numeric_memo.insert(id, n); }
                n
            };
            let evaluate = |r: &[TermId]| proven.is_some_and(|(col, tags)| tags & (1 << id_tag::of(r[col])) != 0)
                || match fast.as_ref().map(|f| f.eval(r, &mut val)) {
                    Some(Ok(b)) => b == Some(true),
                    _ => lexical.as_ref().map_or_else(|| eval_ebv(r), |accepts| accepts(r)),
                };
            // A full filter decision avoids decoding, arithmetic and any
            // general fallback on hits. Numeric pair keys cover repeated
            // comparisons against a reference value without assuming that
            // either column stays constant across the batch.
            let memoize = self.budget.is_none() && rows.len() / w >= 16;
            let check = || self.check();
            match *vs.as_slice() {
                [c] if memoize && !impure(e) => Verdicts::retain(rows, w, [c], evaluate, check),
                [a, b] if memoize && fast.is_some() => Verdicts::retain(rows, w, [a, b], evaluate, check),
                _ => retain_rows(rows, w, evaluate, check),
            }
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

    /// `FILTER [NOT] EXISTS { P }` with deduplicated key probing: identifies the variables referenced by `P`
    /// (`needed_slots`), deduplicates input rows by those slot values without per-row `Vec<TermId>` allocations for
    /// 0/1/2-slot keys, and evaluates `P` once per distinct key. When `P` is distributive, all rows bind the same
    /// subset of `needed_slots`, and there are at least 64 rows, all distinct keys are evaluated in a single batched
    /// semi-/anti-join; otherwise each distinct key (including `UNBOUND` values) is probed once and memoized locally.
    pub(crate) fn exists_batch(&self, expr: &Expression, rows: &[Row]) -> Option<Vec<Row>> {
        let (neg, p) = match expr {
            Expression::Exists(p) => (false, &**p),
            Expression::Not(e) => match &**e { Expression::Exists(p) => (true, &**p), _ => return None },
            _ => return None,
        };
        if !memo_safe(p) { return None }
        if rows.is_empty() { return Some(Vec::new()) }
        let mut names = Vec::new();
        walk_vars(p, &mut names);
        walk_sort_and_aggregate_exprs(p, &mut names);
        let w = rows[0].len();
        let needed_slots: Vec<usize> = names.iter().filter_map(|n| self.vars.get(n).copied()).filter(|&i| i < w).collect();
        if needed_slots.is_empty() {
            let matched = !self.eval(p, vec![self.empty_row()]).is_empty();
            return Some(if matched != neg { rows.to_vec() } else { Vec::new() });
        }
        if rows.len() >= 64 && distributive(p) {
            let key: Vec<usize> = needed_slots.iter().copied().filter(|&i| rows[0][i] != UNBOUND).collect();
            let uniform = rows.iter().all(|r| needed_slots.iter().all(|&i| (r[i] != UNBOUND) == key.contains(&i)));
            if uniform {
                return Some(self.exists_batch_distributive(p, neg, rows, &key));
            }
        }
        Some(self.exists_batch_dedup(p, neg, rows, &needed_slots))
    }

    fn exists_batch_distributive(&self, p: &GraphPattern, neg: bool, rows: &[Row], key: &[usize]) -> Vec<Row> {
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

    fn exists_batch_dedup(&self, p: &GraphPattern, neg: bool, rows: &[Row], needed_slots: &[usize]) -> Vec<Row> {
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
                        self.probe_exists(p, rep)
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
                        self.probe_exists(p, rep)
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
                        let b = self.probe_exists(p, rep);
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn colliding_verdicts_reuse_their_full_keys() {
        let mut memo = Verdicts::new(16);
        let mut buckets = vec![Vec::new(); 8];
        for i in 0..33 {
            let ids = [TermId(i)];
            let index = memo.seed.hash_one(ids) as usize & 7;
            buckets[index].push(ids);
        }
        let same = buckets.iter().find(|b| b.len() >= 5).unwrap();
        for (i, &key) in same[..4].iter().enumerate() {
            assert_eq!(memo.test(key, || i % 2 == 0), i % 2 == 0);
        }
        for (i, &key) in same[..4].iter().enumerate() {
            assert_eq!(memo.test(key, || panic!("lost colliding entry")), i % 2 == 0);
        }
        assert!(!memo.test(same[4], || false));
        assert!(memo.test(same[0], || true));
    }

    #[test]
    fn verdict_misses_and_eviction_never_alias() {
        let mut memo = Verdicts::new(1);
        let a = [UNBOUND, UNBOUND];
        let b = [TermId(1), UNBOUND];
        let c = [TermId(1), TermId(2)];
        assert_eq!(memo.slots.len(), 1);
        assert!(!memo.test(a, || false));
        assert!(!memo.test(a, || panic!("false must be cached")));
        assert!(memo.test(b, || true));
        assert!(memo.test(b, || panic!("true must be cached")));
        assert!(!memo.test(c, || false));
        assert!(memo.test(b, || true));
        assert_eq!(Verdicts::<1>::new(usize::MAX).slots.len(), 8192);
    }
}
