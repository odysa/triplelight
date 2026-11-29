//! Flat BGP execution and optional wide-table access.
use super::{Bgp, table_plan};
use crate::*;
use std::time::Instant;
use triplelight_core::wide::{TableCatalog, TableId};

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
                    true,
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
            order_free: false,
            interrupt: self.interrupt,
            budget: self.budget,
        };
        let mut applied = vec![false; filters.len()];
        let mut pruned = false;
        let mut post = |rows: &mut Vec<TermId>, available: &HashSet<usize>, mark: bool| {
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
                // One batch of a step (`mark` false) leaves the pruning pending for the step's other batches.
                pruned = mark;
            }
            self.apply_filters(
                rows,
                width,
                filters,
                available,
                &mut applied,
                mark,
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

    /// A filter-free BGP evaluated from the single all-unbound row, its rows handed to `fold` morsel by morsel
    /// (`Bgp::eval_order_fold`). `false` if the BGP needs a path the fold does not cover (wide tables, leapfrog, no
    /// planned order, triple terms); then nothing was folded and the caller evaluates it as usual.
    pub(crate) fn eval_bgp_fold(&self, patterns: &[TriplePattern], order_free: bool, fold: &mut dyn FnMut(&[TermId])) -> bool {
        #[cfg(feature = "rdf-12")]
        if patterns.iter().any(crate::triple_term::has_triple_term) { return false }
        let w = self.vars.len();
        if w == 0 || self.force_wide_tables || self.auto_wide_tables { return false }
        let pats: Vec<[Slot; 3]> = patterns.iter().map(|t| self.slots(t)).collect();
        // A constant absent from the dictionary can never match: no rows.
        if pats.iter().any(|p| p.iter().any(|s| matches!(s, Slot::Const(None)))) { return true }
        if self.wcoj && pats.len() >= 3 && pats.iter().all(pattern::no_repeated_var) && pattern::cyclic(&pats) { return false }
        let unit = vec![UNBOUND; w];
        let ranges = self.object_ranges(patterns, &pats, &[], &unit);
        let Some((order, _)) = self.planned_order_est(&pats, true, &ranges, false) else { return false };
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
            bgp.eval_order_fold(&pats, &order, unit.clone(), order_free && self.fold_reverse_morsels, &mut *fold)
        });
        true
    }

    /// `eval_bgp_slots` for a query with at least one variable, as one flat table: the join's flat buffer of rows is
    /// the table as is. Returns the table and each of its columns' query slot: a top-level BGP (one all-unbound input
    /// row) that binds fewer variables than the query runs at its own width k, its variables in order of first
    /// appearance (#159); any other BGP runs at the query's width, with the identity map. The table's width is the
    /// map's length.
    pub(crate) fn eval_bgp_flat(
        &self,
        patterns: &[TriplePattern],
        rows: IdTable,
        filters: &[(&Expression, Vec<usize>)],
    ) -> (IdTable, Vec<usize>) {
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
            return (IdTable::new(self.vars.len()), (0..self.vars.len()).collect());
        }
        let wide = self.vars.len();
        let unbound_start = rows.is_unbound_unit();
        let ranges = self.object_ranges(patterns, &pats, filters, rows.row(0));
        // Narrow rows (#159, v1): only the single all-unbound input, and never where a wide table might answer, since
        // that path reads filters and table columns by query slot.
        let narrow = self.narrow_rows && unbound_start && !self.table_possible(&pats);
        let (pats, ranges, flat, cols) = match narrow.then(|| local_columns(&pats, wide)).flatten() {
            Some(cols) => {
                let mut local = vec![usize::MAX; wide];
                for (i, &c) in cols.iter().enumerate() { local[c] = i }
                let pats: Vec<[Slot; 3]> = pats.iter()
                    .map(|p| p.map(|s| match s { Slot::Var(v) => Slot::Var(local[v]), c => c }))
                    .collect();
                let ranges: range::Ranges = ranges.into_iter().map(|((p, s), r)| ((p, local[s]), r)).collect();
                (pats, ranges, vec![UNBOUND; cols.len()], cols)
            }
            None => (pats, ranges, rows.into_flat(), (0..wide).collect()),
        };
        let w = cols.len();
        let mut widened = 0usize;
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
                order_free: false,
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
                    let mut post = |rows: &mut Vec<TermId>, available: &HashSet<usize>, mark: bool| {
                        self.apply_filters(rows, w, filters, available, &mut applied, mark, &mut numeric_filter_memo)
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
                            |o| plan_trace::var_names(&o.iter().map(|&v| cols[v]).collect::<Vec<_>>(), &self.vars),
                        ),
                    );
                    std::time::Instant::now()
                });
                let mut out = bgp.leapfrog(&pats, &flat, given);
                let joined = out.len() / w;
                if !filters.is_empty() {
                    let all: HashSet<usize> = (0..w).collect();
                    self.apply_filters_at(
                        &mut out,
                        &cols,
                        filters,
                        &all,
                        &mut vec![false; filters.len()],
                        true,
                        &mut numeric_filter_memo,
                        &mut widened,
                    )
                }
                if let (Some(tr), Some(t)) = (tr.as_mut(), t) {
                    tr.step(None, "leapfrog", 1, joined, out.len() / w, t)
                }
                (out, "leapfrog")
            } else {
                let mut applied = vec![false; filters.len()];
                let mut post = |rows: &mut Vec<TermId>, bound: &HashSet<usize>, mark: bool| {
                    self.apply_filters_at(
                        rows,
                        &cols,
                        filters,
                        bound,
                        &mut applied,
                        mark,
                        &mut numeric_filter_memo,
                        &mut widened,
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
                                p.leaves(&pats, |name| self.vars.get(name).and_then(|g| cols.iter().position(|c| c == g)))
                            });
                        (bgp.eval_greedy(&pats, &leaves, flat, &mut post, tr.as_mut()), "greedy")
                    }
                }
            }
        });
        if let Some(mut tr) = tr {
            if w < wide {
                tr.note("width", format!("{w}/{wide}"));
                tr.note("widened", widened);
            }
            tr.finish(strategy, out.len() / w)
        }
        (IdTable::from_flat(w, out.len() / w, out), cols)
    }

    /// Whether a wide table could answer some of `pats` (the test `eval_bgp_flat` makes before considering one,
    /// without the range and selectivity checks). Such a BGP keeps the query's width.
    fn table_possible(&self, pats: &[[Slot; 3]]) -> bool {
        (self.force_wide_tables || self.auto_wide_tables) && on_data!(self, |g| g.wide_tables().is_some_and(|catalog| {
            pats.iter().any(|p| matches!(p[1], Slot::Const(Some(predicate)) if catalog.has_predicate(predicate)))
        }))
    }

    /// `apply_filters` over rows whose columns are the query slots `cols`. At the query's width it is that call. On
    /// narrow rows, each filter that becomes applicable runs on blocks of rows widened into one reused buffer, so the
    /// filters read query slots as always, and the kept rows are narrowed back; `widened` counts the rows widened.
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn apply_filters_at(
        &self,
        rows: &mut Vec<TermId>,
        cols: &[usize],
        filters: &[(&Expression, Vec<usize>)],
        bound: &HashSet<usize>,
        applied: &mut [bool],
        mark: bool,
        numeric_memo: &mut crate::id_hash::IdMap<Option<expr::Num>>,
        widened: &mut usize,
    ) {
        let wide = self.vars.len();
        let k = cols.len();
        if k == wide { return self.apply_filters(rows, wide, filters, bound, applied, mark, numeric_memo) }
        let bound: HashSet<usize> = bound.iter().map(|&l| cols[l]).collect();
        for f in 0..filters.len() {
            let (e, vs) = &filters[f];
            if applied[f] || !vs.iter().all(|v| bound.contains(v)) { continue }
            // Read the narrow rows through the column map (no copies); only a filter the narrow path doesn't
            // cover is evaluated on blocks widened into one reused buffer. One batch of a merge step (`mark`
            // false, #148) filters its rows but leaves the filter pending for the step's other batches.
            if let Some(kept) = phase::filter(|| self.filter_narrow(rows, cols, e, vs, numeric_memo)) {
                if mark { applied[f] = true }
                *rows = kept;
                continue;
            }
            let one = std::slice::from_ref(&filters[f]);
            let mut kept = Vec::with_capacity(rows.len());
            let mut block: Vec<TermId> = Vec::new();
            for chunk in rows.chunks(FILTER_BLOCK_ROWS * k) {
                *widened += chunk.len() / k;
                block.clear();
                block.resize(chunk.len() / k * wide, UNBOUND);
                for (r, out) in chunk.chunks_exact(k).zip(block.chunks_exact_mut(wide)) {
                    for (&id, &c) in r.iter().zip(cols) { out[c] = id }
                }
                let mut done = [false];
                self.apply_filters(&mut block, wide, one, &bound, &mut done, true, numeric_memo);
                for r in block.chunks_exact(wide) { kept.extend(cols.iter().map(|&c| r[c])) }
            }
            if mark { applied[f] = true }
            *rows = kept;
        }
    }
}

/// Rows per block when narrow rows are widened for a filter: big enough to amortize each filter's per-call setup,
/// small enough (a few MB) that the wide copy never approaches the narrow buffer itself.
const FILTER_BLOCK_ROWS: usize = 1 << 16;

/// The BGP's variables in order of first appearance, if at least one and fewer than the query's `wide`; `None` keeps
/// the query's width.
fn local_columns(pats: &[[Slot; 3]], wide: usize) -> Option<Vec<usize>> {
    let mut cols: Vec<usize> = Vec::new();
    for s in pats.iter().flatten() {
        if let Slot::Var(v) = *s && !cols.contains(&v) { cols.push(v) }
    }
    // A BGP without variables (all constants) keeps the query's width: a zero-width buffer can't count its rows.
    (!cols.is_empty() && cols.len() < wide).then_some(cols)
}
