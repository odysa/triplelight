//! Flat BGP execution and optional wide-table access.
use super::{Bgp, Selection, table_plan};
use crate::*;
use std::time::Instant;
use triplelight_core::wide::{TableCatalog, TableId};

/// Keep first-seen order and every duplicate of a successful binding.
fn retain_selected(rows: &mut Vec<TermId>, width: usize, (slot, mut test): Selection<'_>) {
    let mut end = 0;
    for at in (0..rows.len()).step_by(width) {
        if test(rows[at + slot]) {
            if end != at { rows.copy_within(at..at + width, end) }
            end += width;
        }
    }
    rows.truncate(end);
}

/// Compile a full-width projection into independent row swaps. Each
/// swap puts one slot at its final destination, so a cycle of length n
/// takes n-1 swaps. Repeated selectors require the ordinary gather.
fn projection_swaps(columns: &[usize]) -> Option<Vec<(usize, usize)>> {
    let mut destination = vec![usize::MAX; columns.len()];
    for (to, &from) in columns.iter().enumerate() {
        if destination[from] != usize::MAX { return None }
        destination[from] = to;
    }
    let mut swaps = Vec::new();
    for i in 0..columns.len() {
        while destination[i] != i {
            let j = destination[i];
            swaps.push((i, j));
            destination.swap(i, j);
        }
    }
    Some(swaps)
}

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    /// The first, explicitly forced physical path. It unions every matching table
    /// with the ordinary BGP restricted to subjects absent from those tables.
    /// The residual's first join step still scans an index; after that step its
    /// subject filter prevents another expensive join on already covered rows.
    fn evaluate_wide<G: Snapshot + ?Sized>(
        &self,
        snap: &G,
        catalog: &dyn TableCatalog,
        star: &table_plan::Star,
        tables: &[TableId],
        patterns: &[[Slot; 3]],
        input: Vec<TermId>,
        filters: &[(&Expression, Vec<usize>)],
        ranges: &range::Ranges,
        whole_bgp: bool,
        table_ranges: Option<Vec<Option<(TermId, TermId)>>>,
        mut trace: Option<&mut plan_trace::Trace>,
    ) -> Vec<TermId> {
        let width = self.vars.len();
        let bound: HashSet<usize> = std::iter::once(star.subject_slot)
            .chain(star.columns.iter().filter_map(|(_, object)| match object {
                Slot::Var(slot) => Some(*slot),
                Slot::Const(_) => None,
            }))
            .collect();
        let predicates: Vec<TermId> = star.columns.iter().map(|(p, _)| *p).collect();
        let table_ranges = table_ranges.unwrap_or_else(|| self.table_intervals(&star.columns, filters));
        let mut numeric_memo: crate::id_hash::IdMap<Option<expr::Num>> = crate::id_hash::IdMap::default();
        let mut out = Vec::new();
        let mut flat = Vec::new();
        let started = trace.as_ref().map(|_| Instant::now());
        let mut scanned = 0u64;
        let mut emitted = 0u64;
        let mut bytes = 0u64;
        for &table in tables {
            let mut scan = catalog.scan(table, &predicates, &table_ranges);
            while let Some(batch) = scan.next_batch() {
                self.check();
                let batch = batch.unwrap_or_else(|error| storage_failure(error));
                self.fits(
                    (out.len().saturating_add(batch.len().saturating_mul(width)) as u64)
                        .saturating_mul(8),
                );
                flat.clear();
                flat.reserve(batch.len().saturating_mul(width));
                for row in 0..batch.len() {
                    let base = flat.len();
                    flat.resize(base + width, UNBOUND);
                    flat[base + star.subject_slot] = batch.subjects[row];
                    for (column, &(_, object)) in star.columns.iter().enumerate() {
                        if let Slot::Var(slot) = object {
                            flat[base + slot] = batch.values[column][row];
                        }
                    }
                }
                self.fits((out.len().saturating_add(flat.len()) as u64).saturating_mul(8));
                self.apply_filters(
                    &mut flat,
                    width,
                    filters,
                    &bound,
                    &mut vec![false; filters.len()],
                    &mut numeric_memo,
                );
                out.extend_from_slice(&flat);
            }
            let counters = scan.counters();
            scanned += counters.subjects_scanned;
            emitted += counters.rows_emitted;
            bytes += counters.bytes_read;
        }
        if let (Some(trace), Some(started)) = (trace.as_deref_mut(), started) {
            trace.note("tables", tables.len());
            trace.note("star_patterns", star.pattern_indices.len());
            trace.note("table_ranges", table_ranges.iter().filter(|r| r.is_some()).count());
            trace.note("table_subjects", scanned);
            trace.note("table_bytes", bytes);
            trace.step(
                None,
                "wide",
                1,
                emitted as usize,
                out.len() / width,
                started,
            );
        }

        // Every selected type-group table contains every predicate observed for
        // its subjects, and `tables` includes every table with the full star
        // schema. If every subject with one star predicate is in some table,
        // every matching subject is in a selected table; no residual can match.
        if predicates.iter().any(|&p| catalog.covers_all_subjects(p)) {
            return out;
        }

        // The table partition is subject-disjoint. Keep the index BGP's ordinary
        // access order, but prune covered subjects as soon as the first pattern
        // binds them so the following patterns do not redo their joins.
        let bgp = Bgp {
            snap,
            w: width,
            ranges: (!ranges.is_empty()).then_some(ranges),
            sorted_probe: self.sorted_probe,
            interrupt: self.interrupt,
            budget: self.budget,
        };
        let mut applied = vec![false; filters.len()];
        let mut pruned = false;
        let mut post = |rows: &mut Vec<TermId>, available: &HashSet<usize>| {
            if !pruned && available.contains(&star.subject_slot) {
                let mut kept = Vec::with_capacity(rows.len());
                for row in rows.chunks_exact(width) {
                    if !tables
                        .iter()
                        .any(|&table| catalog.member(table, row[star.subject_slot]))
                    {
                        kept.extend_from_slice(row);
                    }
                }
                *rows = kept;
                pruned = true;
            }
            self.apply_filters(
                rows,
                width,
                filters,
                available,
                &mut applied,
                &mut numeric_memo,
            );
        };
        let initial = vec![vec![UNBOUND; width]];
        // A partial star is renumbered locally. Its pattern IDs do not match
        // the full BGP trace, so omit per-pattern residual trace in that case.
        let residual = match self.planned_order_est(patterns, &initial, ranges, whole_bgp && trace.is_some()) {
            Some((order, estimates)) => {
                if let Some(trace) = trace.as_deref_mut().filter(|_| whole_bgp) {
                    trace.planned(&order, estimates);
                }
                bgp.eval_order(patterns, &order, input, &mut post, trace.as_deref_mut().filter(|_| whole_bgp))
            }
            None => bgp.eval_greedy(patterns, &[], input, &mut post, trace.filter(|_| whole_bgp)),
        };
        self.fits((out.len().saturating_add(residual.len()) as u64).saturating_mul(8));
        out.extend(residual);
        out
    }

    /// `eval_bgp_slots` for a query with at least one variable, as one flat buffer of rows (`vars.len()` IDs each),
    /// so a consumer that reads the rows once (`agg::flat`) skips building a `Row` per solution.
    pub(crate) fn eval_bgp_flat(
        &self,
        patterns: &[TriplePattern],
        rows: Vec<Row>,
        filters: &[(&Expression, Vec<usize>)],
    ) -> Vec<TermId> {
        self.eval_flat(patterns, rows, filters, false, None)
    }

    /// A unary test on a guaranteed bound column of a triple-term-free
    /// BGP starting from the empty mapping. Retain producer order.
    pub(crate) fn select_bgp_keys(
        &self, patterns: &[TriplePattern], key: usize, test: impl FnMut(TermId) -> bool,
    ) -> Vec<TermId> {
        phase::bgp(|| self.eval_flat(patterns, vec![self.empty_row()], &[], false, Some((key, Box::new(test)))))
    }

    fn eval_flat(
        &self,
        patterns: &[TriplePattern],
        rows: Vec<Row>,
        filters: &[(&Expression, Vec<usize>)],
        sample: bool,
        mut selection: Option<Selection<'_>>,
    ) -> Vec<TermId> {
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        let mut tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, rows.len()));
        // A constant absent from the dictionary can never match.
        if rows.is_empty()
            || pats
                .iter()
                .any(|p| p.iter().any(|s| matches!(s, Slot::Const(None))))
        {
            if let Some(tr) = tr {
                tr.finish("empty", 0)
            }
            return Vec::new();
        }
        let w = self.vars.len();
        let unbound_start = rows.len() == 1 && rows[0].iter().all(|&x| x == UNBOUND);
        let ranges = self.object_ranges(patterns, &pats, filters, &rows[0]);
        let flat: Vec<TermId> = rows.concat();
        // Numeric literals often flow through multiple range predicates in the same BGP. Keep decoded
        // values for the whole BGP instead of resolving and parsing them again for every predicate.
        let mut numeric_filter_memo: crate::id_hash::IdMap<Option<expr::Num>> = crate::id_hash::IdMap::default();
        if let Some(tr) = tr.as_mut() {
            tr.note("ranges", ranges.len());
            tr.note("filters", filters.len())
        }
        let (mut out, strategy) = on_data!(self, |g| {
            let bgp = bgp::Bgp {
                snap: g,
                w,
                ranges: (!ranges.is_empty()).then_some(&ranges),
                sorted_probe: self.sorted_probe,
                interrupt: self.interrupt,
                budget: self.budget,
            };
            // A zero-row pushed range already proves this BGP empty. Automatic table
            // selection cannot improve it, and even catalog lookup matters at this scale.
            let consider_table = self.force_wide_tables
                || (self.auto_wide_tables && !ranges.values().any(|range| range.rows == 0));
            let candidate = consider_table.then(|| g.wide_tables()).flatten()
                // Most BGPs cannot touch any built table. Avoid star recognition and
                // catalog lookup when none of their fixed predicates is a table column.
                .filter(|catalog| pats.iter().any(|pattern| match pattern[1] {
                    Slot::Const(Some(predicate)) => catalog.has_predicate(predicate),
                    _ => false,
                }))
                .and_then(|catalog| {
                    table_plan::recognize_stars(&pats, unbound_start).into_iter().find_map(|star| {
                        // An automatic table can answer only a complete two-pattern star.
                        // Reject other shapes before probing the catalog or proving intervals.
                        if !self.force_wide_tables && (star.pattern_indices.len() != pats.len()
                            || star.pattern_indices.len() != 2
                            || !star.columns.iter().all(|(_, object)| matches!(object, Slot::Var(_)))
                            || !self.range_reorderable.contains(&(patterns.as_ptr() as usize))) {
                            return None;
                        }
                        let tables = catalog.tables_with(&star.predicates);
                        if tables.is_empty() { return None }
                        let mut intervals = None;
                        if !self.force_wide_tables {
                            let index_start_rows = star.columns.iter().filter_map(|&(predicate, object)| {
                                let Slot::Var(slot) = object else { return None };
                                Some(ranges.get(&(predicate, slot)).map_or_else(
                                    || g.count(Perm::Pso, &[predicate]).unwrap_or_else(|e| storage_failure(e)),
                                    |range| range.rows,
                                ))
                            }).min().unwrap_or(0);
                            // The provisional 4% selectivity gate can reject an index plan
                            // without the extra dictionary and interval work. In particular,
                            // an empty pushed range has zero rows and needs no table proof.
                            let subjects = tables.iter().fold(0u64, |n, &table| {
                                n.saturating_add(catalog.meta(table).subjects)
                            });
                            if subjects == 0 || (index_start_rows as f64) < 0.04 * subjects as f64 {
                                return None;
                            }
                            let bounds = self.table_intervals(&star.columns, filters);
                            if !bounds.iter().any(Option::is_some) { return None }
                            if !table_plan::select_auto(catalog, &star, &tables, index_start_rows, &bounds) {
                                return None;
                            }
                            intervals = Some(bounds);
                        }
                        Some((star, tables, catalog, intervals))
                    })
                });
            if let Some((star, tables, catalog, intervals)) = candidate {
                let star_pats: Vec<_> = star.pattern_indices.iter().map(|&i| pats[i]).collect();
                let mut out = self.evaluate_wide(
                    g, catalog, &star, &tables, &star_pats, flat, filters, &ranges,
                    star_pats.len() == pats.len(), intervals,
                    tr.as_mut(),
                );
                if star_pats.len() != pats.len() && !out.is_empty() {
                    let remaining: Vec<_> = pats.iter().enumerate()
                        .filter_map(|(i, pat)| (!star.pattern_indices.contains(&i)).then_some(*pat))
                        .collect();
                    let bound: HashSet<usize> = std::iter::once(star.subject_slot)
                        .chain(star.columns.iter().filter_map(|(_, object)| match object {
                            Slot::Var(slot) => Some(*slot),
                            Slot::Const(_) => None,
                        }))
                        .collect();
                    let mut applied: Vec<bool> = filters.iter()
                        .map(|(_, vs)| vs.iter().all(|slot| bound.contains(slot)))
                        .collect();
                    let mut post = |rows: &mut Vec<TermId>, available: &HashSet<usize>| {
                        self.apply_filters(rows, w, filters, available, &mut applied, &mut numeric_filter_memo)
                    };
                    // The remaining patterns extend the table-produced rows
                    // through the ordinary indexes, preserving their joins.
                    out = bgp.eval_greedy(&remaining, &[], out, &mut post, None);
                }
                (out, if self.force_wide_tables { "wide-forced" } else { "wide-auto" })
            } else if self.wcoj
                && unbound_start
                && pats.len() >= 3
                && pats.iter().all(pattern::no_repeated_var)
                && pattern::cyclic(&pats)
            {
                let given = self.variable_order(&pats);
                let t = tr.as_mut().map(|tr| {
                    tr.note(
                        "var_order",
                        given.as_deref().map_or_else(
                            || "default".to_string(),
                            |o| plan_trace::var_names(o, &self.vars),
                        ),
                    );
                    std::time::Instant::now()
                });
                let mut out = bgp.leapfrog(&pats, &flat, given);
                let joined = out.len() / w;
                if !filters.is_empty() {
                    let all: HashSet<usize> = (0..w).collect();
                    self.apply_filters(
                        &mut out,
                        w,
                        filters,
                        &all,
                        &mut vec![false; filters.len()],
                        &mut numeric_filter_memo,
                    )
                }
                if let (Some(tr), Some(t)) = (tr.as_mut(), t) {
                    tr.step(None, "leapfrog", 1, joined, out.len() / w, t)
                }
                (out, "leapfrog")
            } else {
                let projection = self.projected_bgp.as_ref()
                    .filter(|p| unbound_start && p.matches(patterns));
                let distinct = projection.filter(|_| self.budget.is_none())
                    .and_then(|p| p.witnesses(&pats, w, |name| self.vars.get(name).copied()));
                let mut applied = vec![false; filters.len()];
                let mut filter = |rows: &mut Vec<TermId>, bound: &HashSet<usize>| {
                    self.apply_filters(
                        rows,
                        w,
                        filters,
                        bound,
                        &mut applied,
                        &mut numeric_filter_memo,
                    );
                };
                let mut post = super::Consumer { filter: (!filters.is_empty()).then_some(&mut filter), distinct };
                let result = if unbound_start && selection.is_none()
                    && post.filter.is_none() && post.distinct.is_none()
                    && (self.budget.is_none() || self.stats.is_none())
                    && let Some(result) = bgp.filtered_edge(&pats, &flat, tr.as_mut())
                {
                    result
                } else if let Some((order, est)) = self.planned_order_est(&pats, &rows, &ranges, tr.is_some()) {
                    if let Some(tr) = tr.as_mut() {
                        tr.planned(&order, est)
                    }
                    (
                        bgp.eval_order_with(&pats, &order, flat, &mut post, &mut selection, tr.as_mut()),
                        "planner",
                    )
                } else {
                    let leaves = projection.filter(|_| !filters.is_empty()).map_or_else(Vec::new, |p| {
                        p.leaves(&pats, |name| self.vars.get(name).copied())
                    });
                    (bgp.eval_greedy_with(&pats, &leaves, sample, flat, &mut post, &mut selection, tr.as_mut()), "greedy")
                };
                if let (Some(state), Some(tr)) = (post.distinct, tr.as_mut()) {
                    state.explain(tr);
                }
                result
            }
        });
        // Wide tables, leapfrog and unsupported scans preserve their
        // ordinary order. Filter before converting the flat IDs to rows.
        if let Some(filter) = selection {
            let _input = self.reserve(out.capacity() as u64 * 8);
            retain_selected(&mut out, w, filter);
            if let Some(tr) = tr.as_mut() { tr.note("path_selection", "late") }
            self.check();
        }
        if let Some(tr) = tr {
            tr.finish(strategy, out.len() / w)
        }
        out
    }

    /// With a single empty input, a complete binding identifies one
    /// matching triple per pattern. The stored RDF graph is a set, so
    /// even a repeated pattern cannot multiply that binding. A filter
    /// can only remove solutions. Extra unbound projection slots are fine.
    /// Leave graph views and internal witnesses to ordinary deduplication.
    pub(crate) fn unique_bgp_rows(&self, patterns: &[TriplePattern], projection: Option<&[Variable]>) -> bool {
        if self.data.get().is_some() { return false }
        let kept = projection.map(|vars| {
            let mut slots = vec![false; self.vars.len()];
            for v in vars { slots[self.var(v)] = true }
            slots
        });
        let visible = |v: &Variable| {
            !sparql::is_internal_variable(v.as_str())
                && kept.as_ref().is_none_or(|slots| slots[self.var(v)])
        };
        let identified = |tp: &TermPattern| match tp {
            TermPattern::Variable(v) => visible(v),
            TermPattern::NamedNode(_) | TermPattern::Literal(_) => true,
            TermPattern::BlankNode(_) => false,
            #[cfg(feature = "rdf-12")]
            TermPattern::Triple(_) => false,
        };
        patterns.iter().all(|t| {
            identified(&t.subject) && identified(&t.object)
                && !matches!(&t.predicate, NamedNodePattern::Variable(v) if !visible(v))
        })
    }

    /// Zero-explosion flat fast path for `SELECT` over `[Slice] -> [Distinct|Reduced] -> Project -> (Bgp | Filter(Bgp))`
    /// on the default graph: evaluates the BGP directly into a flat `Vec<TermId>` and projects into `IdSolutions`
    /// without materializing `Vec<Row>`.
    pub(crate) fn try_flat_select(&self, pattern: &GraphPattern, vars: &[Variable]) -> Option<IdSolutions> {
        if self.data.get().is_some() || self.vars.is_empty() { return None }
        let (slice_node, slice_bounds, after_slice) = match pattern {
            GraphPattern::Slice { inner, start, length } => (Some(pattern), Some((*start, *length)), inner.as_ref()),
            _ => (None, None, pattern),
        };
        let (distinct_node, after_distinct) = match after_slice {
            GraphPattern::Distinct { inner } | GraphPattern::Reduced { inner } => (Some(after_slice), inner.as_ref()),
            _ => (None, after_slice),
        };
        let GraphPattern::Project { inner: proj_inner, .. } = after_distinct else { return None };
        let (filter_node, bgp_node, patterns, filter_expr) = match proj_inner.as_ref() {
            GraphPattern::Bgp { patterns } => (None, proj_inner.as_ref(), patterns.as_slice(), None),
            GraphPattern::Filter { expr, inner } => match inner.as_ref() {
                GraphPattern::Bgp { patterns } => (Some(proj_inner.as_ref()), inner.as_ref(), patterns.as_slice(), Some(expr)),
                _ => return None,
            },
            _ => return None,
        };
        if !triple_term_free(patterns) { return None }
        // Keep `eval_slice`'s early-stopping `first_matches` scan for an unordered LIMIT over a single-pattern BGP.
        if slice_bounds.is_some_and(|(_, l)| l.is_some())
            && distinct_node.is_none()
            && filter_expr.is_none()
            && patterns.len() == 1
        {
            return None;
        }
        let early = match filter_expr {
            None => Vec::new(),
            Some(expr) => {
                // `eval_filter` rewrites `?a = ?b` over non-literals into a join; leave those to it.
                if conjuncts(expr).iter().any(|c| self.unifiable_equality(c, patterns).is_some()) {
                    return None;
                }
                let (early, late) = self.pushed_filters(expr, bgp_node);
                if early.is_empty() || !late.is_empty() {
                    return None;
                }
                early
            }
        };

        self.check();
        let slice_op = slice_node.map(|n| plan_trace::operator(n, 1));
        let distinct_op = distinct_node.map(|n| plan_trace::operator(n, 1));
        let project_op = plan_trace::operator(after_distinct, 1);
        let filter_op = filter_node.map(|n| plan_trace::operator(n, 1));
        let bgp_op = plan_trace::operator(bgp_node, 1);

        let w = self.vars.len();
        let idx: Vec<usize> = vars.iter().map(|v| self.var(v)).collect();
        let (start, length) = slice_bounds.unwrap_or((0, None));

        // Single-variable star projection (e.g. WatDiv C3): intersect center candidates and multiply leaf
        // range counts without materializing any leaf columns.
        if early.is_empty() && idx.len() == 1 && patterns.len() >= 2 && !self.force_wide_tables {
            let proj_slot = idx[0];
            let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
            let unary = w == 1 && pats.iter().all(|p| super::unary_key(p, proj_slot).is_some());
            if unary || (pats.iter().all(pattern::no_repeated_var)
                && pats.iter().all(|p| matches!(p[1], Slot::Const(_)))
                && pattern::star_center(&pats) == Some(proj_slot))
            {
                let missing = pats.iter().flatten().any(|s| matches!(s, Slot::Const(None)));
                let tr = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));
                let all_ids = if missing {
                    Vec::new()
                } else {
                    let join = Bgp {
                        snap: self.snap,
                        w,
                        ranges: None,
                        sorted_probe: self.sorted_probe,
                        interrupt: self.interrupt,
                        budget: self.budget,
                    };
                    phase::bgp(|| join.project_star_center(&pats, proj_slot, distinct_node.is_some()))
                };
                if let Some(tr) = tr {
                    tr.finish(if missing { "empty" } else { "project-star-center" }, all_ids.len());
                }
                let total_rows = all_ids.len();
                bgp_op.finish(total_rows);
                if let Some(op) = filter_op { op.finish(total_rows); }
                project_op.finish(total_rows);
                if let Some(op) = distinct_op { op.finish(total_rows); }
                let start_row = start.min(total_rows);
                let end_row = length.map_or(total_rows, |l| start_row.saturating_add(l).min(total_rows));
                let out_rows = end_row - start_row;
                let ids = if start_row == 0 && end_row == total_rows {
                    all_ids
                } else {
                    all_ids[start_row..end_row].to_vec()
                };
                if let Some(op) = slice_op { op.finish(out_rows); }
                return Some(IdSolutions { vars: vars.to_vec(), ids, scratch: HashMap::new(), rows: out_rows });
            }
        }

        // Changing the join order is safe for a plain top-level projection.
        // Preserve order for slices, expressions and other consumers.
        let sample = filter_node.is_none() && slice_node.is_none() && distinct_node.is_none()
            && self.budget.is_none() && patterns.len() >= 3;
        let mut flat = phase::bgp(|| self.eval_flat(patterns, vec![self.empty_row()], &early, sample, None));
        let bgp_rows = flat.len() / w;
        bgp_op.finish(bgp_rows);
        if let Some(op) = filter_op { op.finish(bgp_rows); }
        project_op.finish(bgp_rows);
        self.fits((flat.len() as u64).saturating_mul(8));

        let proj_w = idx.len();
        let mut ids;
        let out_rows;

        if distinct_node.is_none() || self.unique_bgp_rows(patterns, Some(vars)) {
            if let Some(op) = distinct_op { op.finish(bgp_rows) }
            let start_row = start.min(bgp_rows);
            let end_row = length.map_or(bgp_rows, |l| start_row.saturating_add(l).min(bgp_rows));
            out_rows = end_row - start_row;
            if start_row == 0 && idx.iter().copied().eq(0..w) {
                // Identity projection in slot order: only LIMIT can shorten this buffer.
                let mut v = flat;
                v.truncate(end_row * w);
                ids = v;
            } else if proj_w == w && (out_rows == bgp_rows || self.budget.is_some())
                && let Some(swaps) = projection_swaps(&idx)
            {
                // Keep a single ID buffer when the whole result is consumed
                // or a second one could exhaust an explicit memory budget.
                for i in start_row..end_row {
                    if i.is_multiple_of(4096) { self.check(); }
                    let base = i * w;
                    for &(a, b) in &swaps { flat.swap(base + a, base + b); }
                    if start_row != 0 { flat.copy_within(base..base + w, base - start_row * w); }
                }
                flat.truncate(out_rows * w);
                ids = flat;
            } else {
                self.fits((flat.len().saturating_add(out_rows.saturating_mul(proj_w)) as u64).saturating_mul(8));
                ids = Vec::with_capacity(out_rows * proj_w);
                if proj_w == 1 {
                    let c0 = idx[0];
                    for (n, row) in flat[start_row * w..end_row * w].chunks_exact(w).enumerate() {
                        if n & 4095 == 0 { self.check(); }
                        ids.push(row[c0]);
                    }
                } else if proj_w > 1 {
                    for (n, row) in flat[start_row * w..end_row * w].chunks_exact(w).enumerate() {
                        if n & 4095 == 0 { self.check(); }
                        for &c in &idx { ids.push(row[c]); }
                    }
                }
            }
        } else {
            let stop_at = if plan_trace::enabled() {
                usize::MAX
            } else {
                length.map_or(usize::MAX, |l| start.saturating_add(l))
            };
            ids = Vec::new();
            let mut distinct_seen = 0usize;
            let mut emitted = 0usize;
            match idx.as_slice() {
                [] => {
                    if bgp_rows > 0 {
                        distinct_seen = 1;
                        if start == 0 && length != Some(0) { emitted = 1; }
                    }
                }
                &[c0] => {
                    let mut seen: id_hash::FastSet<TermId> = id_hash::FastSet::default();
                    for (n, row) in flat.chunks_exact(w).enumerate() {
                        if n & 4095 == 0 { self.check(); }
                        let v0 = row[c0];
                        if seen.insert(v0) {
                            if distinct_seen >= start && length.is_none_or(|l| emitted < l) {
                                ids.push(v0);
                                emitted += 1;
                            }
                            distinct_seen += 1;
                            if distinct_seen >= stop_at { break; }
                        }
                    }
                }
                &[c0, c1] => {
                    let mut seen: id_hash::FastSet<[TermId; 2]> = id_hash::FastSet::default();
                    for (n, row) in flat.chunks_exact(w).enumerate() {
                        if n & 4095 == 0 { self.check(); }
                        let k = [row[c0], row[c1]];
                        if seen.insert(k) {
                            if distinct_seen >= start && length.is_none_or(|l| emitted < l) {
                                ids.extend_from_slice(&k);
                                emitted += 1;
                            }
                            distinct_seen += 1;
                            if distinct_seen >= stop_at { break; }
                        }
                    }
                }
                cols => {
                    // The BGP buffer is dead after projection. Compact the
                    // selected slots within each row in increasing physical
                    // order. Every move is leftward, so unread slots survive.
                    // Each disjoint row now owns an immutable hash key.
                    let mut slots = cols.to_vec();
                    slots.sort_unstable();
                    slots.dedup();
                    let base = slots[0];
                    let moves: Vec<_> = slots.iter().enumerate().filter_map(|(i, &src)| {
                        (src != base + i).then_some((base + i, src))
                    }).collect();
                    let order: Vec<_> = cols.iter().map(|c| slots.binary_search(c).unwrap()).collect();
                    let mut seen: id_hash::FastSet<&[TermId]> = id_hash::FastSet::default();
                    for (n, row) in flat.chunks_exact_mut(w).enumerate() {
                        if n & 4095 == 0 { self.check(); }
                        for &(dst, src) in &moves { row[dst] = row[src] }
                        let key = &row[base..base + slots.len()];
                        if seen.insert(key) {
                            if distinct_seen >= start && length.is_none_or(|l| emitted < l) {
                                ids.extend(order.iter().map(|&i| key[i]));
                                emitted += 1;
                            }
                            distinct_seen += 1;
                            if distinct_seen >= stop_at { break; }
                        }
                    }
                }
            }
            if let Some(op) = distinct_op { op.finish(distinct_seen); }
            out_rows = emitted;
        }
        if let Some(op) = slice_op { op.finish(out_rows); }
        let scratch = self.collect_scratch(&ids);
        Some(IdSolutions { vars: vars.to_vec(), ids, scratch, rows: out_rows })
    }
}

