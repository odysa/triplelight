//! Basic-graph-pattern evaluation over flat row buffers (`w` IDs per row, no per-row allocation), parallelized
//! morsel-style: large inputs are split into chunks that rayon workers extend independently.
mod flat;
#[allow(dead_code)] mod table_plan; // automatic selection awaits calibrated residual costs
use super::{storage_failure, UNBOUND};
use super::plan_trace::Trace;
use super::pattern::{vars_of, Slot};
use super::range::{ObjRange, Ranges};
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::{Probe, Snapshot};
use rayon::prelude::*;
use std::collections::{HashMap, HashSet};
use triplelight_sparql::algebra::{GraphPattern, OrderExpression, TriplePattern};

/// Identify output-only leaves of a SELECT over one filtered BGP.
pub(super) struct ProjectedBgp {
    patterns: usize,
    outputs: Vec<String>,
}

impl ProjectedBgp {
    pub(super) fn from_select(mut pattern: &GraphPattern) -> Option<Self> {
        let mut outputs = Vec::new();
        loop {
            pattern = match pattern {
                GraphPattern::Project { inner, variables } => {
                    outputs.extend(variables.iter().map(|v| v.as_str().to_owned()));
                    inner
                }
                GraphPattern::OrderBy { inner, expression } => {
                    for key in expression {
                        let (OrderExpression::Asc(e) | OrderExpression::Desc(e)) = key;
                        if super::impure(e) {
                            return None;
                        }
                        super::walk_expr(e, &mut outputs);
                    }
                    inner
                }
                GraphPattern::Distinct { inner } => inner,
                // SPARQL leaves the order of tied solutions unspecified. This rule may
                // change which tied rows survive a slice with ORDER BY.
                GraphPattern::Slice { inner, .. }
                    if matches!(super::range::slice_input(inner), GraphPattern::OrderBy { .. }) => inner,
                GraphPattern::Filter { inner, expr } => {
                    let GraphPattern::Bgp { patterns } = inner.as_ref() else { return None };
                    if patterns.len() < 2 || super::impure(expr) {
                        return None;
                    }
                    #[cfg(feature = "rdf-12")]
                    if patterns.iter().any(super::triple_term::has_triple_term) {
                        return None;
                    }
                    let filter_vars = super::expr_vars(expr);
                    outputs.retain(|v| !filter_vars.contains(v));
                    return (!outputs.is_empty()).then_some(Self { patterns: patterns.as_ptr() as usize, outputs });
                }
                // Other consumers, including aggregates and unordered slices, keep their order.
                _ => return None,
            };
        }
    }

    pub(super) fn matches(&self, patterns: &[TriplePattern]) -> bool {
        patterns.as_ptr() as usize == self.patterns
    }

    pub(super) fn leaves(&self, patterns: &[[Slot; 3]], lookup: impl Fn(&str) -> Option<usize>) -> Vec<usize> {
        patterns.iter().enumerate().filter_map(|(i, p)| {
            let [Slot::Var(_), Slot::Const(Some(_)), Slot::Var(object)] = *p else { return None };
            let output = self.outputs.iter().any(|name| lookup(name) == Some(object));
            let sole_occurrence = || patterns.iter().flatten()
                .filter(|slot| matches!(slot, Slot::Var(v) if *v == object)).take(2).count() == 1;
            (output && sole_occurrence()).then_some(i)
        }).collect()
    }
}

/// Rows per parallel work unit.
const MORSEL: usize = 1024;
/// Input rows from which a probe join sorts its rows by the probe key first (`Bgp::sorted_probe`).
const SORTED_PROBE_MIN_ROWS: usize = 16 * 1024;
/// Cost of one index probe (a seek plus a short range read) in scanned rows, for choosing between one probe per input
/// row and one scan of the whole range (`extend_hash`'s semi-join).
const PROBE_ROWS: u64 = 20;
/// Input rows from which a probe join over key-sorted rows merges with one positioned scan per morsel instead
/// (`Bgp::extend_merge`), and the rows per such morsel.
const MERGE_MIN_ROWS: usize = 4096;
const MERGE_MORSEL: usize = 8192;

/// The pattern shape `extend_sort_merge` handles: exactly one constant, one variable already bound (the merge key)
/// and one free variable, as `(constant, key, free)` slot positions. `bound` says whether a variable is bound in
/// the input. Shared with the wide-table selector's index cost estimate (#140), so the two cannot drift apart.
pub(crate) fn sort_merge_shape(pat: &[Slot; 3], bound: impl Fn(usize) -> bool) -> Option<(usize, usize, usize)> {
    let (mut cpos, mut kpos, mut fpos) = (None, None, None);
    for (i, s) in pat.iter().enumerate() {
        match s {
            Slot::Const(Some(_)) => { if cpos.is_some() { return None } cpos = Some(i) }
            Slot::Const(None) => return None,
            Slot::Var(v) if bound(*v) => { if kpos.is_some() { return None } kpos = Some(i) }
            Slot::Var(_) => { if fpos.is_some() { return None } fpos = Some(i) }
        }
    }
    let (cpos, kpos, fpos) = (cpos?, kpos?, fpos?);
    let (Slot::Var(kv), Slot::Var(fv)) = (pat[kpos], pat[fpos]) else { return None };
    (kv != fv).then_some((cpos, kpos, fpos))
}

/// Whether a step of that shape is a sort-merge rather than a hash join: in a BGP whose output order is free
/// (`order_free`; today the executor passes "a range was pushed", which implies it), with `n` input rows and `total` rows under the constant, and exactly in the window where
/// `extend_hash` would build a semi-join (not a whole-range table, and within `PROBE_ROWS` per input row).
/// Shared with the wide-table selector's index cost estimate (#140).
pub(crate) fn sort_merge_applies(order_free: bool, n: u64, total: u64) -> bool {
    order_free
        && (MERGE_MIN_ROWS as u64..=u32::MAX as u64).contains(&n)
        && !(total <= 2 * n && total <= 1 << 24)
        && total <= PROBE_ROWS * n
}

#[cfg(test)]
mod sort_merge_window {
    use super::*;
    #[test]
    fn the_window_is_extend_hash_s_semi_join_case_behind_a_range() {
        let n = 1u64 << 20;
        assert!(sort_merge_applies(true, n, 3 * n), "a semi-join behind a range sort-merges");
        assert!(!sort_merge_applies(false, n, 3 * n), "the BGP's order is not free");
        assert!(!sort_merge_applies(true, n, 2 * n), "a whole-range table: extend_hash builds it");
        assert!(!sort_merge_applies(true, n, PROBE_ROWS * n + 1), "past PROBE_ROWS per row: probes");
        assert!(!sort_merge_applies(true, MERGE_MIN_ROWS as u64 - 1, 1 << 30), "too few rows to pay for a sort");
        assert!(sort_merge_applies(true, 1 << 24, (1 << 24) + 1), "within 2n but past the whole-table cap: a semi-join");
    }
    #[test]
    fn the_shape_is_one_constant_one_bound_key_one_free_variable() {
        let c = Slot::Const(Some(TermId(7)));
        assert_eq!(sort_merge_shape(&[Slot::Var(0), c, Slot::Var(1)], |v| v == 0), Some((1, 0, 2)));
        assert_eq!(sort_merge_shape(&[Slot::Var(0), c, Slot::Var(1)], |_| true), None, "two bound variables");
        assert_eq!(sort_merge_shape(&[Slot::Var(0), c, Slot::Var(0)], |v| v == 0), None, "a repeated variable");
        assert_eq!(sort_merge_shape(&[Slot::Var(0), Slot::Const(None), Slot::Var(1)], |v| v == 0), None, "an absent constant");
    }
}

/// `intersect_count`: values of the smallest list per window, split across workers from this many on.
const PAR_LIST: usize = 32_768;
/// `intersect_count`: values per worker task.
const PAR_LIST_CHUNK: usize = 4096;
/// Input rows from which in-memory probe/expand joins (`extend_range`, `extend_member_set`, `extend_hash`)
/// parallelize across rayon chunks, and the rows per chunk.
const PAR_EXTEND_MIN_ROWS: usize = 16_384;
const PAR_EXTEND_CHUNK: usize = 4096;
/// Candidates from which star-center probing (`project_star_center`, `count_star`) parallelizes across rayon chunks,
/// and candidates per chunk (large enough to amortize per-chunk stateful cursor allocation and cold seeks).
const PAR_STAR_MIN_CANDIDATES: usize = 16_384;
const PAR_STAR_CHUNK: usize = 8192;
/// Level-0 leapfrog candidates from which evaluation parallelizes across rayon chunks, and candidates per chunk
/// (large enough to amortize per-chunk stateful `Probe` cursor creation).
const LF_PAR_MIN: usize = 8192;
const LF_PAR_CHUNK: usize = 2048;
/// Input rows between interrupt checks inside leapfrog loops.
const LF_CHECK_ROWS: usize = 4096;
/// When the smallest iterator in a multi-way leapfrog intersection has at most this many triples,
/// read its distinct values directly and probe the remaining iterators instead of running a round-robin seek loop.
const LF_SMALL_LIST_MAX: usize = 8;

pub(super) struct Bgp<'a, S: Snapshot + ?Sized> {
    pub snap: &'a S,
    /// Row width (number of query variables).
    pub w: usize,
    /// Patterns whose object scan is restricted by a pushed-down range filter (`range.rs`), by (predicate, object
    /// variable). Used only when the pattern's subject and object are unbound.
    pub ranges: Option<&'a Ranges>,
    /// Sort-then-probe (`Options::sorted_probe`): see `extend_sorted`.
    pub sorted_probe: bool,
    /// Checked every `CHECK_ROWS` input rows of a probe or merge join (`Options::interrupt`).
    pub interrupt: Option<&'a super::Interrupt>,
    /// The query's working-memory budget: a join step's input and output rows must fit in what is left of it.
    pub budget: Option<&'a super::MemoryBudget>,
}

/// Input rows between two interrupt checks inside a probe join (each row may extend into many).
const CHECK_ROWS: usize = 64;

/// Appends `row` extended by one matching index row, where `value(k)` is that row's value at key position `k`.
/// A variable bound by the row must equal the index value (repeated variable); otherwise the candidate is dropped.
#[inline(always)]
fn push_extension(out: &mut Vec<TermId>, row: &[TermId], pat: &[Slot; 3], order: &[usize; 3], n: usize, value: impl Fn(usize) -> TermId) {
    let start = out.len();
    out.extend_from_slice(row);
    for (k, &pos) in order.iter().enumerate().skip(n) {
        if let Slot::Var(v) = pat[pos] {
            let val = value(k);
            let cell = &mut out[start + v];
            if *cell == UNBOUND { *cell = val } else if *cell != val { out.truncate(start); return }
        }
    }
}

