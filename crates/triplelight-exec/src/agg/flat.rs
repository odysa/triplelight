//! GROUP BY straight over a BGP's flat result buffer (`Ctx::eval_bgp_filtered_flat`), e.g. BSBM BI q3's
//! `{ ?review bsbm:reviewFor ?product . ?review dc:date ?date FILTER(...) } GROUP BY ?product` with `COUNT(?review)`,
//! or LUBM `GROUP BY ?dept (COUNT(?s) AS ?n) (AVG(?score) AS ?avg)`.
//! The general route turns every solution into its own `Row` (one allocation each) only for aggregation to read it
//! once; here the rows are read in place, in the same order, so the groups, their order and their values are the same.
use super::super::{conjuncts, expr, phase, plan_trace, storage_failure, triple_term_free, Ctx, Row, UNBOUND};
use super::{Kind, Spec};
use crate::id_hash::IdMap;
use crate::model::{Perm, TermId};
use crate::pattern::Slot;
use crate::sparql::{AggregateExpression, GraphPattern, TriplePattern};
use crate::storage::Snapshot;
use expr::Num;
use rayon::prelude::*;
use std::sync::atomic::{AtomicBool, Ordering};
use triplelight_rdf::Variable;

/// Subject-aligned `(s, key)` window read from `PSO(p_key)` per parallel merge-aggregate pass.
const FUSED_WINDOW_ROWS: usize = 65_536;
/// Minimum `(s, key)` rows per Rayon worker chunk during fused star aggregation.
const FUSED_MIN_SLICE: usize = 4_096;

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// The grouped rows if `inner` is a BGP, or a FILTER over one whose conjuncts all run inside it, and
    /// `try_fast_group` supports `(keys, aggs)`; `Err(input)` (unchanged) otherwise.
    pub(super) fn try_flat_count_group(&self, inner: &GraphPattern, keys: &[Variable], aggs: &[(Variable, AggregateExpression)], input: Vec<Row>) -> Result<Vec<Row>, Vec<Row>> {
        if self.general_group || self.vars.is_empty() { return Err(input) }
        let Some(mut specs) = self.parse_fast_specs(aggs) else { return Err(input) };
        let (patterns, filter) = match inner {
            GraphPattern::Bgp { patterns } => (patterns, None),
            GraphPattern::Filter { expr, inner } => match inner.as_ref() {
                GraphPattern::Bgp { patterns } => (patterns, Some(expr)),
                _ => return Err(input),
            },
            _ => return Err(input),
        };
        if !triple_term_free(patterns) { return Err(input) }
        let early = match filter {
            None => Vec::new(),
            Some(expr) => {
                // `eval_filter` rewrites `?a = ?b` over non-literals into a join; leave those to it.
                if conjuncts(expr).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) { return Err(input) }
                let (early, late) = self.pushed_filters(expr, patterns);
                if early.is_empty() || !late.is_empty() { return Err(input) }
                early
            }
        };
        let kidx: Vec<usize> = keys.iter().map(|v| self.var(v)).collect();
        let w = self.vars.len();
        self.check();
        // The flat route bypasses `eval` for both the Filter and BGP, so record those observed children here.
        let filter_operator = filter.map(|_| plan_trace::operator(inner, input.len()));
        let bgp_pattern = match inner { GraphPattern::Filter { inner, .. } => inner.as_ref(), _ => inner };
        let bgp_operator = plan_trace::operator(bgp_pattern, input.len());
        if filter.is_none()
            && let Some((key_col, value_col, out_cols)) = Self::single_key_count_spec(&kidx, &specs, aggs)
            && let Some(out) = phase::group(|| self.try_factorized_count_group(patterns, &input, key_col, value_col, &out_cols))
        {
            bgp_operator.finish(out.len());
            return Ok(out);
        }
        if filter.is_none()
            && let Some(out) = phase::group(|| self.try_fused_star_group(patterns, &input, &kidx, &specs))
        {
            bgp_operator.finish(out.len());
            return Ok(out);
        }
        // A complete variable mapping occurs once in this BGP. Other
        // DISTINCT arguments still need their own value sets.
        let unique_solutions = specs.iter().any(|s| matches!(s.kind, Kind::CountAll { distinct: true }))
            && input.len() == 1 && input[0].iter().all(|&id| id == UNBOUND)
            && self.unique_bgp_rows(patterns, None);
        if unique_solutions {
            for spec in &mut specs {
                if matches!(spec.kind, Kind::CountAll { distinct: true }) {
                    spec.kind = Kind::CountAll { distinct: false };
                    spec.distinct = false;
                }
            }
        }
        let flat = self.eval_bgp_filtered_flat(patterns, input, &early);
        let rows_out = flat.len() / w;
        bgp_operator.finish(rows_out);
        if let Some(operator) = filter_operator { operator.finish(rows_out); }
        // The same charge as the BGP's materialized rows (`Ctx::eval`).
        self.fits(rows_out as u64 * self.row_bytes());
        // Aggregated in memory unless that runs out of budget; then one key partition at a time from disk (#111).
        if (kidx.is_empty() || !self.forced_spill(rows_out))
            && let Some(out) = phase::group(|| {
                self.in_memory_or_spill(!kidx.is_empty(), || {
                    // Elide only the solution set. The ordinary parallel
                    // COUNT and SUM plans emit groups in hash order, which
                    // can change the rows selected by a surrounding slice.
                    if unique_solutions && !kidx.is_empty() {
                        self.fast_group_iter(flat.chunks_exact(w), &kidx, &specs)
                    } else {
                        self.fast_group_flat(&flat, w, &kidx, &specs, aggs)
                    }
                })
            })
        {
            return Ok(out);
        }
        let spilled = self.spill_for_group(&kidx, rows_out, flat.chunks_exact(w));
        drop(flat);
        Ok(phase::group(|| {
            self.group_partitions(&spilled, &kidx, |part| {
                self.try_fast_group(&part, &kidx, aggs)
                    .expect("fast group specs already validated")
            })
        }))
    }

    /// Zero-materialization parallel merge-aggregate for unfiltered subject-star BGPs grouping by `?key` with
    /// non-DISTINCT bare-variable `COUNT`/`SUM`/`AVG` (e.g. `lubm_agg_dept_score`:
    /// `?s :dept ?dept . ?s :score ?score [. ?s :type <T>]* GROUP BY ?dept`).
    ///
    /// Scans `PSO(p_key)` in subject-aligned windows and merge-joins each window in parallel against
    /// `PSO(p_val)` via `scan_from`, checking optional unary filters with sequential `POS` probes — zero
    /// intermediate flat row buffer and zero hash join. Only integers with a proven bound on intermediate
    /// sums are reordered. Other numeric inputs return to serial evaluation.
    fn try_fused_star_group(
        &self,
        patterns: &[TriplePattern],
        input: &[Row],
        kidx: &[usize],
        specs: &[Spec<'_>],
    ) -> Option<Vec<Row>> {
        if self.data.get().is_some()
            || self.forced_spill(usize::MAX)
            || input.len() != 1
            || input[0].iter().any(|&id| id != UNBOUND)
            || patterns.len() < 2
        {
            return None;
        }
        let [key_col] = *kidx else { return None };
        if !Self::all_non_distinct_var_count_sum_avg(specs)
            || !specs.iter().any(|s| matches!(s.kind, Kind::Sum | Kind::Avg))
        {
            return None;
        }

        let pats: Vec<[Slot; 3]> = patterns.iter().map(|p| self.slots(p)).collect();
        // Every pattern must have a constant predicate and share the same subject variable.
        let Slot::Var(s_col) = pats[0][0] else { return None };
        let mut missing = false;
        let mut binary_vars: Vec<(Option<TermId>, usize)> = Vec::new();
        let mut unaries: Vec<(TermId, TermId)> = Vec::new();

        for pat in &pats {
            let Slot::Var(s) = pat[0] else { return None };
            if s != s_col {
                return None;
            }
            let pred = match pat[1] {
                Slot::Const(p) => p,
                Slot::Var(_) => return None,
            };
            match pat[2] {
                Slot::Var(o_col) => {
                    if o_col == s_col {
                        return None;
                    }
                    if pred.is_none() {
                        missing = true;
                    }
                    binary_vars.push((pred, o_col));
                }
                Slot::Const(c_opt) => {
                    match (pred, c_opt) {
                        (Some(p), Some(c)) => unaries.push((p, c)),
                        _ => missing = true,
                    }
                }
            }
        }

        // Exactly two binary edges: one binding `key_col` and one binding `val_col` (distinct predicates & vars).
        if binary_vars.len() != 2 {
            return None;
        }
        let (p_key_opt, p_val_opt, val_col) = match (binary_vars[0], binary_vars[1]) {
            ((pk, kc), (pv, vc)) if kc == key_col && vc != key_col => (pk, pv, vc),
            ((pv, vc), (pk, kc)) if kc == key_col && vc != key_col => (pk, pv, vc),
            _ => return None,
        };
        if !specs.iter().all(|s| {
            matches!(s.kind, Kind::CountAll { .. })
                || s.col == s_col
                || s.col == key_col
                || s.col == val_col
        }) {
            return None;
        }

        let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, input.len()));
        if missing {
            if let Some(tr) = tr {
                tr.finish("fused-star-empty", 0);
            }
            return Some(Vec::new());
        }
        let (Some(p_key), Some(p_val)) = (p_key_opt, p_val_opt) else {
            return Some(Vec::new());
        };
        if p_key == p_val {
            return None;
        }

        let snap = self.snap;
        // At most one key edge per (subject, group) in an RDF set, so
        // every value edge contributes at most once to any one group.
        let max_group = snap.count(Perm::Pso, &[p_val]).unwrap_or_else(|e| storage_failure(e));
        if max_group == 0 || snap.count(Perm::Pso, &[p_key]).unwrap_or_else(|e| storage_failure(e)) == 0
        {
            if let Some(tr) = tr {
                tr.finish("fused-star-empty", 0);
            }
            return Some(Vec::new());
        }
        for &(p_u, c_u) in &unaries {
            if snap.count(Perm::Pos, &[p_u, c_u]).unwrap_or_else(|e| storage_failure(e)) == 0 {
                if let Some(tr) = tr {
                    tr.finish("fused-star-empty", 0);
                }
                return Some(Vec::new());
            }
        }

        let interrupt = self.interrupt;
        let budget = self.budget;
        let nspec = specs.len();
        let group_bytes = 64 + 24 * nspec as u64;
        let bail = AtomicBool::new(false);
        let n_threads = rayon::current_num_threads().max(1);

        // When every SUM/AVG spec reads the same column (the common `COUNT + SUM/AVG` case like `lubm_agg_dept_score`),
        // workers accumulate directly into inline `IdMap<(u64, i64)>` (no per-group `Vec`, no `Option` tag check, no
        // per-row `match sp.kind`), promoting seamlessly to `Vec<(u64, Option<Num>)>` only on non-`i64` or overflow.
        let mut single_num_col: Option<usize> = None;
        let mut all_same_num_col = true;
        for sp in specs {
            if matches!(sp.kind, Kind::Sum | Kind::Avg) {
                match single_num_col {
                    None => single_num_col = Some(sp.col),
                    Some(c) if c == sp.col => {}
                    Some(_) => {
                        all_same_num_col = false;
                        break;
                    }
                }
            }
        }
        let fast_num_col = all_same_num_col.then_some(single_num_col).flatten();

        if unaries.is_empty() && fast_num_col == Some(val_col)
            && let Some(rows) = self.integer_column_groups(p_key, p_val, key_col, specs)
        {
            if let Some(tr) = tr { tr.finish("column-integer-group", rows.len()); }
            return Some(rows);
        }

        let process_window = |buf: &[(TermId, TermId)]| -> Option<Vec<IdMap<Vec<(u64, Option<Num>)>>>> {
            if buf.is_empty() || bail.load(Ordering::Relaxed) {
                return (!bail.load(Ordering::Relaxed)).then(Vec::new);
            }
            // Partition `buf` into subject-aligned slices so no subject is ever split across workers.
            let n_slices = if n_threads >= 2 && buf.len() >= FUSED_MIN_SLICE * 2 {
                n_threads.min(buf.len() / FUSED_MIN_SLICE)
            } else {
                1
            };
            let mut ranges: Vec<(usize, usize)> = Vec::with_capacity(n_slices);
            let mut lo = 0usize;
            for si in 0..n_slices {
                if lo >= buf.len() {
                    break;
                }
                let mut hi = if si + 1 == n_slices {
                    buf.len()
                } else {
                    ((buf.len() * (si + 1)) / n_slices).max(lo + 1).min(buf.len())
                };
                if hi < buf.len() {
                    let boundary_s = buf[hi - 1].0;
                    while hi < buf.len() && buf[hi].0 == boundary_s {
                        hi += 1;
                    }
                }
                ranges.push((lo, hi));
                lo = hi;
            }

            let partials: Vec<Option<IdMap<Vec<(u64, Option<Num>)>>>> = ranges
                .par_iter()
                .map(|&(start, end)| {
                    let slice = &buf[start..end];
                    let s_lo = slice[0].0;
                    let s_hi = slice[slice.len() - 1].0;
                    let mut fast_local: IdMap<(u64, i64)> = IdMap::default();
                    let mut fallback: Option<IdMap<Vec<(u64, Option<Num>)>>> = None;
                    let mut nums: IdMap<Option<Num>> = IdMap::default();
                    let mut last_num: (TermId, Option<Num>) = (UNBOUND, None);
                    let mut held = budget.map(|b| b.try_charge(0).unwrap_or_else(|e| crate::limits::over_budget(e)));

                    // Sequential `scan_from` merge cursors for optional unary filters on `s` (no per-row vtable seek).
                    let mut u_scans: Vec<_> = unaries
                        .iter()
                        .map(|&(p_u, c_u)| {
                            let mut it = snap.scan_from(Perm::Pos, &[p_u, c_u], s_lo);
                            let batch = it.next().map(|r| r.unwrap_or_else(|e| storage_failure(e)));
                            (it, batch, 0usize)
                        })
                        .collect();

                    let mut val_scan = snap.scan_from(Perm::Pso, &[p_val], s_lo);
                    let mut batch = val_scan.next().map(|r| r.unwrap_or_else(|e| storage_failure(e)));
                    let mut at = 0usize;
                    let mut extra_vals: Vec<TermId> = Vec::new();
                    let mut i = 0usize;
                    let decode_num = |num_id: TermId, nums: &mut IdMap<Option<Num>>, last: &mut (TermId, Option<Num>)| -> Option<Option<Num>> {
                        if last.0 == num_id {
                            return Some(last.1);
                        }
                        let v = if let Some(&cached) = nums.get(&num_id) {
                            cached
                        } else {
                            let mut v = None;
                            snap.with_term(num_id, &mut |t| { v = expr::term_ref_num(t); })
                                .unwrap_or_else(|e| storage_failure(e));
                            if !Self::safe_partial(v, max_group) {
                                bail.store(true, Ordering::Relaxed);
                                return None;
                            }
                            if nums.len() < super::super::MEMO_CAP {
                                nums.insert(num_id, v);
                            }
                            v
                        };
                        *last = (num_id, v);
                        Some(v)
                    };

                    let promote = |fast_local: &mut IdMap<(u64, i64)>, fallback: &mut Option<IdMap<Vec<(u64, Option<Num>)>>>| {
                        if fallback.is_none() {
                            let mut fb = IdMap::with_capacity_and_hasher(fast_local.len(), Default::default());
                            for (k, (cnt, sm)) in fast_local.drain() {
                                let states: Vec<(u64, Option<Num>)> = specs.iter().map(|sp| match sp.kind {
                                    Kind::Sum | Kind::Avg => (cnt, Some(Num::Int(sm))),
                                    _ => (cnt, None),
                                }).collect();
                                fb.insert(k, states);
                            }
                            *fallback = Some(fb);
                        }
                    };

                    let push_general = |fb: &mut IdMap<Vec<(u64, Option<Num>)>>, k_id: TermId, v_id: TermId, s: TermId, nums: &mut IdMap<Option<Num>>, last: &mut (TermId, Option<Num>), held: &mut Option<crate::Reservation>| -> bool {
                        let mut added = false;
                        let states = fb.entry(k_id).or_insert_with(|| {
                            added = true;
                            specs.iter().map(|sp| match sp.kind {
                                Kind::Sum | Kind::Avg => (0, Some(Num::Int(0))),
                                _ => (0, None),
                            }).collect()
                        });
                        for (st, sp) in states.iter_mut().zip(specs) {
                            match sp.kind {
                                Kind::CountAll { .. } | Kind::Count => st.0 += 1,
                                Kind::Sum | Kind::Avg => {
                                    st.0 += 1;
                                    if let Some(a) = st.1 {
                                        let num_id = if sp.col == val_col {
                                            v_id
                                        } else if sp.col == key_col {
                                            k_id
                                        } else {
                                            s
                                        };
                                        let Some(x) = decode_num(num_id, nums, last) else {
                                            return false;
                                        };
                                        st.1 = x.and_then(|x| expr::num_add(a, x));
                                    }
                                }
                                _ => unreachable!(),
                            }
                        }
                        if added && fb.len().is_multiple_of(4096) {
                            Self::resize(held, fb.len() as u64 * group_bytes);
                        }
                        true
                    };

                    while i < slice.len() {
                        if i.is_multiple_of(4096) {
                            if let Some(intr) = interrupt { intr.check(); }
                            if bail.load(Ordering::Relaxed) { return None; }
                        }
                        let s = slice[i].0;
                        let mut j = i + 1;
                        while j < slice.len() && slice[j].0 == s {
                            j += 1;
                        }
                        let keys_for_s = &slice[i..j];
                        i = j;

                        // Check optional unary filters on `s` via sequential POS merges.
                        let mut ok = true;
                        for (u_it, u_batch, u_at) in &mut u_scans {
                            loop {
                                let Some(b) = u_batch.as_ref() else {
                                    ok = false;
                                    break;
                                };
                                if *u_at >= b.len() {
                                    if let Some(intr) = interrupt { intr.check(); }
                                    *u_batch = u_it.next().map(|r| r.unwrap_or_else(|e| storage_failure(e)));
                                    *u_at = 0;
                                    continue;
                                }
                                let us = b.cols[2][*u_at];
                                if us < s {
                                    *u_at += 1;
                                } else if us == s {
                                    *u_at += 1;
                                    break;
                                } else {
                                    ok = false;
                                    break;
                                }
                            }
                            if !ok {
                                break;
                            }
                        }
                        if !ok {
                            continue;
                        }

                        // Advance `val_scan` directly over batch slices (no closure per row).
                        let first_v = loop {
                            let Some(b) = batch.as_ref() else { break None };
                            if at >= b.len() {
                                if bail.load(Ordering::Relaxed) { return None; }
                                if let Some(intr) = interrupt { intr.check(); }
                                batch = val_scan.next().map(|r| r.unwrap_or_else(|e| storage_failure(e)));
                                at = 0;
                                continue;
                            }
                            let vs = b.cols[1][at];
                            if vs < s {
                                at += 1;
                            } else if vs == s {
                                let vv = b.cols[2][at];
                                at += 1;
                                break Some(vv);
                            } else if vs > s_hi {
                                batch = None;
                                break None;
                            } else {
                                break None;
                            }
                        };
                        let Some(v0) = first_v else { continue };

                        // Collect any additional values for the same subject (rare; avoids `Vec` touch for 1-value subjects).
                        extra_vals.clear();
                        while let Some(b) = batch.as_ref() {
                            if at >= b.len() {
                                if let Some(intr) = interrupt { intr.check(); }
                                batch = val_scan.next().map(|r| r.unwrap_or_else(|e| storage_failure(e)));
                                at = 0;
                                continue;
                            }
                            let vs = b.cols[1][at];
                            if vs == s {
                                extra_vals.push(b.cols[2][at]);
                                at += 1;
                            } else {
                                if vs > s_hi {
                                    batch = None;
                                }
                                break;
                            }
                        }

                        for (ki, &(_, k_id)) in keys_for_s.iter().enumerate() {
                            if ki != 0 && ki.is_multiple_of(256) && let Some(intr) = interrupt { intr.check(); }
                            for idx in 0..=extra_vals.len() {
                                if idx != 0 && idx.is_multiple_of(4096) && let Some(intr) = interrupt { intr.check(); }
                                let v_id = if idx == 0 { v0 } else { extra_vals[idx - 1] };
                                if let Some(col) = fast_num_col && fallback.is_none() {
                                    let num_id = if col == val_col {
                                        v_id
                                    } else if col == key_col {
                                        k_id
                                    } else {
                                        s
                                    };
                                    let x = decode_num(num_id, &mut nums, &mut last_num)?;
                                    if let Some(Num::Int(iv)) = x {
                                        let mut added = false;
                                        let entry = fast_local.entry(k_id).or_insert_with(|| {
                                            added = true;
                                            (0, 0)
                                        });
                                        if let Some(sum) = entry.1.checked_add(iv) {
                                            entry.0 += 1;
                                            entry.1 = sum;
                                            if added && fast_local.len().is_multiple_of(4096) {
                                                Self::resize(&mut held, fast_local.len() as u64 * group_bytes);
                                            }
                                            continue;
                                        }
                                    }
                                    promote(&mut fast_local, &mut fallback);
                                } else if fallback.is_none() {
                                    promote(&mut fast_local, &mut fallback);
                                }
                                let fb = fallback.as_mut().unwrap();
                                if !push_general(fb, k_id, v_id, s, &mut nums, &mut last_num, &mut held) {
                                    return None;
                                }
                            }
                        }
                    }

                    if let Some(fb) = fallback {
                        return Some(fb);
                    }
                    let mut out = IdMap::with_capacity_and_hasher(fast_local.len(), Default::default());
                    for (k, (cnt, sm)) in fast_local {
                        let states: Vec<(u64, Option<Num>)> = specs.iter().map(|sp| match sp.kind {
                            Kind::Sum | Kind::Avg => (cnt, Some(Num::Int(sm))),
                            _ => (cnt, None),
                        }).collect();
                        out.insert(k, states);
                    }
                    Some(out)
                })
                .collect();

            if bail.load(Ordering::Relaxed) || partials.iter().any(Option::is_none) {
                return None;
            }
            Some(partials.into_iter().flatten().collect())
        };

        // Double-buffered window reading: overlap reading the next `PSO(p_key)` window with parallel processing
        // of the current window via `rayon::join`.
        let mut key_scan = snap.scan(Perm::Pso, &[p_key]);
        let mut carry: Vec<(TermId, TermId)> = Vec::new();
        let read_next_window = |scan: &mut Box<dyn Iterator<Item = Result<crate::model::TripleBatch, std::io::Error>> + '_>, carry: &mut Vec<(TermId, TermId)>| -> Vec<(TermId, TermId)> {
            let mut buf = Vec::with_capacity(FUSED_WINDOW_ROWS);
            buf.append(carry);
            while buf.len() < FUSED_WINDOW_ROWS {
                if bail.load(Ordering::Relaxed) {
                    break;
                }
                self.check();
                let Some(next_b) = scan.next() else { break };
                let b = next_b.unwrap_or_else(|e| storage_failure(e));
                for i in 0..b.len() {
                    buf.push((b.cols[1][i], b.cols[2][i]));
                }
                if buf.len() >= FUSED_WINDOW_ROWS {
                    let last_s = buf.last().unwrap().0;
                    let mut split = buf.len();
                    while split > 0 && buf[split - 1].0 == last_s {
                        split -= 1;
                    }
                    if split == 0 {
                        continue;
                    }
                    carry.extend_from_slice(&buf[split..]);
                    buf.truncate(split);
                    break;
                }
            }
            buf
        };

        let mut all_partials: Vec<IdMap<Vec<(u64, Option<Num>)>>> = Vec::new();
        let mut cur = read_next_window(&mut key_scan, &mut carry);
        while !cur.is_empty() {
            self.check();
            if bail.load(Ordering::Relaxed) {
                return None;
            }
            let (part, next) = if n_threads >= 2 {
                // Keep `key_scan` (`!Send`) on the calling thread while workers process `cur` in parallel.
                let mut part = None;
                let mut next = Vec::new();
                rayon::in_place_scope(|s| {
                    s.spawn(|_| {
                        part = Some(process_window(&cur));
                    });
                    next = read_next_window(&mut key_scan, &mut carry);
                });
                (part.unwrap(), next)
            } else {
                (process_window(&cur), read_next_window(&mut key_scan, &mut carry))
            };
            all_partials.extend(part?);
            cur = next;
        }

        let rows = self.merge_and_materialize_exact_num_groups(all_partials, key_col, specs);
        if let Some(tr) = tr {
            tr.finish("fused-star-group", rows.len());
        }
        Some(rows)
    }
}

