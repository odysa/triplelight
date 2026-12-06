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
            order_free: false,            interrupt: self.interrupt,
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
                interrupt: self.interrupt,
                budget: self.budget,
            };
            bgp.eval_order_fold_filtered(&pats, &order, unit.clone(), order_free && self.fold_reverse_morsels, &mut post, &mut *fold)
        });
        true
    }

    /// `eval_bgp_fold_filtered` for a one-key COUNT, with the fold's windows on all cores (`Bgp::fold_parallel`, #192
    /// item 1). Returns each group's `(key, count)` in the order the serial fold meets them: windows are merged in
    /// window order, and a key keeps the position of the first window that had it. `value_col` is COUNT(?x)'s column
    /// (rows with it unbound do not count), `None` for COUNT(*). `order_free` is passed to the join as the serial fold
    /// passes it, so a kept-order fold keeps the serial row order inside each window.
    ///
    /// The query context is not `Sync`, so the pushed filters are resolved on this thread first: each must test one
    /// variable that some pattern binds as the object of a constant predicate, and its verdict is computed here for
    /// every distinct object of that predicate (at most `VERDICT_LIMIT`), through the same `ebv` the serial path
    /// uses. The workers then only look verdicts up. Any other filter, a pushed range, a path the fold does not cover,
    /// one pool thread, or `TRIPLELIGHT_FOLD_PARALLEL=0` gives `None`, and the caller folds serially. A verdict the
    /// table lacks (it cannot, the table holds every object) also abandons the parallel result for the serial one.
    pub(crate) fn fold_count_parallel(&self, patterns: &[TriplePattern], filters: &[(&Expression, Vec<usize>)], key_col: usize,
                                      value_col: Option<usize>, order_free: bool) -> Option<Vec<(TermId, i64)>> {
        const VERDICT_LIMIT: usize = 1 << 16;
        if std::env::var("TRIPLELIGHT_FOLD_PARALLEL").as_deref() == Ok("0") || rayon::current_num_threads() < 2 { return None }
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(crate::triple_term::has_triple_term) { return None }
        let w = self.vars.len();
        if w == 0 || self.force_wide_tables || self.auto_wide_tables || crate::plan_trace::enabled() { return None }
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        if pats.iter().any(|p| p.iter().any(|s| matches!(s, Slot::Const(None)))) { return Some(Vec::new()) }
        if self.wcoj && pats.len() >= 3 && pats.iter().all(pattern::no_repeated_var) && pattern::cyclic(&pats) { return None }
        let unit = vec![UNBOUND; w];
        let ranges = self.object_ranges(patterns, &pats, filters, &unit);
        if !ranges.is_empty() { return None }
        // A dead chain (#192 BI q1): `?x <p> ?v . ?v <q> <o>` where ?v occurs nowhere else (no other pattern, filter,
        // key or count) contributes, per binding of ?x, exactly the number of ?v with both triples. The two patterns
        // are replaced by that weight, read once from `<p>`'s subjects against `<q> <o>`'s subjects, and each folded
        // row counts its weight instead of 1 (0: the row is dropped). The bag count is unchanged.
        let filter_cols: Vec<usize> = filters.iter().flat_map(|(_, vs)| vs.iter().copied()).collect();
        let chain = dead_chain(&pats, |v| v == key_col || value_col == Some(v) || filter_cols.contains(&v));
        let weights = chain.and_then(|c| on_data!(self, |g| self.chain_weights(g, c.p, c.q, c.o)));
        let pats: Vec<[Slot; 3]> = match (chain, &weights) {
            (Some(c), Some(_)) => pats.iter().enumerate().filter(|(i, _)| *i != c.a && *i != c.b).map(|(_, p)| *p).collect(),
            _ => pats,
        };
        let weight_col = chain.filter(|_| weights.is_some()).map(|c| c.x);
        let (order, _) = self.planned_order_est(&pats, true, &ranges, false)?;
        // Narrow rows (#192): the folded join only reads the BGP's own variables and the COUNT's key and value columns,
        // so its windows and steps carry just those, renumbered in first-use order, instead of a column for every
        // variable of the query. Every row copy in the fold (window building, merge output) shrinks by that ratio.
        let mut narrow = vec![usize::MAX; w];
        let mut nw = 0usize;
        let used: Vec<usize> = pats.iter().flatten().filter_map(|s| if let Slot::Var(v) = s { Some(*v) } else { None })
            .chain(std::iter::once(key_col)).chain(value_col).chain(weight_col).collect();
        for v in used { if narrow[v] == usize::MAX { narrow[v] = nw; nw += 1 } }
        let npats: Vec<[Slot; 3]> = pats.iter().map(|p| p.map(|s| match s { Slot::Var(v) => Slot::Var(narrow[v]), s => s })).collect();
        let (nkey, nvalue) = (narrow[key_col], value_col.map(|c| narrow[c]));
        let nweight = weight_col.map(|c| narrow[c]);
        // One verdict table per filter: (narrow column, the predicate's objects' verdicts).
        let mut tables: Vec<(usize, crate::id_hash::IdMap<bool>)> = Vec::with_capacity(filters.len());
        for (e, vs) in filters {
            let [c] = vs.as_slice() else { return None };
            if crate::impure(e) { return None }
            let p = pats.iter().find_map(|t| match t { [_, Slot::Const(Some(p)), Slot::Var(o)] if o == c => Some(*p), _ => None })?;
            let mut verdicts = crate::id_hash::IdMap::default();
            let mut row = vec![UNBOUND; w];
            let mut target = TermId(1);
            while let Some(o) = on_data!(self, |g| g.seek(crate::model::Perm::Pos, &[p], target)).unwrap_or_else(|e| crate::storage_failure(e)) {
                if verdicts.len() >= VERDICT_LIMIT { return None }
                row[*c] = o;
                verdicts.insert(o, self.ebv(e, &row));
                if o.0 == u64::MAX { break }
                target = TermId(o.0 + 1);
            }
            tables.push((narrow[*c], verdicts));
        }
        let unit = vec![UNBOUND; nw];
        let missed = std::sync::atomic::AtomicBool::new(false);
        let post = |rows: &mut Vec<TermId>, before: &HashSet<usize>, after: &HashSet<usize>, first: bool| {
            for (c, verdicts) in &tables {
                let now = after.contains(c);
                let earlier = !first && before.contains(c);
                if !now || earlier || rows.is_empty() { continue }
                expr::retain_rows(rows, nw, |r| match verdicts.get(&r[*c]) {
                    Some(&b) => b,
                    None => { missed.store(true, std::sync::atomic::Ordering::Relaxed); false }
                });
            }
        };
        type Groups = (crate::id_hash::FastMap<TermId, usize>, Vec<(TermId, i64)>);
        let new_acc = || -> Groups { Default::default() };
        let fold = |acc: &mut Groups, rows: &[TermId]| {
            for r in rows.chunks_exact(nw) {
                let n = match (nweight, &weights) { (Some(c), Some(t)) => t.get(r[c]), _ => 1 };
                if n == 0 { continue }
                let k = r[nkey];
                let i = *acc.0.entry(k).or_insert_with(|| { acc.1.push((k, 0)); acc.1.len() - 1 });
                acc.1[i].1 += n * i64::from(nvalue.is_none_or(|c| r[c] != UNBOUND));
            }
        };
        let windows = on_data!(self, |g| {
            let bgp = Bgp {
                snap: g, w: nw, ranges: None, sorted_probe: self.sorted_probe, order_free,
                interrupt: self.interrupt, budget: self.budget,
            };
            bgp.fold_parallel(&npats, &order, &unit, &post, &new_acc, &fold)
        })?;
        if missed.load(std::sync::atomic::Ordering::Relaxed) { return None }
        // Started at the largest window's group count, a lower bound on the distinct keys that is already resident:
        // growing from empty rehashed the map at every doubling while merging (#192 q3 profile). Growth beyond it is
        // charged as before.
        let largest = windows.iter().map(|(_, window)| window.len()).max().unwrap_or(0);
        let mut held = self.reserve(largest as u64 * (64 + 8 + 32));
        let mut positions: crate::id_hash::FastMap<TermId, usize> = crate::id_hash::FastMap::with_capacity_and_hasher(largest, Default::default());
        let mut groups: Vec<(TermId, i64)> = Vec::with_capacity(largest);
        for (_, window) in windows {
            for (k, n) in window {
                match positions.get(&k) {
                    Some(&i) => groups[i].1 += n,
                    None => {
                        positions.insert(k, groups.len());
                        groups.push((k, n));
                        if groups.len() > largest && groups.len().is_multiple_of(4096) { Self::resize(&mut held, groups.len() as u64 * (64 + 8 + 32)) }
                    }
                }
            }
        }
        Some(groups)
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
                order_free: false,                interrupt: self.interrupt,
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
                order_free: false,                interrupt: self.interrupt,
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

/// A dead chain in a folded COUNT's BGP: patterns `a` = `?x <p> ?v` and `b` = `?v <q> <o>`, where ?v occurs in no
/// other slot and is not read by the aggregate or a filter, and ?x is bound by some other pattern.
#[derive(Clone, Copy)]
pub(super) struct Chain { a: usize, b: usize, x: usize, p: TermId, q: TermId, o: TermId }

/// The first dead chain in `pats`, if any. `read(v)`: whether the aggregate or a filter reads variable `v`.
pub(super) fn dead_chain(pats: &[[Slot; 3]], read: impl Fn(usize) -> bool) -> Option<Chain> {
    if pats.len() < 3 { return None }
    let occurrences = |v: usize| pats.iter().flatten().filter(|s| matches!(s, Slot::Var(u) if *u == v)).count();
    for (a, pa) in pats.iter().enumerate() {
        let [Slot::Var(x), Slot::Const(Some(p)), Slot::Var(v)] = *pa else { continue };
        if x == v || read(v) || occurrences(v) != 2 { continue }
        for (b, pb) in pats.iter().enumerate() {
            let [Slot::Var(s), Slot::Const(Some(q)), Slot::Const(Some(o))] = *pb else { continue };
            if b == a || s != v { continue }
            let elsewhere = pats.iter().enumerate()
                .any(|(i, t)| i != a && i != b && t.iter().any(|s| matches!(s, Slot::Var(u) if *u == x)));
            if elsewhere { return Some(Chain { a, b, x, p, q, o }) }
        }
    }
    None
}

/// Per ?x, the number of ?v with `?x <p> ?v` and `?v <q> <o>`. Built once per fold from `<p>`'s PSO range, split by
/// subject across the pool; each part keeps its own map, found by the subject's split.
pub(super) struct ChainWeights { splits: Vec<TermId>, parts: Vec<crate::id_hash::IdMap<u32>> }

impl ChainWeights {
    pub(super) fn get(&self, x: TermId) -> i64 {
        let i = self.splits.partition_point(|s| *s <= x);
        self.parts[i].get(&x).map_or(0, |&n| i64::from(n))
    }
}

impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    /// `ChainWeights` for `p`, `q`, `o`, charged to the query's budget while the fold runs (it lives as long as the
    /// returned table). `None` if the build cannot run here (one pool thread).
    pub(super) fn chain_weights<G: Snapshot + ?Sized + Sync>(&self, g: &G, p: TermId, q: TermId, o: TermId) -> Option<ChainWeights> {
        use crate::model::Perm;
        use rayon::prelude::*;
        let mut members: crate::id_hash::IdMap<()> = Default::default();
        for batch in g.scan(Perm::Pos, &[q, o]) {
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            members.extend(batch.cols[2][..batch.len()].iter().map(|&s| (s, ())));
        }
        let bgp = Bgp { snap: g, w: 1, ranges: None, sorted_probe: false, order_free: true, interrupt: self.interrupt, budget: self.budget };
        let splits = bgp.split_keys(Perm::Pso, &[p], 4 * rayon::current_num_threads().max(1));
        let bounds: Vec<(TermId, Option<TermId>)> = std::iter::once(TermId(0)).chain(splits.iter().copied())
            .zip(splits.iter().copied().map(Some).chain(std::iter::once(None))).collect();
        let parts: Vec<crate::id_hash::IdMap<u32>> = bounds.par_iter().map(|&(lo, hi)| {
            let mut part: crate::id_hash::IdMap<u32> = Default::default();
            'scan: for batch in g.scan_from(Perm::Pso, &[p], lo) {
                let batch = batch.unwrap_or_else(|e| storage_failure(e));
                bgp.check();
                for i in 0..batch.len() {
                    let (x, v) = (batch.cols[1][i], batch.cols[2][i]);
                    if hi.is_some_and(|hi| x >= hi) { break 'scan }
                    if members.contains_key(&v) { *part.entry(x).or_insert(0) += 1 }
                }
            }
            part
        }).collect();
        let entries: usize = parts.iter().map(|m| m.len()).sum::<usize>() + members.len();
        self.fits(entries as u64 * 24);
        Some(ChainWeights { splits, parts })
    }
}