impl<'a, S: Snapshot + ?Sized> Bgp<'a, S> {
    fn check(&self) { if let Some(i) = self.interrupt { i.check() } }
    fn check_budget(&self, ids: usize) {
        let bytes = (ids as u64).saturating_mul(8);
        if let Some(b) = self.budget && bytes > b.available() {
            super::limits::over_budget(super::OverBudget { requested: bytes, available: b.available() })
        }
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> u64 { self.snap.count(perm, prefix).unwrap_or_else(|e| storage_failure(e)) }
    fn make_probes<'b>(&'b self, plans: &[(Perm, [Slot; 3])]) -> Vec<Box<dyn Probe + 'b>> {
        plans.iter().map(|&(perm, _)| self.snap.probe(perm)).collect()
    }

    /// Variables bound in every row of `rows`.
    fn bound_in_every_row(&self, rows: &[TermId]) -> HashSet<usize> {
        let w = self.w;
        (0..w).filter(|&i| rows.chunks(w).all(|r| r[i] != UNBOUND)).collect()
    }

    /// One join step shared by both evaluation orders: extend `rows` by pattern `pat`, mark its variables bound, then
    /// let `post` apply whatever has become evaluable. With a plan trace (`plan_trace`), records the step as pattern `pi`.
    fn join_step(&self, pat: &[Slot; 3], pi: usize, rows: &[TermId], bound: &mut HashSet<usize>, post: &mut dyn FnMut(&mut Vec<TermId>, &HashSet<usize>), trace: Option<&mut Trace>) -> Vec<TermId> {
        let t = trace.is_some().then(std::time::Instant::now);
        let (mut out, access) = self.extend_via(pat, rows);
        let extended = out.len();
        let step_bytes = (rows.len() + out.len()) as u64 * 8;
        if let Some(b) = self.budget && step_bytes > b.available() {
            super::limits::over_budget(super::OverBudget { requested: step_bytes, available: b.available() })
        }
        for s in pat { if let Slot::Var(v) = s { bound.insert(*v); } }
        post(&mut out, bound);
        if let (Some(tr), Some(t)) = (trace, t) { let w = self.w.max(1); tr.step(Some(pi), access, rows.len() / w, extended / w, out.len() / w, t) }
        out
    }

    /// Greedy order with exact index counts, evaluated by index nested-loop joins.
    /// `post` runs after every join step with the set of variables bound so far (used to apply filters as early as
    /// their variables are bound).
    pub fn eval_greedy(&self, pats: &[[Slot; 3]], leaves: &[usize], mut rows: Vec<TermId>, post: &mut dyn FnMut(&mut Vec<TermId>, &HashSet<usize>), mut trace: Option<&mut Trace>) -> Vec<TermId> {
        let w = self.w;
        if rows.is_empty() { return rows }
        let mut remaining: Vec<usize> = (0..pats.len()).collect();
        let mut bound = self.bound_in_every_row(&rows);
        while !remaining.is_empty() && !rows.is_empty() {
            let sample = rows[..w].to_vec();
            let is_bound_leaf = |pi: usize| {
                leaves.contains(&pi) && matches!(pats[pi][0], Slot::Var(v) if bound.contains(&v))
            };
            // A bound output-only leaf unlocks neither a filter nor another join. On
            // equal estimated fanout, let the other pattern reduce the input first.
            let (k, _, _) = remaining.iter().enumerate()
                .map(|(k, &pi)| (k, pi, self.estimate(&pats[pi], &bound, &sample)))
                .min_by(|a, b| a.2.partial_cmp(&b.2).unwrap()
                    .then_with(|| is_bound_leaf(a.1).cmp(&is_bound_leaf(b.1)))).unwrap();
            let pi = remaining.remove(k);
            rows = self.join_step(&pats[pi], pi, &rows, &mut bound, post, trace.as_deref_mut());
        }
        rows
    }

    pub fn eval_order(&self, pats: &[[Slot; 3]], order: &[usize], mut rows: Vec<TermId>, post: &mut dyn FnMut(&mut Vec<TermId>, &HashSet<usize>), mut trace: Option<&mut Trace>) -> Vec<TermId> {
        let mut bound = if rows.is_empty() { HashSet::new() } else { self.bound_in_every_row(&rows) };
        for &pi in order {
            if rows.is_empty() { break }
            rows = self.join_step(&pats[pi], pi, &rows, &mut bound, post, trace.as_deref_mut());
        }
        rows
    }

    fn estimate(&self, pat: &[Slot; 3], bound: &HashSet<usize>, sample: &[TermId]) -> f64 {
        let fixed: [Option<TermId>; 3] = std::array::from_fn(|i| match pat[i] {
            Slot::Const(c) => c,
            Slot::Var(v) if bound.contains(&v) => Some(sample[v]),
            _ => None,
        });
        let c = match self.ranged(pat, |v| bound.contains(&v)) {
            Some(r) => r.rows as f64,
            None => { let (perm, prefix, n) = choose_perm(&fixed); self.count(perm, &prefix[..n]) as f64 }
        };
        let connected = pat.iter().any(|s| matches!(s, Slot::Var(v) if bound.contains(v)));
        if bound.is_empty() || connected { c } else { c * 1e6 } // avoid cross products
    }

    /// The pushed-down object range of `pat` if it has one and neither its subject nor its object is bound
    /// (`is_bound`); otherwise the pattern is read through its bound positions as usual.
    fn ranged(&self, pat: &[Slot; 3], is_bound: impl Fn(usize) -> bool) -> Option<&'a ObjRange> {
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pat else { return None };
        if is_bound(o) || is_bound(s) { return None }
        self.ranges?.get(&(p, o))
    }

    /// `pat` read through its pushed-down object range: POS with the predicate and each candidate object bound, so
    /// only triples whose object can pass the range filter are produced (the filter itself still runs afterwards).
    fn extend_range(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 || rows.is_empty() { return None }
        let first = &rows[..w];
        let r = self.ranged(pat, |v| first[v] != UNBOUND)?;
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pat else { return None };
        if rows.chunks_exact(w).any(|row| row[o] != UNBOUND || row[s] != UNBOUND) { return None }
        // POS key order: predicate, object, subject.
        let order = Perm::Pos.order();
        let mut matches: Vec<[TermId; 3]> = Vec::with_capacity(r.rows.min(1 << 24) as usize);
        let mut keep = |b: TripleBatch, all: bool| {
            // `r.objects` is ascending, so membership is a binary search.
            matches.extend((0..b.len()).filter(|&i| all || r.objects.binary_search(&b.cols[1][i]).is_ok()).map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]));
        };
        // One probe per object, unless that costs more than one scan of the predicate (a dense range).
        if r.objects.len() as u64 * PROBE_ROWS > self.count(Perm::Pos, &[p]) {
            for b in self.snap.scan(Perm::Pos, &[p]) { keep(b.unwrap_or_else(|e| storage_failure(e)), false) }
        } else {
            for &obj in &r.objects {
                for b in self.snap.scan(Perm::Pos, &[p, obj]) { keep(b.unwrap_or_else(|e| storage_failure(e)), true) }
            }
        }
        if matches.is_empty() { return Some(Vec::new()) }
        let n_rows = rows.len() / w;
        let out = if n_rows >= PAR_EXTEND_MIN_ROWS {
            if s != o {
                self.check_budget(rows.len().saturating_add(rows.len().saturating_mul(matches.len())));
            }
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * PAR_EXTEND_CHUNK).map(|chunk| {
                self.check();
                let mut out = Vec::with_capacity(chunk.len().saturating_mul(matches.len()));
                for row in chunk.chunks_exact(w) {
                    for t in &matches { push_extension(&mut out, row, pat, &order, 1, |k| t[k]) }
                }
                out
            }).collect();
            let total: usize = parts.iter().map(Vec::len).sum();
            self.check_budget(rows.len().saturating_add(total));
            parts.concat()
        } else {
            let mut out = Vec::with_capacity(rows.len().saturating_mul(matches.len()));
            for (i, row) in rows.chunks_exact(w).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { self.check() }
                for t in &matches { push_extension(&mut out, row, pat, &order, 1, |k| t[k]) }
            }
            out
        };
        Some(out)
    }

    /// Index nested-loop join of `rows` with one pattern: one index range read per input row.
    pub fn extend(&self, pat: &[Slot; 3], rows: &[TermId]) -> Vec<TermId> { self.extend_via(pat, rows).0 }

    /// `extend`, also naming the access path it took (for `plan_trace`).
    fn extend_via(&self, pat: &[Slot; 3], rows: &[TermId]) -> (Vec<TermId>, &'static str) {
        let w = self.w;
        if let Some(out) = self.extend_range(pat, rows) { return (out, "range") }
        if let Some(out) = self.extend_member_set(pat, rows) { return (out, "member-set") }
        if let Some(out) = self.extend_merge(pat, rows) { return (out, "merge") }
        if let Some(out) = self.extend_sort_merge(pat, rows) { return (out, "sort-merge") }
        if let Some(out) = self.extend_hash(pat, rows) { return (out, "hash") }
        if let Some(out) = self.extend_sorted(pat, rows) { return (out, "sorted") }
        if rows.len() / w.max(1) >= 2 * MORSEL {
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * MORSEL).map(|c| self.extend_seq(pat, c)).collect();
            (parts.concat(), "probe-par")
        } else {
            (self.extend_seq(pat, rows), "probe")
        }
    }

    /// Merge join for a pattern with one constant, one variable bound in every row and one free variable when the
    /// rows are sorted by the bound variable (e.g. `?review dc:date ?date` after a PSO scan of `?review bsbm:reviewFor
    /// ?product`) and the constant's range is no more than `PROBE_ROWS` times the input: each morsel of rows reads the
    /// permutation `(constant, key, free)` once, positioned at its first key (`Snapshot::scan_from`), and walks it
    /// alongside the rows. Per row, the values come in index order, as a probe's would, and rows keep their order, so
    /// the output equals the probe join's.
    fn extend_merge(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 { return None }
        let n = rows.len() / w;
        if n < MERGE_MIN_ROWS { return None }
        let first = &rows[..w];
        let (mut cpos, mut kpos, mut fpos) = (None, None, None);
        for (i, s) in pat.iter().enumerate() {
            match s {
                Slot::Const(Some(_)) => { if cpos.is_some() { return None } cpos = Some(i) }
                Slot::Const(None) => return None,
                Slot::Var(v) if first[*v] != UNBOUND => { if kpos.is_some() { return None } kpos = Some(i) }
                Slot::Var(_) => { if fpos.is_some() { return None } fpos = Some(i) }
            }
        }
        let (cpos, kpos, fpos) = (cpos?, kpos?, fpos?);
        let (Slot::Const(Some(c)), Slot::Var(kv), Slot::Var(fv)) = (pat[cpos], pat[kpos], pat[fpos]) else { return None };
        if kv == fv { return None }
        if rows.chunks_exact(w).any(|r| r[kv] == UNBOUND || r[fv] != UNBOUND) { return None }
        if !rows.chunks_exact(w).map(|r| r[kv]).is_sorted() { return None }
        let perm = Perm::ALL.into_iter().find(|p| p.order() == [cpos, kpos, fpos])?;
        if self.count(perm, &[c]) > PROBE_ROWS * n as u64 { return None }
        let parts: Vec<Vec<TermId>> = rows.par_chunks(w * MERGE_MORSEL).map(|chunk| {
            let (lo, hi) = (chunk[kv], chunk[chunk.len() - w + kv]);
            let mut out = Vec::with_capacity(chunk.len());
            let mut scan = self.snap.scan_from(perm, &[c], lo);
            let (mut batch, mut at) = (TripleBatch::default(), 0usize);
            // The values of the current key, reused by consecutive rows with that key.
            let (mut key, mut vals): (Option<TermId>, Vec<TermId>) = (None, Vec::new());
            // The scan's next row (key, free value), or None at its end or past `hi`.
            let mut next = || -> Option<(TermId, TermId)> {
                while at >= batch.len() {
                    batch = scan.next()?.unwrap_or_else(|e| storage_failure(e));
                    at = 0;
                }
                let r = (batch.cols[1][at], batch.cols[2][at]);
                if r.0 > hi { return None }
                at += 1;
                Some(r)
            };
            let mut pending = next();
            self.check();
            for row in chunk.chunks_exact(w) {
                let k = row[kv];
                if key != Some(k) {
                    vals.clear();
                    while let Some((pk, _)) = pending && pk < k { pending = next() }
                    while let Some((pk, f)) = pending && pk == k { vals.push(f); pending = next() }
                    key = Some(k);
                }
                for &f in &vals {
                    let at = out.len() + fv;
                    out.extend_from_slice(row);
                    out[at] = f;
                }
            }
            out
        }).collect();
        Some(parts.concat())
    }

    /// Sort-merge join for the semi-join case of `extend_hash`: a BGP with a pushed-down range (so its solution order
    /// cannot reach the answers, `range::reorderable_bgps`), many rows arriving unsorted on the join key (e.g. a date
    /// range's reviews, products and offers in date order, joined to `?review bsbm:reviewFor ?product`), and a
    /// constant's range too large for the whole-range hash table but within `PROBE_ROWS` per row. Instead of a key
    /// set, a filtered scan into a hash table and one random lookup per row, the rows are sorted by the key and
    /// `extend_merge` walks the permutation `(constant, key, free)` beside them. The bag of solutions is the hash
    /// join's; only their order differs, which the pushed range already makes free.
    fn extend_sort_merge(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 { return None }
        let n = rows.len() / w;
        // Cheap exits first: the full check below needs a scan of every row and an index count.
        if !sort_merge_applies(self.ranges.is_some(), n as u64, PROBE_ROWS * n as u64) { return None }
        let first = rows.get(..w)?;
        let (cpos, kpos, fpos) = sort_merge_shape(pat, |v| first[v] != UNBOUND)?;
        let (Slot::Const(Some(c)), Slot::Var(kv), Slot::Var(fv)) = (pat[cpos], pat[kpos], pat[fpos]) else { return None };
        if rows.chunks_exact(w).any(|r| r[kv] == UNBOUND || r[fv] != UNBOUND) { return None }
        let perm = Perm::ALL.into_iter().find(|p| p.order() == [cpos, kpos, fpos])?;
        if !sort_merge_applies(self.ranges.is_some(), n as u64, self.count(perm, &[c])) { return None }
        let mut order: Vec<u32> = (0..n as u32).collect();
        order.par_sort_unstable_by_key(|&i| rows[i as usize * w + kv]);
        let mut sorted = Vec::with_capacity(rows.len());
        for &i in &order { let i = i as usize; sorted.extend_from_slice(&rows[i * w..(i + 1) * w]) }
        drop(order);
        self.extend_merge(pat, &sorted)
    }

    /// Membership filter for a pattern with two constants and one variable bound in every row (e.g.
    /// `?reviewer bsbm:country <US>`): when the constants' range is no larger than the input, one scan builds the
    /// set of matching values and each row is a hash lookup instead of an index probe. Keeps row order.
    fn extend_member_set(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 { return None }
        let n_rows = rows.len() / w;
        if n_rows < 1024 { return None }
        let vars: Vec<(usize, usize)> = pat.iter().enumerate().filter_map(|(i, s)| match s { Slot::Var(v) => Some((i, *v)), _ => None }).collect();
        let [(pos, v)] = vars.as_slice() else { return None };
        let mut fixed: [Option<TermId>; 3] = [None; 3];
        for (i, s) in pat.iter().enumerate() {
            if let Slot::Const(c) = s { fixed[i] = Some((*c)?) }
        }
        let (perm, prefix, n) = choose_perm(&fixed);
        if n != 2 || perm.order()[2] != *pos { return None }
        if rows.chunks_exact(w).any(|r| r[*v] == UNBOUND) { return None }
        let total = self.count(perm, &prefix[..2]);
        if total > n_rows as u64 || total > 1 << 24 { return None }
        let mut set: crate::id_hash::FastSet<TermId> = crate::id_hash::fast_set(total as usize);
        for b in self.snap.scan(perm, &prefix[..2]) {
            let b = b.unwrap_or_else(|e| storage_failure(e));
            set.extend(b.cols[2].iter().copied());
        }
        if set.is_empty() { return Some(Vec::new()) }
        let out = if n_rows >= PAR_EXTEND_MIN_ROWS {
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * PAR_EXTEND_CHUNK).map(|chunk| {
                self.check();
                let mut out = Vec::with_capacity(chunk.len());
                for r in chunk.chunks_exact(w) {
                    if set.contains(&r[*v]) { out.extend_from_slice(r) }
                }
                out
            }).collect();
            let total: usize = parts.iter().map(Vec::len).sum();
            self.check_budget(rows.len().saturating_add(total));
            parts.concat()
        } else {
            let mut out = Vec::with_capacity(rows.len());
            for (i, r) in rows.chunks_exact(w).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { self.check() }
                if set.contains(&r[*v]) { out.extend_from_slice(r) }
            }
            out
        };
        Some(out)
    }

    /// Hash join for a pattern with one constant, one variable bound in every row and one free variable (e.g.
    /// `?review rev:reviewer ?reviewer` for many reviews): when the constant's range is at most twice the input,
    /// one scan of the permutation `(constant, key, free)` builds key -> values, and each row is a lookup instead
    /// of an index probe. Per row, values come in the same (index) order as the probe join's range scan. In a BGP
    /// with a pushed-down range, a larger range is still scanned once, as a semi-join on the rows' keys, when that is
    /// cheaper than probing per row (`PROBE_ROWS`).
    fn extend_hash(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 { return None }
        let n_rows = rows.len() / w;
        if n_rows < 1024 { return None }
        let first = &rows[..w];
        let (mut cpos, mut kpos, mut fpos) = (None, None, None);
        for (i, s) in pat.iter().enumerate() {
            match s {
                Slot::Const(Some(_)) => { if cpos.is_some() { return None } cpos = Some(i) }
                Slot::Const(None) => return None,
                Slot::Var(v) if first[*v] != UNBOUND => { if kpos.is_some() { return None } kpos = Some(i) }
                Slot::Var(_) => { if fpos.is_some() { return None } fpos = Some(i) }
            }
        }
        let (cpos, kpos, fpos) = (cpos?, kpos?, fpos?);
        let (Slot::Const(Some(c)), Slot::Var(kv), Slot::Var(fv)) = (pat[cpos], pat[kpos], pat[fpos]) else { return None };
        if kv == fv { return None }
        if rows.chunks_exact(w).any(|r| r[kv] == UNBOUND || r[fv] != UNBOUND) { return None }
        let perm = [Perm::Spo, Perm::Sop, Perm::Pso, Perm::Pos, Perm::Osp, Perm::Ops].into_iter().find(|p| p.order() == [cpos, kpos, fpos])?;
        let total = self.count(perm, &[c]);
        let whole = total <= 2 * n_rows as u64 && total <= 1 << 24;
        // Semi-join, only in a BGP with a pushed-down range (whose first pattern can leave many rows in object order,
        // where today's plan would have scanned both patterns): when one probe per row would cost more than one
        // scan of the constant's range, scan it once and keep only the keys some row has. Memory is the kept
        // entries, so the 2^24 cap of the whole-range table does not apply.
        let semi = !whole && self.ranges.is_some() && total <= PROBE_ROWS * n_rows as u64 && total <= u64::from(u32::MAX);
        if !whole && !semi { return None }
        let keys: Option<crate::id_hash::FastSet<TermId>> = semi.then(|| {
            let mut ks = crate::id_hash::fast_set(n_rows.min(1 << 20));
            ks.extend(rows.chunks_exact(w).map(|r| r[kv]));
            ks
        });
        let mut vals: Vec<TermId> = Vec::with_capacity(if semi { n_rows } else { total as usize });
        let mut index: crate::id_hash::IdMap<(u32, u32)> =
            crate::id_hash::IdMap::with_capacity_and_hasher(n_rows.min(total as usize), Default::default());
        // `scan(perm, &[c])` yields `(k, f)` ordered by `k`, so identical keys form contiguous runs:
        // coalesce each run before inserting once into `index` (and probing `keys` once per distinct `k`).
        let mut run: Option<(TermId, bool, u32, u32)> = None;
        for b in self.snap.scan(perm, &[c]) {
            let b = b.unwrap_or_else(|e| storage_failure(e));
            for i in 0..b.len() {
                let (k, f) = (b.cols[1][i], b.cols[2][i]);
                if let Some((rk, kept, _, len)) = &mut run && *rk == k {
                    if *kept {
                        vals.push(f);
                        *len += 1;
                    }
                    continue;
                }
                if let Some((rk, true, start, len)) = run {
                    index.insert(rk, (start, len));
                }
                let kept = keys.as_ref().is_none_or(|ks| ks.contains(&k));
                if kept {
                    let start = vals.len() as u32;
                    vals.push(f);
                    run = Some((k, true, start, 1));
                } else {
                    run = Some((k, false, 0, 0));
                }
            }
        }
        if let Some((rk, true, start, len)) = run {
            index.insert(rk, (start, len));
        }
        if index.is_empty() { return Some(Vec::new()) }
        let out = if n_rows >= PAR_EXTEND_MIN_ROWS {
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * PAR_EXTEND_CHUNK).map(|chunk| {
                self.check();
                let mut out = Vec::with_capacity(chunk.len());
                for r in chunk.chunks_exact(w) {
                    if let Some(&(start, len)) = index.get(&r[kv]) {
                        for &f in &vals[start as usize..(start + len) as usize] {
                            let at = out.len() + fv;
                            out.extend_from_slice(r);
                            out[at] = f;
                        }
                    }
                }
                out
            }).collect();
            let total: usize = parts.iter().map(Vec::len).sum();
            self.check_budget(rows.len().saturating_add(total));
            parts.concat()
        } else {
            let mut out = Vec::with_capacity(rows.len());
            for (i, r) in rows.chunks_exact(w).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { self.check() }
                if let Some(&(start, len)) = index.get(&r[kv]) {
                    for &f in &vals[start as usize..(start + len) as usize] {
                        let at = out.len() + fv;
                        out.extend_from_slice(r);
                        out[at] = f;
                    }
                }
            }
            out
        };
        Some(out)
    }

    /// Sort-then-probe: a probe join of many rows (at least `SORTED_PROBE_MIN_ROWS`) whose pattern has exactly one
    /// variable bound (the key, bound in every row) probes the rows in key order, so consecutive probes read nearby
    /// index blocks instead of jumping across the index (e.g. reviews arriving in product order, probed by review
    /// in SPO). The output is put back in input-row order, each row's extensions in index order as `extend_seq`
    /// gives them, so the result is identical to the unsorted probe join. The cost is a stable sort of row indices,
    /// one copy of the input and one gather of the output. `None` (the caller probes in input order) when off, the
    /// input is small, has no single bound key, or is already in key order.
    fn extend_sorted(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if !self.sorted_probe || w == 0 { return None }
        let n = rows.len() / w;
        if n < SORTED_PROBE_MIN_ROWS || n > u32::MAX as usize { return None }
        let first = &rows[..w];
        let mut key = None;
        for s in pat {
            if let Slot::Var(v) = *s && first[v] != UNBOUND {
                if key.is_some_and(|k| k != v) { return None }
                key = Some(v);
            }
        }
        let kv = key?;
        if rows.chunks_exact(w).any(|r| r[kv] == UNBOUND) { return None }
        if rows.chunks_exact(w).map(|r| r[kv]).is_sorted() { return None }
        let mut order: Vec<u32> = (0..n as u32).collect();
        order.par_sort_by_key(|&i| rows[i as usize * w + kv]);
        let mut sorted = Vec::with_capacity(rows.len());
        for &i in &order {
            let i = i as usize;
            sorted.extend_from_slice(&rows[i * w..(i + 1) * w]);
        }
        // Per morsel of sorted rows: its output and where each row's extensions end in it.
        let parts: Vec<(Vec<TermId>, Vec<usize>)> = sorted.par_chunks(w * MORSEL).map(|chunk| {
            let mut out = Vec::with_capacity(chunk.len());
            let mut ends = Vec::with_capacity(chunk.len() / w);
            self.check();
            for row in chunk.chunks_exact(w) {
                self.probe_row(pat, row, &mut out);
                ends.push(out.len());
            }
            (out, ends)
        }).collect();
        // Input row -> (morsel, start, end) of its extensions, then gather in input order.
        let mut segment = vec![(0u32, 0usize, 0usize); n];
        let mut j = 0;
        for (p, (_, ends)) in parts.iter().enumerate() {
            let mut start = 0;
            for &end in ends {
                segment[order[j] as usize] = (p as u32, start, end);
                start = end;
                j += 1;
            }
        }
        let mut out = Vec::with_capacity(parts.iter().map(|p| p.0.len()).sum());
        for &(p, start, end) in &segment { out.extend_from_slice(&parts[p as usize].0[start..end]) }
        Some(out)
    }

    fn extend_seq(&self, pat: &[Slot; 3], rows: &[TermId]) -> Vec<TermId> {
        let w = self.w;
        let mut out = Vec::with_capacity(rows.len());
        for (i, row) in rows.chunks_exact(w.max(1)).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) { self.check() }
            self.probe_row(pat, &row[..w], &mut out)
        }
        out
    }

    /// Appends `row`'s extensions by `pat` (one index probe), in index order.
    fn probe_row(&self, pat: &[Slot; 3], row: &[TermId], out: &mut Vec<TermId>) {
        let fixed: [Option<TermId>; 3] = std::array::from_fn(|i| match pat[i] {
            Slot::Const(c) => c,
            Slot::Var(v) => (row[v] != UNBOUND).then_some(row[v]),
        });
        let (perm, prefix, n) = choose_perm(&fixed);
        if n == 3 {
            // Fully bound: a membership probe, no scan.
            if self.count(perm, &prefix) > 0 { out.extend_from_slice(row) }
            return;
        }
        let order = perm.order();
        // Compact layout: rows without their first key column; `t[k - 1]` is key position `k` (k >= n >= 1).
        if let Some(tails) = self.snap.matching_tail(perm, &prefix[..n]) {
            for t in tails { push_extension(out, row, pat, &order, n, |k| t[k - 1]); }
            return;
        }
        if let Some(rows) = self.snap.matching_rows(perm, &prefix[..n]) {
            for t in rows { push_extension(out, row, pat, &order, n, |k| t[k]); }
            return;
        }
        // Which key columns bind new variables, and which must equal an already-bound value (repeated variable).
        for batch in self.snap.scan(perm, &prefix[..n]) {
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            #[allow(clippy::needless_range_loop)] // columnar batch: one row across several columns
            for i in 0..batch.len() { push_extension(out, row, pat, &order, n, |k| batch.cols[k][i]); }
        }
    }

    /// Exact match count of each pattern's constant prefix (its candidate rows before any join).
    fn const_counts<'b>(&'b self, pats: &'b [[Slot; 3]]) -> impl Iterator<Item = u64> + 'b {
        pats.iter().map(move |p| {
            let fixed: [Option<TermId>; 3] = std::array::from_fn(|i| if let Slot::Const(c) = p[i] { c } else { None });
            let (perm, prefix, n) = choose_perm(&fixed);
            self.count(perm, &prefix[..n])
        })
    }

    /// Leapfrog triejoin (Veldhuizen, ICDT'14), the worst-case-optimal join: bind one variable at a time,
    /// intersecting by index seeks the sorted value lists of every pattern containing it. Each pattern reads the
    /// permutation keyed (its constants, then its variables in the global order) through a per-worker stateful
    /// `Probe` cursor. Level-0 scans the smallest iterator sequentially instead of root-level seeks, and large
    /// candidate lists are split across coarse rayon chunks so each worker amortizes cursor creation.
    pub fn leapfrog(&self, pats: &[[Slot; 3]], row: &[TermId], given: Option<Vec<usize>>) -> Vec<TermId> {
        let counts: Vec<_> = self.const_counts(pats).collect();
        if counts.contains(&0) { return Vec::new() }
        let (order, plans) = lf_plan(pats, &counts, given);
        if order.is_empty() { return row.to_vec() }
        let (first, rest) = self.lf_first_candidates(&plans, order[0], row, &counts, true);
        if first.is_empty() { return Vec::new() }
        let run = |vals: &[TermId], r: &mut Vec<TermId>, probes: &mut [Box<dyn Probe + '_>]| {
            let mut out = Vec::with_capacity(vals.len().min(64).saturating_mul(self.w));
            let mut next_min = TermId(0);
            for (idx, &x) in vals.iter().enumerate() {
                if idx.is_multiple_of(LF_CHECK_ROWS) { self.check() }
                match lf_match_rest(&rest, x, &mut next_min, probes) {
                    Some(true) => { r[order[0]] = x; self.lf_depth(&plans, &counts, &order, 1, r, probes, &mut out) }
                    Some(false) => {}
                    None => break,
                }
            }
            out
        };
        if first.len() >= LF_PAR_MIN {
            let parts: Vec<Vec<TermId>> = first.par_chunks(LF_PAR_CHUNK).map(|vals| {
                let (mut r, mut probes) = (row.to_vec(), self.make_probes(&plans));
                run(vals, &mut r, &mut probes)
            }).collect();
            self.check_budget(parts.iter().map(Vec::len).sum());
            parts.concat()
        } else {
            let (mut r, mut probes) = (row.to_vec(), self.make_probes(&plans));
            run(&first, &mut r, &mut probes)
        }
    }

    /// Keep the ordinary binary join order, but sum the final range counts
    /// rather than allocating its output rows. Preserve morsel parallelism.
    pub fn count_binary(&self,pats:&[[Slot;3]],order:Option<&[usize]>)->u64 {
        if pats.is_empty(){return 1;}
        let mut seen=HashSet::new();
        if pats.iter().all(|p|p.iter().filter_map(|s|if let Slot::Var(v)=s{Some(*v)}else{None}).all(|v|seen.insert(v))) {
            return self.const_counts(pats).fold(1, checked_count_product);
        }
        let mut rows=vec![UNBOUND;self.w];let mut bound=HashSet::new();
        let mut remaining:Vec<_>=order.map_or_else(||(0..pats.len()).collect(),|o|o.to_vec());
        while remaining.len()>1 && !rows.is_empty(){
            let k=if order.is_some(){0}else{
                remaining.iter().enumerate().map(|(k,&pi)|(k,self.estimate(&pats[pi],&bound,&rows[..self.w]))).min_by(|a,b|a.1.partial_cmp(&b.1).unwrap()).unwrap().0
            };
            let pi=remaining.remove(k);rows=self.extend(&pats[pi],&rows);
            for s in &pats[pi]{if let Slot::Var(v)=s{bound.insert(*v);}}
        }
        if rows.is_empty(){return 0;}
        let pat=&pats[remaining[0]];
        let part=|ids:&[TermId]| {
            ids.chunks_exact(self.w).map(|row| {
                let fixed=std::array::from_fn(|i|match pat[i]{Slot::Const(c)=>c,Slot::Var(v)=>(row[v]!=UNBOUND).then_some(row[v])});
                let (perm,prefix,n)=choose_perm(&fixed);self.count(perm,&prefix[..n])
            }).fold(0,checked_count)
        };
        if rows.len()/self.w>=2*MORSEL { rows.par_chunks(self.w*MORSEL).map(part).reduce(||0,checked_count) }else{part(&rows)}
    }

    /// Count complete BGP bindings without allocating result rows. The final
    /// variable contributes an intersection size, or an exact prefix count when
    /// only one relation contains it. Callers reject repeated-variable patterns.
    pub fn count_leapfrog(&self, pats: &[[Slot; 3]], given: Option<Vec<usize>>) -> u64 {
        let counts: Vec<_> = self.const_counts(pats).collect();
        if counts.contains(&0) { return 0; }
        if pats.len() == 1 { return counts[0]; }
        // Disconnected BGP components are independent factors. Counting their
        // product avoids walking an otherwise enormous Cartesian product.
        let mut components: Vec<Vec<usize>> = Vec::new();
        let mut remaining: Vec<usize> = (0..pats.len()).collect();
        while let Some(first) = remaining.pop() {
            let mut group = vec![first];
            let mut variables: HashSet<usize> = pats[first].iter().filter_map(|s| if let Slot::Var(v)=s {Some(*v)} else {None}).collect();
            while let Some(k) = remaining.iter().position(|&i| pats[i].iter().any(|s| matches!(s, Slot::Var(v) if variables.contains(v)))) {
                let i = remaining.remove(k); group.push(i);
                variables.extend(pats[i].iter().filter_map(|s| if let Slot::Var(v)=s {Some(*v)} else {None}));
            }
            components.push(group);
        }
        if components.len() > 1 {
            return components.into_iter().map(|indices| {
                let part: Vec<_> = indices.into_iter().map(|i|pats[i]).collect();
                self.count_leapfrog(&part,None)
            }).fold(1, checked_count_product);
        }
        if pats.iter().all(|p| vars_of(p).is_empty()) { return 1; }
        let (order, plans) = lf_plan(pats, &counts, given);
        let mut row = vec![UNBOUND; self.w];
        if order.len() == 1 {
            let mut probes = self.make_probes(&plans);
            return self.lf_count_depth(&plans, &counts, &order, 0, &mut row, &mut probes);
        }
        let (first, rest) = self.lf_first_candidates(&plans, order[0], &row, &counts, false);
        if first.is_empty() { return 0 }
        let run = |vals: &[TermId], r: &mut Vec<TermId>, probes: &mut [Box<dyn Probe + '_>]| {
            let (mut sum, mut next_min) = (0u64, TermId(0));
            for (idx, &x) in vals.iter().enumerate() {
                if idx.is_multiple_of(LF_CHECK_ROWS) { self.check() }
                match lf_match_rest(&rest, x, &mut next_min, probes) {
                    Some(true) => {
                        r[order[0]] = x;
                        sum = checked_count(sum, self.lf_count_depth(&plans, &counts, &order, 1, r, probes));
                    }
                    Some(false) => {}
                    None => break,
                }
            }
            sum
        };
        if first.len() >= LF_PAR_MIN {
            first.par_chunks(LF_PAR_CHUNK).map(|vals| {
                let (mut r, mut probes) = (row.clone(), self.make_probes(&plans));
                run(vals, &mut r, &mut probes)
            }).reduce(|| 0, checked_count)
        } else {
            let mut probes = self.make_probes(&plans);
            run(&first, &mut row, &mut probes)
        }
    }

    fn star_plan(&self, pats: &[[Slot; 3]], center: usize) -> Option<StarPlan> {
        let mut counted: Vec<(u64, [Slot; 3])> = self.const_counts(pats).zip(pats.iter().copied()).collect();
        if counted.is_empty() || counted.iter().any(|&(n, _)| n == 0) { return None }
        // Candidates from the most selective pattern; the next most selective probes first, so misses stop early.
        counted.sort_by_key(|&(n, _)| n);
        let (counts, pats): (Vec<u64>, Vec<[Slot; 3]>) = counted.into_iter().unzip();
        let mut order = vec![center];
        for p in &pats { order.extend(vars_of(p).into_iter().filter(|&v| v != center)) }
        let (_, plans) = lf_plan(&pats, &counts, Some(order));
        // Each plan is keyed constants, then the center, then its own leaves: the center's count prefix.
        let prefixes: Vec<(Perm, [TermId; 3], usize)> = plans.iter().map(|(perm, key)| {
            let k = key.iter().position(|s| matches!(s, Slot::Var(v) if *v == center)).unwrap();
            let mut prefix = [UNBOUND; 3];
            for (j, s) in key[..k].iter().enumerate() { if let Slot::Const(id) = s { prefix[j] = id.unwrap() } }
            (*perm, prefix, k)
        }).collect();
        // A pattern whose only variable is the center (`?c p o`) is a sorted list of exactly the centers it admits:
        // the leapfrog intersects those, skipping ahead in each, and only the patterns with leaves are probed.
        let (lists, probes): (Vec<usize>, Vec<usize>) = (0..plans.len()).partition(|&i| prefixes[i].2 == 2);
        // The most selective pattern leads the intersection too, leaves or not (it is then also probed for its count,
        // unless a single-list sequential scan already counted it).
        let lead_is_probe = !lists.contains(&0);
        let lists = if lead_is_probe { std::iter::once(0).chain(lists).collect() } else { lists };
        Some(StarPlan {
            list_prefixes: lists.iter().map(|&i| (prefixes[i].0, prefixes[i].1)).collect(),
            lists: lists.into_iter().map(|i| plans[i]).collect(),
            probes: probes.into_iter().map(|i| prefixes[i]).collect(),
            lead_is_probe,
        })
    }

    /// Distinct ascending centers from `plan.lists`. When there is only one list, scans it sequentially instead of
    /// issuing one `seek` per candidate; if that list is also `plan.probes[0]` (`plan.lead_is_probe`), returns
    /// `skip_first = true` (and per-candidate counts when `need_counts` is true) so `plan.probes[0]` is not re-probed.
    fn star_candidates(&self, plan: &StarPlan, center: usize, need_counts: bool, allow_scan: bool) -> (Vec<TermId>, Option<Vec<u64>>, bool) {
        if allow_scan && plan.lists.len() == 1 {
            let (perm, key) = plan.lists[0];
            let k = key.iter().position(|s| matches!(s, Slot::Var(v) if *v == center)).unwrap();
            let mut prefix = [UNBOUND; 3];
            for (j, s) in key[..k].iter().enumerate() {
                if let Slot::Const(id) = s { prefix[j] = id.unwrap() }
            }
            let mut candidates = Vec::new();
            let mut counts = (plan.lead_is_probe && need_counts).then(Vec::new);
            for batch in self.snap.scan(perm, &prefix[..k]) {
                self.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                if k == 2 {
                    candidates.extend_from_slice(&batch.cols[2]);
                } else if let Some(cs) = &mut counts {
                    for &c in &batch.cols[k] {
                        if candidates.last() == Some(&c) {
                            *cs.last_mut().unwrap() += 1;
                        } else {
                            candidates.push(c);
                            cs.push(1);
                        }
                    }
                } else {
                    for &c in &batch.cols[k] {
                        if candidates.last() != Some(&c) {
                            candidates.push(c);
                        }
                    }
                }
            }
            return (candidates, counts, plan.lead_is_probe);
        }
        let mut candidates = Vec::new();
        let mut seekers = self.make_probes(&plan.lists);
        self.leap_with_probes(&plan.lists, center, &vec![UNBOUND; self.w], &mut seekers, allow_scan, |x, _| candidates.push(x));
        (candidates, None, false)
    }

    /// Solutions of a star BGP (`pattern::star_center`), and how many distinct center values they have, without
    /// enumerating the leaves. The candidates are the leapfrog intersection of the most selective pattern and every
    /// pattern with no leaf; each pattern with leaves is probed with one range count per candidate (zero drops it), and
    /// a candidate contributes the product of those counts. Split across rayon workers
    /// like `count_leapfrog`.
    pub fn count_star(&self, pats: &[[Slot; 3]], center: usize) -> (u64, u64) {
        let Some(plan) = self.star_plan(pats, center) else { return (0, 0) };
        // Only lists (`?c p o` patterns): the answer is the intersection's size, and `lists[0]` is the smallest by its
        // exact count (the plans are in count order).
        if plan.probes.is_empty() {
            let n = self.intersect_count(&plan.list_prefixes);
            return (n, n);
        }
        let (candidates, init_counts, skip_first) = self.star_candidates(&plan, center, false, false);
        let probes = if skip_first { &plan.probes[1..] } else { &plan.probes[..] };
        let part = |values: &[TermId], base_counts: Option<&[u64]>| {
            self.check();
            let (mut sum, mut centers) = (0, 0);
            let mut counters: Vec<_> = probes.iter().map(|&(perm, _, _)| self.snap.probe(perm)).collect();
            'next: for (idx, &c) in values.iter().enumerate() {
                if idx.is_multiple_of(CHECK_ROWS * 16) { self.check() }
                let mut product = base_counts.map_or(1u64, |cs| cs[idx]);
                for (j, &(_, mut prefix, k)) in probes.iter().enumerate() {
                    prefix[k] = c;
                    let n = counters[j].count(&prefix[..=k]).unwrap_or_else(|e| storage_failure(e));
                    if n == 0 { continue 'next }
                    product = checked_count_product(product, n);
                }
                (sum, centers) = (checked_count(sum, product), centers + 1);
            }
            (sum, centers)
        };
        let add = |a: (u64, u64), b: (u64, u64)| (checked_count(a.0, b.0), a.1 + b.1);
        if candidates.len() >= PAR_STAR_MIN_CANDIDATES && rayon::current_num_threads() >= 2 {
            candidates.par_chunks(PAR_STAR_CHUNK).enumerate().map(|(ci, values)| {
                let start = ci * PAR_STAR_CHUNK;
                part(values, init_counts.as_deref().map(|cs| &cs[start..start + values.len()]))
            }).reduce(|| (0, 0), add)
        } else {
            part(&candidates, init_counts.as_deref())
        }
    }

    /// Center values of a star BGP (`pattern::star_center`) projecting only `center`, without enumerating leaf
    /// columns. When `distinct` is false, each surviving center is emitted once per matching leaf combination
    /// (exact SPARQL bag multiplicity); when `distinct` is true, each surviving center is emitted once.
    pub(crate) fn project_star_center(&self, pats: &[[Slot; 3]], center: usize, distinct: bool) -> Vec<TermId> {
        let Some(plan) = self.star_plan(pats, center) else { return Vec::new() };
        let (candidates, init_counts, skip_first) = self.star_candidates(&plan, center, !distinct, true);
        let probes = if skip_first { &plan.probes[1..] } else { &plan.probes[..] };
        if probes.is_empty() && init_counts.is_none() {
            self.check_budget(candidates.len());
            return candidates;
        }
        let part = |values: &[TermId], base_counts: Option<&[u64]>| {
            self.check();
            let mut out = Vec::with_capacity(values.len());
            let mut counters: Vec<_> = probes.iter().map(|&(perm, _, _)| self.snap.probe(perm)).collect();
            'next: for (idx, &c) in values.iter().enumerate() {
                if idx.is_multiple_of(CHECK_ROWS * 16) { self.check() }
                let mut product = base_counts.map_or(1u64, |cs| cs[idx]);
                for (j, &(_, mut prefix, k)) in probes.iter().enumerate() {
                    prefix[k] = c;
                    let n = counters[j].count(&prefix[..=k]).unwrap_or_else(|e| storage_failure(e));
                    if n == 0 { continue 'next }
                    if !distinct { product = checked_count_product(product, n); }
                }
                if distinct {
                    out.push(c);
                } else {
                    let mult = usize::try_from(product).unwrap_or_else(|_| {
                        storage_failure(std::io::Error::new(std::io::ErrorKind::InvalidData, "star projection multiplicity overflow"))
                    });
                    self.check_budget(out.len().saturating_add(mult));
                    out.resize(out.len() + mult, c);
                }
            }
            out
        };
        if candidates.len() >= PAR_STAR_MIN_CANDIDATES && rayon::current_num_threads() >= 2 {
            let parts: Vec<Vec<TermId>> = candidates.par_chunks(PAR_STAR_CHUNK).enumerate().map(|(ci, values)| {
                let start = ci * PAR_STAR_CHUNK;
                part(values, init_counts.as_deref().map(|cs| &cs[start..start + values.len()]))
            }).collect();
            let total: usize = parts.iter().map(Vec::len).sum();
            self.check_budget(total);
            parts.concat()
        } else {
            let out = part(&candidates, init_counts.as_deref());
            self.check_budget(out.len());
            out
        }
    }

    /// How many values every sorted center list `(perm, [constant, constant, _])` holds, the first being the smallest.
    /// The first list is read by a scan, so it costs no searches, and each value is sought in the other lists through
    /// a cursor (its targets ascend). From `PAR_LIST` values on, a window is split across rayon workers, each with its
    /// own cursors; below that one thread does it, since the fork would cost more than a sub-millisecond count.
    fn intersect_count(&self, lists: &[(Perm, [TermId; 3])]) -> u64 {
        let ((perm, first), rest) = (lists[0], &lists[1..]);
        let count = |values: &[TermId]| -> u64 {
            let mut seekers: Vec<_> = rest.iter().map(|&(perm, _)| self.snap.probe(perm)).collect();
            let mut n = 0;
            'next: for &c in values {
                for (seeker, (_, prefix)) in seekers.iter_mut().zip(rest) {
                    if seeker.seek(&prefix[..2], c).unwrap_or_else(|e| storage_failure(e)) != Some(c) { continue 'next }
                }
                n += 1;
            }
            n
        };
        let mut window: Vec<TermId> = Vec::new();
        let flush = |window: &mut Vec<TermId>| -> u64 {
            self.check();
            let n = if window.len() >= PAR_LIST { window.par_chunks(PAR_LIST_CHUNK).map(count).sum() } else { count(window) };
            window.clear();
            n
        };
        let mut total = 0;
        for batch in self.snap.scan(perm, &first[..2]) {
            window.extend_from_slice(&batch.unwrap_or_else(|e| storage_failure(e)).cols[2]);
            if window.len() >= PAR_LIST { total += flush(&mut window) }
        }
        total + flush(&mut window)
    }

    /// Level-0 candidates for `v`: scan the smallest iterator sequentially instead of root-level seeks when alone
    /// or when its count reaches `LF_PAR_MIN`, returning any remaining iterators for per-candidate worker checks.
    fn lf_first_candidates(&self, plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId], counts: &[u64], allow_scan: bool) -> (Vec<TermId>, Vec<LeapIter>) {
        let mut its = build_leap_iters(plans, v, row, Some(counts));
        let slice = its.as_mut_slice();
        if slice.is_empty() { return (Vec::new(), Vec::new()) }
        let mut probes = self.make_probes(plans);
        if allow_scan && slice.len() == 1 {
            let mut vals = Vec::new();
            self.for_each_distinct(&slice[0], &mut probes, |y, _| vals.push(y));
            return (vals, Vec::new());
        }
        if !fill_and_sort_iters(slice, &mut probes) { return (Vec::new(), Vec::new()) }
        if allow_scan && slice[0].card >= LF_PAR_MIN as u64 {
            let mut vals = Vec::new();
            self.for_each_distinct(&slice[0], &mut probes, |y, _| vals.push(y));
            return if vals.is_empty() { (vals, Vec::new()) } else { (vals, slice[1..].to_vec()) };
        }
        let mut vals = Vec::new();
        self.leap_sorted_iters(slice, &mut probes, allow_scan, |x, _| vals.push(x));
        (vals, Vec::new())
    }

    /// Yield every distinct ascending value at key position `it.k` under `it.prefix[..it.k]`, using zero-copy slices
    /// when available and otherwise a sequential `scan` (skipping dedup when `it.k == 2`).
    fn for_each_distinct<'b>(&self, it: &LeapIter, probes: &mut [Box<dyn Probe + 'b>], mut emit: impl FnMut(TermId, &mut [Box<dyn Probe + 'b>])) {
        let mut last = None;
        let mut push = |y: TermId, p: &mut [Box<dyn Probe + 'b>]| {
            if it.k == 2 || last != Some(y) { last = Some(y); emit(y, p); }
        };
        if let Some(tails) = self.snap.matching_tail(it.perm, &it.prefix[..it.k]) {
            for t in tails { push(t[it.k - 1], probes) }
            return;
        }
        if let Some(rows) = self.snap.matching_rows(it.perm, &it.prefix[..it.k]) {
            for r in rows { push(r[it.k], probes) }
            return;
        }
        for batch in self.snap.scan(it.perm, &it.prefix[..it.k]) {
            self.check();
            for &y in &batch.unwrap_or_else(|e| storage_failure(e)).cols[it.k] { push(y, probes) }
        }
    }

    /// Collect up to `LF_SMALL_LIST_MAX` distinct ascending values for `it` (`it.card <= LF_SMALL_LIST_MAX`),
    /// using zero-copy slices when available and otherwise stopping `probe.seek` as soon as `it.card` values are read.
    fn collect_small_list<'b>(&self, it: &LeapIter, probe: &mut (dyn Probe + 'b), buf: &mut [TermId; LF_SMALL_LIST_MAX]) -> usize {
        let mut n = 0usize;
        let mut push = |y: TermId| {
            if (n == 0 || buf[n - 1] != y) && n < LF_SMALL_LIST_MAX { buf[n] = y; n += 1; }
        };
        if let Some(tails) = self.snap.matching_tail(it.perm, &it.prefix[..it.k]) {
            for t in tails { push(t[it.k - 1]) }
            return n;
        }
        if let Some(rows) = self.snap.matching_rows(it.perm, &it.prefix[..it.k]) {
            for r in rows { push(r[it.k]) }
            return n;
        }
        let mut target = TermId(1);
        while let Some(y) = probe.seek(&it.prefix[..it.k], target).unwrap_or_else(|e| storage_failure(e)) {
            if n == LF_SMALL_LIST_MAX { break }
            buf[n] = y;
            n += 1;
            if n as u64 == it.card || y.0 == u64::MAX { break }
            target = TermId(y.0 + 1);
        }
        n
    }

    fn lf_count_depth<'b>(&self, plans: &[(Perm, [Slot; 3])], counts: &[u64], order: &[usize], depth: usize, row: &mut Vec<TermId>, probes: &mut [Box<dyn Probe + 'b>]) -> u64 {
        let v = order[depth];
        let mut its = build_leap_iters(plans, v, row, Some(counts));
        if depth + 1 == order.len() {
            let slice = its.as_mut_slice();
            if slice.len() == 1 {
                let it = &slice[0];
                return if it.card > 0 { it.card } else { probes[it.pat].count(&it.prefix[..it.k]).unwrap_or_else(|e| storage_failure(e)) };
            }
            let mut n = 0u64;
            self.leap_iters(slice, probes, false, |_, _| { n = checked_count(n, 1); });
            return n;
        }
        let mut total = 0;
        self.leap_iters(its.as_mut_slice(), probes, false, |value, probes| {
            row[v] = value;
            total = checked_count(total, self.lf_count_depth(plans, counts, order, depth + 1, row, probes));
        });
        row[v] = UNBOUND;
        total
    }

    /// Intersect the sorted value lists of every pattern in `plans` that contains `v`, seeking through stateful `probes`.
    fn leap_with_probes<'b>(&self, plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId], probes: &mut [Box<dyn Probe + 'b>], allow_scan: bool, emit: impl FnMut(TermId, &mut [Box<dyn Probe + 'b>])) {
        let mut its = build_leap_iters(plans, v, row, None);
        self.leap_iters(its.as_mut_slice(), probes, allow_scan, emit);
    }

    /// Leapfrog intersection over `its` using stateful `probes`, ordering multiple iterators by prefix cardinality
    /// (constant-prefix counts reused with zero probes; smallest fanout first, `k == 2` last on ties).
    fn leap_iters<'b>(&self, its: &mut [LeapIter], probes: &mut [Box<dyn Probe + 'b>], allow_scan: bool, emit: impl FnMut(TermId, &mut [Box<dyn Probe + 'b>])) {
        if its.is_empty() { return }
        if its.len() >= 2 && !fill_and_sort_iters(its, probes) { return }
        self.leap_sorted_iters(its, probes, allow_scan, emit);
    }

    /// Intersect `its` (already sorted by `(card, k == 2)` when `its.len() >= 2`). Tiny leading iterators
    /// (`card <= LF_SMALL_LIST_MAX`) are materialized into a stack buffer and probed against `its[1..]` via
    /// single-bound `seek` checks so large trailing indexes are skipped on misses.
    fn leap_sorted_iters<'b>(&self, its: &mut [LeapIter], probes: &mut [Box<dyn Probe + 'b>], allow_scan: bool, mut emit: impl FnMut(TermId, &mut [Box<dyn Probe + 'b>])) {
        let Some((first, rest)) = its.split_first() else { return };
        if first.card > 0 && first.card <= LF_SMALL_LIST_MAX as u64 {
            let mut buf = [TermId(0); LF_SMALL_LIST_MAX];
            let n = self.collect_small_list(first, &mut *probes[first.pat], &mut buf);
            let mut next_min = TermId(0);
            for &x in &buf[..n] {
                match lf_match_rest(rest, x, &mut next_min, probes) {
                    Some(true) => emit(x, probes),
                    Some(false) => {}
                    None => return,
                }
            }
            return;
        }
        if allow_scan && rest.is_empty() {
            self.for_each_distinct(first, probes, emit);
            return;
        }
        let mut x = TermId(1);
        'outer: loop {
            let (mut agreed, mut i) = (0, 0);
            while agreed < its.len() {
                let it = &its[i];
                let Some(y) = probes[it.pat].seek(&it.prefix[..it.k], x).unwrap_or_else(|e| storage_failure(e)) else { break 'outer };
                if y == x { agreed += 1; i = (i + 1) % its.len(); }
                else { x = y; agreed = 1; i = usize::from(i == 0); }
            }
            emit(x, probes);
            if x.0 == u64::MAX { break }
            x = TermId(x.0 + 1);
        }
    }

    fn lf_depth<'b>(&self, plans: &[(Perm, [Slot; 3])], counts: &[u64], order: &[usize], d: usize, row: &mut Vec<TermId>, probes: &mut [Box<dyn Probe + 'b>], out: &mut Vec<TermId>) {
        if d == order.len() { out.extend_from_slice(row); return }
        let v = order[d];
        let mut its = build_leap_iters(plans, v, row, Some(counts));
        if d + 1 == order.len() {
            self.leap_iters(its.as_mut_slice(), probes, true, |x, _| {
                let start = out.len();
                out.extend_from_slice(row);
                out[start + v] = x;
            });
            return;
        }
        self.leap_iters(its.as_mut_slice(), probes, true, |x, probes| {
            row[v] = x;
            self.lf_depth(plans, counts, order, d + 1, row, probes, out);
        });
        row[v] = UNBOUND;
    }
}

