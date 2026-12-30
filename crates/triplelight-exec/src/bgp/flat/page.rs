//! Page a two-edge bag join in its existing physical order. A run of
//! consecutive outer bindings with the same join key is a rectangle of
//! height run.len() and width the exact degree on the second edge.
//! Batches may split a rectangle. Splitting at any outer row is exact.
mod merge;
mod profile;
mod weighted;
use super::*;

const MAX_PAGE_CELLS: usize = 1 << 20;

#[derive(Clone, Copy)]
enum Access {
    Scan,
    Rank,
    Adaptive,
    Profile,
    Suffix,
    Weighted,
    WeightedSparse,
}

impl Access {
    fn selected() -> Option<Self> {
        match std::env::var("TL_FACTOR_PAGE").as_deref() {
            Ok("1") => Some(Self::Scan),
            Ok("rank") => Some(Self::Rank),
            Ok("adaptive") => Some(Self::Adaptive),
            Ok("profile") => Some(Self::Profile),
            Ok("suffix") => Some(Self::Suffix),
            Ok("weighted") => Some(Self::Weighted),
            Ok("weighted-sparse") => Some(Self::WeightedSparse),
            _ => None,
        }
    }
}

#[derive(Clone, Copy)]
struct Edge {
    predicate: TermId,
    leaf: usize,
    by_center: Perm,
}

impl Edge {
    fn new(pat: [Slot; 3], center: usize) -> Option<Self> {
        let [Slot::Var(s), Slot::Const(Some(predicate)), Slot::Var(o)] = pat else {
            return None;
        };
        let (leaf, by_center) = match (s == center, o == center) {
            (true, false) => (o, Perm::Pso),
            (false, true) => (s, Perm::Pos),
            _ => return None,
        };
        Some(Self {
            predicate,
            leaf,
            by_center,
        })
    }
}

fn invalid_degree() -> ! {
    storage_failure(std::io::Error::new(
        std::io::ErrorKind::InvalidData,
        "page adjacency length disagrees with prefix count",
    ))
}

// TripleBatch is supplied by a storage backend. Validate the whole shape
// before using the key column to index another, even for hidden leaves.
fn check_columns(batch: &crate::model::TripleBatch) {
    if batch.cols.iter().any(|col| col.len() != batch.len()) {
        storage_failure(StorageError::other("inconsistent page scan column lengths"));
    }
}

// Both fast paths request scratch before producing any rows. A headroom
// check alone cannot keep another budget user from consuming the space
// needed for the page. Admit scratch only after reserving both charges.
// The temporary charge drops if another user wins the race.
fn page_workspace<'a>(
    budget: &'a MemoryBudget,
    output: &mut Option<Reservation<'a>>,
    max_cells: usize,
    scratch: u64,
) -> Option<Reservation<'a>> {
    let page = (max_cells * size_of::<TermId>()) as u64;
    // Sparse continuation may request workspace after an initial run.
    // Its already reserved output counts toward the same full page.
    let extra = page.saturating_sub(output.as_ref()?.bytes());
    if budget.available().checked_sub(extra)? < scratch {
        return None;
    }
    let workspace = budget.try_charge(scratch).ok()?;
    output.as_mut()?.try_resize(page).ok()?;
    Some(workspace)
}

/// The two disjoint rank intervals are in storage order, regardless of
/// their order on the page. A streaming snapshot needs at most one pass.
/// A borrowed adjacency skips the gap without a storage extension.
fn visit_inner<S: Snapshot + ?Sized>(
    snap: &S,
    check: &impl Fn(),
    edge: Edge,
    center: TermId,
    degree: u64,
    ranges: [std::ops::Range<u64>; 2],
    mut emit: impl FnMut(u64, TermId),
) {
    let prefix = [edge.predicate, center];
    let perm = edge.by_center;
    if let Some(tail) = snap.matching_tail(perm, &prefix) {
        if tail.len() as u64 != degree {
            invalid_degree()
        }
        for i in ranges.into_iter().flatten() {
            emit(i, tail[i as usize][1]);
        }
        return;
    }
    if let Some(rows) = snap.matching_rows(perm, &prefix) {
        if rows.len() as u64 != degree {
            invalid_degree()
        }
        for i in ranges.into_iter().flatten() {
            emit(i, rows[i as usize][2]);
        }
        return;
    }
    let mut base = 0u64;
    for batch in snap.scan(perm, &prefix) {
        check();
        let batch = batch.unwrap_or_else(|e| storage_failure(e));
        check_columns(&batch);
        if batch.len() as u64 > degree - base {
            invalid_degree()
        }
        let end = base + batch.len() as u64;
        for ranks in &ranges {
            for i in ranks.start.max(base)..ranks.end.min(end) {
                emit(i, batch.cols[2][(i - base) as usize]);
            }
        }
        if end >= ranges[1].end {
            return;
        }
        base = end;
    }
    invalid_degree()
}

