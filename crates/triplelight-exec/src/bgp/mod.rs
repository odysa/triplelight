//! Basic-graph-pattern evaluation over flat row buffers (`w` IDs per row, no per-row allocation), parallelized
//! morsel-style: large inputs are split into chunks that rayon workers extend independently.
mod flat;
mod prefetch;
#[allow(dead_code)] mod table_plan; // automatic selection awaits calibrated residual costs
use super::{storage_failure, UNBOUND};
use super::plan_trace::Trace;
use super::pattern::{vars_of, Slot};
pub(crate) mod range;
use range::{ObjRange, Ranges};
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::Snapshot;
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
/// Rows per morsel when a BGP is folded into an aggregate (`eval_order_fold`): large enough for the merge steps.
const FOLD_MORSEL: usize = 1 << 18;

#[cfg(test)]
thread_local! {
    /// Test hook: a smaller fold morsel, so tests reach the many-morsel case on small data.
    static TEST_FOLD_MORSEL: std::cell::Cell<Option<usize>> = const { std::cell::Cell::new(None) };
}

#[cfg(test)]
thread_local! {
    /// Test hook: how many times a join step scanned a constant's whole range to build a table (`extend_hash`).
    static FULL_RANGE_BUILDS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

/// Rows per fold morsel (`FOLD_MORSEL`, or the test hook's size).
fn fold_morsel() -> usize {
    #[cfg(test)]
    if let Some(n) = TEST_FOLD_MORSEL.with(|c| c.get()) { return n }
    FOLD_MORSEL
}

#[cfg(test)]
thread_local! {
    /// Test hook: force the subject-bounds switch (`subject_bounds_on`) on or off for this thread.
    static TEST_SUBJECT_BOUNDS: std::cell::Cell<Option<bool>> = const { std::cell::Cell::new(None) };
    /// Test hook: rows the streamed ranged first step handed on to the next steps (after its object range and bounds).
    static STREAM_ROWS_KEPT: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

/// Subject-bounds pushdown into the streamed first step (#254 L1): `TRIPLELIGHT_SUBJECT_BOUNDS=1`, off by default so
/// the stock build is the A side of its A/B. Answer-preserving either way.
fn subject_bounds_on() -> bool {
    #[cfg(test)]
    if let Some(on) = TEST_SUBJECT_BOUNDS.with(|c| c.get()) { return on }
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| std::env::var("TRIPLELIGHT_SUBJECT_BOUNDS").is_ok_and(|v| v == "1"))
}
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

pub(super) struct Bgp<'a, S: Snapshot + ?Sized> {
    pub snap: &'a S,
    /// Row width (number of query variables).
    pub w: usize,
    /// Patterns whose object scan is restricted by a pushed-down range filter (`bgp/range.rs`), by (predicate, object
    /// variable). Used only when the pattern's subject and object are unbound.
    pub ranges: Option<&'a Ranges>,
    /// Sort-then-probe (`Options::sorted_probe`): see `extend_sorted`.
    pub sorted_probe: bool,
    /// The consumer does not depend on row order (a folded GROUP BY): join steps may reorder their output, as with a
    /// pushed range (`sort_merge_applies`'s `order_free`).
    pub order_free: bool,
    /// When set (non-zero), the row count a merge step's density check uses instead of its own input's: a folded BGP
    /// (`fold_steps`) joins morsels of a larger step input, and merging stays right whenever it is for the whole input.
    pub density_rows: std::sync::atomic::AtomicUsize,
    /// Fold steps choose their access path from the whole step's input (`plan_rows`) and pass deeper steps an
    /// estimate of theirs (#175); off, each morsel decides from its own rows as before. Set with the streamed
    /// first step (`Options::fold_stream_first`), so one switch is the before/after of both.
    pub whole_plan: bool,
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
    fn count(&self, perm: Perm, prefix: &[TermId]) -> u64 { self.snap.count(perm, prefix).unwrap_or_else(|e| storage_failure(e)) }
    /// The rows a join step's access-path choice is made for: the whole step's input (`density_rows`, set by a fold
    /// for every morsel of a step) when it is larger than `n`, the rows at hand. Only for paths whose per-call cost
    /// shrinks with the morsel (the merge density check, the sorted probe). Paths that scan the constant's whole range
    /// on every call (member set, hash, sort-merge) keep the morsel's own rows: in a fold they run once per morsel, so
    /// comparing one range scan against the whole input would scan it ceil(N / morsel) times (#175).
    fn plan_rows(&self, n: usize) -> usize {
        if !self.whole_plan { return n }
        n.max(self.density_rows.load(std::sync::atomic::Ordering::Relaxed))
    }
    /// Whether a join step may change row order: the consumer declared it order-free, or the BGP has a pushed range,
    /// which `object_ranges` only computes for BGPs whose solution order cannot reach the answers
    /// (`range::reorderable_bgps`: under a Slice only with a tie-free ORDER BY, under a Group only with COUNTs).
    fn reorder_ok(&self) -> bool { self.order_free || self.ranges.is_some() }
    fn seek(&self, perm: Perm, prefix: &[TermId], t: TermId) -> Option<TermId> {
        self.snap.seek(perm, prefix, t).unwrap_or_else(|e| storage_failure(e))
    }

    /// The smallest and largest subject of predicate `q` (`Pso` key position 1) in the merged view, overlay terms
    /// included; `None` when `q` has no triples. One seek for the minimum, a seek-driven binary search for the maximum
    /// (at most 64 seeks), so it costs a few index searches per query.
    fn subject_span(&self, q: TermId) -> Option<(TermId, TermId)> {
        let lo = self.seek(Perm::Pso, &[q], TermId(1))?;
        // Invariant: some subject is >= a (a is one), and none is > b.
        let (mut a, mut b) = (lo.0, u64::MAX);
        while a < b {
            let mid = a + (b - a).div_ceil(2);
            match self.seek(Perm::Pso, &[q], TermId(mid)) { Some(v) => a = v.0, None => b = mid - 1 }
        }
        Some((lo, TermId(a)))
    }

    /// #254 L1: bounds on the subject variable of the streamed first pattern `pats[first]` (`?s p ?o`) implied by the
    /// rest of the BGP: every other pattern `?s q _` with a constant, index-backed predicate (`seek_is_indexed`) needs
    /// `?s` among `q`'s subjects, so a first-step row whose subject lies outside `[min, max]` of any of them cannot reach a solution. The intersection
    /// of those spans, `Some((1, 0))` (empty) when one predicate has no triples; `None` when no pattern constrains `?s`
    /// or the switch is off. Pure ID bounds: correct for any dictionary numbering, effective when the numbering
    /// clusters the constrained subjects (term-text order in the unified dictionary).
    fn first_subject_bounds(&self, pats: &[[Slot; 3]], first: usize) -> Option<(TermId, TermId)> {
        if !subject_bounds_on() { return None }
        let Slot::Var(s) = pats[first][0] else { return None };
        let mut span: Option<(TermId, TermId)> = None;
        for (j, pat) in pats.iter().enumerate() {
            if j == first || pat[0] != Slot::Var(s) { continue }
            let Slot::Const(Some(q)) = pat[1] else { continue };
            // A derived order (RDFS `rdf:type`) answers each seek by building the matching rows: no bound from it.
            if !self.snap.seek_is_indexed(Perm::Pso, &[q]) { continue }
            let (lo, hi) = self.subject_span(q).unwrap_or((TermId(1), TermId(0)));
            span = Some(match span { None => (lo, hi), Some((a, b)) => (a.max(lo), b.min(hi)) });
        }
        span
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

    /// The pattern order `eval_greedy` picks for `rows` (no leaves), found without running the join. Greedy picks each
    /// step from the first row it holds, and join steps keep input order, so that row is the first depth-first
    /// extension of the input under the steps chosen so far (`first_extension`). `Ok(None)`: the join is empty.
    /// `Err(())`: finding the order would visit more than `budget` rows.
    pub fn greedy_order(&self, pats: &[[Slot; 3]], rows: &[TermId], mut budget: usize) -> Result<Option<Vec<usize>>, ()> {
        let w = self.w;
        if rows.is_empty() || w == 0 { return Ok(None) }
        let mut remaining: Vec<usize> = (0..pats.len()).collect();
        let mut bound = self.bound_in_every_row(rows);
        let mut order = Vec::with_capacity(pats.len());
        let mut sample = rows[..w].to_vec();
        while !remaining.is_empty() {
            // As `eval_greedy`: the smallest estimate, the first one on ties.
            let (k, _) = remaining.iter().enumerate()
                .map(|(k, &pi)| (k, self.estimate(&pats[pi], &bound, &sample)))
                .min_by(|a, b| a.1.partial_cmp(&b.1).unwrap()).unwrap();
            let pi = remaining.remove(k);
            for s in &pats[pi] { if let Slot::Var(v) = s { bound.insert(*v); } }
            order.push(pi);
            if remaining.is_empty() { break }
            match self.first_extension(pats, &order, rows, &mut budget)? {
                Some(row) => sample = row,
                None => return Ok(None),
            }
        }
        Ok(Some(order))
    }

    /// The first row `eval_order(order)` would produce from `rows`, found depth first: each input row in order, its
    /// matches for the first step in order, and so on. `Err(())` once more than `budget` rows have been produced.
    fn first_extension(&self, pats: &[[Slot; 3]], order: &[usize], rows: &[TermId], budget: &mut usize) -> Result<Option<Vec<TermId>>, ()> {
        let w = self.w;
        let Some((&pi, rest)) = order.split_first() else { return Ok(Some(rows[..w].to_vec())) };
        for row in rows.chunks_exact(w) {
            let (out, _) = self.extend_via(&pats[pi], row);
            *budget = budget.checked_sub(out.len() / w + 1).ok_or(())?;
            if out.is_empty() { continue }
            if let Some(first) = self.first_extension(pats, rest, &out, budget)? { return Ok(Some(first)) }
        }
        Ok(None)
    }

    /// `eval_order` for a BGP with no pushed filters, folded: each step's input is cut into morsels of at most
    /// `FOLD_MORSEL` rows, each morsel is extended through the remaining steps, and the final rows go to `fold`, then
    /// are dropped. Peak memory is one morsel's chain of outputs, not the whole join (step 3a). The rows `fold` sees
    /// are the same bag `eval_order` returns. Filters are excluded because their "already applied" state is per BGP.
    pub fn eval_order_fold(&self, pats: &[[Slot; 3]], order: &[usize], rows: Vec<TermId>, reverse: bool, fold: &mut dyn FnMut(&[TermId])) {
        self.eval_order_fold_filtered(pats, order, rows, reverse, false, &mut |_, _, _, _| {}, fold)
    }

    /// `eval_order_fold` with pushed filters: after each step, `post(rows, bound_before, bound_after, first)` keeps the
    /// rows that pass the filters whose variables that step completed, exactly where `eval_order`'s `post` would
    /// apply them, so each morsel's surviving rows and their order equal `eval_order`'s (step 3c).
    /// `stream_first`: from the unit row, read the first step's index range in morsels (`stream_unit`) instead of
    /// materializing it whole (#175, L6 step B); `Options::fold_stream_first`, off for the A/B switch.
    #[allow(clippy::too_many_arguments)]
    pub fn eval_order_fold_filtered(&self, pats: &[[Slot; 3]], order: &[usize], rows: Vec<TermId>, reverse: bool, stream_first: bool,
                                    post: &mut dyn FnMut(&mut Vec<TermId>, &HashSet<usize>, &HashSet<usize>, bool),
                                    fold: &mut dyn FnMut(&[TermId])) {
        if rows.is_empty() { return }
        let bound = self.bound_in_every_row(&rows);
        if stream_first && !reverse && self.w > 0 && rows.len() == self.w
            && let Some((&pi, rest)) = order.split_first() {
            let pat = &pats[pi];
            let mut after = bound.clone();
            for s in pat { if let Slot::Var(v) = s { after.insert(*v); } }
            // Only the ranged path uses the bounds: any other first step pays no seeks (Alex 2ad45c2a).
            let span = if self.ranged(pat, |v| rows[v] != UNBOUND).is_some() { self.first_subject_bounds(pats, pi) } else { None };
            let streamed = self.stream_unit(pat, &rows, span, &mut |mut out: Vec<TermId>, total: usize| {
                // As `join_step`: the budget check, then `post` with step 0's bindings, then the remaining steps; the
                // next steps see the whole first step's size (`total`) for their merge decisions, as when it was one Vec.
                if let Some(b) = self.budget && (out.len() as u64 * 8) > b.available() {
                    super::limits::over_budget(super::OverBudget { requested: out.len() as u64 * 8, available: b.available() })
                }
                let before = (out.len() / self.w).max(1);
                post(&mut out, &bound, &after, true);
                // The step's whole output after its filters, estimated from this morsel's survival.
                let total = (total as u128 * (out.len() / self.w) as u128 / before as u128) as usize;
                if !out.is_empty() { self.fold_steps(pats, rest, &out, &after, false, false, Some(total.max(out.len() / self.w)), &mut *post, &mut *fold) }
            });
            if streamed { return }
        }
        self.fold_steps(pats, order, &rows, &bound, reverse, true, None, post, fold);
    }

    /// The first fold step from the unit row `row`, streamed: the same rows, in the same order, that `extend_via` would
    /// return for that one row (a pushed object range, `extend_range`, or one index probe, `probe_row`: no other access
    /// path takes a single input row), handed to `emit` in morsels of at most `FOLD_MORSEL` rows together with the
    /// first step's total row estimate. `false`, having emitted nothing, if the step is fully bound.
    /// `span` (#254 L1, `first_subject_bounds`): only rows whose subject lies in `[lo, hi]` can reach a solution, so the
    /// ranged path skips the others, and its per-object scans start at `lo` and stop past `hi`. The rows kept are a
    /// subsequence of the unbounded rows, in the same order.
    fn stream_unit(&self, pat: &[Slot; 3], row: &[TermId], span: Option<(TermId, TermId)>, emit: &mut dyn FnMut(Vec<TermId>, usize)) -> bool {
        let w = self.w;
        let cap = w * fold_morsel();
        let mut buf: Vec<TermId> = Vec::new();
        let mut flush = |buf: &mut Vec<TermId>, total: usize, force: bool| {
            if buf.len() >= cap || (force && !buf.is_empty()) { emit(std::mem::take(buf), total) }
        };
        if let Some(r) = self.ranged(pat, |v| row[v] != UNBOUND)
            && let [Slot::Var(_), Slot::Const(Some(p)), Slot::Var(_)] = *pat {
            // `extend_range` for one row: the same dense-scan or per-object choice, matches in index order.
            let order = Perm::Pos.order();
            let total = r.rows as usize;
            // Returns true once a row's subject is past `span`'s end: within one object the subjects ascend, so a
            // per-object scan (`all`) stops there; the dense scan (objects interleaved) only skips.
            let mut take = |b: TripleBatch, all: bool, buf: &mut Vec<TermId>| -> bool {
                for i in 0..b.len() {
                    if !all && r.objects.binary_search(&b.cols[1][i]).is_err() { continue }
                    if let Some((lo, hi)) = span {
                        let s = b.cols[2][i];
                        if s > hi { if all { return true } continue }
                        if s < lo { continue }
                    }
                    let t = [b.cols[0][i], b.cols[1][i], b.cols[2][i]];
                    #[cfg(test)]
                    STREAM_ROWS_KEPT.with(|c| c.set(c.get() + 1));
                    push_extension(buf, row, pat, &order, 1, |k| t[k]);
                    flush(buf, total, false);
                }
                false
            };
            if r.objects.len() as u64 * PROBE_ROWS > self.count(Perm::Pos, &[p]) {
                for b in self.snap.scan(Perm::Pos, &[p]) { self.check(); take(b.unwrap_or_else(|e| storage_failure(e)), false, &mut buf); }
            } else {
                for &obj in &r.objects {
                    let scan = match span { Some((lo, _)) => self.snap.scan_from(Perm::Pos, &[p, obj], lo), None => self.snap.scan(Perm::Pos, &[p, obj]) };
                    for b in scan { self.check(); if take(b.unwrap_or_else(|e| storage_failure(e)), true, &mut buf) { break } }
                }
            }
            flush(&mut buf, total, true);
            return true;
        }
        // `probe_row` for one row.
        let (perm, prefix, n) = probe_key(pat, row);
        if n == 3 { return false }
        let order = perm.order();
        let total = self.count(perm, &prefix[..n]) as usize;
        if let Some(tails) = self.snap.matching_tail(perm, &prefix[..n]) {
            for t in tails { push_extension(&mut buf, row, pat, &order, n, |k| t[k - 1]); flush(&mut buf, total, false) }
        } else if let Some(rows) = self.snap.matching_rows(perm, &prefix[..n]) {
            for t in rows { push_extension(&mut buf, row, pat, &order, n, |k| t[k]); flush(&mut buf, total, false) }
        } else {
            for batch in self.snap.scan(perm, &prefix[..n]) {
                self.check();
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                #[allow(clippy::needless_range_loop)] // columnar batch: one row across several columns
            for i in 0..batch.len() { push_extension(&mut buf, row, pat, &order, n, |k| batch.cols[k][i]); flush(&mut buf, total, false) }
            }
        }
        flush(&mut buf, total, true);
        true
    }

    #[allow(clippy::too_many_arguments)]
    fn fold_steps(&self, pats: &[[Slot; 3]], order: &[usize], rows: &[TermId], bound: &HashSet<usize>, reverse: bool, first: bool,
                  total: Option<usize>,
                  post: &mut dyn FnMut(&mut Vec<TermId>, &HashSet<usize>, &HashSet<usize>, bool), fold: &mut dyn FnMut(&[TermId])) {
        let Some((&pi, rest)) = order.split_first() else { fold(rows); return };
        let mut none = |_: &mut Vec<TermId>, _: &HashSet<usize>| {};
        let total = total.unwrap_or(rows.len() / self.w.max(1));
        let mut step = |part: &[TermId]| {
            let mut b = bound.clone();
            self.density_rows.store(total, std::sync::atomic::Ordering::Relaxed);
            let mut out = self.join_step(&pats[pi], pi, part, &mut b, &mut none, None);
            self.density_rows.store(0, std::sync::atomic::Ordering::Relaxed);
            post(&mut out, bound, &b, first);
            if reverse && rest.is_empty() { let w = self.w.max(1); let rows: Vec<&[TermId]> = out.chunks(w).rev().collect(); out = rows.concat(); }
            // The next step's whole input, estimated from this morsel's fan-out over this step's whole input.
            let w = self.w.max(1);
            let next = ((out.len() / w) as u128 * total as u128 / (part.len() / w).max(1) as u128).max((out.len() / w) as u128) as usize;
            if !out.is_empty() { self.fold_steps(pats, rest, &out, &b, reverse, false, self.whole_plan.then_some(next), &mut *post, fold) }
        };
        let morsel = if reverse { self.w.max(1) * 64 } else { self.w.max(1) * fold_morsel() };
        if reverse { for part in rows.chunks(morsel).rev() { step(part) } } else { for part in rows.chunks(morsel) { step(part) } }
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
        // Every match extends every input row, and each output row is `w` IDs: `rows` already counts IDs.
        let mut out = Vec::with_capacity(matches.len() * rows.len());
        for row in rows.chunks_exact(w) {
            for t in &matches { push_extension(&mut out, row, pat, &order, 1, |k| t[k]) }
        }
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
            let prefetch = prefetch::enabled();
            let parts: Vec<Vec<TermId>> = rows.par_chunks(w * MORSEL).map(|chunk| {
                if prefetch { self.prefetch_rows(pat, chunk); }
                self.extend_seq(pat, chunk)
            }).collect();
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
        if self.plan_rows(n) < MERGE_MIN_ROWS { return None }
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
        let n_density = n.max(self.density_rows.load(std::sync::atomic::Ordering::Relaxed));
        if self.count(perm, &[c]) > PROBE_ROWS * n_density as u64 { return None }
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
        let np = n as u64;
        if !sort_merge_applies(self.reorder_ok(), np, PROBE_ROWS * np) { return None }
        let first = rows.get(..w)?;
        let (cpos, kpos, fpos) = sort_merge_shape(pat, |v| first[v] != UNBOUND)?;
        let (Slot::Const(Some(c)), Slot::Var(kv), Slot::Var(fv)) = (pat[cpos], pat[kpos], pat[fpos]) else { return None };
        if rows.chunks_exact(w).any(|r| r[kv] == UNBOUND || r[fv] != UNBOUND) { return None }
        let perm = Perm::ALL.into_iter().find(|p| p.order() == [cpos, kpos, fpos])?;
        if !sort_merge_applies(self.reorder_ok(), np, self.count(perm, &[c])) { return None }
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
        let mut out = Vec::with_capacity(rows.len());
        for r in rows.chunks_exact(w) { if set.contains(&r[*v]) { out.extend_from_slice(r) } }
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
        let semi = !whole && self.reorder_ok() && total <= PROBE_ROWS * n_rows as u64 && total <= u64::from(u32::MAX);
        if !whole && !semi { return None }
        let keys: Option<crate::id_hash::FastSet<TermId>> = semi.then(|| rows.chunks_exact(w).map(|r| r[kv]).collect());
        let mut vals: Vec<TermId> = Vec::with_capacity(if semi { n_rows } else { total as usize });
        let mut index: crate::id_hash::IdMap<(u32, u32)> = crate::id_hash::IdMap::default();
        #[cfg(test)]
        FULL_RANGE_BUILDS.with(|c| c.set(c.get() + 1));
        for b in self.snap.scan(perm, &[c]) {
            let b = b.unwrap_or_else(|e| storage_failure(e));
            for i in 0..b.len() {
                let (k, f) = (b.cols[1][i], b.cols[2][i]);
                if keys.as_ref().is_some_and(|ks| !ks.contains(&k)) { continue }
                let e = index.entry(k).or_insert((vals.len() as u32, 0));
                e.1 += 1;
                vals.push(f);
            }
        }
        let mut out = Vec::with_capacity(rows.len());
        for r in rows.chunks_exact(w) {
            if let Some(&(start, len)) = index.get(&r[kv]) {
                for &f in &vals[start as usize..(start + len) as usize] {
                    out.extend_from_slice(r);
                    let at = out.len() - w;
                    out[at + fv] = f;
                }
            }
        }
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
        if self.plan_rows(n) < SORTED_PROBE_MIN_ROWS || n > u32::MAX as usize { return None }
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
        // One input row (a leading scan, e.g. LUBM q6's 7.9M-row type scan): the index count for its prefix is exact,
        // so size the output once. Growing it by doubling holds old and new buffers together, about 3x the result.
        if w > 0 && rows.len() == w {
            let fixed: [Option<TermId>; 3] = std::array::from_fn(|i| match pat[i] {
                Slot::Const(c) => c,
                Slot::Var(v) => (rows[v] != UNBOUND).then_some(rows[v]),
            });
            let (perm, prefix, n) = choose_perm(&fixed);
            // Exact only with at least one key bound and no repeated variable (`?x p ?x` matches fewer rows than the
            // count); capped so a huge count never turns into one giant reservation.
            let vars: Vec<usize> = pat.iter().filter_map(|s| if let Slot::Var(v) = s { Some(*v) } else { None }).collect();
            let repeated = vars.iter().enumerate().any(|(i, v)| vars[..i].contains(v));
            let unknown = pat.iter().any(|s| matches!(s, Slot::Const(None)));
            if (1..3).contains(&n) && !repeated && !unknown {
                let want = (self.count(perm, &prefix[..n]) as usize).saturating_mul(w);
                if want <= 1 << 25 { out.reserve(want) }
            }
        }
        for (i, row) in rows.chunks_exact(w.max(1)).enumerate() {
            if i.is_multiple_of(CHECK_ROWS) { self.check() }
            self.probe_row(pat, &row[..w], &mut out)
        }
        out
    }

    /// Appends `row`'s extensions by `pat` (one index probe), in index order.
    fn probe_row(&self, pat: &[Slot; 3], row: &[TermId], out: &mut Vec<TermId>) {
        let (perm, prefix, n) = probe_key(pat, row);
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
    /// permutation keyed (its constants, then its variables in the global order). The first variable's values are
    /// split across rayon workers.
    pub fn leapfrog(&self, pats: &[[Slot; 3]], row: &[TermId], given: Option<Vec<usize>>) -> Vec<TermId> {
        let counts: Vec<_> = self.const_counts(pats).collect();
        if counts.contains(&0) { return Vec::new() }
        let (order, plans) = lf_plan(pats, &counts, given);
        let mut row = row.to_vec();
        let first = self.intersect(&plans, order[0], &row);
        if first.len() >= 64 {
            let prefetch = prefetch::enabled();
            let parts: Vec<Vec<TermId>> = first.par_chunks(16).map(|vals| {
                if prefetch { self.prefetch_leapfrog(&plans, &order, &row, vals); }
                let mut r = row.clone();
                let mut out = Vec::new();
                for &x in vals { r[order[0]] = x; self.lf_depth(&plans, &order, 1, &mut r, &mut out); }
                out
            }).collect();
            parts.concat()
        } else {
            let mut out = Vec::new();
            for x in first { row[order[0]] = x; self.lf_depth(&plans, &order, 1, &mut row, &mut out); }
            out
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
        let parallel = rows.len() / self.w >= 2 * MORSEL;
        let prefetch = parallel && prefetch::enabled();
        let part=|ids:&[TermId]| {
            if prefetch { self.prefetch_rows(pat, ids); }
            ids.chunks_exact(self.w).map(|row| {
                let (perm,prefix,n)=probe_key(pat,row);self.count(perm,&prefix[..n])
            }).fold(0,checked_count)
        };
        if parallel { rows.par_chunks(self.w*MORSEL).map(part).reduce(||0,checked_count) }else{part(&rows)}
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
        if order.len()==1 { return self.lf_count_depth(&plans,&order,0,&mut vec![UNBOUND;self.w]); }
        let row=vec![UNBOUND;self.w];
        let first=self.intersect(&plans,order[0],&row);
        let parallel = first.len() >= 64;
        let prefetch = parallel && prefetch::enabled();
        let part=|values:&[TermId]| {
            if prefetch { self.prefetch_leapfrog(&plans, &order, &row, values); }
            let mut row=row.clone();let mut sum=0;
            for &value in values { row[order[0]]=value;sum=checked_count(sum,self.lf_count_depth(&plans,&order,1,&mut row)); }
            sum
        };
        if parallel { first.par_chunks(16).map(part).reduce(||0,checked_count) } else { part(&first) }
    }

    /// Stream counted suffixes in join order. A key can contribute under
    /// multiple bindings of variables preceding it. Callers reject diagonals.
    pub(super) fn visit_key_counts(
        &self,
        pats: &[[Slot; 3]],
        key: usize,
        given: Option<Vec<usize>>,
        mut emit: impl FnMut(TermId, u64),
    ) {
        self.check();
        if pats.iter().flatten().any(|slot| matches!(slot, Slot::Const(None))) {
            return;
        }
        let counts: Vec<_> = self.const_counts(pats).collect();
        if counts.contains(&0) {
            return;
        }
        let (order, plans) = lf_plan(pats, &counts, given);
        let key_depth = order.iter().position(|&v| v == key).expect("group key is bound");
        self.visit_key_depth(
            (&plans, &order, key_depth), 0, &mut vec![UNBOUND; self.w], &mut emit,
        );
    }

    /// `visit_key_counts` over a key of several variables: `emit(values, witnesses)` once per distinct binding of
    /// `keys` that has a solution, in no particular order. The values are in `keys` order.
    pub(super) fn visit_keys_counts(
        &self,
        pats: &[[Slot; 3]],
        keys: &[usize],
        given: Option<Vec<usize>>,
        mut emit: impl FnMut(&[TermId], u64),
    ) {
        self.check();
        if pats.iter().flatten().any(|slot| matches!(slot, Slot::Const(None))) {
            return;
        }
        let counts: Vec<_> = self.const_counts(pats).collect();
        if counts.contains(&0) {
            return;
        }
        let (order, plans) = lf_plan(pats, &counts, given);
        let key_depth = keys.iter().map(|k| order.iter().position(|v| v == k).expect("group key is bound")).max().expect("a key");
        let mut values = vec![UNBOUND; keys.len()];
        let mut emit_row = |row: &[TermId], witnesses: u64| {
            for (value, &k) in values.iter_mut().zip(keys) { *value = row[k] }
            emit(&values, witnesses);
        };
        self.visit_keys_depth((&plans, &order, key_depth), 0, &mut vec![UNBOUND; self.w], &mut emit_row);
    }

    fn visit_keys_depth(
        &self,
        plan: (&[(Perm, [Slot; 3])], &[usize], usize),
        depth: usize,
        row: &mut Vec<TermId>,
        emit: &mut impl FnMut(&[TermId], u64),
    ) {
        let (plans, order, key_depth) = plan;
        let variable = order[depth];
        self.leap(plans, variable, &row.clone(), |value| {
            self.check();
            row[variable] = value;
            if depth == key_depth {
                let witnesses = if depth + 1 == order.len() {
                    1
                } else {
                    self.lf_count_depth(plans, order, depth + 1, row)
                };
                if witnesses != 0 { emit(&row[..], witnesses); }
            } else {
                self.visit_keys_depth(plan, depth + 1, row, emit);
            }
        });
        row[variable] = UNBOUND;
    }

    fn visit_key_depth(
        &self,
        plan: (&[(Perm, [Slot; 3])], &[usize], usize),
        depth: usize,
        row: &mut Vec<TermId>,
        emit: &mut impl FnMut(TermId, u64),
    ) {
        let (plans, order, key_depth) = plan;
        let variable = order[depth];
        self.leap(plans, variable, &row.clone(), |value| {
            self.check();
            row[variable] = value;
            if depth == key_depth {
                let witnesses = if depth + 1 == order.len() {
                    1
                } else {
                    self.lf_count_depth(plans, order, depth + 1, row)
                };
                if witnesses != 0 { emit(value, witnesses); }
            } else {
                self.visit_key_depth(plan, depth + 1, row, emit);
            }
        });
        row[variable] = UNBOUND;
    }

    /// Solutions of a star BGP (`pattern::star_center`), and how many distinct center values they have, without
    /// enumerating the leaves. The candidates are the leapfrog intersection of the most selective pattern and every
    /// pattern with no leaf; each pattern with leaves is probed with one range count per candidate (zero drops it), and
    /// a candidate contributes the product of those counts. Split across rayon workers
    /// like `count_leapfrog`.
    pub fn count_star(&self, pats: &[[Slot; 3]], center: usize) -> (u64, u64) {
        let mut counted: Vec<(u64, [Slot; 3])> = self.const_counts(pats).zip(pats.iter().copied()).collect();
        if counted.iter().any(|&(n, _)| n == 0) { return (0, 0) }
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
        // The most selective pattern leads the intersection too, leaves or not (it is then also probed for its count).
        let lists = if lists.contains(&0) { lists } else { std::iter::once(0).chain(lists).collect() };
        // Only lists (`?c p o` patterns): the answer is the intersection's size, and `lists[0]` is the smallest by its
        // exact count (the plans are in count order).
        if probes.is_empty() {
            let n = self.intersect_count(&lists.iter().map(|&i| (prefixes[i].0, prefixes[i].1)).collect::<Vec<_>>());
            return (n, n);
        }
        let probes: Vec<_> = probes.into_iter().map(|i| prefixes[i]).collect();
        let lists: Vec<_> = lists.into_iter().map(|i| plans[i]).collect();
        // Candidates ascend, so every pattern's seeks and counts move forward through its index: each pattern gets a
        // probe (`Snapshot::probe`) that resumes from where its previous search landed.
        let mut candidates = Vec::new();
        {
            let mut seekers: Vec<_> = lists.iter().map(|&(perm, _)| self.snap.probe(perm)).collect();
            self.leap_with(&lists, center, &vec![UNBOUND; self.w], |i, _, prefix, x| {
                seekers[i].seek(prefix, x).unwrap_or_else(|e| storage_failure(e))
            }, |x| candidates.push(x));
        }
        let part = |values: &[TermId]| {
            let (mut sum, mut centers) = (0, 0);
            let mut counters: Vec<_> = probes.iter().map(|&(perm, _, _)| self.snap.probe(perm)).collect();
            'next: for &c in values {
                let mut product = 1;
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
        if candidates.len() >= 64 { candidates.par_chunks(256).map(part).reduce(|| (0, 0), add) } else { part(&candidates) }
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

    fn lf_count_depth(&self, plans: &[(Perm, [Slot; 3])], order: &[usize], depth: usize, row: &mut Vec<TermId>) -> u64 {
        let v = order[depth];
        if depth + 1 == order.len() {
            let mut sources = plans.iter().filter(|(_, key)| key.iter().any(|s| matches!(s, Slot::Var(x) if *x == v)));
            let first = sources.next().expect("count variable has an index source");
            if sources.next().is_none() {
                let (perm, key) = first;
                let k = key.iter().position(|s| matches!(s, Slot::Var(x) if *x == v)).unwrap();
                let prefix: Vec<_> = key[..k].iter().map(|s| match s { Slot::Const(c) => c.unwrap(), Slot::Var(x) => row[*x] }).collect();
                return self.count(*perm, &prefix);
            }
            let mut n = 0u64;
            self.leap(plans, v, row, |_| { n = checked_count(n, 1); });
            return n;
        }
        let mut total = 0;
        let prefix = row.clone();
        self.leap(plans, v, &prefix, |value| {
            row[v] = value;
            total = checked_count(total, self.lf_count_depth(plans, order, depth + 1, row));
        });
        row[v] = UNBOUND;
        total
    }

    /// All values of `v` on which every pattern containing it agrees, given the bound prefix in `row`.
    fn intersect(&self, plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId]) -> Vec<TermId> {
        let mut out = Vec::new();
        self.leap(plans, v, row, |x| out.push(x));
        out
    }

    fn leap(&self, plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId], emit: impl FnMut(TermId)) {
        self.leap_with(plans, v, row, |_, perm, prefix, x| self.seek(perm, prefix, x), emit)
    }

    /// `leap`, seeking through `seek(i, perm, prefix, target)`, where `i` numbers the plans that contain `v` in order;
    /// each one's seek targets ascend.
    fn leap_with(&self, plans: &[(Perm, [Slot; 3])], v: usize, row: &[TermId], mut seek: impl FnMut(usize, Perm, &[TermId], TermId) -> Option<TermId>, mut emit: impl FnMut(TermId)) {
        let mut its: Vec<(Perm, [TermId; 3], usize)> = Vec::with_capacity(plans.len());
        for (perm, key) in plans {
            let Some(k) = key.iter().position(|s| matches!(s, Slot::Var(x) if *x == v)) else { continue };
            let mut prefix = [UNBOUND; 3];
            for (j, s) in key[..k].iter().enumerate() {
                prefix[j] = match s { Slot::Const(c) => c.unwrap(), Slot::Var(x) => row[*x] };
            }
            its.push((*perm, prefix, k));
        }
        let mut x = TermId(1);
        'outer: loop {
            let (mut agreed, mut i) = (0, 0);
            while agreed < its.len() {
                let (perm, prefix, k) = &its[i];
                let Some(y) = seek(i, *perm, &prefix[..*k], x) else { break 'outer };
                if y == x { agreed += 1 } else { x = y; agreed = 1 }
                i = (i + 1) % its.len();
            }
            emit(x);
            if x.0 == u64::MAX { break }
            x = TermId(x.0 + 1);
        }
    }

    fn lf_depth(&self, plans: &[(Perm, [Slot; 3])], order: &[usize], d: usize, row: &mut Vec<TermId>, out: &mut Vec<TermId>) {
        if d == order.len() { out.extend_from_slice(row); return }
        let v = order[d];
        let vals = self.intersect(plans, v, row);
        for x in vals {
            row[v] = x;
            self.lf_depth(plans, order, d + 1, row, out);
        }
        row[v] = UNBOUND;
    }
}

fn probe_key(pat: &[Slot; 3], row: &[TermId]) -> (Perm, [TermId; 3], usize) {
    let fixed = std::array::from_fn(|i| match pat[i] {
        Slot::Const(c) => c,
        Slot::Var(v) => (row[v] != UNBOUND).then_some(row[v]),
    });
    choose_perm(&fixed)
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

    type PrefetchBatch = Vec<(Perm, Vec<TermId>)>;

    /// Triples in every key order, scanned from sorted arrays: just enough of a store for `extend` (and for the
    /// path tests in `path.rs`).
    pub(crate) struct Triples {
        by_perm: Vec<(Perm, Vec<[TermId; 3]>)>,
        prefetches: std::sync::Mutex<Vec<PrefetchBatch>>,
    }
    impl Triples {
        pub(crate) fn new(t: &[[u64; 3]]) -> Self {
            let by_perm = Perm::ALL.into_iter().map(|perm| {
                let o = perm.order();
                let mut rows: Vec<[TermId; 3]> = t.iter().map(|x| o.map(|i| TermId(x[i]))).collect();
                rows.sort();
                rows.dedup();
                (perm, rows)
            }).collect();
            Self { by_perm, prefetches: Default::default() }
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
        fn prefetch(&self, probes: &[(Perm, &[TermId])], _: usize) -> usize {
            self.prefetches.lock().unwrap().push(
                probes.iter().map(|(perm, prefix)| (*perm, prefix.to_vec())).collect(),
            );
            0
        }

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

    /// The fold, its first step streamed or not (#175), at several morsel sizes down to a tiny one (so the second
    /// morsel case always hits): without a pushed range it hands over exactly `eval_order`'s rows, in order; with one
    /// (order-free by construction, `reorder_ok`) the same bag, and the streamed rows equal the materialized rows at
    /// the same morsel size. Probe-read first step, repeated variable, dense and per-object ranges, empty tail.
    #[test]
    fn streamed_first_step_folds_exactly_eval_orders_rows() {
        let n = 20_000u64;
        let mut t: Vec<[u64; 3]> = Vec::new();
        for r in 0..n {
            let s = 1_000_000 + r;
            t.push([s, 10, 100 + r % 37]);        // ?r :for ?p
            t.push([s, 11, 500 + r % 1000]);      // ?r :date ?d (objects 500..1500)
            if r % 5 == 0 { t.push([s, 12, s]) }  // ?r :self ?r (repeated variable)
        }
        let snap = Triples::new(&t);
        let c = |id| Slot::Const(Some(TermId(id)));
        let cases: Vec<(Vec<[Slot; 3]>, Vec<usize>, Option<ObjRange>)> = vec![
            (vec![[Slot::Var(0), c(10), Slot::Var(1)], [Slot::Var(0), c(11), Slot::Var(2)]], vec![0, 1], None),
            (vec![[Slot::Var(0), c(12), Slot::Var(0)], [Slot::Var(0), c(10), Slot::Var(1)]], vec![0, 1], None),
            (vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(10), Slot::Var(1)]], vec![0, 1],
             Some(ObjRange { objects: (600..1400).map(TermId).collect(), rows: 0 })),
            (vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(10), Slot::Var(1)]], vec![0, 1],
             Some(ObjRange { objects: vec![TermId(700), TermId(701)], rows: 0 })),
            (vec![[Slot::Var(0), c(10), Slot::Var(1)], [Slot::Var(0), c(99), Slot::Var(2)]], vec![0, 1], None),
        ];
        let sorted = |v: &[TermId]| { let mut rows: Vec<&[TermId]> = v.chunks(3).collect(); rows.sort(); rows.concat() };
        for (k, (pats, order, range)) in cases.into_iter().enumerate() {
            let mut ranges = Ranges::default();
            let ranged = range.is_some();
            if let Some(mut r) = range {
                r.rows = r.objects.iter().map(|&o| snap.count(Perm::Pos, &[TermId(11), o]).unwrap()).sum();
                ranges.insert((TermId(11), 2), r);
            }
            let bgp = Bgp { snap: &snap, w: 3, ranges: (!ranges.is_empty()).then_some(&ranges), sorted_probe: false, order_free: false,
                            density_rows: Default::default(), whole_plan: true, interrupt: None, budget: None };
            let unit = vec![UNBOUND; 3];
            let want = bgp.eval_order(&pats, &order, unit.clone(), &mut |_, _| {}, None);
            for morsel in [FOLD_MORSEL, 4096, 1000, 7] {
                TEST_FOLD_MORSEL.with(|m| m.set(Some(morsel)));
                let mut runs = Vec::new();
                for stream in [false, true] {
                    let mut got = Vec::new();
                    let mut morsels = 0;
                    bgp.eval_order_fold_filtered(&pats, &order, unit.clone(), false, stream, &mut |_, _, _, _| {}, &mut |rows: &[TermId]| { morsels += 1; got.extend_from_slice(rows) });
                    if stream && want.len() / 3 > morsel { assert!(morsels > 1, "case {k}, morsel {morsel}: the stream was not cut") }
                    if ranged { assert_eq!(sorted(&got), sorted(&want), "case {k}, morsel {morsel}, stream={stream}: bag") }
                    else if got != want {
                        let at = got.chunks(3).zip(want.chunks(3)).position(|(a, b)| a != b);
                        panic!("case {k}, morsel {morsel}, stream={stream}: fold {} rows, eval_order {} rows, first difference at row {at:?}",
                               got.len() / 3, want.len() / 3);
                    }
                    runs.push(got);
                }
                assert_eq!(runs[0], runs[1], "case {k}, morsel {morsel}: streamed rows differ from materialized rows");
            }
            TEST_FOLD_MORSEL.with(|m| m.set(None));
        }
    }

    /// #254 L1: with the subject-bounds switch on, the streamed ranged first step (`?s :date ?d`, range pushed) skips
    /// rows whose subject lies outside the `[min, max]` subjects of the other pattern's predicate (`?s :for ?p`), and
    /// the fold hands over the same bag as `eval_order` and as the switch off. Dated subjects come in three ID blocks
    /// (products below, reviews between, offers above), as term-text numbering lays out BSBM; a second layout
    /// interleaves them (load-order numbering: same answers, little skipped); a third constrains `?s` by a predicate
    /// with no triples (empty bag). Both range paths: per-object scans (two dates) and the dense scan (all dates).
    #[test]
    fn subject_bounds_skip_rows_that_cannot_join_and_keep_the_bag() {
        let c = |id| Slot::Const(Some(TermId(id)));
        let sorted = |v: &[TermId]| { let mut rows: Vec<&[TermId]> = v.chunks(3).collect(); rows.sort(); rows.concat() };
        for clustered in [true, false] {
            let mut t: Vec<[u64; 3]> = Vec::new();
            for k in 0..6_000u64 {
                // kind 0 = product, 1 = review, 2 = offer; clustered: kind decides the ID block, else IDs interleave.
                let kind = k % 3;
                let s = if clustered { 1_000_000 + kind * 100_000 + k } else { 1_000_000 + k };
                t.push([s, 11, 500 + k % 1000]);                        // ?s :date ?d (objects 500..1500)
                if kind == 1 { t.push([s, 10, 100 + k % 37]) }           // ?s :for ?p, reviews only
            }
            let snap = Triples::new(&t);
            for (objects, case) in [((510..512).map(TermId).collect::<Vec<_>>(), "per-object"), ((500..1500).map(TermId).collect(), "dense")] {
                for (pats, empty) in [
                    (vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(10), Slot::Var(1)]], false),
                    (vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(99), Slot::Var(1)]], true),
                ] {
                    let mut ranges = Ranges::default();
                    let rows = objects.iter().map(|&o| snap.count(Perm::Pos, &[TermId(11), o]).unwrap()).sum();
                    ranges.insert((TermId(11), 2), ObjRange { objects: objects.clone(), rows });
                    let bgp = Bgp { snap: &snap, w: 3, ranges: Some(&ranges), sorted_probe: false, order_free: false,
                                    density_rows: Default::default(), whole_plan: true, interrupt: None, budget: None };
                    let unit = vec![UNBOUND; 3];
                    let want = bgp.eval_order(&pats, &[0, 1], unit.clone(), &mut |_, _| {}, None);
                    assert_eq!(want.is_empty(), empty, "{case}: the fixture");
                    let mut read = [0usize; 2];
                    for (i, on) in [false, true].into_iter().enumerate() {
                        TEST_SUBJECT_BOUNDS.with(|b| b.set(Some(on)));
                        STREAM_ROWS_KEPT.with(|r| r.set(0));
                        let mut got = Vec::new();
                        bgp.eval_order_fold_filtered(&pats, &[0, 1], unit.clone(), false, true, &mut |_, _, _, _| {}, &mut |rows: &[TermId]| got.extend_from_slice(rows));
                        read[i] = STREAM_ROWS_KEPT.with(|r| r.get());
                        assert_eq!(sorted(&got), sorted(&want), "{case}, clustered={clustered}, empty={empty}, on={on}: bag");
                    }
                    TEST_SUBJECT_BOUNDS.with(|b| b.set(None));
                    assert!(read[1] <= read[0], "{case}: the bounds kept more rows ({} vs {})", read[1], read[0]);
                    // Clustered IDs: only the reviews' block (a third of the dated rows) goes on to probe `:for`.
                    // Interleaved IDs: the span covers nearly everything, so nearly nothing is skipped (answers equal
                    // above). An empty constraint keeps nothing on either path.
                    if clustered && !empty { assert_eq!(read[1] * 3, read[0], "{case}: {} vs {} rows kept", read[1], read[0]) }
                    if empty { assert_eq!(read[1], 0, "{case}: an empty span kept rows") }
                }
            }
        }
    }

    /// #254 L1 under an update: the span is read from the snapshot each query, so a review added above the old
    /// maximum subject (an insert into a later snapshot) widens it and is counted, and one deleted at the old minimum
    /// narrows it, with the fold equal to `eval_order` and to the switch off on each snapshot.
    #[test]
    fn subject_bounds_follow_inserts_and_deletes() {
        let c = |id| Slot::Const(Some(TermId(id)));
        let sorted = |v: &[TermId]| { let mut rows: Vec<&[TermId]> = v.chunks(3).collect(); rows.sort(); rows.concat() };
        let mut base: Vec<[u64; 3]> = Vec::new();
        for k in 0..300u64 {
            let s = 1_000 + k;
            base.push([s, 11, 500 + k % 3]);                 // ?s :date ?d
            if (100..200).contains(&k) { base.push([s, 10, 100 + k % 7]) } // reviews: subjects 1100..1199
        }
        let mut inserted = base.clone();
        inserted.push([5_000, 11, 501]);
        inserted.push([5_000, 10, 100]);                      // a new review above the old max
        let deleted: Vec<[u64; 3]> = base.iter().copied().filter(|t| !(t[0] == 1_100 && t[1] == 10)).collect();
        let pats = vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(10), Slot::Var(1)]];
        for (t, span) in [(&base, (1_100, 1_199)), (&inserted, (1_100, 5_000)), (&deleted, (1_101, 1_199))] {
            let snap = Triples::new(t);
            let mut ranges = Ranges::default();
            let objects = vec![TermId(501)];
            let rows = snap.count(Perm::Pos, &[TermId(11), TermId(501)]).unwrap();
            ranges.insert((TermId(11), 2), ObjRange { objects, rows });
            let bgp = Bgp { snap: &snap, w: 3, ranges: Some(&ranges), sorted_probe: false, order_free: false,
                            density_rows: Default::default(), whole_plan: true, interrupt: None, budget: None };
            assert_eq!(bgp.subject_span(TermId(10)), Some((TermId(span.0), TermId(span.1))));
            let unit = vec![UNBOUND; 3];
            let want = bgp.eval_order(&pats, &[0, 1], unit.clone(), &mut |_, _| {}, None);
            for on in [false, true] {
                TEST_SUBJECT_BOUNDS.with(|b| b.set(Some(on)));
                let mut got = Vec::new();
                bgp.eval_order_fold_filtered(&pats, &[0, 1], unit.clone(), false, true, &mut |_, _, _, _| {}, &mut |rows: &[TermId]| got.extend_from_slice(rows));
                assert_eq!(sorted(&got), sorted(&want), "span {span:?}, on={on}");
            }
            TEST_SUBJECT_BOUNDS.with(|b| b.set(None));
            assert_eq!(want.chunks(3).any(|r| r[0] == TermId(5_000)), t.len() > base.len(), "the inserted review is in the answer");
        }
    }

    /// #254 L1 takes no bound from a predicate whose seeks are not index searches (`seek_is_indexed` false, as RDFS
    /// entailment's derived `rdf:type`): no span, no seeks, every row kept, same bag.
    #[test]
    fn subject_bounds_skip_predicates_without_indexed_seeks() {
        struct Derived(Triples);
        impl Dictionary for Derived {
            fn lookup(&self, t: &Term) -> Result<Option<TermId>, StorageError> { self.0.lookup(t) }
            fn resolve(&self, id: TermId) -> Result<Term, StorageError> { self.0.resolve(id) }
            fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> { self.0.with_term(id, f) }
        }
        impl Snapshot for Derived {
            fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> { self.0.scan(perm, prefix) }
            fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { self.0.count(perm, prefix) }
            fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
                SEEKS.with(|c| c.set(c.get() + 1));
                self.0.seek(perm, prefix, target)
            }
            fn seek_is_indexed(&self, _: Perm, prefix: &[TermId]) -> bool { prefix != [TermId(10)] }
        }
        thread_local! { static SEEKS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) }; }
        let c = |id| Slot::Const(Some(TermId(id)));
        let mut t: Vec<[u64; 3]> = Vec::new();
        for k in 0..300u64 { t.push([1_000 + k, 11, 501]); if k % 3 == 0 { t.push([1_000 + k, 10, 7]) } }
        let snap = Derived(Triples::new(&t));
        let mut ranges = Ranges::default();
        ranges.insert((TermId(11), 2), ObjRange { objects: vec![TermId(501)], rows: 300 });
        let bgp = Bgp { snap: &snap, w: 3, ranges: Some(&ranges), sorted_probe: false, order_free: false,
                        density_rows: Default::default(), whole_plan: true, interrupt: None, budget: None };
        let pats = vec![[Slot::Var(0), c(11), Slot::Var(2)], [Slot::Var(0), c(10), Slot::Var(1)]];
        TEST_SUBJECT_BOUNDS.with(|b| b.set(Some(true)));
        SEEKS.with(|c| c.set(0));
        assert_eq!(bgp.first_subject_bounds(&pats, 0), None, "a derived predicate gave a bound");
        assert_eq!(SEEKS.with(|c| c.get()), 0, "the span was searched anyway");
        TEST_SUBJECT_BOUNDS.with(|b| b.set(None));
    }

    /// The subject span is the exact [min, max] of a predicate's subjects, found by seeks; `None` for no triples.
    #[test]
    fn subject_span_is_the_predicates_min_and_max_subject() {
        let t: Vec<[u64; 3]> = vec![[7, 10, 1], [9, 11, 2], [42, 10, 3], [1_000_003, 10, 4], [5, 12, 1]];
        let snap = Triples::new(&t);
        let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
        assert_eq!(bgp.subject_span(TermId(10)), Some((TermId(7), TermId(1_000_003))));
        assert_eq!(bgp.subject_span(TermId(12)), Some((TermId(5), TermId(5))));
        assert_eq!(bgp.subject_span(TermId(99)), None);
        let max = vec![[u64::MAX, 13, 1], [3, 13, 2]];
        let snap = Triples::new(&max);
        let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
        assert_eq!(bgp.subject_span(TermId(13)), Some((TermId(3), TermId(u64::MAX))));
    }

    /// A fold over many morsels never builds a constant's whole-range table once per morsel because of the whole
    /// input's size: the hash path decides from the morsel's own rows (#175). Here the second pattern's
    /// constant range (30,000) is under twice the whole input (2 x 20,000) but over twice a morsel (2 x 4,096): the
    /// old whole-input rule built the table in each of the 5 morsels; the morsel rule probes instead.
    #[test]
    fn fold_never_rebuilds_a_whole_range_table_per_morsel() {
        let mut t: Vec<[u64; 3]> = Vec::new();
        for r in 0..20_000u64 { t.push([1_000_000 + r, 10, 100 + r % 37]) }
        for x in 0..30_000u64 { t.push([1_000_000 + x, 13, 5_000_000 + x]) }
        let snap = Triples::new(&t);
        let c = |id| Slot::Const(Some(TermId(id)));
        let pats = vec![[Slot::Var(0), c(10), Slot::Var(1)], [Slot::Var(0), c(13), Slot::Var(2)]];
        let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, order_free: false,
                        density_rows: Default::default(), whole_plan: true, interrupt: None, budget: None };
        let unit = vec![UNBOUND; 3];
        let want = bgp.eval_order(&pats, &[0, 1], unit.clone(), &mut |_, _| {}, None);
        TEST_FOLD_MORSEL.with(|m| m.set(Some(4096)));
        FULL_RANGE_BUILDS.with(|b| b.set(0));
        let mut got = Vec::new();
        bgp.eval_order_fold_filtered(&pats, &[0, 1], unit, false, true, &mut |_, _, _, _| {}, &mut |rows: &[TermId]| got.extend_from_slice(rows));
        TEST_FOLD_MORSEL.with(|m| m.set(None));
        assert_eq!(got, want);
        assert_eq!(FULL_RANGE_BUILDS.with(|b| b.get()), 0, "a whole-range table was built per morsel");
    }

    #[test]
    fn grouped_count_keeps_witnesses_and_handles_an_absent_term() {
        let snap = Triples::new(&[
            [1, 10, 3], [1, 10, 4], [2, 10, 4], [3, 10, 5],
            [3, 11, 20], [4, 11, 20],
        ]);
        let bgp = Bgp { snap: &snap, w: 2, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
        let constant = |id| Slot::Const(Some(TermId(id)));
        let mut pats = [
            [Slot::Var(0), constant(10), Slot::Var(1)],
            [Slot::Var(1), constant(11), constant(20)],
        ];
        let mut counts = Vec::new();
        bgp.visit_key_counts(&pats, 0, Some(vec![0, 1]), |key, count| counts.push((key, count)));
        assert_eq!(counts, [(TermId(1), 2), (TermId(2), 1)]);

        let mut events = Vec::new();
        bgp.visit_key_counts(&pats, 0, Some(vec![1, 0]), |key, count| {
            events.push((key, count));
        });
        assert_eq!(events, [(TermId(1), 1), (TermId(1), 1), (TermId(2), 1)]);

        pats[1][1] = Slot::Const(None);
        bgp.visit_key_counts(&pats, 0, None, |_, _| panic!("absent term cannot have a witness"));
    }

    #[test]
    fn morsel_prefetch_keeps_per_row_and_next_leapfrog_prefixes() {
        let snap = Triples::new(&[]);
        let bgp = Bgp { snap: &snap, w: 3, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
        let constant = |id| Slot::Const(Some(TermId(id)));
        let pattern = [Slot::Var(0), constant(100), Slot::Var(1)];
        let rows = [TermId(10), UNBOUND, UNBOUND, UNBOUND, TermId(20), UNBOUND];
        bgp.prefetch_rows(&pattern, &rows);

        let plans = [
            (Perm::Pso, [constant(100), Slot::Var(0), Slot::Var(1)]),
            (Perm::Pos, [constant(101), Slot::Var(1), Slot::Var(2)]),
        ];
        bgp.prefetch_leapfrog(&plans, &[0, 1, 2], &[UNBOUND; 3], &[TermId(10), TermId(11)]);
        let batches = snap.prefetches.into_inner().unwrap();
        assert_eq!(batches, vec![
            vec![(Perm::Spo, vec![TermId(10), TermId(100)]), (Perm::Pos, vec![TermId(100), TermId(20)])],
            vec![(Perm::Pso, vec![TermId(100), TermId(10)]), (Perm::Pso, vec![TermId(100), TermId(11)])],
        ]);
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
        let on = Bgp { snap: &snap, w, ranges: None, sorted_probe: true, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
        let off = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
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
        let b = Bgp { snap: &snap, w, ranges: None, sorted_probe: false, order_free: false, density_rows: Default::default(), whole_plan: false, interrupt: None, budget: None };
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
}