struct StarPlan {
    lists: Vec<(Perm, [Slot; 3])>,
    list_prefixes: Vec<(Perm, [TermId; 3])>,
    probes: Vec<(Perm, [TermId; 3], usize)>,
    lead_is_probe: bool,
}

#[derive(Clone, Copy)]
struct LeapIter {
    pat: usize,
    perm: Perm,
    prefix: [TermId; 3],
    k: usize,
    /// Exact prefix count when non-zero (pre-filled from `const_counts` for constant-only prefixes, or via `probe.count`).
    card: u64,
}

const INLINE_LEAP_ITERS: usize = 8;

enum LeapIters {
    Inline { buf: [LeapIter; INLINE_LEAP_ITERS], len: usize },
    Heap(Vec<LeapIter>),
}

impl LeapIters {
    fn as_mut_slice(&mut self) -> &mut [LeapIter] {
        match self {
            Self::Inline { buf, len } => &mut buf[..*len],
            Self::Heap(v) => v.as_mut_slice(),
        }
    }
}

fn fill_and_sort_iters<'b>(its: &mut [LeapIter], probes: &mut [Box<dyn Probe + 'b>]) -> bool {
    for it in its.iter_mut() {
        if it.card == 0 {
            let c = probes[it.pat].count(&it.prefix[..it.k]).unwrap_or_else(|e| storage_failure(e));
            if c == 0 { return false }
            it.card = c;
        }
    }
    its.sort_unstable_by_key(|it| (it.card, it.k == 2));
    true
}

