//! Basic-graph-pattern evaluation over flat row buffers (`w` IDs per row, no per-row allocation), parallelized
//! morsel-style: large inputs are split into chunks that rayon workers extend independently.
pub(super) mod scan;
mod anchor;
mod degree;
mod expansion;
mod flat;
mod paired;
mod product;
mod selection;
mod spokes;
mod triangle;
mod witness;
#[allow(dead_code)] mod table_plan; // automatic selection awaits calibrated residual costs
use self::expansion::Expansion;
use super::{storage_failure, UNBOUND};
use selection::Selection;
use super::plan_trace::Trace;
use super::pattern::{vars_of, Slot};
use super::pattern::range::{ObjRange, Ranges};
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::{Probe, Snapshot};
use rayon::prelude::*;
use std::collections::{HashMap, HashSet};
use triplelight_sparql::algebra::{GraphPattern, OrderExpression, TriplePattern};

/// Identify output-only leaves and variables observable after one BGP.
pub(super) struct ProjectedBgp {
    patterns: usize,
    outputs: Vec<String>,
    distinct_keys: Option<Vec<String>>,
}

impl ProjectedBgp {
    pub(super) fn from_select(mut pattern: &GraphPattern) -> Option<Self> {
        let mut outputs = Vec::new();
        let mut distinct = false;
        let (patterns, filter_vars) = loop {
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
                GraphPattern::Distinct { inner } => { distinct = true; inner }
                // SPARQL leaves the order of tied solutions unspecified. This rule may
                // change which tied rows survive a slice with ORDER BY.
                GraphPattern::Slice { inner, .. }
                    if matches!(super::pattern::range::slice_input(inner), GraphPattern::OrderBy { .. }) => {
                        // An outer DISTINCT cannot consume duplicates on the other side of a slice.
                        distinct = false;
                        inner
                    }
                GraphPattern::Filter { inner, expr } => {
                    let GraphPattern::Bgp { patterns } = inner.as_ref() else { return None };
                    if super::impure(expr) { return None }
                    break (patterns, super::expr_vars(expr));
                }
                GraphPattern::Bgp { patterns } if distinct => break (patterns, Vec::new()),
                // Other consumers, including aggregates and unordered slices, keep their order.
                _ => return None,
            };
        };
        if patterns.len() < 2 { return None }
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(super::triple_term::has_triple_term) { return None }
        let distinct_keys = distinct.then(|| outputs.iter().chain(&filter_vars).cloned().collect());
        outputs.retain(|v| !filter_vars.contains(v));
        (distinct || !outputs.is_empty()).then_some(Self {
            patterns: patterns.as_ptr() as usize, outputs, distinct_keys,
        })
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
/// A pair cursor tolerates occasional restarts between increasing key runs.
/// More than 16 restarts per 1,024-row morsel leaves locality to sort-then-probe.
const CURSOR_MIN_RUN: usize = 64;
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

/// Only a deterministic, duplicate-insensitive consumer supplies a witness proof.
type FilterRows<'a> = dyn FnMut(&mut Vec<TermId>, &HashSet<usize>) + 'a;

struct Consumer<'a> {
    filter: Option<&'a mut FilterRows<'a>>,
    distinct: Option<witness::Witnesses>,
}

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
/// Keep a disconnected interval behind connected work when costs are close.
const DISCONNECTED_COST: u64 = 1_000_000;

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
    fn join_step(&self, pat: &[Slot; 3], pi: usize, mut rows: Vec<TermId>, bound: &mut HashSet<usize>, post: &mut Consumer<'_>, selection: &mut Option<Selection<'_>>, trace: Option<&mut Trace>) -> Vec<TermId> {
        let t = trace.is_some().then(std::time::Instant::now);
        let input = rows.len();
        let union = post.distinct.as_mut().and_then(|d| d.union(self.snap, pat, bound, &rows, || self.check()));
        let fused = union.is_some();
        let (mut out, access) = if !fused && self.retain_members(pat, &mut rows) {
            (rows, "member-merge")
        } else {
            let result = if let Some(out) = union {
                (out, "witness-union")
            } else if selection.is_some() && let Some(out) = self.extend_selected(pat, &rows, bound, selection) {
                (out, "path-membership")
            } else {
                self.extend_via(pat, &rows)
            };
            self.check_budget(input.saturating_add(result.0.len()));
            result
        };
        let extended = out.len();
        for s in pat { if let Slot::Var(v) = s { bound.insert(*v); } }
        if let Some(filter) = &mut post.filter { filter(&mut out, bound); }
        if let Some(d) = &mut post.distinct {
            d.after_join(pat, bound, &mut out, fused, || self.check());
        }
        if let (Some(tr), Some(t)) = (trace, t) { let w = self.w.max(1); tr.step(Some(pi), access, input / w, extended / w, out.len() / w, t) }
        out
    }

    /// Greedy order with exact index counts, evaluated by index nested-loop joins.
    /// `post` runs after every join step with the set of variables bound so far (used to apply filters as early as
    /// their variables are bound).
    pub fn eval_greedy(&self, pats: &[[Slot; 3]], leaves: &[usize], rows: Vec<TermId>, filter: &mut FilterRows<'_>, trace: Option<&mut Trace>) -> Vec<TermId> {
        self.eval_greedy_with(pats, leaves, false, rows, &mut Consumer { filter: Some(filter), distinct: None }, &mut None, trace)
    }

    fn eval_greedy_with(&self, pats: &[[Slot; 3]], leaves: &[usize], sample: bool, mut rows: Vec<TermId>, post: &mut Consumer<'_>, selection: &mut Option<Selection<'_>>, mut trace: Option<&mut Trace>) -> Vec<TermId> {
        let w = self.w;
        if rows.is_empty() { return rows }
        let mut remaining: Vec<usize> = (0..pats.len()).collect();
        let mut bound = self.bound_in_every_row(&rows);
        let fuse = self.budget.is_some() && self.ranges.is_none() && !sample
            && selection.is_none() && post.filter.is_none() && post.distinct.is_none();
        let mut sampled_steps = 0usize;
        while !remaining.is_empty() && !rows.is_empty() {
            let is_bound_leaf = |pi: usize| {
                leaves.contains(&pi) && matches!(pats[pi][0], Slot::Var(v) if bound.contains(&v))
            };
            let choice = if sample {
                self.choose_spoke(pats, &remaining, &bound, &mut rows, trace.as_deref_mut())
            } else { None };
            let k = if let Some(k) = choice {
                sampled_steps += 1;
                if rows.is_empty() { break }
                k
            } else {
                // A bound output-only leaf unlocks neither a filter nor another join. On
                // equal estimated fanout, let the other pattern reduce the input first.
                remaining.iter().enumerate()
                    .map(|(k, &pi)| (k, pi, self.estimate(&pats[pi], &bound, &rows[..w])))
                    .min_by(|a, b| a.2.partial_cmp(&b.2).unwrap()
                        .then_with(|| is_bound_leaf(a.1).cmp(&is_bound_leaf(b.1)))).unwrap().0
            };
            let pi = remaining.remove(k);
            if fuse && let &[a, b] = remaining.as_slice() {
                let start = trace.is_some().then(std::time::Instant::now);
                if let Some(out) = self.anchored_tail(&pats[pi], &pats[a], &pats[b], &bound, &rows) {
                    if let (Some(tr), Some(t)) = (trace.as_deref_mut(), start) {
                        tr.note("tail", format_args!("{a},{b}"));
                        tr.step(Some(pi), "anchored-tail", rows.len() / w, out.len() / w, out.len() / w, t);
                    }
                    return out;
                }
            }
            // Early removal could change the sample used to choose the
            // next pattern. Wait until there is at most one choice.
            let active = if remaining.len() <= 1 { &mut *selection } else { &mut None };
            rows = self.join_step(&pats[pi], pi, rows, &mut bound, post, active, trace.as_deref_mut());
        }
        if sampled_steps > 0 && let Some(trace) = trace {
            trace.note("sampled_steps", sampled_steps);
        }
        rows
    }

    pub fn eval_order(&self, pats: &[[Slot; 3]], order: &[usize], rows: Vec<TermId>, filter: &mut FilterRows<'_>, trace: Option<&mut Trace>) -> Vec<TermId> {
        self.eval_order_with(pats, order, rows, &mut Consumer { filter: Some(filter), distinct: None }, &mut None, trace)
    }

    fn eval_order_with(&self, pats: &[[Slot; 3]], order: &[usize], mut rows: Vec<TermId>, post: &mut Consumer<'_>, selection: &mut Option<Selection<'_>>, mut trace: Option<&mut Trace>) -> Vec<TermId> {
        let mut bound = if rows.is_empty() { HashSet::new() } else { self.bound_in_every_row(&rows) };
        for &pi in order {
            if rows.is_empty() { break }
            rows = self.join_step(&pats[pi], pi, rows, &mut bound, post, selection, trace.as_deref_mut());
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
        if bound.is_empty() || connected { c } else { c * DISCONNECTED_COST as f64 }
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
        let mut matches = if self.budget.is_some() { Vec::new() } else { Vec::with_capacity(r.rows.min(1 << 24) as usize) };
        let mut keep = |b: TripleBatch, all: bool| {
            self.check();
            // `r.objects` is ascending, so membership is a binary search.
            matches.extend((0..b.len())
                .filter(|&i| (s != o || b.cols[1][i] == b.cols[2][i])
                    && (all || r.objects.binary_search(&b.cols[1][i]).is_ok()))
                .map(|i| [b.cols[0][i], b.cols[1][i], b.cols[2][i]]));
            self.check_budget(rows.len().saturating_mul(matches.len().saturating_add(1)));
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
        if let Some(out) = self.extend_product(pat, rows) { return (out, "product") }
        if let Some(out) = self.extend_member_set(pat, rows) { return (out, "member-set") }
        if let Some(out) = self.extend_merge(pat, rows) { return (out, "merge") }
        if let Some(out) = self.extend_sort_merge(pat, rows) { return (out, "sort-merge") }
        if let Some(out) = self.extend_hash(pat, rows) { return (out, "hash") }
        if let Some(out) = self.extend_member_cursor(pat, rows) { return (out, "member-cursor") }
        if let Some(out) = self.extend_pairs(pat, rows) { return (out, "cursor") }
        if let Some(out) = self.extend_sorted(pat, rows) { return (out, "sorted") }
        if rows.len() / w.max(1) >= 2 * MORSEL {
            let size = Expansion::new(self.budget, rows.len());
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * MORSEL).panic_fuse()
                .map(|c| self.extend_chunk(pat, c, &size)).collect();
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
        let mut previous = rows[kv];
        let mut unique = true;
        for row in rows[w..].chunks_exact(w) {
            if row[kv] < previous { return None }
            unique &= row[kv] != previous;
            previous = row[kv];
        }
        let perm = Perm::ALL.into_iter().find(|p| p.order() == [cpos, kpos, fpos])?;
        let total = self.count(perm, &[c]);
        if total > PROBE_ROWS * n as u64 { return None }
        // A strictly increasing key uses each scanned triple at most once,
        // even across task boundaries. Only skip the shared accounting when
        // the *whole* index interval would fit alongside the input.
        let direct = unique && self.budget.is_none_or(|budget| {
            total.saturating_add(n as u64).saturating_mul(w as u64) <= budget.available() / 8
        });
        let size = Expansion::new(self.budget, rows.len());
        let parts: Vec<Vec<TermId>> = rows.par_chunks(w * MERGE_MORSEL).panic_fuse().map(|chunk| {
            let (lo, hi) = (chunk[kv], chunk[chunk.len() - w + kv]);
            let mut scan = self.snap.scan_from(perm, &[c], lo);
            let (mut batch, mut at) = (TripleBatch::default(), 0usize);
            // The scan's next row (key, free value), or None at its end or past `hi`.
            let mut next = || -> Option<(TermId, TermId)> {
                while at >= batch.len() {
                    self.check();
                    batch = scan.next()?.unwrap_or_else(|e| storage_failure(e));
                    at = 0;
                }
                let r = (batch.cols[1][at], batch.cols[2][at]);
                if r.0 > hi { return None }
                at += 1;
                Some(r)
            };
            let mut pending = next();
            let mut visit = |k: TermId, emit: &mut dyn FnMut(TermId)| {
                while let Some((pk, _)) = pending && pk < k { pending = next() }
                while let Some((pk, f)) = pending && pk == k { emit(f); pending = next() }
            };
            if direct {
                let mut out = Vec::with_capacity(chunk.len());
                for row in chunk.chunks_exact(w) {
                    visit(row[kv], &mut |f| {
                        let slot = out.len() + fv;
                        out.extend_from_slice(row);
                        out[slot] = f;
                    });
                }
                out
            } else {
                size.runs(chunk, w, kv, fv, || self.check(), |_| {}, visit)
            }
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

    /// A unary restriction on the subject of a binary edge preserves PSO
    /// order in either greedy join order. Align the two scans before making
    /// rows, so only the matching triples consume the result budget.
    fn filtered_edge(
        &self, pats: &[[Slot; 3]], empty: &[TermId], trace: Option<&mut Trace>,
    ) -> Option<(Vec<TermId>, &'static str)> {
        let [left, right] = pats else { return None };
        let (edge, (v, (perm, prefix)), edge_at) = if let Some(key) = member_key(left) {
            (right, key, 1)
        } else {
            (left, member_key(right)?, 0)
        };
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *edge else { return None };
        if s != v || s == o { return None }
        let n = self.count(Perm::Pso, &[p]);
        let m = self.count(perm, &prefix);
        if n.min(m) < MERGE_MIN_ROWS as u64 || n.max(m) > n.min(m).saturating_mul(PROBE_ROWS) {
            // Keep the ordinary probe strategy on small or asymmetric
            // inputs. Both greedy estimates are already exact here.
            let lead = if n == m { 0 } else if n < m { edge_at } else { 1 - edge_at };
            let out = self.eval_order(pats, &[lead, 1 - lead], empty.to_vec(), &mut |_, _| {}, trace);
            return Some((out, "greedy"));
        }
        let mut keys = self.snap.scan(perm, &prefix).flat_map(|batch| {
            self.check();
            let [_, _, ids] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
            ids
        });
        let mut out = Vec::new();
        let mut row = empty.to_vec();
        let Some(mut allowed) = keys.next() else { return Some((out, "filtered-edge")) };
        'edges: for batch in self.snap.scan_from(Perm::Pso, &[p], allowed) {
            self.check();
            let [_, subjects, objects] = batch.unwrap_or_else(|e| storage_failure(e)).cols;
            for (x, y) in subjects.into_iter().zip(objects) {
                while allowed < x {
                    let Some(next) = keys.next() else { break 'edges };
                    allowed = next;
                }
                if allowed != x { continue }
                if out.capacity() - out.len() < self.w {
                    self.check_budget(out.len().saturating_add(self.w));
                    let capacity = n.saturating_mul(self.w as u64);
                    let capacity = self.budget.map_or(capacity, |b| capacity.min(b.available() / 8));
                    let room = usize::try_from(capacity).unwrap_or(usize::MAX).saturating_sub(out.len());
                    out.reserve_exact(out.len().max(self.w * CHECK_ROWS).min(room));
                }
                row[s] = x;
                row[o] = y;
                out.extend_from_slice(&row);
            }
        }
        self.check_budget(out.len());
        Some((out, "filtered-edge"))
    }

    /// A fully bound unary pattern can only filter. Under a query budget,
    /// compact sorted rows in place instead of holding both input and output.
    /// Consume a key once for all its duplicates and keep their input order.
    fn retain_members(&self, pat: &[Slot; 3], rows: &mut Vec<TermId>) -> bool {
        let w = self.w;
        if self.budget.is_none() || w == 0 || rows.len() / w < MERGE_MIN_ROWS { return false }
        let Some((v, (perm, prefix))) = member_key(pat) else { return false };
        let mut distinct = 0u64;
        let mut previous = UNBOUND;
        for (i, row) in rows.chunks_exact(w).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) { self.check() }
            let key = row[v];
            if key == UNBOUND || key < previous { return false }
            distinct += u64::from(key != previous);
            previous = key;
        }
        self.check_budget(rows.len());
        let mut from = rows[v];
        let (mut read, mut write) = (0, 0);
        // Every admissible key certifies that all smaller, unprocessed
        // inputs are gaps. Return the next key still needing a decision.
        let mut accept = |key| {
            while rows[read + v] <= key {
                if rows[read + v] == key {
                    if write != read { rows.copy_within(read..read + w, write) }
                    write += w;
                }
                read += w;
                if read == rows.len() { return None }
                if read.is_multiple_of(CHECK_ROWS) { self.check() }
            }
            Some(rows[read + v])
        };
        if self.count(perm, &prefix) > distinct.saturating_mul(PROBE_ROWS) {
            let mut probe = self.snap.probe(perm);
            while let Some(key) = probe.seek(&prefix, from).unwrap_or_else(|e| storage_failure(e)) {
                let Some(next) = accept(key) else { break };
                from = next;
            }
        } else {
            'list: for batch in self.snap.scan_from(perm, &prefix, from) {
                self.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                for &key in &batch.cols[2] {
                    if accept(key).is_none() { break 'list }
                }
            }
        }
        rows.truncate(write);
        // Sparse survivors can become an owned result kept by the caller.
        if write <= rows.capacity() / 4 { rows.shrink_to_fit() }
        true
    }

    /// Test fully bound rows against one ordered list. A seek certifies
    /// both its hit and the gap from the requested key up to that hit.
    /// Keep that interval even when inputs repeat or arrive out of order.
    fn extend_member_cursor(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let w = self.w;
        if w == 0 || rows.len() / w < 32 || self.budget.is_some() { return None }
        let (v, (perm, prefix)) = member_key(pat)?;
        if rows.chunks_exact(w).any(|r| r[v] == UNBOUND) { return None }
        // A memory index exposes the whole list directly. Locate that slice
        // once instead of finding the constant prefix again on every seek.
        let tails = self.snap.matching_tail(perm, &prefix);
        let full = self.snap.matching_rows(perm, &prefix);
        let filter = |chunk: &[TermId]| {
            let mut probe = self.snap.probe(perm);
            let mut out = Vec::with_capacity(chunk.len());
            let mut lo = UNBOUND;
            let mut hit = Some(UNBOUND);
            for (i, row) in chunk.chunks_exact(w).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { self.check(); }
                let key = row[v];
                if key < lo || hit.is_some_and(|id| id < key) {
                    hit = if let Some(list) = tails {
                        list.get(list.partition_point(|r| r[1] < key)).map(|r| r[1])
                    } else if let Some(list) = full {
                        list.get(list.partition_point(|r| r[2] < key)).map(|r| r[2])
                    } else {
                        probe.seek(&prefix, key).unwrap_or_else(|e| storage_failure(e))
                    };
                    lo = key;
                }
                if hit == Some(key) { out.extend_from_slice(row); }
            }
            out
        };
        Some(if rows.len() / w >= 2 * MORSEL && rayon::current_num_threads() > 1 {
            rows.par_chunks(w * MORSEL).map(filter).collect::<Vec<_>>().concat()
        } else {
            filter(rows)
        })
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
            self.check();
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
        let size = Expansion::new(self.budget, rows.len());
        let expand = |chunk: &[TermId]| {
            let mut out = Vec::with_capacity(chunk.len());
            let mut locations = [(0u32, 0u32); CHECK_ROWS];
            for batch in chunk.chunks(w * CHECK_ROWS) {
                self.check();
                let mut count = 0usize;
                for (location, r) in locations.iter_mut().zip(batch.chunks_exact(w)) {
                    *location = index.get(&r[kv]).copied().unwrap_or_default();
                    count = count.saturating_add(location.1 as usize);
                }
                size.claim(count.saturating_mul(w));
                for (&(start, len), r) in locations.iter().zip(batch.chunks_exact(w)) {
                    for (j, &f) in vals[start as usize..(start + len) as usize].iter().enumerate() {
                        if j != 0 && j.is_multiple_of(4096) { self.check() }
                        let at = out.len() + fv;
                        out.extend_from_slice(r);
                        out[at] = f;
                    }
                }
            }
            out
        };
        let out = if n_rows >= PAR_EXTEND_MIN_ROWS {
            rows.par_chunks(w * PAR_EXTEND_CHUNK).panic_fuse().map(expand).collect::<Vec<_>>().concat()
        } else {
            expand(rows)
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
        let pairs = match *pat {
            [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] if s != o => {
                let (free, perm) = if kv == s { (o, Perm::Pso) } else { (s, Perm::Pos) };
                sorted.chunks_exact(w).all(|r| r[free] == UNBOUND).then_some((p, free, perm))
            }
            _ => None,
        };
        // Per morsel of sorted rows: its output and where each row's extensions end in it.
        let size = Expansion::new(self.budget, rows.len());
        let parts: Vec<(Vec<TermId>, Vec<usize>)> = sorted.par_chunks(w * MORSEL).panic_fuse().map(|chunk| {
            let mut ends = Vec::with_capacity(chunk.len() / w);
            let out = if let Some((p, free, perm)) = pairs {
                let mut probe = self.snap.probe(perm);
                size.runs(chunk, w, kv, free, || self.check(), |n| ends.push(n), |id, emit| {
                    probe.visit(&[p, id], emit).unwrap_or_else(|e| storage_failure(e));
                })
            } else {
                let mut out = Vec::with_capacity(chunk.len());
                self.check();
                for row in chunk.chunks_exact(w) {
                    self.probe_row(pat, row, &mut out, &size);
                    ends.push(out.len());
                }
                out
            };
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

    /// A constant predicate and exactly one uniformly bound endpoint.
    /// Reuse a cursor across the morsel instead of allocating a scan per row.
    fn extend_pairs(&self, pat: &[Slot; 3], rows: &[TermId]) -> Option<Vec<TermId>> {
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pat else { return None };
        let w = self.w;
        if s == o || w == 0 || rows.len() / w < 32 { return None; }
        let (key, free, perm) = if rows[s] == UNBOUND { (o, s, Perm::Pos) } else { (s, o, Perm::Pso) };
        // A union of posting lists is often already ordered within each list.
        // Count cursor restarts while validating the binding shape. When there
        // are many, keep the sort-and-gather path for its better block locality.
        let n = rows.len() / w;
        let can_sort = self.sorted_probe && (SORTED_PROBE_MIN_ROWS..=u32::MAX as usize).contains(&n);
        let mut restarts = 0;
        let mut previous = rows[key];
        for row in rows.chunks_exact(w) {
            if row[key] == UNBOUND || row[free] != UNBOUND { return None }
            if can_sort && row[key] < previous {
                restarts += 1;
                if restarts > n / CURSOR_MIN_RUN { return None }
            }
            previous = row[key];
        }
        // A functional predicate admits one direct lookup per bound subject.
        // Avoid constructing a whole column to accelerate a handful of probes.
        if perm == Perm::Pso && self.budget.is_none() && n >= 8192
            && let Some(column) = self.snap.functional_column(p, (n as u64).saturating_mul(128), &|| self.check()).unwrap_or_else(|e| storage_failure(e))
        {
            let mut out = Vec::with_capacity(rows.len());
            for (i, row) in rows.chunks_exact(w).enumerate() {
                if i.is_multiple_of(CHECK_ROWS) { self.check(); }
                if let Some(id) = column.get(row[key]) {
                    let slot = out.len() + free;
                    out.extend_from_slice(row);
                    out[slot] = id;
                }
            }
            return Some(out);
        }
        let size = Expansion::new(self.budget, rows.len());
        let expand = |chunk: &[TermId]| {
            let mut probe = self.snap.probe(perm);
            size.runs(chunk, w, key, free, || self.check(), |_| {}, |id, emit| {
                probe.visit(&[p, id], emit).unwrap_or_else(|e| storage_failure(e));
            })
        };
        Some(if rows.len() / w >= 2 * MORSEL {
            rows.par_chunks(w * MORSEL).panic_fuse().map(expand).collect::<Vec<_>>().concat()
        } else {
            expand(rows)
        })
    }

    fn extend_seq(&self, pat: &[Slot; 3], rows: &[TermId]) -> Vec<TermId> {
        self.extend_chunk(pat, rows, &Expansion::new(self.budget, rows.len()))
    }

    fn extend_chunk(&self, pat: &[Slot; 3], rows: &[TermId], size: &Expansion<'_>) -> Vec<TermId> {
        let w = self.w;
        let mut out = Vec::with_capacity(rows.len());
        for (i, row) in rows.chunks_exact(w.max(1)).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) { self.check() }
            self.probe_row(pat, &row[..w], &mut out, size)
        }
        out
    }

    /// Appends `row`'s extensions by `pat` (one index probe), in index order.
    fn probe_row(&self, pat: &[Slot; 3], row: &[TermId], out: &mut Vec<TermId>, size: &Expansion<'_>) {
        let fixed: [Option<TermId>; 3] = std::array::from_fn(|i| match pat[i] {
            Slot::Const(c) => c,
            Slot::Var(v) => (row[v] != UNBOUND).then_some(row[v]),
        });
        let (perm, prefix, n) = choose_perm(&fixed);
        if n == 3 {
            // Fully bound: a membership probe, no scan.
            if self.count(perm, &prefix) > 0 { size.claim(row.len()); out.extend_from_slice(row) }
            return;
        }
        let order = perm.order();
        if n == 2 && self.w == 1 && matches!(pat[order[2]], Slot::Var(0)) && row[0] == UNBOUND {
            // Single-variable two-constant scan (e.g. LUBM Q14): copy column 2 directly instead of per-row `push_extension`.
            if let Some(tails) = self.snap.matching_tail(perm, &prefix[..2]) {
                size.claim(tails.len());
                out.reserve(tails.len());
                out.extend(tails.iter().map(|t| t[1]));
                return;
            }
            if let Some(rows) = self.snap.matching_rows(perm, &prefix[..2]) {
                size.claim(rows.len());
                out.reserve(rows.len());
                out.extend(rows.iter().map(|t| t[2]));
                return;
            }
            for batch in self.snap.scan(perm, &prefix[..2]) {
                self.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                size.claim(batch.len());
                out.extend_from_slice(&batch.cols[2]);
            }
            return;
        }
        // Compact layout: rows without their first key column; `t[k - 1]` is key position `k` (k >= n >= 1).
        if let Some(tails) = self.snap.matching_tail(perm, &prefix[..n]) {
            for chunk in tails.chunks(4096) {
                self.check();
                size.append(out, row, pat, &order, n, chunk.len(), |i, k| chunk[i][k - 1]);
            }
            return;
        }
        if let Some(rows) = self.snap.matching_rows(perm, &prefix[..n]) {
            for chunk in rows.chunks(4096) {
                self.check();
                size.append(out, row, pat, &order, n, chunk.len(), |i, k| chunk[i][k]);
            }
            return;
        }
        // Which key columns bind new variables, and which must equal an already-bound value (repeated variable).
        for batch in self.snap.scan(perm, &prefix[..n]) {
            self.check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            size.append(out, row, pat, &order, n, batch.len(), |i, k| batch.cols[k][i]);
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
        if let Some((out, _)) = self.paired_cycle(pats, &order, &counts, Some(row)) {
            return out;
        }
        if let Some((out, _)) = self.triangle(&order, &plans, &counts, Some(row)) {
            return out;
        }
        let (first, rest) = self.lf_first_candidates(&plans, order[0], row, &counts, true);
        if first.is_empty() { return Vec::new() }
        // Only complete solutions contribute to the output. A root key
        // or a partial binding can still fail a deeper intersection.
        let size = Expansion::new(self.budget, 0);
        // If every nonfinal level constrains a later variable, keep
        // replay state out of the hot path for the entire traversal.
        let reuse = order.iter().skip(1).rev().skip(1).any(|&v| {
            plans.iter().all(|(_, key)| !key[..2].contains(&Slot::Var(v)))
        });
        let run = |vals: &[TermId], r: &mut Vec<TermId>, probes: &mut [Box<dyn Probe + '_>]| {
            let mut out = Vec::with_capacity(vals.len().min(64).saturating_mul(self.w));
            let mut next_min = TermId(0);
            for (idx, &x) in vals.iter().enumerate() {
                if idx.is_multiple_of(LF_CHECK_ROWS) { self.check() }
                match lf_match_rest(&rest, x, &mut next_min, probes) {
                    Some(true) => {
                        r[order[0]] = x;
                        if reuse {
                            self.lf_depth::<true>(&plans, &counts, &order, 1, r, probes, &mut out, &size)
                        } else {
                            self.lf_depth::<false>(&plans, &counts, &order, 1, r, probes, &mut out, &size)
                        }
                    }
                    Some(false) => {}
                    None => break,
                }
            }
            out
        };
        if first.len() >= LF_PAR_MIN {
            let parts: Vec<Vec<TermId>> = first.par_chunks(LF_PAR_CHUNK).panic_fuse().map(|vals| {
                let (mut r, mut probes) = (row.to_vec(), self.make_probes(&plans));
                run(vals, &mut r, &mut probes)
            }).collect();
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
        let part = |ids: &[TermId]| {
            let mut last: Option<(Perm, [TermId; 3], usize, u64)> = None;
            let mut probe: Option<(Perm, Box<dyn Probe + '_>)> = None;
            ids.chunks_exact(self.w).map(|row| {
                let fixed = std::array::from_fn(|i| match pat[i] {
                    Slot::Const(c) => c,
                    Slot::Var(v) => (row[v] != UNBOUND).then_some(row[v]),
                });
                let (perm, prefix, n) = choose_perm(&fixed);
                if let Some((lp, lpref, ln, lc)) = last
                    && lp == perm
                    && ln == n
                    && lpref[..n] == prefix[..n]
                {
                    return lc;
                }
                let c = match &mut probe {
                    Some((pp, p)) if *pp == perm => {
                        p.count(&prefix[..n]).unwrap_or_else(|e| storage_failure(e))
                    }
                    _ => {
                        let mut p = self.snap.probe(perm);
                        let c = p.count(&prefix[..n]).unwrap_or_else(|e| storage_failure(e));
                        probe = Some((perm, p));
                        c
                    }
                };
                last = Some((perm, prefix, n, c));
                c
            }).fold(0, checked_count)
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
        if let Some((_, n)) = self.paired_cycle(pats, &order, &counts, None) {
            return n;
        }
        if let Some((_, n)) = self.triangle(&order, &plans, &counts, None) {
            return n;
        }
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

    /// In a short ordered intersection, a seek miss gives a lower bound
    /// for the next match. Reuse its result when a later candidate hits it.
    fn intersect_short(&self, [(lead, key), (rest, guard)]: [UnaryKey; 2], mut emit: impl FnMut(TermId)) {
        self.check();
        let mut other = self.snap.probe(rest);
        let mut next = Some(UNBOUND);
        self.snap.probe(lead).visit(&key, &mut |x| {
            if next.is_some_and(|min| min < x) {
                next = other.seek(&guard, x).unwrap_or_else(|e| storage_failure(e));
            }
            if next == Some(x) { emit(x) }
        }).unwrap_or_else(|e| storage_failure(e));
    }

    fn star_plan(&self, pats: &[[Slot; 3]], center: usize) -> Option<StarPlan> {
        let mut counted: Vec<(u64, [Slot; 3])> = self.const_counts(pats).zip(pats.iter().copied()).collect();
        if counted.is_empty() || counted.iter().any(|&(n, _)| n == 0) { return None }
        // Candidates from the most selective pattern; the next most selective probes first, so misses stop early.
        counted.sort_by_key(|&(n, _)| n);
        // At most one interrupt interval. Keep the exact cardinality order
        // and bypass general variable ordering and redundant range counts.
        if let [(n, a), (_, b)] = counted.as_slice()
            && *n <= CHECK_ROWS as u64
            && let (Some(a), Some(b)) = (unary_key(a, center), unary_key(b, center))
        {
            return Some(StarPlan::Short([a, b]));
        }
        if self.budget.is_none()
            && let Some(star) = degree::Star::build(self.snap, &counted, center, &|| self.check())
        {
            return Some(StarPlan::Degrees(star));
        }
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
        // With many candidates a few seeks can prove the entire join empty,
        // including mixed subject/object stars that cannot use degree columns.
        if counts[0] >= PAR_STAR_MIN_CANDIDATES as u64 && self.disjoint_centers(&prefixes) {
            return None;
        }
        // A pattern whose only variable is the center (`?c p o`) is a sorted list of exactly the centers it admits:
        // the leapfrog intersects those, skipping ahead in each, and only the patterns with leaves are probed.
        let (lists, probes): (Vec<usize>, Vec<usize>) = (0..plans.len()).partition(|&i| prefixes[i].2 == 2);
        // The most selective pattern leads the intersection too, leaves or not (it is then also probed for its count,
        // unless a single-list sequential scan already counted it).
        let lead_is_probe = !lists.contains(&0);
        let lists = if lead_is_probe { std::iter::once(0).chain(lists).collect() } else { lists };
        Some(StarPlan::General(StarJoin {
            list_prefixes: lists.iter().map(|&i| (prefixes[i].0, prefixes[i].1)).collect(),
            lists: lists.into_iter().map(|i| plans[i]).collect(),
            probes: probes.into_iter().map(|i| prefixes[i]).collect(),
            lead_is_probe,
        }))
    }

    /// Every common center must be at least the successor seen so far. A
    /// second sweep gives earlier lists the bound from the last list. Stop
    /// there even when the prefixes have holes. Skip derived one-key orders
    /// which could need an entire regroup just to return one successor.
    fn disjoint_centers(&self, prefixes: &[(Perm, [TermId; 3], usize)]) -> bool {
        let mut lower = TermId(0);
        for _ in 0..2 {
            let start = lower;
            for &(perm, key, k) in prefixes {
                if k == 1 && matches!(perm, Perm::Sop | Perm::Ops) { continue }
                self.check();
                let next = self.snap.seek(perm, &key[..k], lower).unwrap_or_else(|e| storage_failure(e));
                let Some(id) = next else { return true };
                lower = id;
            }
            if lower == start { break }
        }
        false
    }

    /// Distinct ascending centers from `plan.lists`. When there is only one list, scans it sequentially instead of
    /// issuing one `seek` per candidate; if that list is also `plan.probes[0]` (`plan.lead_is_probe`), returns
    /// `skip_first = true` (and per-candidate counts when `need_counts` is true) so `plan.probes[0]` is not re-probed.
    fn star_candidates(&self, plan: &StarJoin, center: usize, need_counts: bool, allow_scan: bool) -> (Vec<TermId>, Option<Vec<u64>>, bool) {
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
    /// enumerating the leaves. Dense subject stars align whole degree columns. Otherwise candidates are the
    /// leapfrog intersection of the most selective pattern and every
    /// pattern with no leaf; each pattern with leaves is probed with one range count per candidate (zero drops it), and
    /// a candidate contributes the product of those counts. Split across rayon workers
    /// like `count_leapfrog`.
    pub fn count_star(&self, pats: &[[Slot; 3]], center: usize) -> (u64, u64) {
        let plan = match self.star_plan(pats, center) {
            Some(StarPlan::General(plan)) => plan,
            Some(StarPlan::Degrees(star)) => return star.count(self.snap, &|| self.check()),
            Some(StarPlan::Short(pair)) => {
                let mut n = 0u64;
                self.intersect_short(pair, |_| n += 1);
                return (n, n);
            }
            None => return (0, 0),
        };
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
        let plan = match self.star_plan(pats, center) {
            Some(StarPlan::General(plan)) => plan,
            Some(StarPlan::Degrees(star)) => {
                return star.project(self.snap, distinct, &|| self.check(), |out, c, n| self.append_center(out, c, n));
            }
            Some(StarPlan::Short(pair)) => {
                let mut ids = Vec::new();
                self.intersect_short(pair, |id| ids.push(id));
                self.check_budget(ids.len());
                return ids;
            }
            None => return Vec::new(),
        };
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
                    self.append_center(&mut out, c, product);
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

    /// Keep a high-fanout expansion interruptible, including a single surviving subject.
    fn append_center(&self, out: &mut Vec<TermId>, center: TermId, n: u64) {
        let end = usize::try_from(n).ok().and_then(|n| out.len().checked_add(n))
            .filter(|&end| end <= isize::MAX as usize / size_of::<TermId>())
            .unwrap_or_else(|| storage_failure(std::io::Error::new(std::io::ErrorKind::InvalidData, "star projection multiplicity overflow")));
        self.check_budget(end);
        while end - out.len() > PAR_STAR_CHUNK {
            self.check();
            out.resize(out.len() + PAR_STAR_CHUNK, center);
        }
        out.resize(end, center);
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
        let slice = its.as_mut_slice();
        if depth + 1 == order.len() || slice.iter().all(|it| it.k == 2) {
            let matches = if let [it] = slice {
                if it.card > 0 { it.card } else { probes[it.pat].count(&it.prefix[..it.k]).unwrap_or_else(|e| storage_failure(e)) }
            } else {
                let mut n = 0u64;
                self.leap_iters(slice, probes, false, |_, _| { n = checked_count(n, 1); });
                n
            };
            if matches == 0 || depth + 1 == order.len() { return matches }
            // No later pattern mentions this variable. Count the remaining
            // suffix once without assigning a value to its unused slot.
            let tail = self.lf_count_depth(plans, counts, order, depth + 1, row, probes);
            return checked_count_product(matches, tail);
        }
        let mut total = 0;
        self.leap_iters(slice, probes, false, |value, probes| {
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
        let mut visits = 0usize;
        'outer: loop {
            let (mut agreed, mut i) = (0, 0);
            while agreed < its.len() {
                // One skewed prefix can drive many seeks before the next outer interrupt check.
                visits += 1;
                if visits.is_multiple_of(LF_CHECK_ROWS) { self.check(); }
                let it = &its[i];
                let Some(y) = probes[it.pat].seek(&it.prefix[..it.k], x).unwrap_or_else(|e| storage_failure(e)) else { break 'outer };
                if y == x { agreed += 1; }
                else { x = y; agreed = 1; }
                // The current iterator already agrees with x. Always advance
                // cyclically so a new candidate visits every other iterator once.
                i = if i + 1 == its.len() { 0 } else { i + 1 };
            }
            emit(x, probes);
            if x.0 == u64::MAX { break }
            x = TermId(x.0 + 1);
        }
    }

    fn lf_depth<'b, const REUSE: bool>(
        &self,
        plans: &[(Perm, [Slot; 3])],
        counts: &[u64],
        order: &[usize],
        d: usize,
        row: &mut [TermId],
        probes: &mut [Box<dyn Probe + 'b>],
        out: &mut Vec<TermId>,
        size: &Expansion<'_>,
    ) {
        let append = |out: &mut Vec<TermId>, solution: &[TermId]| {
            if out.len().is_multiple_of(LF_CHECK_ROWS) { self.check() }
            size.claim(solution.len());
            out.extend_from_slice(solution);
        };
        if d == order.len() { append(out, row); return }
        let v = order[d];
        let mut its = build_leap_iters(plans, v, row, Some(counts));
        let its = its.as_mut_slice();
        // A last-column variable closes every incident pattern at this
        // depth. Later bindings depend only on the already fixed prefix.
        // Keep the first complete suffix in the output itself, including
        // hidden witnesses. An empty range is a reusable empty answer.
        let closed = REUSE && d + 1 < order.len() && its.iter().all(|it| it.k == 2);
        let start = out.len();
        let mut end: Option<usize> = None;
        self.leap_iters(its, probes, true, |x, probes| {
            row[v] = x;
            if d + 1 == order.len() {
                append(out, row);
            } else if REUSE && let Some(end) = end {
                size.claim(end - start);
                let mut at = start;
                self.check();
                while at < end {
                    let stop = end.min(at.saturating_add(row.len().saturating_mul(LF_CHECK_ROWS)));
                    let next = out.len();
                    out.extend_from_within(at..stop);
                    for copy in out[next..].chunks_exact_mut(row.len()) { copy[v] = x }
                    at = stop;
                    if at < end { self.check() }
                }
            } else {
                self.lf_depth::<REUSE>(plans, counts, order, d + 1, row, probes, out, size);
                if closed { end = Some(out.len()) }
            }
        });
        row[v] = UNBOUND;
    }
}

/// An ordered list of IDs, one per binding of the only variable.
type UnaryKey = (Perm, [TermId; 2]);

fn member_key(pat: &[Slot; 3]) -> Option<(usize, UnaryKey)> {
    match *pat {
        [Slot::Var(v), Slot::Const(Some(p)), Slot::Const(Some(o))] => Some((v, (Perm::Pos, [p, o]))),
        [Slot::Const(Some(s)), Slot::Const(Some(p)), Slot::Var(v)] => Some((v, (Perm::Spo, [s, p]))),
        _ => None,
    }
}

fn unary_key(pat: &[Slot; 3], center: usize) -> Option<UnaryKey> {
    let (v, key) = member_key(pat)?;
    (v == center).then_some(key)
}

enum StarPlan {
    Short([UnaryKey; 2]),
    Degrees(degree::Star),
    General(StarJoin),
}

struct StarJoin {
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
pub(crate) mod sorted_probe_tests;
