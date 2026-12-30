//! Flat BGP execution and optional wide-table access.
mod page;
use super::{Bgp, Selection, table_plan};
use crate::*;
use std::time::Instant;
use triplelight_core::wide::{TableCatalog, TableId};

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
        order_free: bool,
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
            } else if filters.is_empty() && selection.is_none()
                && let Some(proof) = bgp.disconnected_empty(
                    &pats, &flat, unbound_start && self.data.get().is_none(), tr.as_mut(),
                )
            {
                (Vec::new(), proof)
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
                let result = match self.planned_order_est(&pats, &rows, &ranges, tr.is_some()) {
                    Some((order, est)) => {
                        if let Some(tr) = tr.as_mut() {
                            tr.planned(&order, est)
                        }
                        (
                            bgp.eval_order_with(&pats, &order, flat, &mut post, &mut selection, tr.as_mut()),
                            "planner",
                        )
                    }
                    None => {
                        let leaves = projection.filter(|_| !filters.is_empty()).map_or_else(Vec::new, |p| {
                            p.leaves(&pats, |name| self.vars.get(name).copied())
                        });
                        (bgp.eval_greedy_with(&pats, &leaves, order_free, flat, &mut post, &mut selection, tr.as_mut()), "greedy")
                    }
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
            super::selection::retain_selected(&mut out, w, filter, || {});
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
                let (early, late) = self.pushed_filters(expr, patterns);
                if early.is_empty() || !late.is_empty() {
                    return None;
                }
                early
            }
        };

        self.check();
        let slice_op = slice_node.map(|n| plan_trace::operator(n, 1));
        let w = self.vars.len();
        let idx: Vec<usize> = vars.iter().map(|v| self.var(v)).collect();
        let (start, length) = slice_bounds.unwrap_or((0, None));

        // Fuse only Slice(Project(Bgp)). An expression or another consumer
        // may require effects, duplicate elimination or a different order.
        if let Some(limit) = length
            && patterns.len() == 2 && distinct_node.is_none() && filter_node.is_none()
            && !self.force_wide_tables
            && let Some((ids, rows)) = self.try_factor_page(patterns, &idx, start, limit)
        {
            // Only the fused Slice produced rows. A skipped prefix
            // cannot establish the cardinality of Project or the BGP.
            if let Some(op) = slice_op { op.finish(rows); }
            return Some(IdSolutions { vars: vars.to_vec(), ids, scratch: HashMap::new(), rows });
        }

        let distinct_op = distinct_node.map(|n| plan_trace::operator(n, 1));
        let project_op = plan_trace::operator(after_distinct, 1);
        let filter_op = filter_node.map(|n| plan_trace::operator(n, 1));
        let bgp_op = plan_trace::operator(bgp_node, 1);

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
        let order_free = filter_node.is_none() && slice_node.is_none() && distinct_node.is_none()
            && patterns.len() >= 3;
        let mut flat = phase::bgp(|| self.eval_flat(patterns, vec![self.empty_row()], &early, order_free, None));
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
mod flat_select_tests;