/// Check ascending candidate `x` against `rest` via single-bound `seek` probes (one `bound_from` on disk indexes,
/// vs two for `count`), advancing `next_min` on misses to skip ahead. Returns `None` once any iterator ends.
#[inline]
fn lf_match_rest<'b>(
    rest: &[LeapIter],
    x: TermId,
    next_min: &mut TermId,
    probes: &mut [Box<dyn Probe + 'b>],
) -> Option<bool> {
    if x < *next_min { return Some(false) }
    for it in rest {
        match probes[it.pat].seek(&it.prefix[..it.k], x).unwrap_or_else(|e| storage_failure(e)) {
            Some(y) if y == x => {}
            Some(y) => { *next_min = y; return Some(false) }
            None => return None,
        }
    }
    Some(true)
}

fn build_leap_iters(plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId], const_counts: Option<&[u64]>) -> LeapIters {
    let mut buf = [LeapIter { pat: 0, perm: Perm::Spo, prefix: [UNBOUND; 3], k: 0, card: 0 }; INLINE_LEAP_ITERS];
    let mut len = 0usize;
    let mut heap: Option<Vec<LeapIter>> = None;
    for (pat, &(perm, ref key)) in plans.iter().enumerate() {
        let Some(k) = key.iter().position(|s| matches!(s, Slot::Var(x) if *x == v)) else { continue };
        let mut prefix = [UNBOUND; 3];
        let mut all_const = true;
        for (j, s) in key[..k].iter().enumerate() {
            prefix[j] = match s {
                Slot::Const(c) => c.unwrap(),
                Slot::Var(x) => { all_const = false; row[*x] }
            };
        }
        let card = if all_const { const_counts.map_or(0, |cs| cs[pat]) } else { 0 };
        let it = LeapIter { pat, perm, prefix, k, card };
        if let Some(vec) = &mut heap {
            vec.push(it);
        } else if len < INLINE_LEAP_ITERS {
            buf[len] = it;
            len += 1;
        } else {
            let mut vec = Vec::with_capacity(plans.len());
            vec.extend_from_slice(&buf[..len]);
            vec.push(it);
            heap = Some(vec);
        }
    }
    match heap {
        Some(v) => LeapIters::Heap(v),
        None => LeapIters::Inline { buf, len },
    }
}