/// Materialize only the clipped rectangle. Inner ranks occur periodically
/// at stride degree, even when several rows project to identical bindings.
struct Rectangle<'r> {
    key: TermId,
    leaves: &'r [TermId],
    merged: Option<&'r [TermId]>,
    degree: u64,
    offset: u64,
    access: Access,
}

impl Rectangle<'_> {
    /// A declined capability may fall back only before the first ID.
    /// Verify exact rank coverage before accepting a provider's page.
    fn try_rank<S: Snapshot + ?Sized>(
        &self,
        snap: &S,
        check: &impl Fn(),
        edge: Edge,
        ranges: &[std::ops::Range<u64>],
        emit: &mut impl FnMut(u64, TermId),
    ) -> bool {
        if matches!(self.access, Access::Scan) {
            return false;
        }
        let mut expected = ranges.iter().cloned().flatten();
        let mut started = false;
        let invalid = || {
            storage_failure(std::io::Error::new(
                std::io::ErrorKind::InvalidData,
                "page rank reader did not honor the requested intervals",
            ))
        };
        let accepted = snap
            .visit_tail_ranks(
                edge.by_center,
                &[edge.predicate, self.key],
                self.degree,
                ranges,
                check,
                &mut |rank, id| {
                    if expected.next() != Some(rank) || id == UNBOUND {
                        invalid();
                    }
                    started = true;
                    emit(rank, id);
                },
            )
            .unwrap_or_else(|e| storage_failure(e));
        if accepted && expected.next().is_some() || !accepted && started {
            invalid();
        }
        accepted
    }

    /// Returns the number of logical intervals and the number of IDs
    /// supplied by native rank access. The latter excludes repetitions.
    fn project<S: Snapshot + ?Sized>(
        &self,
        snap: &S,
        check: &impl Fn(),
        center: usize,
        [outer, inner]: [Edge; 2],
        projection: &[usize],
        out: &mut [TermId],
    ) -> (u64, u64) {
        let width = projection.len();
        let take = (out.len() / width) as u64;
        let begin = self.offset % self.degree;
        let mut rank = (self.offset / self.degree) as usize;
        let mut remaining = self.degree - begin;
        for (i, row) in out.chunks_exact_mut(width).enumerate() {
            if i.is_multiple_of(4096) {
                check();
            }
            for (cell, &slot) in row.iter_mut().zip(projection) {
                if slot == center {
                    *cell = self.key;
                } else if slot == outer.leaf {
                    *cell = self.leaves[rank];
                } else if slot == inner.leaf
                    && let Some(tails) = self.merged
                {
                    *cell = tails[(self.degree - remaining) as usize];
                }
            }
            remaining -= 1;
            if remaining == 0 {
                remaining = self.degree;
                rank += 1;
            }
        }
        if self.merged.is_some() || !projection.contains(&inner.leaf) {
            return (0, 0);
        }
        let cycle = self.degree.min(take);
        let suffix = cycle.min(self.degree - begin);
        let prefix = cycle - suffix;
        let mut written = 0usize;
        // Only one inner cycle needs decoding. Scatter by absolute rank
        // so even a prefix read before its suffix lands in bag order.
        let ranges = [0..prefix, begin..begin + suffix];
        let mut scatter = |r: u64, id| {
            let mut i = if r >= begin {
                r - begin
            } else {
                self.degree - begin + r
            };
            while i < take {
                if written.is_multiple_of(4096) {
                    check();
                }
                written += 1;
                for (col, &slot) in projection.iter().enumerate() {
                    if slot == inner.leaf {
                        out[i as usize * width + col] = id;
                    }
                }
                i = i.saturating_add(self.degree);
            }
        };
        let ranked = self.try_rank(snap, check, inner, &ranges, &mut scatter);
        if !ranked {
            visit_inner(snap, check, inner, self.key, self.degree, ranges, scatter);
        }
        (1 + u64::from(prefix != 0), if ranked { cycle } else { 0 })
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// Keep growth geometric up to the last affordable cell. A non-power
    /// of two budget must not force one reallocation per subsequent run.
    fn grow_page(
        &self,
        ids: &mut Vec<TermId>,
        end: usize,
        max_cells: usize,
        charge: &mut Option<Reservation<'_>>,
    ) {
        let cell = size_of::<TermId>() as u64;
        let mut target = end.next_power_of_two().min(max_cells);
        let held = charge.as_ref().map_or(0, Reservation::bytes);
        if let Some(budget) = self.budget
            && held < target as u64 * cell
        {
            let available = held.saturating_add(budget.available()) / cell;
            // Ask the ledger for at least the required size, so a refusal
            // takes the normal ResourceLimit path before allocation.
            target = end.max((target as u64).min(available) as usize);
            Self::resize(charge, target as u64 * cell);
        }
        if ids.try_reserve_exact(target - ids.len()).is_err() {
            if let Some(budget) = self.budget {
                budget.oversized_workspace();
            }
            limits::over_budget(limits::OverBudget {
                requested: target as u64 * cell,
                available: 0,
            });
        }
        if ids.capacity() > target && ids.capacity() as u64 * cell > held {
            Self::resize(charge, ids.capacity() as u64 * cell);
        }
    }

    // The caller decides whether fusion is legal. Keep the physical
    // experiment and its timing entirely inside the page operator.
    pub(super) fn try_factor_page(
        &self,
        patterns: &[TriplePattern],
        projection: &[usize],
        start: usize,
        limit: usize,
    ) -> Option<(Vec<TermId>, usize)> {
        let access = Access::selected()?;
        phase::bgp(|| self.factor_page(patterns, projection, start, limit, access))
    }

    fn factor_page(
        &self,
        patterns: &[TriplePattern],
        projection: &[usize],
        start: usize,
        limit: usize,
        access: Access,
    ) -> Option<(Vec<TermId>, usize)> {
        let [a, b] = patterns else { return None };
        // Bound the experiment to finite pages of at most 8 MiB of IDs.
        let width = projection.len();
        let max_cells = width.checked_mul(limit)?;
        if width == 0 || max_cells > MAX_PAGE_CELLS {
            return None;
        }
        let pats = [self.slots(a), self.slots(b)];
        let center = pattern::star_center(&pats)?;
        let edges = [Edge::new(pats[0], center)?, Edge::new(pats[1], center)?];
        let center_only = projection == [center];
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(patterns, 1));

        if let Some(t) = trace.as_mut() {
            t.note("fused", "slice-project-bgp");
            t.note("cardinality", "page");
            t.note(
                "page_mode",
                match access {
                    Access::Scan => "scan",
                    Access::Rank => "rank",
                    Access::Adaptive => "adaptive",
                    Access::Profile => "profile",
                    Access::Suffix => "suffix",
                    Access::Weighted => "weighted",
                    Access::WeightedSparse => "weighted-sparse",
                },
            );
        }
        self.check();
        if limit == 0 {
            if let Some(t) = trace {
                t.finish("factor-page", 0);
            }
            return Some((Vec::new(), 0));
        }
        // Match the ordinary planner or its first greedy pick, including
        // ties. Center-only SELECT already uses ascending center ID order.
        let planned = if center_only {
            None
        } else {
            self.planned_order_est(
                &pats,
                &[self.empty_row()],
                &range::Ranges::new(),
                trace.is_some(),
            )
        };
        self.check();
        let count = |perm, prefix: &[TermId]| {
            self.check();
            let n = self
                .snap
                .count(perm, prefix)
                .unwrap_or_else(|e| storage_failure(e));
            self.check();
            n
        };
        let cardinalities = || edges.map(|e| count(Perm::Pso, &[e.predicate]));
        let mut totals = None;
        let first = match planned {
            Some((order, estimates)) => {
                let first = order[0];
                if let Some(t) = trace.as_mut() {
                    t.planned(&order, estimates);
                }
                first
            }
            None => {
                let counts = cardinalities();
                totals = Some(counts);
                usize::from((counts[1] as f64) < counts[0] as f64)
            }
        };
        let outer = edges[first];
        let inner = edges[1 - first];
        if matches!(access, Access::Weighted | Access::WeightedSparse)
            && let Some((ids, rows)) = self.weighted_page(
                matches!(access, Access::WeightedSparse),
                [outer, inner],
                center,
                projection,
                start,
                limit,
                trace.as_mut(),
            )
        {
            if let Some(mut t) = trace {
                t.note("page_first", first);
                t.finish("factor-page", rows);
            }
            return Some((ids, rows));
        }
        let scan = if center_only {
            outer.by_center
        } else {
            Perm::Pso
        };
        let key_col = if scan == outer.by_center { 1 } else { 2 };
        let mut ids = Vec::new();
        let mut charge = self.reserve(0);
        let mut skip = start as u128;
        let mut left = limit;
        let mut runs = 0u64;
        let mut reads = 0u64;
        let mut allocations = 0usize;
        let mut rank_reads = 0u64;
        let mut rank_ids = 0u64;
        let mut last = None;
        let mut degree = 0u64;
        let mut cursor = None;
        let mut demand = profile::Demand::new([outer, inner], access, start, limit, max_cells);
        let sizes = || {
            let counts = totals.unwrap_or_else(cardinalities);
            [counts[first], counts[1 - first]]
        };
        // Both scan and count may be the first operation on a cold
        // predicate. Defer preparing the inner until the first outer
        // row actually needs its degree.
        let prepare = |predicate| {
            self.snap
                .prepare_predicate(predicate, &|| self.check())
                .unwrap_or_else(|e| storage_failure(e));
        };
        prepare(outer.predicate);
        let mut source = self.snap.scan(scan, &[outer.predicate]);
        'scan: while let Some(batch) = source.next() {
            self.check();
            let batch = batch.unwrap_or_else(|e| storage_failure(e));
            check_columns(&batch);
            let keys = &batch.cols[key_col];
            if runs == 0 && !keys.is_empty() && inner.predicate != outer.predicate {
                prepare(inner.predicate);
            }
            // PSO with the center in object position is not ordered on
            // that key. Never reorder the outer relation to enable a merge.
            if runs == 0
                && key_col == 1
                && matches!(access, Access::Adaptive | Access::Profile | Access::Suffix)
                && let Some(&key) = keys.first()
            {
                last = Some(key);
                degree = count(inner.by_center, &[inner.predicate, key]);
                cursor = merge::Cursor::open(
                    self.snap,
                    inner,
                    (keys, start.saturating_add(limit), degree),
                    sizes,
                    max_cells,
                    self.budget,
                    &mut charge,
                );
            }
            let mut base = 0;
            for run in keys.chunk_by(|a, b| a == b) {
                if runs.is_multiple_of(4096) {
                    self.check();
                }
                runs += 1;
                let leaves = &batch.cols[3 - key_col][base..base + run.len()];
                base += run.len();
                let key = run[0];
                let merged = cursor.as_mut().and_then(|c| {
                    c.lookup(key, run.len(), &|| self.check(), || {
                        // Retiring the cursor returns unused page headroom.
                        Self::resize(&mut charge, (ids.capacity() * size_of::<TermId>()) as u64);
                    })
                });
                if let Some(values) = merged {
                    if last == Some(key) && degree != values.len() as u64 {
                        invalid_degree()
                    }
                    degree = values.len() as u64;
                    last = Some(key);
                } else if last != Some(key) {
                    degree = if key_col == 2 && matches!(access, Access::Profile | Access::Suffix) {
                        use profile::Decision;
                        match demand.next(
                            self.snap,
                            self.budget,
                            [key, leaves[0]],
                            (skip, left),
                            sizes,
                            &|| self.check(),
                        ) {
                            Decision::Degree(d) => d,
                            Decision::Exhausted(remaining) => {
                                skip = remaining;
                                break 'scan;
                            }
                            Decision::Restart(from, local) => {
                                source = self.snap.scan_from(scan, &[outer.predicate], from);
                                skip = local;
                                last = None;
                                continue 'scan;
                            }
                        }
                    } else {
                        count(inner.by_center, &[inner.predicate, key])
                    };
                    last = Some(key);
                }
                let size = run.len() as u128 * u128::from(degree);
                if skip >= size {
                    skip -= size;
                    continue;
                }

                let take = (size - skip).min(left as u128) as usize;
                let offset = skip;
                skip = 0;
                let begin = ids.len();
                let end = begin + take * width;
                if end > ids.capacity() {
                    demand.make_room(end - ids.capacity(), self.budget);
                    self.grow_page(&mut ids, end, max_cells, &mut charge);
                    allocations += 1;
                }
                ids.resize(end, UNBOUND);
                // offset is bounded by the original usize OFFSET. Only
                // the rectangle product above can need more than 64 bits.
                let rect = Rectangle {
                    key,
                    leaves,
                    merged,
                    degree,
                    offset: offset as u64,
                    access,
                };
                let (ranges, ranked) = rect.project(
                    self.snap,
                    &|| self.check(),
                    center,
                    [outer, inner],
                    projection,
                    &mut ids[begin..],
                );
                reads += ranges;
                rank_reads += u64::from(ranked != 0);
                rank_ids += ranked;
                left -= take;
                if demand.done(limit - left) {
                    break 'scan;
                }
            }
        }
        self.check();
        demand.finish(limit - left, trace.as_mut());
        if let Some(mut t) = trace {
            t.note("page_first", first);
            t.note("page_runs", runs);
            t.note("page_skipped", start as u128 - skip);
            t.note("page_inner_ranges", reads);
            t.note("page_allocations", allocations);
            t.note("page_rank_reads", rank_reads);
            t.note("page_rank_ids", rank_ids);
            if matches!(access, Access::Adaptive | Access::Profile | Access::Suffix) {
                let (merged, rows, retired) =
                    cursor.as_ref().map_or((0, 0, false), merge::Cursor::stats);
                t.note("page_merge_runs", merged);
                t.note("page_merge_rows", rows);
                t.note("page_merge_retired", u8::from(retired));
            }
            t.finish("factor-page", limit - left);
        }
        Some((ids, limit - left))
    }
}

#[cfg(test)]
mod guards;
#[cfg(test)]
mod tests;
