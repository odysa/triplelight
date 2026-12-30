//! Ask the snapshot for a page addressed by cumulative inner degrees.
//! Only incoming pairs use the required order (PSO outer, POS inner).
//! Keep the planner's orientation until the final projection so dropping
//! a leaf preserves every duplicate and the exact order of the slice.
use super::*;

fn invalid_page() -> ! {
    storage_failure(std::io::Error::new(
        std::io::ErrorKind::InvalidData,
        "invalid weighted PSO page or callback sequence",
    ))
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(super) fn weighted_page(
        &self,
        sparse: bool,
        [outer, inner]: [Edge; 2],
        center: usize,
        projection: &[usize],
        start: usize,
        limit: usize,
        trace: Option<&mut plan_trace::Trace>,
    ) -> Option<(Vec<TermId>, usize)> {
        // A center-only SELECT already has ascending center order.
        if projection == [center] || outer.by_center != Perm::Pos || inner.by_center != Perm::Pos {
            if let Some(t) = trace {
                t.note("page_weighted", "shape");
            }
            return None;
        }

        // The caller checked the product and the 8 MiB page cap. The two
        // callbacks share an output reservation. Only accepted scratch
        // requires prepayment. Otherwise charge as actual rows arrive.
        let max_cells = projection.len() * limit;
        let mut ids = Vec::new();
        let output = std::cell::RefCell::new(self.reserve(0));
        let mut allocations = 0usize;
        let mut workspace = None;
        let mut admitted = None;
        let mut previous = None;
        let rows = std::cell::Cell::new(0usize);
        self.check();
        let visit = if sparse {
            S::visit_sparse_pso
        } else {
            S::visit_weighted_pso
        };
        let result = visit(
            self.snap,
            [outer.predicate, inner.predicate],
            start,
            limit,
            &mut |bytes| {
                self.check();
                if admitted.is_some() || (!sparse && rows.get() != 0) || (sparse && bytes == 0) {
                    invalid_page();
                }
                admitted = Some(0);
                // Even LIMIT 1 can require a window per object label.
                // Without a user budget, allow one maximum page of scratch.
                // A refusal continues the same ordered walk in constant space.
                if self.budget.is_none() && bytes > MAX_PAGE_CELLS * size_of::<TermId>() {
                    return false;
                }
                if let Some(budget) = self.budget
                    && bytes != 0
                {
                    let Some(charge) =
                        page_workspace(budget, &mut output.borrow_mut(), max_cells, bytes as u64)
                    else {
                        return false;
                    };
                    workspace = Some(charge);
                }
                admitted = Some(bytes);
                true
            },
            &|| self.check(),
            &mut |index, triple| {
                // The unprojected keys of a graph are strictly ordered,
                // even on self joins where both subjects can be equal.
                if index != rows.get()
                    || index >= limit
                    || triple.contains(&UNBOUND)
                    || previous.is_some_and(|p| p >= triple)
                {
                    invalid_page();
                }
                previous = Some(triple);
                rows.set(index + 1);
                let end = ids.len() + projection.len();
                if end > ids.capacity() {
                    self.grow_page(&mut ids, end, max_cells, &mut output.borrow_mut());
                    allocations += 1;
                }
                for chunk in projection.chunks(4096) {
                    self.check();
                    ids.extend(chunk.iter().map(|&slot| {
                        if slot == outer.leaf {
                            triple[0]
                        } else if slot == center {
                            triple[1]
                        } else if slot == inner.leaf {
                            triple[2]
                        } else {
                            UNBOUND
                        }
                    }));
                }
            },
        );
        drop(workspace);
        let report = result.unwrap_or_else(|e| storage_failure(e));
        self.check();
        let Some(page) = report else {
            // Only a clean refusal may retry the ordinary rectangle path.
            if admitted.is_some() || rows.get() != 0 {
                invalid_page();
            }
            if let Some(t) = trace {
                t.note("page_weighted", "unsupported");
            }
            return None;
        };
        if page.rows != rows.get()
            || page.skipped > start
            || (page.rows != 0 && page.skipped != start)
            || page.scratch != admitted.unwrap_or(0)
            || (sparse && page.scratch_denied != (admitted == Some(0)))
        {
            invalid_page();
        }
        if let Some(t) = trace {
            t.note("page_weighted", "used");
            t.note("page_weighted_outer", page.outer);
            t.note("page_weighted_groups", page.groups);
            t.note("page_weighted_slots", page.slots);
            t.note("page_weighted_windows", page.windows);
            t.note("page_weighted_scratch", page.scratch);
            if sparse {
                t.note("page_weighted_scratch_denied", page.scratch_denied);
                t.note("page_frontier_labels", page.frontier_labels);
                t.note("page_frontier_rows", page.frontier_rows);
                t.note("page_frontier_slots", page.frontier_slots);
            }
            t.note("page_skipped", page.skipped);
            t.note("page_allocations", allocations);
            // No executor-side rectangles or rank calls in this route.
            t.note("page_runs", 0);
            t.note("page_inner_ranges", 0);
            t.note("page_rank_reads", 0);
            t.note("page_rank_ids", 0);
        }
        Some((ids, page.rows))
    }
}