#[cfg(test)]
mod tests {
    use crate::model::{Perm, TermId, TripleBatch};
    use crate::storage::{Dictionary, Snapshot, StorageError};
    use crate::{query_with, Options, QueryResult};
    use std::collections::HashMap;
    use triplelight_rdf::{Literal, NamedNode, Term, TermRef};

    struct MemSnap {
        terms: Vec<Term>,
        ids: HashMap<Term, TermId>,
        by_perm: Vec<(Perm, Vec<[TermId; 3]>)>,
    }

    impl MemSnap {
        fn new(triples: Vec<(Term, Term, Term)>) -> Self {
            let mut terms = Vec::new();
            let mut ids = HashMap::new();
            let mut intern = |t: Term| -> TermId {
                if let Some(&id) = ids.get(&t) { return id; }
                let id = TermId((terms.len() + 1) as u64);
                ids.insert(t.clone(), id);
                terms.push(t);
                id
            };
            let raw: Vec<[TermId; 3]> = triples.into_iter().map(|(s, p, o)| [intern(s), intern(p), intern(o)]).collect();
            let by_perm = Perm::ALL.into_iter().map(|perm| {
                let o = perm.order();
                let mut rows: Vec<[TermId; 3]> = raw.iter().map(|r| [r[o[0]], r[o[1]], r[o[2]]]).collect();
                rows.sort();
                rows.dedup();
                (perm, rows)
            }).collect();
            Self { terms, ids, by_perm }
        }
        fn range(&self, perm: Perm, prefix: &[TermId]) -> &[[TermId; 3]] {
            let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            &rows[lo..hi]
        }
    }