/// Permutation whose leading key components are exactly the fixed positions; returns (perm, key prefix, length).
pub(super) fn choose_perm(fixed: &[Option<TermId>; 3]) -> (Perm, [TermId; 3], usize) {
    let perm = match [fixed[0].is_some(), fixed[1].is_some(), fixed[2].is_some()] {
        [true, true, _] => Perm::Spo,
        [true, false, true] => Perm::Sop,
        [true, false, false] => Perm::Spo,
        [false, true, true] => Perm::Pos,
        [false, true, false] => Perm::Pso,
        [false, false, true] => Perm::Osp,
        [false, false, false] => Perm::Spo,
    };
    let mut prefix = [UNBOUND; 3];
    let mut n = 0;
    for &p in &perm.order() {
        match fixed[p] { Some(id) => { prefix[n] = id; n += 1 } None => break }
    }
    (perm, prefix, n)
}

fn checked_count(a:u64,b:u64)->u64 {
    a.checked_add(b).unwrap_or_else(|| storage_failure(std::io::Error::new(std::io::ErrorKind::InvalidData,"aggregate count overflow")))
}

fn checked_count_product(a: u64, b: u64) -> u64 {
    a.checked_mul(b).unwrap_or_else(|| {
        storage_failure(std::io::Error::new(std::io::ErrorKind::InvalidData, "aggregate count overflow"))
    })
}