#[cfg(test)]
mod flat_select_tests {
    use super::*;
    use crate::model::TripleBatch;
    use crate::storage::{Dictionary, StorageError};
    use triplelight_rdf::{Literal, NamedNode, TermRef};

    struct MemSnap {
        fail: Option<Perm>,
        terms: Vec<Term>,
        ids: HashMap<Term, TermId>,
        by_perm: Vec<(Perm, Vec<[TermId; 3]>)>,
    }

    impl MemSnap {
        fn new(triples: &[(Term, Term, Term)]) -> Self {
            let mut terms = Vec::new();
            let mut ids = HashMap::new();
            let mut intern = |t: &Term| -> TermId {
                if let Some(&id) = ids.get(t) { return id; }
                let idx = terms.len() as u64 + 1;
                let tag = match t {
                    Term::NamedNode(_) => 1u64 << 60,
                    Term::BlankNode(_) => 2u64 << 60,
                    Term::Literal(_) => 3u64 << 60,
                    #[cfg(feature = "rdf-12")]
                    Term::Triple(_) => 4u64 << 60,
                };
                let id = TermId(tag | idx);
                terms.push(t.clone());
                ids.insert(t.clone(), id);
                id
            };
            let encoded: Vec<[TermId; 3]> = triples.iter().map(|(s, p, o)| [intern(s), intern(p), intern(o)]).collect();
            let by_perm = [Perm::Spo, Perm::Pos, Perm::Osp, Perm::Sop, Perm::Pso, Perm::Ops].into_iter().map(|perm| {
                let o = perm.order();
                let mut rows: Vec<[TermId; 3]> = encoded.iter().map(|x| o.map(|i| x[i])).collect();
                rows.sort();
                rows.dedup();
                (perm, rows)
            }).collect();
            Self { terms, ids, by_perm, fail: None }
        }

