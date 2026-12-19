//! Flat BGP execution and optional wide-table access.
use super::{Bgp, table_plan};
use crate::*;
use std::time::Instant;
use triplelight_core::wide::{TableCatalog, TableId};

/// Rows `Bgp::greedy_order` may visit while finding greedy's order for a folded sideways join.
const FOLD_ORDER_BUDGET: usize = 1 << 20;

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
                let mut flat = Vec::with_capacity(batch.len().saturating_mul(width));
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
                out.extend(flat);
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
            order_free: false, density_rows: Default::default(), whole_plan: false,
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
        // A partial star is renumbered locally. Its pattern IDs do not match
        // the full BGP trace, so omit per-pattern residual trace in that case.
        // The residual starts from one all-unbound row.
        let residual = match self.planned_order_est(patterns, true, ranges, whole_bgp && trace.is_some()) {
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

    /// A BGP evaluated from the single all-unbound row, its rows handed to `fold` morsel by morsel
    /// (`Bgp::eval_order_fold_filtered`). `filters` are the FILTER conjuncts `eval_filter` would push into it
    /// (`pushed_filters`'s early list, empty for a filter-free BGP): the same ranges and planned order as
    /// `eval_bgp_flat` with them, each applied per morsel right after the step that binds its last variable, as
    /// `eval_bgp_flat`'s `post` does (step 3c). `false` if the BGP needs a path the fold does not cover (wide tables,
    /// leapfrog, no planned order, triple terms); then nothing was folded and the caller evaluates it as usual.
    pub(crate) fn eval_bgp_fold_filtered(&self, patterns: &[TriplePattern], filters: &[(&Expression, Vec<usize>)], order_free: bool, fold: &mut dyn FnMut(&[TermId])) -> bool {
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(crate::triple_term::has_triple_term) { return false }
        let w = self.vars.len();
        if w == 0 || self.force_wide_tables || self.auto_wide_tables { return false }
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        // A constant absent from the dictionary can never match: no rows.
        if pats.iter().any(|p| p.iter().any(|s| matches!(s, Slot::Const(None)))) { return true }
        if self.wcoj && pats.len() >= 3 && pats.iter().all(pattern::no_repeated_var) && pattern::cyclic(&pats) { return false }
        let unit = vec![UNBOUND; w];
        let ranges = self.object_ranges(patterns, &pats, filters, &unit);
        let Some((order, _)) = self.planned_order_est(&pats, true, &ranges, false) else { return false };
        let mut numeric_memo: crate::id_hash::IdMap<Option<expr::Num>> = crate::id_hash::IdMap::default();
        // Per morsel and step: the filters whose variables this step completed (or, at the first step, every filter
        // already evaluable), which is where `apply_filters` under `eval_bgp_flat`'s `post` applies them.
        let mut post = |rows: &mut Vec<TermId>, before: &HashSet<usize>, after: &HashSet<usize>, first: bool| {
            if filters.is_empty() || rows.is_empty() { return }
            let mut applied: Vec<bool> = filters.iter().map(|(_, vs)| {
                let now = vs.iter().all(|v| after.contains(v));
                let earlier = !first && vs.iter().all(|v| before.contains(v));
                !now || earlier
            }).collect();
            self.apply_filters(rows, w, filters, after, &mut applied, &mut numeric_memo);
        };
        on_data!(self, |g| {
            let bgp = Bgp {
                snap: g,
                w,
                ranges: (!ranges.is_empty()).then_some(&ranges),
                sorted_probe: self.sorted_probe,
                order_free,
                density_rows: Default::default(), whole_plan: self.fold_stream_first,
                interrupt: self.interrupt,
                budget: self.budget,
            };
            bgp.eval_order_fold_filtered(&pats, &order, unit.clone(), order_free && self.fold_reverse_morsels, self.fold_stream_first, &mut post, &mut *fold)
        });
        true
    }

    /// #254 L2 (`try_dual_fold_join`): one order-free fold of `patterns` for two filter sets whose pushed ranges restrict
    /// the same (predicate, object variable) pairs. The first step scans the union of both sides' objects once; every
    /// joined morsel then goes to `fold(0, ..)` with `filters[0]` applied and to `fold(1, ..)` with `filters[1]`
    /// applied. Filters are pure functions of a row's bindings and the BGP is an inner join, so applying them after the
    /// last step keeps exactly the rows each side's `eval_bgp_fold_filtered` folds (as a bag). `false`, having folded
    /// nothing, where `eval_bgp_fold_filtered` would be, or when the two sides' ranges differ in what they restrict.
    pub(crate) fn eval_bgp_fold_dual(&self, patterns: &[TriplePattern], filters: [&[(&Expression, Vec<usize>)]; 2], fold: &mut dyn FnMut(usize, &[TermId])) -> bool {
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(crate::triple_term::has_triple_term) { return false }
        let w = self.vars.len();
        if w == 0 || self.force_wide_tables || self.auto_wide_tables { return false }
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        if pats.iter().any(|p| p.iter().any(|s| matches!(s, Slot::Const(None)))) { return true }
        if self.wcoj && pats.len() >= 3 && pats.iter().all(pattern::no_repeated_var) && pattern::cyclic(&pats) { return false }
        let unit = vec![UNBOUND; w];
        let sides = [self.object_ranges(patterns, &pats, filters[0], &unit), self.object_ranges(patterns, &pats, filters[1], &unit)];
        if sides[0].is_empty() || sides[0].len() != sides[1].len() || !sides[0].keys().all(|k| sides[1].contains_key(k)) { return false }
        let mut ranges = super::range::Ranges::default();
        for (key, a) in &sides[0] {
            let b = &sides[1][key];
            let mut objects: Vec<TermId> = a.objects.iter().chain(&b.objects).copied().collect();
            objects.sort_unstable();
            objects.dedup();
            // An estimate for the planner and the next steps' access paths: exact unless the windows overlap.
            ranges.insert(*key, super::range::ObjRange { objects, rows: a.rows + b.rows });
        }
        let Some((order, _)) = self.planned_order_est(&pats, true, &ranges, false) else { return false };
        let bound: HashSet<usize> = pats.iter().flatten().filter_map(|s| if let Slot::Var(v) = s { Some(*v) } else { None }).collect();
        let mut memos: [crate::id_hash::IdMap<Option<expr::Num>>; 2] = Default::default();
        let mut route = |rows: &[TermId]| {
            for (side, memo) in memos.iter_mut().enumerate() {
                let mut kept = rows.to_vec();
                let mut applied = vec![false; filters[side].len()];
                self.apply_filters(&mut kept, w, filters[side], &bound, &mut applied, memo);
                if !kept.is_empty() { fold(side, &kept) }
            }
        };
        on_data!(self, |g| {
            let bgp = Bgp {
                snap: g,
                w,
                ranges: Some(&ranges),
                sorted_probe: self.sorted_probe,
                order_free: true,
                density_rows: Default::default(), whole_plan: self.fold_stream_first,
                interrupt: self.interrupt,
                budget: self.budget,
            };
            bgp.eval_order_fold_filtered(&pats, &order, unit.clone(), self.fold_reverse_morsels, self.fold_stream_first, &mut |_, _, _, _| {}, &mut route)
        });
        true
    }

    /// `eval_bgp_fold_filtered` from the rows of a sideways join (`fold_join_group`), keeping row order. The order is the one
    /// `eval_bgp_flat` takes for these rows: planned, else greedy's (`Bgp::greedy_order`, found without the join).
    /// `false` if the BGP needs a path the fold does not cover, or finding greedy's order would cost too much.
    pub(crate) fn eval_bgp_fold_rows(&self, patterns: &[TriplePattern], rows: IdTable, fold: &mut dyn FnMut(&[TermId])) -> bool {
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(crate::triple_term::has_triple_term) { return false }
        let w = self.vars.len();
        if w == 0 || self.force_wide_tables || self.auto_wide_tables || rows.is_unbound_unit() { return false }
        if rows.is_empty() { return true }
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        // A constant absent from the dictionary can never match: no rows.
        if pats.iter().any(|p| p.iter().any(|s| matches!(s, Slot::Const(None)))) { return true }
        let ranges = self.object_ranges(patterns, &pats, &[], rows.row(0));
        let planned = self.planned_order_est(&pats, false, &ranges, false).map(|(order, _)| order);
        let mut flat = Some(rows.into_flat());
        on_data!(self, |g| {
            let bgp = Bgp {
                snap: g,
                w,
                ranges: (!ranges.is_empty()).then_some(&ranges),
                sorted_probe: self.sorted_probe,
                order_free: false, density_rows: Default::default(), whole_plan: false,
                interrupt: self.interrupt,
                budget: self.budget,
            };
            let flat = flat.take().expect("one data view");
            let order = match planned.clone() { Some(order) => Ok(Some(order)), None => bgp.greedy_order(&pats, &flat, FOLD_ORDER_BUDGET) };
            match order {
                Ok(Some(order)) => { bgp.eval_order_fold(&pats, &order, flat, false, &mut *fold); true }
                // Greedy's search found the join empty: there is nothing to fold.
                Ok(None) => true,
                Err(()) => false,
            }
        })
    }

    /// `eval_bgp_slots` for a query with at least one variable: the join's flat buffer of rows (`vars.len()` IDs
    /// each) is the result table as is.
    pub(crate) fn eval_bgp_flat(
        &self,
        patterns: &[TriplePattern],
        rows: IdTable,
        filters: &[(&Expression, Vec<usize>)],
    ) -> IdTable {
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
            return IdTable::new(self.vars.len());
        }
        let w = self.vars.len();
        let unbound_start = rows.is_unbound_unit();
        let ranges = self.object_ranges(patterns, &pats, filters, rows.row(0));
        let flat: Vec<TermId> = rows.into_flat();
        // Numeric literals often flow through multiple range predicates in the same BGP. Keep decoded
        // values for the whole BGP instead of resolving and parsing them again for every predicate.
        let mut numeric_filter_memo: crate::id_hash::IdMap<Option<expr::Num>> = crate::id_hash::IdMap::default();
        if let Some(tr) = tr.as_mut() {
            tr.note("ranges", ranges.len());
            tr.note("filters", filters.len())
        }
        let (out, strategy) = on_data!(self, |g| {
            let bgp = bgp::Bgp {
                snap: g,
                w,
                ranges: (!ranges.is_empty()).then_some(&ranges),
                sorted_probe: self.sorted_probe,
                order_free: false, density_rows: Default::default(), whole_plan: false,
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
                let mut applied = vec![false; filters.len()];
                let mut post = |rows: &mut Vec<TermId>, bound: &HashSet<usize>| {
                    self.apply_filters(
                        rows,
                        w,
                        filters,
                        bound,
                        &mut applied,
                        &mut numeric_filter_memo,
                    )
                };
                match self.planned_order_est(&pats, unbound_start, &ranges, tr.is_some()) {
                    Some((order, est)) => {
                        if let Some(tr) = tr.as_mut() {
                            tr.planned(&order, est)
                        }
                        (
                            bgp.eval_order(&pats, &order, flat, &mut post, tr.as_mut()),
                            "planner",
                        )
                    }
                    None => {
                        let leaves = self.projected_bgp.as_ref()
                            .filter(|p| unbound_start && !filters.is_empty() && p.matches(patterns))
                            .map_or_else(Vec::new, |p| {
                                p.leaves(&pats, |name| self.vars.get(name).copied())
                            });
                        (bgp.eval_greedy(&pats, &leaves, flat, &mut post, tr.as_mut()), "greedy")
                    }
                }
            }
        });
        if let Some(tr) = tr {
            tr.finish(strategy, out.len() / w)
        }
        IdTable::from_flat(w, out.len() / w, out)
    }
}