/// Leapfrog plan shared by `leapfrog` and `count_leapfrog`: the global variable order (the optimizer's `given` order
/// when it is a permutation of the BGP's variables, otherwise greedy: connected first, then smallest constant-prefix
/// count) and, per pattern, the permutation keyed (constants, then variables in that order) with its reordered slots.
fn lf_plan(pats: &[[Slot; 3]], counts: &[u64], given: Option<Vec<usize>>) -> (Vec<usize>, Vec<(Perm, [Slot; 3])>) {
    let all: HashSet<usize> = pats.iter().flat_map(vars_of).collect();
    let mut order: Vec<usize> = given.filter(|o| o.len() == all.len() && o.iter().copied().collect::<HashSet<_>>().len() == all.len() && o.iter().all(|v| all.contains(v))).unwrap_or_default();
    while order.len() < all.len() {
        let cand = all.iter().filter(|v| !order.contains(v)).min_by_key(|&&v| {
            let connected = order.is_empty() || pats.iter().any(|p| { let vs = vars_of(p); vs.contains(&v) && vs.iter().any(|x| order.contains(x)) });
            let best = pats.iter().zip(counts).filter(|(p, _)| vars_of(p).contains(&v)).map(|(_, c)| *c).min().unwrap_or(u64::MAX);
            (!connected, best, v)
        }).copied().unwrap();
        order.push(cand);
    }
    let rank: HashMap<usize, usize> = order.iter().enumerate().map(|(i, &v)| (v, i)).collect();
    let plans = pats.iter().map(|p| {
        let mut pos = [0usize, 1, 2];
        pos.sort_by_key(|&i| match p[i] { Slot::Const(_) => (0, 0), Slot::Var(v) => (1, rank[&v]) });
        let perm = *Perm::ALL.iter().find(|q| q.order() == pos).unwrap();
        (perm, [p[pos[0]], p[pos[1]], p[pos[2]]])
    }).collect();
    (order, plans)
}

#[cfg(test)]
mod extension_bench {
    use super::*;
    use std::time::Instant;

    /// The previous `extend_seq` row loop for the `matching_rows` layout, kept here only as the microbenchmark baseline.
    fn old_rows(out: &mut Vec<TermId>, row: &[TermId], pat: &[Slot; 3], order: &[usize; 3], n: usize, rows: &[[TermId; 3]]) {
        'mrows: for t in rows {
            let start = out.len();
            out.extend_from_slice(row);
            for (k, &pos) in order.iter().enumerate().skip(n) {
                if let Slot::Var(v) = pat[pos] {
                    let val = t[k];
                    let cell = &mut out[start + v];
                    if *cell == UNBOUND { *cell = val } else if *cell != val { out.truncate(start); continue 'mrows }
                }
            }
        }
    }
    fn new_rows(out: &mut Vec<TermId>, row: &[TermId], pat: &[Slot; 3], order: &[usize; 3], n: usize, rows: &[[TermId; 3]]) {
        for t in rows { push_extension(out, row, pat, order, n, |k| t[k]); }
    }
    fn input() -> (Vec<[TermId; 3]>, Vec<Vec<TermId>>) {
        // Index rows sorted on the first column; every 7th row shares its object with the pre-bound variable so the
        // conflict (truncate) path runs too.
        let rows: Vec<[TermId; 3]> = (0..5000u64).map(|i| [TermId(1 + i / 5), TermId(10 + i % 13), TermId(100 + i % 7)]).collect();
        let outer: Vec<Vec<TermId>> = (0..200u64).map(|j| vec![TermId(1 + j), UNBOUND, if j % 2 == 0 { TermId(100 + j % 7) } else { UNBOUND }]).collect();
        (rows, outer)
    }

    /// `cargo test --release -p triplelight-exec extension_bench -- --ignored --nocapture`
    #[test]
    #[ignore]
    fn push_extension_is_not_slower_than_the_inlined_loop() {
        let (rows, outer) = input();
        let pat = [Slot::Var(0), Slot::Var(1), Slot::Var(2)];
        let order = [0, 1, 2];
        let n = 1;
        // Same output first.
        let (mut a, mut b) = (Vec::new(), Vec::new());
        for row in &outer { old_rows(&mut a, row, &pat, &order, n, &rows); new_rows(&mut b, row, &pat, &order, n, &rows); }
        assert_eq!(a, b, "the helper must produce identical rows");
        let per_round = (outer.len() * rows.len()) as f64;
        let (mut old_ns, mut new_ns) = (Vec::new(), Vec::new());
        for round in 0..9 {
            // Alternate which variant goes first so order effects cancel.
            for variant in if round % 2 == 0 { [0, 1] } else { [1, 0] } {
                let mut out = Vec::with_capacity(a.len());
                let t = Instant::now();
                for row in &outer {
                    if variant == 0 { old_rows(&mut out, row, &pat, &order, n, &rows) } else { new_rows(&mut out, row, &pat, &order, n, &rows) }
                }
                let ns = t.elapsed().as_nanos() as f64 / per_round;
                std::hint::black_box(&out);
                if variant == 0 { old_ns.push(ns) } else { new_ns.push(ns) }
            }
        }
        old_ns.sort_by(f64::total_cmp);
        new_ns.sort_by(f64::total_cmp);
        let (o, nw) = (old_ns[old_ns.len() / 2], new_ns[new_ns.len() / 2]);
        eprintln!("extend loop, ns per index row (median of 9, interleaved): old {o:.2}, new {nw:.2}, ratio {:.3}", nw / o);
        assert!(nw <= o * 1.05, "new is more than 5% slower");
    }
}

#[cfg(test)]
pub(crate) mod sorted_probe_tests {
    use super::*;
    use crate::storage::{Dictionary, StorageError};
    use triplelight_rdf::{Term, TermRef};

    /// Triples in every key order, scanned from sorted arrays: just enough of a store for `extend` (and for the
    /// path tests in `path.rs`).
    pub(crate) struct Triples { by_perm: Vec<(Perm, Vec<[TermId; 3]>)> }
    impl Triples {
        pub(crate) fn new(t: &[[u64; 3]]) -> Self {
            let by_perm = Perm::ALL.into_iter().map(|perm| {
                let o = perm.order();
                let mut rows: Vec<[TermId; 3]> = t.iter().map(|x| o.map(|i| TermId(x[i]))).collect();
                rows.sort();
                rows.dedup();
                (perm, rows)
            }).collect();
            Self { by_perm }
        }
        fn matching(&self, perm: Perm, prefix: &[TermId]) -> Vec<[TermId; 3]> {
            let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            rows[lo..hi].to_vec()
        }
    }
    impl Dictionary for Triples {
        fn lookup(&self, _: &Term) -> Result<Option<TermId>, StorageError> { Ok(None) }
        fn resolve(&self, _: TermId) -> Result<Term, StorageError> { Err(StorageError::other("encoded-only fixture")) }
        fn with_term(&self, _: TermId, _: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { Err(StorageError::other("encoded-only fixture")) }
    }
    impl Snapshot for Triples {
        fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
            let mut b = TripleBatch::default();
            for r in self.matching(perm, prefix) {
                for (i, id) in r.into_iter().enumerate() { b.cols[i].push(id) }
            }
            Box::new(std::iter::once(Ok(b)))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { Ok(self.matching(perm, prefix).len() as u64) }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            Ok(self.matching(perm, prefix).into_iter().map(|r| r[prefix.len()]).find(|id| *id >= target))
        }
    }