        fn matching(&self, perm: Perm, prefix: &[TermId]) -> Vec<[TermId; 3]> {
            let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
            let k = prefix.len();
            let lo = rows.partition_point(|r| &r[..k] < prefix);
            let hi = rows.partition_point(|r| &r[..k] <= prefix);
            rows[lo..hi].to_vec()
        }
    }

    impl Dictionary for MemSnap {
        fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
            Ok(self.ids.get(term).copied())
        }
        fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
            let idx = (id.0 & !(0xf << 60)) as usize;
            self.terms.get(idx - 1).cloned().ok_or_else(|| StorageError::other("unknown id"))
        }
        fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
            let t = self.resolve(id)?;
            f(t.as_ref());
            Ok(())
        }
    }

    impl Snapshot for MemSnap {
        fn scan<'b>(&'b self, perm: Perm, prefix: &[TermId]) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
            if self.fail == Some(perm) { return Box::new(std::iter::once(Err(StorageError::other("scan failed")))) }
            let mut b = TripleBatch::default();
            for r in self.matching(perm, prefix) {
                for (i, id) in r.into_iter().enumerate() { b.cols[i].push(id); }
            }
            Box::new(std::iter::once(Ok(b)))
        }
        fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
            Ok(self.matching(perm, prefix).len() as u64)
        }
        fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            Ok(self.matching(perm, prefix).into_iter().map(|r| r[prefix.len()]).find(|id| *id >= target))
        }
    }

    fn iri(s: &str) -> Term { Term::NamedNode(NamedNode::new_unchecked(s)) }
    fn int(n: i64) -> Term { Term::Literal(Literal::from(n)) }

    fn fixture_snap() -> MemSnap {
        let mut triples = Vec::new();
        for p in 0..8 {
            let prod = iri(&format!("urn:p{p}"));
            let cat = iri(&format!("urn:c{}", p % 3));
            triples.push((prod.clone(), iri("urn:cat"), cat));
            triples.push((prod.clone(), iri("urn:score"), int(p as i64 * 10)));
            // Multiple offers per product to create duplicate projections and repeated EXISTS keys.
            for o in 0..12 {
                let offer = iri(&format!("urn:o{p}_{o}"));
                triples.push((offer.clone(), iri("urn:product"), prod.clone()));
                triples.push((offer, iri("urn:price"), int((p * 10 + o) as i64)));
            }
            if p % 2 == 0 {
                triples.push((prod.clone(), iri("urn:feat"), iri(&format!("urn:f{}", p % 4))));
                triples.push((prod.clone(), iri("urn:tag"), iri("urn:hot")));
            }
            if p % 3 == 0 {
                triples.push((prod, iri("urn:opt"), iri(&format!("urn:f{}", p % 4))));
            }
        }
        MemSnap::new(&triples)
    }

    fn assert_flat_select_matches_general(snap: &MemSnap, sparql: &str, expect_flat: bool) {
        let q = crate::sparql::parse_query(sparql, None).unwrap();
        let Query::Select { pattern, .. } = &q else { panic!("expected SELECT") };
        let opts = Options { raw_ids: true, ..Options::default() };
        let views = Views::new(None, snap as &dyn Snapshot, None, None, &[]).unwrap();
        let mut ctx = Ctx::for_query(snap, None, &views, Vec::new(), &q, &opts, udf::QueryExtensions::default(), path::CsrLimits::default());
        fn projected(p: &GraphPattern) -> Option<&Vec<Variable>> {
            match p {
                GraphPattern::Project { variables, .. } => Some(variables),
                GraphPattern::Slice { inner, .. } | GraphPattern::Distinct { inner } | GraphPattern::Reduced { inner } => projected(inner),
                _ => None,
            }
        }
        let vars = projected(pattern).cloned().unwrap_or_else(|| ctx.collect_visible(pattern));
        ctx.register_all(pattern);

        let flat = ctx.try_flat_select(pattern, &vars);
        assert_eq!(flat.is_some(), expect_flat, "unexpected flat fast-path eligibility for: {sparql}");
        if let Some(flat_sol) = flat {
            let rows = ctx.eval(pattern, vec![ctx.empty_row()]);
            let idx: Vec<usize> = vars.iter().map(|v| ctx.var(v)).collect();
            let mut ids = Vec::with_capacity(rows.len() * idx.len());
            for r in &rows { for &i in &idx { ids.push(r[i]); } }
            assert_eq!(flat_sol.vars, vars, "vars mismatch for: {sparql}");
            assert_eq!(flat_sol.rows, rows.len(), "row count mismatch for: {sparql}");
            assert_eq!(flat_sol.ids, ids, "ids mismatch for: {sparql}");
        }
    }

    #[test]
    fn filtered_edge_observes_slices_and_propagates_scan_failures() {
        let mut triples = Vec::new();
        for i in 0..8192 {
            let key = iri(&format!("urn:k{i}"));
            triples.push((key.clone(), iri("urn:edge"), int(i % 37)));
            if i % 2 == 0 {
                triples.push((key, iri("urn:member"), int(1)));
            }
        }
        triples.push((iri("urn:k0"), iri("urn:rare"), int(1)));
        let mut snap = MemSnap::new(&triples);
        let stats = Stats::from_snapshot(&snap).unwrap();
        let sql = "SELECT ?o ?s WHERE { ?s <urn:member> 1 . ?s <urn:edge> ?o } OFFSET 7 LIMIT 19";
        let budget = crate::MemoryBudget::new(1 << 20);
        let opts = Options { memory_budget: Some(&budget), ..Options::default() };
        let expected: Vec<_> = (14..52).step_by(2).map(|i| {
            vec![Some(int(i % 37)), Some(iri(&format!("urn:k{i}")))]
        }).collect();
        let planned = Options { stats: Some(&stats), ..Options::default() };
        // A recent update can move the live prefix across the merge gate.
        let member = snap.lookup(&iri("urn:member")).unwrap().unwrap();
        let added = snap.lookup(&iri("urn:k0")).unwrap().unwrap();
        let prior = Stats::from_spo(snap.matching(Perm::Spo, &[]).into_iter()
            .filter(|r| (r[0], r[1]) != (added, member))).unwrap();
        let stale = Options { stats: Some(&prior), ..Options::default() };
        for options in [&opts, &planned, &stale, &Options::default()] {
            let (answer, trace) = plan_trace::capture(|| query_with(&snap, sql, options).unwrap());
            let QueryResult::Solutions { rows, .. } = answer else { unreachable!() };
            assert!(trace.iter().any(|t| t.contains("strategy=filtered-edge")), "{trace:?}");
            assert_eq!(rows, expected);
        }
        // Preserve existing witness pruning and skew-aware access. Neither
        // fallback may start after emitting a partial fused result.
        for (query, size) in [
            ("SELECT DISTINCT ?o WHERE { ?s <urn:member> 1 . ?s <urn:edge> ?o }", 37),
            ("SELECT ?s ?o WHERE { ?s <urn:rare> 1 . ?s <urn:edge> ?o }", 1),
        ] {
            let (answer, trace) = plan_trace::capture(|| query_with(&snap, query, &planned).unwrap());
            let QueryResult::Solutions { rows, .. } = answer else { unreachable!() };
            assert!(!trace.iter().any(|t| t.contains("strategy=filtered-edge")), "{trace:?}");
            assert_eq!(rows.len(), size);
        }

        // Selecting the path source during the first scan keeps one row.
        // Materializing the 4096-row join before that selection cannot fit.
        let path_sql = "SELECT ?o ?s WHERE { ?s <urn:member> 1 . ?s <urn:edge> ?o . ?s <urn:edge>* <urn:k0> }";
        let tight = crate::MemoryBudget::new(32768);
        let limited = Options { memory_budget: Some(&tight), ..Options::default() };
        let (answer, trace) = plan_trace::capture(|| query_with(&snap, path_sql, &limited).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else { unreachable!() };
        assert!(trace.iter().any(|t| t.contains("path-membership")), "{trace:?}");
        assert_eq!(rows, vec![vec![Some(int(0)), Some(iri("urn:k0"))]]);

        for perm in [Perm::Pso, Perm::Pos] {
            snap.fail = Some(perm);
            for options in [&opts, &planned] {
                let err = query_with(&snap, sql, options).err().unwrap();
                assert_eq!(err.kind, crate::QueryErrorKind::Storage);
            }
        }
    }

    #[test]
    fn sampled_competitors_preserve_unsampled_matches_and_order_sensitive_plans() {
        let mut triples = Vec::new();
        for i in 0..768 {
            let s = iri(&format!("urn:s{i}"));
            triples.push((s.clone(), iri("urn:lead"), int(1)));
            // The first row suggests expanding the large edge first. The
            // sampled rows all miss the rare edge, but its final match counts.
            if i != 0 {
                for value in 0..5 {
                    triples.push((s.clone(), iri("urn:expand"), int(value)));
                }
            }
            if i == 0 || i == 767 {
                triples.push((s, iri("urn:rare"), int(1)));
            }
            triples.push((iri(&format!("urn:outside{i}")), iri("urn:rare"), int(2)));
        }
        let snap = MemSnap::new(&triples);
        let body = "?s <urn:lead> ?seed . ?s <urn:expand> ?out . ?s <urn:rare> ?flag";
        let select = format!("SELECT ?s ?flag WHERE {{ {body} }}");
        let (answer, trace) = plan_trace::capture(|| query(&snap, &select).unwrap());
        let QueryResult::Solutions { rows, .. } = answer else { unreachable!() };
        assert_eq!(rows, vec![vec![Some(iri("urn:s767")), Some(int(1))]; 5]);
        assert!(trace.iter().any(|t| t.contains("sampled_steps=1") && t.contains("order=0,2,1")), "{trace:?}");
        for sql in [
            format!("{select} LIMIT 2"),
            format!("{select} ORDER BY ?flag"),
            format!("SELECT DISTINCT ?s ?flag WHERE {{ {body} }}"),
            format!("SELECT ?s ?flag WHERE {{ {body} FILTER(?flag = 1) }}"),
        ] {
            let (_, trace) = plan_trace::capture(|| query(&snap, &sql).unwrap());
            assert!(trace.iter().all(|t| !t.contains("sampled_steps=")), "{sql}: {trace:?}");
        }
    }

    #[test]
    fn sampled_semijoin_prunes_before_expansion_but_keeps_guard_multiplicity() {
        let mut triples = Vec::new();
        for i in 0..400 {
            let s = iri(&format!("urn:s{i}"));
            // Two input bindings per key. Each has four incoming edges,
            // and the last quarter of keys has twenty outgoing ones.
            for v in 0..2 { triples.push((s.clone(), iri("urn:lead"), int(v))); }
            for v in 0..4 { triples.push((iri(&format!("urn:from{v}")), iri("urn:in"), s.clone())); }
            if i >= 300 {
                for v in 0..20 { triples.push((s.clone(), iri("urn:out"), int(v))); }
            }
        }
        let snap = MemSnap::new(&triples);
        let sql = "SELECT ?s ?v WHERE { ?s <urn:lead> ?k . ?x <urn:in> ?s . ?s <urn:out> ?v }";
        let (answer, trace) = plan_trace::capture(|| query(&snap, sql).unwrap());
        assert!(trace.iter().any(|t| t.contains("semijoin=2") && t.contains("pruned=600")), "{trace:?}");
        let QueryResult::Solutions { rows, .. } = answer else { unreachable!() };
        let mut counts = HashMap::new();
        for row in rows { *counts.entry(row).or_insert(0) += 1; }
        assert_eq!(counts.len(), 2000);
        for i in 300..400 {
            for v in 0..20 {
                assert_eq!(counts[&vec![Some(iri(&format!("urn:s{i}"))), Some(int(v))]], 8);
            }
        }
    }

    #[test]
    fn flat_select_matches_general_path_across_shapes() {
        let snap = fixture_snap();
        let flat_queries = [
            "SELECT ?p WHERE { ?p <urn:cat> <urn:c0> . ?p <urn:tag> <urn:hot> }",
            "SELECT DISTINCT ?p WHERE { ?p <urn:tag> <urn:hot> . ?p <urn:cat> <urn:c0> } LIMIT 1 OFFSET 1",
            "SELECT ?p WHERE { <urn:o0_0> <urn:product> ?p . ?p <urn:cat> <urn:c0> }",
            "SELECT ?p WHERE { ?p <urn:cat> <urn:absent> . ?p <urn:tag> <urn:hot> }",
            "SELECT ?p WHERE { ?p <urn:cat> ?c }",
            "SELECT ?p ?c WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s }",
            "SELECT ?p ?c ?s WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s }",
            "SELECT ?p ?missing WHERE { ?p <urn:cat> ?c }",
            "SELECT ?x WHERE {}",
            "SELECT ?p ?s WHERE { ?p <urn:cat> ?c . ?p <urn:score> ?s FILTER(?s > 20 && ?s < 60) }",
            "SELECT DISTINCT ?c WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c }",
            "SELECT REDUCED ?c ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c }",
            "SELECT DISTINCT ?c ?p ?s WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:score> ?s }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 5 LIMIT 17",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } LIMIT 0",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 500 LIMIT 10",
            "SELECT DISTINCT ?p WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c } OFFSET 2 LIMIT 4",
            "SELECT DISTINCT ?c ?s WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:score> ?s FILTER(?s >= 20) } OFFSET 1 LIMIT 3",
        ];
        for q in flat_queries {
            assert_flat_select_matches_general(&snap, q, true);
        }
        assert_flat_select_matches_general(&snap, "SELECT ?p WHERE { ?p <urn:score> ?s } ORDER BY ?s", false);
        assert_flat_select_matches_general(&snap, "SELECT ?p WHERE { ?p <urn:cat> ?c } LIMIT 3", false);
    }

    #[test]
    fn exists_batch_matches_row_by_row_for_repeated_keys_and_unbounds() {
        let snap = fixture_snap();
        let queries = [
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { ?p <urn:tag> <urn:hot> } }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { ?p <urn:tag> <urn:hot> } }",
            "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:feat> ?f FILTER EXISTS { ?p <urn:feat> ?f . ?p <urn:tag> <urn:hot> } }",
            "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p . ?p <urn:cat> ?c . ?p <urn:feat> ?f FILTER NOT EXISTS { ?p <urn:opt> ?f } }",
            "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p OPTIONAL { ?p <urn:opt> ?f } FILTER EXISTS { ?p <urn:feat> ?f } }",
            "SELECT ?o ?p ?f WHERE { ?o <urn:product> ?p OPTIONAL { ?p <urn:opt> ?f } FILTER NOT EXISTS { ?p <urn:feat> ?f } }",
            "SELECT ?p ?c WHERE { ?p <urn:cat> ?c FILTER EXISTS { ?p <urn:tag> <urn:hot> } }",
            "SELECT ?p ?c WHERE { ?p <urn:cat> ?c FILTER NOT EXISTS { ?p <urn:tag> <urn:hot> } }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { { ?p <urn:tag> <urn:hot> } UNION { ?p <urn:opt> ?f } } }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { { ?p <urn:tag> <urn:hot> } UNION { ?p <urn:opt> ?f } } }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER EXISTS { <urn:p0> <urn:tag> <urn:hot> } }",
            "SELECT ?o ?p WHERE { ?o <urn:product> ?p FILTER NOT EXISTS { <urn:p0> <urn:tag> <urn:missing> } }",
        ];
        for sparql in queries {
            let q = crate::sparql::parse_query(sparql, None).unwrap();
            let Query::Select { pattern, .. } = &q else { panic!("expected SELECT") };
            let GraphPattern::Project { inner, .. } = pattern else { panic!("expected Project") };
            let GraphPattern::Filter { expr, inner: filter_inner } = inner.as_ref() else { panic!("expected Filter") };

            let opts = Options::default();
            let views = Views::new(None, &snap as &dyn Snapshot, None, None, &[]).unwrap();
            let mut ctx = Ctx::for_query(&snap, None, &views, Vec::new(), &q, &opts, udf::QueryExtensions::default(), path::CsrLimits::default());
            ctx.register_all(pattern);

            let input_rows = ctx.eval(filter_inner, vec![ctx.empty_row()]);
            let batched = ctx.exists_batch(expr, &input_rows).expect("exists_batch should handle query");
            let expected: Vec<Row> = input_rows.into_iter().filter(|r| ctx.ebv(expr, r)).collect();
            assert_eq!(batched, expected, "exists_batch mismatch for: {sparql}");
        }
    }
}