    impl Dictionary for MemSnap {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> { Ok(self.ids.get(term).copied()) }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> { Ok(self.terms[(id.0 - 1) as usize].clone()) }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            f(self.terms[(id.0 - 1) as usize].as_ref());
            Ok(())
        }
    }

    impl Snapshot for MemSnap {
        fn scan<'a>(&'a self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
            let mut batch = TripleBatch::default();
            for r in self.range(perm, prefix) {
                for (i, &id) in r.iter().enumerate() { batch.cols[i].push(id); }
            }
            Box::new(std::iter::once(Ok(batch)))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> { Ok(self.range(perm, prefix).len() as u64) }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            let rows = self.range(perm, prefix);
            let k = prefix.len();
            let idx = rows.partition_point(|r| r[k] < target);
            Ok(rows.get(idx).map(|r| r[k]))
        }
    }

    fn iri(s: &str) -> Term { Term::NamedNode(NamedNode::new_unchecked(s)) }
    fn sorted_rows(res: QueryResult) -> Vec<Vec<Option<Term>>> {
        let QueryResult::Solutions { mut rows, .. } = res else { panic!("expected solutions") };
        rows.sort_by_key(|r| format!("{r:?}"));
        rows
    }

    #[test]
    fn grouped_filters_need_bindings_from_the_patterns() {
        let text = |s: &str| Term::from(Literal::new_simple_literal(s));
        let number = |i: i64| Some(Term::from(Literal::from(i)));
        let snap = MemSnap::new(["a", "b"].into_iter().map(|s| (iri("urn:g"), iri("urn:v"), text(s))).collect());
        let both = ["a", "b"].map(|s| vec![Some(text(s)), number(2), number(2), number(1)]);
        let first = vec![Some(text("a")), number(1), number(1), number(1)];
        for (expr, want) in [
            ("?x < ?missing", vec![]),
            ("BOUND(?missing)", vec![]),
            ("?x < ?y && BOUND(?missing)", vec![]),
            ("!BOUND(?missing)", both.to_vec()),
            ("?x < ?y || ?x < ?missing", vec![first.clone()]),
            ("?x < ?y && !BOUND(?missing)", vec![first.clone()]),
            ("?x < ?y", vec![first]),
        ] {
            let q = format!("SELECT ?x (COUNT(*) AS ?n) (COUNT(DISTINCT ?y) AS ?d) (COUNT(DISTINCT ?j) AS ?k)
                WHERE {{ ?j <urn:v> ?x . ?j <urn:v> ?y FILTER ({expr}) }} GROUP BY ?x");
            for opts in [Options::default(), Options { general_group: true, count_pushdown: false, ..Options::default() }] {
                assert_eq!(sorted_rows(query_with(&snap, &q, &opts).unwrap()), want, "{expr}");
            }
        }
    }

    #[test]
    fn fused_star_group_matches_general_with_multivalued_unary_and_float_bailout() {
        let p_dept = iri("http://ex.org/dept");
        let p_score = iri("http://ex.org/score");
        let p_type = iri("http://ex.org/type");
        let t_student = iri("http://ex.org/Student");
        let mut triples = Vec::new();
        for i in 0..300usize {
            let s = iri(&format!("http://ex.org/s{i}"));
            let d1 = iri(&format!("http://ex.org/d{}", i % 10));
            triples.push((s.clone(), p_dept.clone(), d1));
            if i % 7 == 0 {
                triples.push((s.clone(), p_dept.clone(), iri(&format!("http://ex.org/d{}", (i + 3) % 10))));
            }
            if i % 5 != 0 {
                triples.push((s.clone(), p_score.clone(), Literal::from((i * 3) as i64).into()));
            }
            if i % 11 == 0 {
                triples.push((s.clone(), p_score.clone(), Literal::from((i + 1) as i64).into()));
            }
            if i % 3 != 0 {
                triples.push((s, p_type.clone(), t_student.clone()));
            }
        }
        let snap = MemSnap::new(triples.clone());
        let fast = Options::default();
        let general = Options { general_group: true, count_pushdown: false, ..Options::default() };

        for q in [
            "SELECT ?d (COUNT(?s) AS ?n) (SUM(?sc) AS ?sum) (AVG(?sc) AS ?avg) WHERE { ?s <http://ex.org/dept> ?d . ?s <http://ex.org/score> ?sc } GROUP BY ?d",
            "SELECT ?d (COUNT(?s) AS ?n) (AVG(?sc) AS ?avg) WHERE { ?s <http://ex.org/type> <http://ex.org/Student> . ?s <http://ex.org/dept> ?d . ?s <http://ex.org/score> ?sc } GROUP BY ?d",
            "SELECT ?d (COUNT(?s) AS ?n) (AVG(?sc) AS ?avg) WHERE { ?s <http://ex.org/dept> ?d . ?s <http://ex.org/score> ?sc . FILTER(?sc >= 100) } GROUP BY ?d",
        ] {
            let got = sorted_rows(query_with(&snap, q, &fast).unwrap());
            let want = sorted_rows(query_with(&snap, q, &general).unwrap());
            assert_eq!(got, want, "query mismatch: {q}");
            assert!(!got.is_empty());
        }

        // Adding a double literal forces clean bail-out to exact serial folding.
        triples.push((iri("http://ex.org/s1"), p_score, Literal::from(1.5f64).into()));
        let float_snap = MemSnap::new(triples);
        let q = "SELECT ?d (COUNT(?s) AS ?n) (AVG(?sc) AS ?avg) WHERE { ?s <http://ex.org/dept> ?d . ?s <http://ex.org/score> ?sc } GROUP BY ?d";
        assert_eq!(
            sorted_rows(query_with(&float_snap, q, &fast).unwrap()),
            sorted_rows(query_with(&float_snap, q, &general).unwrap()),
        );
    }

    #[test]
    fn checked_sum_does_not_depend_on_parallel_slice_boundaries() {
        let mut triples = Vec::new();
        for i in 0..8192 {
            let subject = iri(&format!("urn:s{i:04}"));
            let value = match i { 4095 => -1, 4096 => i64::MAX, 4097 => 1, _ => 0 };
            triples.push((subject.clone(), iri("urn:key"), iri("urn:group")));
            triples.push((subject, iri("urn:val"), Literal::from(value).into()));
        }
        let snap = MemSnap::new(triples);
        let q = "SELECT ?k (SUM(?v) AS ?sum) WHERE { ?s <urn:key> ?k . ?s <urn:val> ?v } GROUP BY ?k";
        let want = sorted_rows(query_with(&snap, q, &Options { general_group: true, ..Options::default() }).unwrap());
        assert_eq!(want[0][1], Some(Literal::from(i64::MAX).into()));
        for threads in [1, 2] {
            let pool = rayon::ThreadPoolBuilder::new().num_threads(threads).build().unwrap();
            let got = pool.install(|| sorted_rows(query_with(&snap, q, &Options::default()).unwrap()));
            assert_eq!(got, want);
        }
    }

    #[test]
    fn eliding_solution_sets_preserves_group_slices_across_thread_counts() {
        let snap = MemSnap::new((0..super::super::PARALLEL_COUNT_THRESHOLD + 1).map(|i| {
            (iri(&format!("urn:s{i}")), iri("urn:group"), Literal::from((i % 67) as i64).into())
        }).collect());
        let serial = rayon::ThreadPoolBuilder::new().num_threads(1).build().unwrap();
        let parallel = rayon::ThreadPoolBuilder::new().num_threads(2).build().unwrap();
        for (keys, extra) in [
            ("?g", ""),
            ("?s ?g", "(COUNT(*) AS ?all)"),
            ("?g", "(COUNT(?s) AS ?bound)"),
            ("?g", "(SUM(?g) AS ?sum)"),
        ] {
            let q = format!("SELECT {keys} (COUNT(DISTINCT *) AS ?d) {extra}
                WHERE {{ ?s <urn:group> ?g FILTER(BOUND(?s)) }} GROUP BY {keys} OFFSET 5 LIMIT 17");
            let run = |general_group| {
                let opts = Options { general_group, count_pushdown: false, ..Options::default() };
                let QueryResult::Solutions { rows, .. } = query_with(&snap, &q, &opts).unwrap()
                    else { panic!("expected solutions") };
                rows
            };
            let expected = serial.install(|| run(true));
            assert_eq!(expected.len(), 17);
            assert_eq!(serial.install(|| run(false)), expected, "{q}");
            assert_eq!(parallel.install(|| run(false)), expected, "{q}");
        }
    }

    #[test]
    fn parallel_exact_sum_avg_flat_matches_general_above_threshold() {
        let p_dept = iri("http://ex.org/dept");
        let p_score = iri("http://ex.org/score");
        let mut triples = Vec::new();
        for i in 0..(super::super::PARALLEL_COUNT_THRESHOLD + 200) {
            let s = iri(&format!("http://ex.org/s{i}"));
            triples.push((s.clone(), p_dept.clone(), iri(&format!("http://ex.org/d{}", i % 8))));
            triples.push((s, p_score.clone(), Literal::from((i % 97) as i64).into()));
        }
        let snap = MemSnap::new(triples);
        let q = "SELECT ?d (COUNT(?s) AS ?n) (SUM(?sc) AS ?sum) (AVG(?sc) AS ?avg) WHERE { ?s <http://ex.org/dept> ?d . ?s <http://ex.org/score> ?sc . FILTER(?sc >= 10) } GROUP BY ?d";
        let got = sorted_rows(query_with(&snap, q, &Options::default()).unwrap());
        let want = sorted_rows(query_with(&snap, q, &Options { general_group: true, count_pushdown: false, ..Options::default() }).unwrap());
        assert_eq!(got, want);
        assert_eq!(got.len(), 8);
    }
}