    #[test]
    fn sorted_probe_output_is_identical_and_in_input_order() {
        let mut rng = 0x2545_f491_4f6c_dd1du64;
        let mut next = |m: u64| {
            rng ^= rng << 13;
            rng ^= rng >> 7;
            rng ^= rng << 17;
            rng % m
        };
        // Subjects 1..=300 with predicates 1000..=1002; objects 1..=400, so many objects are subjects too.
        let mut t = Vec::new();
        for s in 1..=300u64 {
            for _ in 0..1 + next(4) { t.push([s, 1000 + next(3), 1 + next(400)]) }
        }
        let snap = Triples::new(&t);
        let w = 3;
        let n = SORTED_PROBE_MIN_ROWS + 3000;
        // ?0 bound (duplicates; some keys without matches), ?1 unbound, ?2 sometimes bound (a repeated-variable
        // check against the index value), sometimes UNBOUND.
        let mut rows = Vec::with_capacity(n * w);
        for _ in 0..n {
            rows.push(TermId(1 + next(350)));
            rows.push(UNBOUND);
            rows.push(if next(3) == 0 { TermId(1 + next(400)) } else { UNBOUND });
        }
        rows[2] = UNBOUND; // the first row decides the key: only ?0 bound
        rows[w] = rows[0]; // a duplicate key next to it
        let on = Bgp { snap: &snap, w, ranges: None, sorted_probe: true, interrupt: None, budget: None };
        let off = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let patterns = [
            [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)], // key as subject
            [Slot::Var(1), Slot::Const(Some(TermId(1001))), Slot::Var(0)], // key as object
            [Slot::Var(0), Slot::Var(1), Slot::Var(2)],                    // ?2 bound in some rows only
            [Slot::Var(0), Slot::Const(Some(TermId(1002))), Slot::Var(0)], // repeated key variable
        ];
        for pat in &patterns {
            let sorted = on.extend_sorted(pat, &rows).expect("unsorted input with a single bound key");
            assert_eq!(sorted, off.extend_seq(pat, &rows), "{pat:?}");
            assert_eq!(on.extend(pat, &rows), off.extend(pat, &rows), "{pat:?}");
        }
        // Not taken: an UNBOUND key in some row, two bound key variables, input already in key order, or off.
        let mut holes = rows.clone();
        holes[w * 5] = UNBOUND;
        assert!(on.extend_sorted(&patterns[0], &holes).is_none());
        assert_eq!(on.extend(&patterns[0], &holes), off.extend(&patterns[0], &holes));
        let mut both = rows.clone();
        both[2] = TermId(7); // first row binds ?2 too
        assert!(on.extend_sorted(&patterns[2], &both).is_none());
        let mut in_order: Vec<TermId> = Vec::with_capacity(rows.len());
        let mut keyed: Vec<&[TermId]> = rows.chunks_exact(w).collect();
        keyed.sort_by_key(|r| r[0]);
        for r in keyed { in_order.extend_from_slice(r) }
        assert!(on.extend_sorted(&patterns[0], &in_order).is_none());
        assert!(off.extend_sorted(&patterns[0], &rows).is_none());
        // Below the threshold.
        assert!(on.extend_sorted(&patterns[0], &rows[..w * (SORTED_PROBE_MIN_ROWS - 1)]).is_none());
    }

    /// The merge join over key-sorted rows equals the probe join row for row: duplicate keys, keys without matches,
    /// keys past the last index key, morsel boundaries inside a key's run, the key as subject or as object.
    #[test]
    fn merge_join_matches_probes_in_order() {
        let mut t = Vec::new();
        for s in 1..=400u64 {
            for j in 0..(s % 5) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 500]) }
            if s % 3 == 0 { t.push([1 + (s * 11) % 450, 1001, s]) }
        }
        let snap = Triples::new(&t);
        let w = 3;
        let mut keys: Vec<u64> = (0..MERGE_MORSEL as u64 * 2 + 777).map(|i| 1 + (i * 2654435761) % 470).collect();
        keys.sort_unstable();
        let rows: Vec<TermId> = keys.iter().flat_map(|&k| [TermId(k), UNBOUND, TermId(9)]).collect();
        let b = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        for pat in [
            [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(1001))), Slot::Var(0)],
        ] {
            let merged = b.extend_merge(&pat, &rows).expect("sorted keys, dense enough");
            assert_eq!(merged, b.extend_seq(&pat, &rows), "{pat:?}");
        }
        // Not taken: unsorted keys, or the free variable already bound.
        let mut unsorted = rows.clone();
        unsorted.swap(0, w * 100);
        assert!(b.extend_merge(&[Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)], &unsorted).is_none());
        assert!(b.extend_merge(&[Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(2)], &rows).is_none());
    }

    #[test]
    fn hash_join_matches_probes_in_order() {
        let mut t = Vec::new();
        for s in 1..=3000u64 {
            for j in 0..(s % 5) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 500]) }
        }
        let snap = Triples::new(&t);
        let w = 2;
        let pat = [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)];
        // Whole-range hash join: total <= 2 * n_rows.
        let many: Vec<TermId> = (0..4000u64).flat_map(|i| [TermId(1 + (i * 2654435761) % 3200), UNBOUND]).collect();
        let b = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        assert_eq!(b.extend_hash(&pat, &many).expect("whole-range hash"), b.extend_seq(&pat, &many));
        // Semi-join hash path: total > 2 * n_rows, ranges is Some.
        let fewer: Vec<TermId> = (0..1200u64).flat_map(|i| [TermId(1 + (i * 2654435761) % 3200), UNBOUND]).collect();
        let empty_ranges = Ranges::new();
        let b_semi = Bgp { snap: &snap, w, ranges: Some(&empty_ranges), sorted_probe: false, interrupt: None, budget: None };
        assert_eq!(b_semi.extend_hash(&pat, &fewer).expect("semi-join hash"), b_semi.extend_seq(&pat, &fewer));
    }

    /// Stateful cursor probe over `Triples` that remembers its last row index and counts probe calls,
    /// mirroring `DiskIndex::Cursor` to verify stateful-cursor leapfrog correctness.
    struct CountingSnap {
        inner: Triples,
        probe_seeks: std::sync::atomic::AtomicUsize,
        stateless_seeks: std::sync::atomic::AtomicUsize,
    }
    impl CountingSnap {
        fn new(t: &[[u64; 3]]) -> Self {
            Self {
                inner: Triples::new(t),
                probe_seeks: std::sync::atomic::AtomicUsize::new(0),
                stateless_seeks: std::sync::atomic::AtomicUsize::new(0),
            }
        }
    }
    struct CursorProbe<'a> {
        rows: &'a [[TermId; 3]],
        pos: usize,
        seeks: &'a std::sync::atomic::AtomicUsize,
    }
    impl Probe for CursorProbe<'_> {
        fn count(&mut self, prefix: &[TermId]) -> Result<u64, StorageError> {
            let k = prefix.len();
            let lo = self.rows.partition_point(|r| &r[..k] < prefix);
            let hi = self.rows.partition_point(|r| &r[..k] <= prefix);
            Ok((hi - lo) as u64)
        }
        fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            self.seeks.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            let k = prefix.len();
            let mut key = [TermId(0); 3];
            key[..k].copy_from_slice(prefix);
            key[k] = target;
            // Search forward from `self.pos` when the cursor is at or before `key`.
            let start = if self.pos < self.rows.len() && self.rows[self.pos][..=k] <= key[..=k] {
                self.pos
            } else {
                0
            };
            let idx = start + self.rows[start..].partition_point(|r| r[..=k] < key[..=k]);
            self.pos = idx;
            Ok(self.rows.get(idx).filter(|r| &r[..k] == prefix).map(|r| r[k]))
        }
    }
    impl Dictionary for CountingSnap {
        fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.inner.lookup(t) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.inner.resolve(id) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_term(id, f) }
    }
    impl Snapshot for CountingSnap {
        fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
            self.inner.scan(perm, prefix)
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.inner.count(perm, prefix) }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            self.stateless_seeks.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            self.inner.seek(perm, prefix, target)
        }
        fn probe(&self, perm: Perm) -> Box<dyn Probe + '_> {
            let rows = &self.inner.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
            Box::new(CursorProbe { rows, pos: 0, seeks: &self.probe_seeks })
        }
    }

    fn sorted_rows(flat: &[TermId], w: usize) -> Vec<Vec<TermId>> {
        let mut out: Vec<Vec<TermId>> = flat.chunks_exact(w).map(|r| r.to_vec()).collect();
        out.sort();
        out
    }

    #[test]
    fn stateful_leapfrog_matches_greedy_on_triangles_multiway_and_empty() {
        let mut t = Vec::new();
        // Directed graph with triangles across >= 80 vertices (exercises parallel level-0 path).
        let edge = 1000u64;
        for u in 1..=90u64 {
            t.push([u, edge, u + 1]);
            if u + 2 <= 91 { t.push([u, edge, u + 2]); }
            if u % 3 == 0 && u + 3 <= 91 { t.push([u, edge, u + 3]); }
            // Extra unary/type-check predicates for multi-way intersection (>2 and >8 iterators).
            t.push([u, 2000, 9999]); // all 90
            if u % 2 == 0 { t.push([u, 2001, 9999]); }
            if u % 3 == 0 { t.push([u, 2002, 9999]); }
            if u % 5 == 0 { t.push([u, 2003, 9999]); }
            for p in 2004..=2010 {
                if u <= 60 { t.push([u, p, 9999]); }
            }
        }
        let snap = CountingSnap::new(&t);
        let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};

        // 1. Triangles (?0 edge ?1), (?1 edge ?2), (?0 edge ?2).
        let tri = [
            [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
            [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
        ];
        let bgp3 = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let lf = bgp3.leapfrog(&tri, &[UNBOUND; 3], None);
        let greedy = bgp3.eval_greedy(&tri, &[], vec![UNBOUND; 3], &mut noop, None);
        assert_eq!(sorted_rows(&lf, 3), sorted_rows(&greedy, 3));
        assert!(!lf.is_empty());
        assert_eq!(bgp3.count_leapfrog(&tri, None), (lf.len() / 3) as u64);
        assert!(snap.probe_seeks.load(std::sync::atomic::Ordering::Relaxed) > 0, "must use stateful Probe::seek");
        assert_eq!(snap.stateless_seeks.load(std::sync::atomic::Ordering::Relaxed), 0, "must not fall back to stateless Snapshot::seek");

        // 2. Multi-way intersection (>2 iterators and >8 iterators to test inline + heap spill + cardinality ordering).
        let multi: Vec<[Slot; 3]> = (2000..=2010)
            .map(|p| [Slot::Var(0), Slot::Const(Some(TermId(p))), Slot::Const(Some(TermId(9999)))])
            .chain([
                [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(1)],
                [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
                [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Var(2)],
            ])
            .collect();
        let lf_m = bgp3.leapfrog(&multi, &[UNBOUND; 3], Some(vec![0, 1, 2]));
        let greedy_m = bgp3.eval_greedy(&multi, &[], vec![UNBOUND; 3], &mut noop, None);
        assert_eq!(sorted_rows(&lf_m, 3), sorted_rows(&greedy_m, 3));
        assert!(!lf_m.is_empty());
        assert_eq!(bgp3.count_leapfrog(&multi, Some(vec![0, 1, 2])), (lf_m.len() / 3) as u64);

        // 3. Empty results (disjoint intersection at level 0, empty at deeper level, and absent constant prefix).
        let empty_l0 = [
            [Slot::Var(0), Slot::Const(Some(TermId(2001))), Slot::Const(Some(TermId(9999)))],
            [Slot::Var(0), Slot::Const(Some(TermId(edge))), Slot::Const(Some(TermId(91)))], // only 88, 89, 90 -> 88, 90 even
            [Slot::Var(0), Slot::Const(Some(TermId(2004))), Slot::Const(Some(TermId(9999)))], // <= 60 -> disjoint with {88, 90}
        ];
        let bgp1 = Bgp { snap: &snap, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        assert!(bgp1.leapfrog(&empty_l0, &[UNBOUND], None).is_empty());
        assert_eq!(bgp1.count_leapfrog(&empty_l0, None), 0);

        let absent = [
            [Slot::Var(0), Slot::Const(Some(TermId(99999))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(edge))), Slot::Var(0)],
        ];
        let bgp2 = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        assert!(bgp2.leapfrog(&absent, &[UNBOUND; 2], None).is_empty());
        assert_eq!(bgp2.count_leapfrog(&absent, None), 0);
    }

    #[test]
    fn leapfrog_parallel_level0_small_list_and_multiway_match_greedy() {
        // LUBM Q9-shaped triangle (> LF_PAR_MIN students): exercises level-0 scan, coarse parallel chunks,
        // constant-prefix count reuse, and small-list probing at depth 1 (card 1) and final depth 2 (card 2).
        let (n_students, n_faculty, n_courses) = (LF_PAR_MIN as u64 + 1000, 200u64, 400u64);
        let mut t = Vec::new();
        for f in 1..=n_faculty {
            let fid = 100_000 + f;
            t.extend([[fid, 10, 101], [fid, 12, 200_000 + f * 2 - 1], [fid, 12, 200_000 + f * 2]]);
        }
        for c in 1..=n_courses { t.push([200_000 + c, 10, 102]) }
        for s in 1..=n_students {
            let (sid, f) = (1000 + s, 1 + (s % n_faculty));
            let (c1, c2) = (200_000 + f * 2 - 1, 200_000 + f * 2);
            if s % 17 != 0 { t.push([sid, 10, 100]) }
            t.push([sid, 11, 100_000 + f]);
            let (a, b) = match s % 3 {
                0 => (c1, c2),
                1 => (c1, 200_001 + (f * 2 + 5) % n_courses),
                _ => (200_001 + (f * 2 + 3) % n_courses, 200_001 + (f * 2 + 7) % n_courses),
            };
            t.extend([[sid, 13, a], [sid, 13, b]]);
        }
        let snap = CountingSnap::new(&t);
        let q9 = [
            [Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(100)))],
            [Slot::Var(1), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(101)))],
            [Slot::Var(2), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(102)))],
            [Slot::Var(0), Slot::Const(Some(TermId(11))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(12))), Slot::Var(2)],
            [Slot::Var(0), Slot::Const(Some(TermId(13))), Slot::Var(2)],
        ];
        let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
        let lf = bgp.leapfrog(&q9, &[UNBOUND; 3], Some(vec![0, 1, 2]));
        assert_eq!(sorted_rows(&lf, 3), sorted_rows(&bgp.eval_greedy(&q9, &[], vec![UNBOUND; 3], &mut noop, None), 3));
        assert!(!lf.is_empty());
        assert_eq!(bgp.count_leapfrog(&q9, Some(vec![0, 1, 2])), (lf.len() / 3) as u64);
        assert_eq!(snap.stateless_seeks.load(std::sync::atomic::Ordering::Relaxed), 0);

        // Non-small multi-way intersection (> LF_SMALL_LIST_MAX) + single-iterator leaf scan.
        let mut t2 = Vec::new();
        for x in 1..=200u64 {
            t2.push([x, 1, 999]);
            if x % 2 == 0 { t2.push([x, 2, 999]) }
            if x % 3 == 0 { t2.push([x, 3, 999]) }
            if x % 6 == 0 { for j in 0..12u64 { t2.push([x, 4, 1000 + x * 20 + j]) } }
        }
        let snap2 = CountingSnap::new(&t2);
        let pats2 = [
            [Slot::Var(0), Slot::Const(Some(TermId(1))), Slot::Const(Some(TermId(999)))],
            [Slot::Var(0), Slot::Const(Some(TermId(2))), Slot::Const(Some(TermId(999)))],
            [Slot::Var(0), Slot::Const(Some(TermId(3))), Slot::Const(Some(TermId(999)))],
            [Slot::Var(0), Slot::Const(Some(TermId(4))), Slot::Var(1)],
        ];
        let bgp2 = Bgp { snap: &snap2, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let lf2 = bgp2.leapfrog(&pats2, &[UNBOUND; 2], Some(vec![0, 1]));
        assert_eq!(sorted_rows(&lf2, 2), sorted_rows(&bgp2.eval_greedy(&pats2, &[], vec![UNBOUND; 2], &mut noop, None), 2));
        assert_eq!(bgp2.count_leapfrog(&pats2, Some(vec![0, 1])), ((200 / 6) * 12) as u64);

        // Disjoint large level-0 ranges (`lf_match_rest -> None`) and tiny-vs-large single-variable intersection.
        let mut t3 = Vec::new();
        for x in 1..=(LF_PAR_MIN as u64 + 100) { t3.extend([[x, 1, 999], [x + 1_000_000, 2, 999]]) }
        let snap3 = CountingSnap::new(&t3);
        let p2 = [[Slot::Var(0), Slot::Const(Some(TermId(1))), Slot::Const(Some(TermId(999)))], [Slot::Var(0), Slot::Const(Some(TermId(2))), Slot::Const(Some(TermId(999)))]];
        let bgp3 = Bgp { snap: &snap3, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        assert!(bgp3.leapfrog(&p2, &[UNBOUND], None).is_empty() && bgp3.count_leapfrog(&p2, None) == 0);
        let mut t4: Vec<[u64; 3]> = (1..=500u64).map(|x| [x, 1, 999]).collect();
        t4.extend([10u64, 50, 250, 499, 777].into_iter().map(|x| [x, 2, 999]));
        let snap4 = CountingSnap::new(&t4);
        let bgp4 = Bgp { snap: &snap4, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        assert_eq!(sorted_rows(&bgp4.leapfrog(&p2, &[UNBOUND], None), 1), [10, 50, 250, 499].into_iter().map(|x| vec![TermId(x)]).collect::<Vec<_>>());
        assert_eq!(bgp4.count_leapfrog(&p2, None), 4);
    }

    #[test]
    fn leapfrog_uses_matching_rows_and_tail_for_scan_and_small_lists() {
        struct ZeroCopySnap { inner: Triples, use_tail: bool, tails: Vec<(Perm, Vec<[TermId; 2]>)> }
        impl ZeroCopySnap {
            fn rows(&self, perm: Perm, prefix: &[TermId]) -> Option<(usize, usize, &[[TermId; 3]])> {
                let rows = &self.inner.by_perm.iter().find(|(p, _)| *p == perm)?.1;
                let k = prefix.len();
                Some((rows.partition_point(|r| &r[..k] < prefix), rows.partition_point(|r| &r[..k] <= prefix), rows))
            }
        }
        impl Dictionary for ZeroCopySnap {
            fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.inner.lookup(t) }
            fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.inner.resolve(id) }
            fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.inner.with_term(id, f) }
        }
        impl Snapshot for ZeroCopySnap {
            fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> { self.inner.scan(perm, prefix) }
            fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.inner.count(perm, prefix) }
            fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> { self.inner.seek(perm, prefix, target) }
            fn matching_rows(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 3]]> {
                if self.use_tail { return None }
                let (lo, hi, rows) = self.rows(perm, prefix)?;
                Some(&rows[lo..hi])
            }
            fn matching_tail(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> {
                if !self.use_tail || prefix.is_empty() { return None }
                let (lo, hi, _) = self.rows(perm, prefix)?;
                Some(&self.tails.iter().find(|(p, _)| *p == perm)?.1[lo..hi])
            }
        }
        let mut t = Vec::new();
        for x in 1..=30u64 {
            t.extend([[x, 10, 900], [x, 11, x + 100]]);
            if x % 2 == 0 { t.extend([[x, 11, x + 200], [x + 100, 12, 901]]) }
            if x % 3 == 0 { for j in 0..10u64 { t.push([x, 13, 1000 + x * 10 + j]) } }
        }
        let inner = Triples::new(&t);
        let tails: Vec<_> = inner.by_perm.iter().map(|(p, rs)| (*p, rs.iter().map(|r| [r[1], r[2]]).collect())).collect();
        let pats = [
            [Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(900)))],
            [Slot::Var(0), Slot::Const(Some(TermId(11))), Slot::Var(1)],
            [Slot::Var(1), Slot::Const(Some(TermId(12))), Slot::Const(Some(TermId(901)))],
        ];
        let leaf = [[Slot::Var(0), Slot::Const(Some(TermId(10))), Slot::Const(Some(TermId(900)))], [Slot::Var(0), Slot::Const(Some(TermId(13))), Slot::Var(1)]];
        let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
        for use_tail in [false, true] {
            let snap = ZeroCopySnap { inner: Triples::new(&t), use_tail, tails: tails.clone() };
            let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, interrupt: None, budget: None };
            assert_eq!(sorted_rows(&bgp.leapfrog(&pats, &[UNBOUND; 2], Some(vec![0, 1])), 2), sorted_rows(&bgp.eval_greedy(&pats, &[], vec![UNBOUND; 2], &mut noop, None), 2));
            assert_eq!(sorted_rows(&bgp.leapfrog(&leaf, &[UNBOUND; 2], Some(vec![0, 1])), 2), sorted_rows(&bgp.eval_greedy(&leaf, &[], vec![UNBOUND; 2], &mut noop, None), 2));
        }
    }

    #[test]
    fn parallel_extend_paths_match_serial_output() {
        let mut t = Vec::new();
        for s in 1..=2000u64 {
            for j in 0..(s % 4) { t.push([s, 1000, 1 + (s * 7 + j * 13) % 400]) }
            if s % 3 == 0 { t.push([s, 1001, 42]) }
        }
        // Small predicate for `extend_range`.
        for s in 1..=15u64 {
            t.push([s, 1002, 500 + s]);
        }
        let snap = Triples::new(&t);
        let n_rows = PAR_EXTEND_MIN_ROWS + 512;

        // 1. Parallel `extend_member_set` vs serial `extend_seq`.
        let w = 2;
        let rows: Vec<TermId> = (0..n_rows as u64)
            .flat_map(|i| [TermId(1 + (i * 2654435761) % 2100), UNBOUND])
            .collect();
        let bgp = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let member_pat = [Slot::Var(0), Slot::Const(Some(TermId(1001))), Slot::Const(Some(TermId(42)))];
        assert_eq!(
            bgp.extend_member_set(&member_pat, &rows).expect("parallel member-set"),
            bgp.extend_seq(&member_pat, &rows)
        );

        // 2. Parallel `extend_hash` (whole-range) vs serial `extend_seq`.
        let hash_pat = [Slot::Var(0), Slot::Const(Some(TermId(1000))), Slot::Var(1)];
        assert_eq!(
            bgp.extend_hash(&hash_pat, &rows).expect("parallel hash"),
            bgp.extend_seq(&hash_pat, &rows)
        );

        // 3. Parallel `extend_range` vs serial `extend_seq`.
        let w3 = 3;
        let range_rows: Vec<TermId> = (0..n_rows as u64)
            .flat_map(|i| [TermId(1 + i), UNBOUND, UNBOUND])
            .collect();
        let mut ranges = Ranges::new();
        ranges.insert(
            (TermId(1002), 2),
            ObjRange { objects: vec![TermId(502), TermId(505), TermId(509)], rows: 3 },
        );
        let bgp_r = Bgp { snap: &snap, w: w3, ranges: Some(&ranges), sorted_probe: false, interrupt: None, budget: None };
        let range_pat = [Slot::Var(1), Slot::Const(Some(TermId(1002))), Slot::Var(2)];
        let got = bgp_r.extend_range(&range_pat, &range_rows).expect("parallel range");
        // Filter `extend_seq` to the pushed object set for exact comparison.
        let allowed: HashSet<TermId> = [TermId(502), TermId(505), TermId(509)].into_iter().collect();
        let expected: Vec<TermId> = bgp_r.extend_seq(&range_pat, &range_rows)
            .chunks_exact(w3)
            .filter(|r| allowed.contains(&r[2]))
            .flat_map(|r| r.iter().copied())
            .collect();
        assert_eq!(got, expected);
    }

    #[test]
    fn project_star_center_matches_standard_bgp_bag_multiplicity() {
        let mut t = Vec::new();
        // 120 centers (exercises parallel path >= 64) with varying leaf fanouts and some missing leaves.
        for c in 1..=120u64 {
            if c % 5 != 0 { t.push([c, 100, 900]); } // ?c rdf:type <T>
            for j in 0..(c % 4) { t.push([c, 101, 1000 + c * 10 + j]); } // 0..3 leaves
            for j in 0..(1 + c % 3) { t.push([c, 102, 2000 + c * 10 + j]); } // 1..3 leaves
            if c % 2 == 0 {
                t.push([3000 + c, 103, c]); // incoming edge (?s 103 ?c)
                if c % 4 == 0 { t.push([4000 + c, 103, c]); }
            }
        }
        let snap = Triples::new(&t);
        let pats = [
            [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
            [Slot::Var(0), Slot::Const(Some(TermId(101))), Slot::Var(1)],
            [Slot::Var(0), Slot::Const(Some(TermId(102))), Slot::Var(2)],
            [Slot::Var(3), Slot::Const(Some(TermId(103))), Slot::Var(0)],
        ];
        let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let mut noop = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
        let full = bgp.eval_greedy(&pats, &[], vec![UNBOUND; 4], &mut noop, None);
        let mut expected_bag: Vec<TermId> = full.as_chunks::<4>().0.iter().map(|r| r[0]).collect();
        expected_bag.sort();
        let mut expected_distinct = expected_bag.clone();
        expected_distinct.dedup();

        let got_bag = bgp.project_star_center(&pats, 0, false);
        let got_distinct = bgp.project_star_center(&pats, 0, true);
        assert_eq!(got_bag, expected_bag, "exact bag multiplicity must match standard BGP");
        assert_eq!(got_distinct, expected_distinct, "distinct projection must match deduplicated BGP");
        assert_eq!(bgp.count_star(&pats, 0), (got_bag.len() as u64, got_distinct.len() as u64));

        // All-list star (no leaf probes): every matching center has multiplicity 1.
        let list_only = [
            [Slot::Var(0), Slot::Const(Some(TermId(100))), Slot::Const(Some(TermId(900)))],
        ];
        let bgp1 = Bgp { snap: &snap, w: 1, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let got_list = bgp1.project_star_center(&list_only, 0, false);
        let expected_list: Vec<TermId> = (1..=120u64).filter(|c| c % 5 != 0).map(TermId).collect();
        assert_eq!(got_list, expected_list);
    }

    #[test]
    fn project_star_center_parallel_large_all_leaf_star_preserves_order_and_multiplicity() {
        let n_centers = (PAR_STAR_MIN_CANDIDATES + 2000) as u64;
        let mut t = Vec::with_capacity((n_centers * 5) as usize);
        let mut expected_bag = Vec::new();
        let mut expected_distinct = Vec::new();
        for c in 1..=n_centers {
            // Pattern 0 (smallest): 1..=2 leaves per center (lead_is_probe = true, lists.len() == 1).
            let m0 = 1 + (c % 2);
            for j in 0..m0 { t.push([c, 200, 100_000 + c * 4 + j]); }
            // Pattern 1: missing on c % 7 == 0, otherwise 1..=3 leaves.
            let m1 = if c % 7 == 0 { 0 } else { 1 + (c % 3) };
            for j in 0..m1 { t.push([c, 201, 200_000 + c * 4 + j]); }
            // Pattern 2: incoming edge (?s 202 ?c), 1..=2 leaves except c % 11 == 0.
            let m2 = if c % 11 == 0 { 0 } else { 1 + ((c / 3) % 2) };
            for j in 0..m2 { t.push([300_000 + c * 4 + j, 202, c]); }
            let mult = m0 * m1 * m2;
            if mult > 0 {
                expected_distinct.push(TermId(c));
                expected_bag.resize(expected_bag.len() + mult as usize, TermId(c));
            }
        }
        let snap = Triples::new(&t);
        let pats = [
            [Slot::Var(0), Slot::Const(Some(TermId(200))), Slot::Var(1)],
            [Slot::Var(0), Slot::Const(Some(TermId(201))), Slot::Var(2)],
            [Slot::Var(3), Slot::Const(Some(TermId(202))), Slot::Var(0)],
        ];
        let bgp = Bgp { snap: &snap, w: 4, ranges: None, sorted_probe: false, interrupt: None, budget: None };
        let got_bag = bgp.project_star_center(&pats, 0, false);
        let got_distinct = bgp.project_star_center(&pats, 0, true);
        assert_eq!(got_bag, expected_bag);
        assert_eq!(got_distinct, expected_distinct);
        assert_eq!(bgp.count_star(&pats, 0), (expected_bag.len() as u64, expected_distinct.len() as u64));
    }
}
