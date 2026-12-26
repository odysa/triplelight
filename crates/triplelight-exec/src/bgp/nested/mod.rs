//! Index nested-loop execution owns the mutable join order, bound slots
//! and post-join consumers. Only this module can fuse a start or suffix.
//! The flat-row planner chooses fixed or greedy execution and other
//! operators continue to see the same evaluation entry points.
mod anchor;
mod lookahead;
mod pair;
mod seed;

use super::{Bgp, Consumer, FilterRows, HashSet, Selection, Slot, Snapshot, TermId, Trace};

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// One join step shared by both evaluation orders: extend `rows` by pattern `pat`, mark its variables bound, then
    /// let `post` apply whatever has become evaluable. With a plan trace (`plan_trace`), records the step as pattern `pi`.
    fn join_step(
        &self,
        pat: &[Slot; 3],
        pi: usize,
        mut rows: Vec<TermId>,
        bound: &mut HashSet<usize>,
        post: &mut Consumer<'_>,
        selection: &mut Option<Selection<'_>>,
        mut trace: Option<&mut Trace>,
    ) -> Vec<TermId> {
        let t = trace.is_some().then(std::time::Instant::now);
        let mut input = rows.len();
        let union = post
            .distinct
            .as_mut()
            .and_then(|d| d.union(self.snap, pat, bound, &rows, || self.check()));
        let fused = union.is_some();
        let mut proof = None;
        let (mut out, access) = if !fused && self.retain_members(pat, &mut rows) {
            (rows, "member-merge")
        } else {
            // Greedy execution withholds the test while an earlier
            // rejection could still change a subsequent order choice.
            // Keep in-place member merges and other consumers untouched.
            let _slack = if selection.is_some() && post.filter.is_none() && post.distinct.is_none()
            {
                let held = self.select_bound(&mut rows, bound, selection, trace.as_deref_mut());
                if rows.is_empty() {
                    return Vec::new();
                }
                input = rows.len();
                held
            } else {
                None
            };
            let result = if let Some(out) = union {
                (out, "witness-union")
            } else if selection.is_some()
                && let Some(out) = self.extend_selected(pat, &rows, bound, selection)
            {
                (out, "path-membership")
            } else if let Some((out, scanned)) = self.extend_range(pat, &rows) {
                proof = scanned;
                (out, "range")
            } else {
                self.extend_unranged(pat, &rows)
            };
            self.check_budget(input.saturating_add(result.0.len()));
            result
        };
        let extended = out.len();
        for s in pat {
            if let Slot::Var(v) = s {
                bound.insert(*v);
            }
        }
        if let Some(filter) = &mut post.filter {
            filter(&mut out, bound, proof);
        }
        if let Some(d) = &mut post.distinct {
            d.after_join(pat, bound, &mut out, fused, || self.check());
        }
        if let (Some(tr), Some(t)) = (trace, t) {
            let w = self.w.max(1);
            tr.step(Some(pi), access, input / w, extended / w, out.len() / w, t)
        }
        out
    }

    /// Greedy order with exact index counts, evaluated by index nested-loop joins.
    /// `post` runs after every join step with the set of variables bound so far (used to apply filters as early as
    /// their variables are bound).
    pub fn eval_greedy(
        &self,
        pats: &[[Slot; 3]],
        leaves: &[usize],
        rows: Vec<TermId>,
        filter: &mut FilterRows<'_>,
        trace: Option<&mut Trace>,
    ) -> Vec<TermId> {
        self.eval_greedy_with(
            pats,
            leaves,
            false,
            rows,
            &mut Consumer {
                filter: Some(&mut |rows, bound, _| filter(rows, bound)),
                distinct: None,
            },
            &mut None,
            trace,
        )
    }

    pub(super) fn eval_greedy_with(
        &self,
        pats: &[[Slot; 3]],
        leaves: &[usize],
        order_free: bool,
        mut rows: Vec<TermId>,
        post: &mut Consumer<'_>,
        selection: &mut Option<Selection<'_>>,
        mut trace: Option<&mut Trace>,
    ) -> Vec<TermId> {
        let w = self.w;
        if rows.is_empty() {
            return rows;
        }
        let mut remaining: Vec<usize> = (0..pats.len()).collect();
        let mut bound = self.bound_in_every_row(&rows);
        let sample = order_free && self.budget.is_none();
        let fuse = self.budget.is_some()
            && self.ranges.is_none()
            && !sample
            && selection.is_none()
            && post.filter.is_none()
            && post.distinct.is_none();
        let mut seed = self.seed_mode(pats.len(), &rows, post, selection);
        let preview = selection.is_some()
            && !order_free
            && leaves.is_empty()
            && self.ranges.is_none()
            && post.filter.is_none()
            && post.distinct.is_none()
            && rows.len() == w
            && bound.is_empty()
            && super::selection::bound_enabled();
        let mut pinned = false;
        let mut sampled_steps = 0usize;
        while !remaining.is_empty() && !rows.is_empty() {
            let choice = if sample {
                self.choose_spoke(pats, &remaining, &bound, &mut rows, trace.as_deref_mut())
            } else {
                None
            };
            let k = if pinned {
                0
            } else if let Some(k) = choice {
                sampled_steps += 1;
                if rows.is_empty() {
                    break;
                }
                k
            } else {
                self.greedy_pick(pats, &remaining, leaves, &bound, &rows[..w])
            };
            if order_free
                && let Some(mode) = seed
                && let Some(start) =
                    self.bounded_start(mode, pats, remaining[k], trace.as_deref_mut())
            {
                seed = None;
                match start {
                    seed::Start::Empty => return Vec::new(),
                    seed::Start::Declined => {}
                    seed::Start::Joined {
                        slot,
                        rows: out,
                        consumed,
                    } => {
                        remaining.retain(|i| !consumed.contains(i));
                        bound.insert(slot);
                        rows = out;
                        continue;
                    }
                }
            }
            let pi = remaining.remove(k);
            if let Some(mode) = seed.take()
                && let Some(next) = self.seed_next(pats, pi, &remaining, leaves)
                && let Some((v, out)) =
                    self.seed_pair(mode, pats, [pi, remaining[next]], trace.as_deref_mut())
            {
                remaining.remove(next);
                bound.insert(v);
                rows = out;
                continue;
            }
            // Only one possible successor. Keep the actual first pick,
            // including ties and the original cardinality estimates.
            if !order_free
                && selection.is_some()
                && let &[second] = remaining.as_slice()
                && let Some(out) = self.select_pair(
                    pats,
                    [pi, second],
                    &mut rows,
                    post,
                    selection,
                    trace.as_deref_mut(),
                )
            {
                return out;
            }
            if fuse && let &[a, b] = remaining.as_slice() {
                let start = trace.is_some().then(std::time::Instant::now);
                if let Some(out) = self.anchored_tail(&pats[pi], &pats[a], &pats[b], &bound, &rows)
                {
                    if let (Some(tr), Some(t)) = (trace.as_deref_mut(), start) {
                        tr.note("tail", format_args!("{a},{b}"));
                        tr.step(
                            Some(pi),
                            "anchored-tail",
                            rows.len() / w,
                            out.len() / w,
                            out.len() / w,
                            t,
                        );
                    }
                    return out;
                }
            }
            // The unfiltered first binding determines each future choice.
            // Prove all such choices before testing the first key. On a
            // decline, keep waiting until at most one pattern remains.
            let pin = if preview
                && !pinned
                && let Some((key, _)) = selection
            {
                self.pin_selection(
                    pats,
                    pi,
                    &mut remaining,
                    &rows,
                    &bound,
                    *key,
                    trace.as_deref_mut(),
                )
            } else {
                None
            };
            pinned |= pin.is_some();
            let active = if pinned || remaining.len() <= 1 {
                &mut *selection
            } else {
                &mut None
            };
            rows = self.join_step(
                &pats[pi],
                pi,
                rows,
                &mut bound,
                post,
                active,
                trace.as_deref_mut(),
            );
            drop(pin);
        }
        if sampled_steps > 0
            && let Some(trace) = trace
        {
            trace.note("sampled_steps", sampled_steps);
        }
        rows
    }

    pub fn eval_order(
        &self,
        pats: &[[Slot; 3]],
        order: &[usize],
        rows: Vec<TermId>,
        filter: &mut FilterRows<'_>,
        trace: Option<&mut Trace>,
    ) -> Vec<TermId> {
        self.eval_order_with(
            pats,
            order,
            rows,
            &mut Consumer {
                filter: Some(&mut |rows, bound, _| filter(rows, bound)),
                distinct: None,
            },
            &mut None,
            trace,
        )
    }

    pub(super) fn eval_order_with(
        &self,
        pats: &[[Slot; 3]],
        order: &[usize],
        mut rows: Vec<TermId>,
        post: &mut Consumer<'_>,
        selection: &mut Option<Selection<'_>>,
        mut trace: Option<&mut Trace>,
    ) -> Vec<TermId> {
        let mut bound = if rows.is_empty() {
            HashSet::new()
        } else {
            self.bound_in_every_row(&rows)
        };
        if selection.is_some()
            && let &[first, second] = order
            && let Some(out) = self.select_pair(
                pats,
                [first, second],
                &mut rows,
                post,
                selection,
                trace.as_deref_mut(),
            )
        {
            return out;
        }
        let mut order = order;
        if let Some(mode) = self.seed_mode(order.len(), &rows, post, selection)
            && let Some((v, out)) =
                self.seed_pair(mode, pats, [order[0], order[1]], trace.as_deref_mut())
        {
            bound.insert(v);
            rows = out;
            order = &order[2..];
        }
        for &pi in order {
            if rows.is_empty() {
                break;
            }
            rows = self.join_step(
                &pats[pi],
                pi,
                rows,
                &mut bound,
                post,
                selection,
                trace.as_deref_mut(),
            );
        }
        rows
    }

    fn greedy_pick(
        &self,
        pats: &[[Slot; 3]],
        remaining: &[usize],
        leaves: &[usize],
        bound: &HashSet<usize>,
        row: &[TermId],
    ) -> usize {
        // A bound output-only leaf unlocks neither a filter nor another join. On
        // equal estimated fanout, let the other pattern reduce the input first.
        let is_bound_leaf = |pi: usize| {
            leaves.contains(&pi) && matches!(pats[pi][0], Slot::Var(v) if bound.contains(&v))
        };
        remaining
            .iter()
            .enumerate()
            .map(|(k, &pi)| (k, pi, self.estimate(&pats[pi], bound, row)))
            .min_by(|a, b| {
                a.2.partial_cmp(&b.2)
                    .unwrap()
                    .then_with(|| is_bound_leaf(a.1).cmp(&is_bound_leaf(b.1)))
            })
            .unwrap()
            .0
    }
}
