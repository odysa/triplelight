//! Collect the candidate intersection, usually in a single pass.
//! A short rank is valid through exactly 65,535 candidates.
//! Tight budgets can admit a shallow traversal even when two full stacks
//! would not fit. No search can grow a stack behind the budget's back.
use super::super::{Frame, Mark, Rank, Search, slots};
use super::{Layout, Links, PathBuffer, Scope, Snapshot, Stats, TermId, adjacent, cursors, domain};
use crate::{MemoryBudget, limits::Reservation, model::Perm};

const ID: usize = size_of::<TermId>();

// A lower bound on live bytes even if the DFS needs only one frame.
// The admission check for the actual workspace follows collection.
fn limit(layout: Layout, available: u64) -> usize {
    let fits = |bytes| usize::try_from(available / bytes as u64).unwrap_or(usize::MAX);
    if matches!(layout, Layout::Plain | Layout::Bits) {
        return fits(ID + size_of::<u32>()).min(super::MAX_ACTIVE);
    }
    if layout == Layout::Single {
        return fits(ID + Search::<u32>::bytes(1) as usize).min(u32::MAX as usize);
    }
    let small = fits(ID + size_of::<Mark<u16>>()).min(u16::MAX as usize);
    let large = fits(ID + size_of::<Mark<u32>>()).min(u32::MAX as usize);
    small.max(large)
}

fn collect<'a, const MEMBERSHIP: bool, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    layout: Layout,
    stats: &mut Stats,
) -> Option<PathBuffer<'a, TermId>> {
    let max = limit(
        layout,
        scope.budget.map_or(u64::MAX, MemoryBudget::available),
    );
    let mut ids = scope.list(ID as u64);
    let mut refill = false;
    let scan = domain(scope, links, &mut stats.fill_seeks, |id| {
        stats.candidates = stats.candidates.checked_add(1)?;
        if stats.candidates > max {
            // Even the smallest workspace cannot admit this prefix.
            // Do not finish a potentially very long scan before fallback.
            return None;
        }
        if MEMBERSHIP && refill {
            return Some(());
        }
        if ids.len() == ids.values.capacity() {
            // At most three simultaneous ID slots per observed candidate,
            // counting the old buffer during each geometric growth.
            let next = ids.len().saturating_mul(2).max(2).min(max);
            // A large old allocation can block even a one-slot resize.
            // Count the tail, then refill once without that overlap.
            if MEMBERSHIP
                && scope
                    .budget
                    .is_some_and(|b| b.available() < next as u64 * ID as u64)
            {
                refill = true;
                return Some(());
            }
            ids.stage_capacity(next)?;
            if ids.values.capacity() != next {
                return None;
            }
        }
        ids.values.push(id);
        Some(())
    });
    stats.id_capacity = ids.values.capacity();
    if MEMBERSHIP && refill {
        stats.count_seeks = std::mem::take(&mut stats.fill_seeks);
    }
    scan?;
    stats.domain_complete = true;
    if MEMBERSHIP && refill {
        drop(ids);
        stats.id_capacity = 0;
        let exact = super::fill(scope, links, stats.candidates, &mut stats.fill_seeks)?;
        stats.id_capacity = exact.values.capacity();
        return (stats.id_capacity == stats.candidates).then_some(exact);
    }
    let n = ids.len();
    debug_assert_eq!(n, stats.candidates);
    if stats.id_capacity == n {
        return Some(ids);
    }
    // Both allocations are charged during the optional tightening copy.
    // When the copy cannot fit, keep slack for the membership layouts
    // or a narrow adaptive DFS whose full arrays still fit in 28n.
    if scope
        .budget
        .is_some_and(|b| b.available() < n as u64 * ID as u64)
    {
        return (MEMBERSHIP
            || (layout == Layout::Adaptive
                && n <= u16::MAX as usize
                && stats.id_capacity * 4 <= 7 * n))
            .then_some(ids);
    }
    let mut exact = scope.list(ID as u64);
    exact.stage_capacity(n)?;
    if exact.values.capacity() != n {
        return None;
    }
    for chunk in ids.chunks(4096) {
        scope.check();
        exact.values.extend_from_slice(chunk);
    }
    stats.id_capacity = n;
    Some(exact)
}

pub(super) fn search<'a, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    layout: Layout,
    stats: &mut Stats,
) -> Option<PathBuffer<'a, TermId>> {
    let mut ids = match layout {
        Layout::Plain | Layout::Bits => collect::<true, _>(scope, links, layout, stats)?,
        _ => collect::<false, _>(scope, links, layout, stats)?,
    };
    if ids.is_empty() {
        return Some(ids);
    }
    let mut arms = cursors(scope, links, Perm::Pso)?;
    let mut edges = 0;
    let mut seek = |node, from| adjacent(&mut arms.values, node, from, &mut edges);
    let check = || scope.check();
    let result = if layout == Layout::Bits {
        super::membership::retain::<true>(&mut ids.values, scope.budget, &mut seek, &check, stats)
    } else if layout == Layout::Plain {
        super::membership::retain::<false>(&mut ids.values, scope.budget, &mut seek, &check, stats)
    } else if layout == Layout::Single {
        // Isolate the collection change by invoking the original packed kernel.
        let bytes = Search::<u32>::bytes(ids.len());
        let _held = scope.budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
        stats.rank_bytes = size_of::<u32>();
        stats.stack_capacity = ids.len();
        stats.scc_bytes = bytes;
        Search::<u32>::packed(&mut ids.values, &mut seek, &check)
    } else if ids.len() <= u16::MAX as usize {
        Search::<u16>::adaptive(&mut ids.values, scope.budget, &mut seek, &check, stats)
    } else {
        Search::<u32>::adaptive(&mut ids.values, scope.budget, &mut seek, &check, stats)
    };
    stats.edge_seeks = edges;
    result?;
    Some(ids)
}

impl<R: Rank> Search<R> {
    fn adaptive(
        ids: &mut Vec<TermId>,
        budget: Option<&MemoryBudget>,
        seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>,
        check: &impl Fn(),
        stats: &mut Stats,
    ) -> Option<()> {
        let n = ids.len();
        if n > R::NONE.index() {
            return None;
        }
        let full = Self::bytes(n);
        let limited = budget.is_some_and(|b| b.available() < full);
        let cap = if limited { 0 } else { n };
        let fixed = n as u64 * size_of::<Mark<R>>() as u64;
        let initial = if limited { fixed } else { full };
        let mut held = budget.map(|b| b.try_charge(initial)).transpose().ok()?;
        stats.rank_bytes = size_of::<R>();
        stats.scc_bytes = initial;
        stats.stack_capacity = cap;
        let mut search = Self {
            marks: slots(n)?,
            active: slots(cap)?,
            path: slots(cap)?,
        };
        for i in 0..n {
            if i.is_multiple_of(4096) {
                check();
            }
            search.marks.push(Mark::fresh(i));
        }
        if limited {
            let charge = held.as_mut()?;
            let budget = budget?;
            search.limited(ids, seek, check, |s| {
                s.grow(charge, fixed, budget.available(), stats)
            })?;
        } else {
            search.run(ids, seek, check);
        }
        search.compact(ids, |_| {}, check);
        Some(())
    }

    fn pair_bytes() -> u64 {
        (size_of::<R>() + size_of::<Frame<R>>()) as u64
    }

    // Each frame owns a distinct unresolved rank. Thus active.len() is
    // always an upper bound on path.len(). Admit both stacks together.
    fn grow(
        &mut self,
        held: &mut Reservation<'_>,
        fixed: u64,
        free: u64,
        stats: &mut Stats,
    ) -> Option<()> {
        let old = self.active.capacity();
        let affordable = usize::try_from(free / Self::pair_bytes()).unwrap_or(usize::MAX);
        let next = old
            .saturating_mul(2)
            .max(4)
            .min(self.marks.len().checked_sub(old)?)
            .min(affordable)
            .max(old.checked_add(1)?);
        // Even if a concurrent operator frees bytes, never overshoot
        // the fully provisioned workspace during growth.
        let peak = old.checked_add(next).filter(|&n| n <= self.marks.len())?;
        let bytes =
            |slots: usize| fixed.checked_add((slots as u64).checked_mul(Self::pair_bytes())?);
        let overlap = bytes(peak)?;
        held.try_resize(overlap).ok()?;
        // The reservation includes both arrays at their old and new sizes.
        // Record it even if either subsequent allocation fails.
        stats.stack_capacity = stats.stack_capacity.max(peak);
        stats.scc_bytes = stats.scc_bytes.max(overlap);
        self.active
            .try_reserve_exact(next - self.active.len())
            .ok()?;
        self.path.try_reserve_exact(next - self.path.len()).ok()?;
        if self.active.capacity() != next || self.path.capacity() != next {
            return None;
        }
        held.try_resize(bytes(next)?).ok()?;
        Some(())
    }

    // Same lowlink transitions as Search::run, with a fallible capacity
    // check only on entry to a fresh rank. Discard all marks on refusal.
    fn limited(
        &mut self,
        ids: &[TermId],
        seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>,
        check: &impl Fn(),
        mut expand: impl FnMut(&mut Self) -> Option<()>,
    ) -> Option<()> {
        for root in 0..ids.len() {
            if root.is_multiple_of(4096) {
                check();
            }
            if self.marks[root].successor.index() != root {
                continue;
            }
            if self.active.len() == self.active.capacity() {
                expand(self)?;
            }
            self.open(root, root);
            while !self.path.is_empty() {
                if let Some(rank) = self.neighbor(ids, seek, check) {
                    if self.active.len() == self.active.capacity()
                        && self.marks[rank].successor.index() == rank
                    {
                        expand(self)?;
                    }
                    self.follow(rank);
                } else {
                    self.close(check);
                }
            }
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Interrupt;

    #[test]
    fn limited_stack_growth_checks_cancellation_and_overlapping_reservations() {
        let n = 1024;
        // Each independent cycle has eight ranks. Going from four to
        // eight entries needs space for twelve stack pairs at once.
        let needed = 6 * n + 8 * 12;
        for (bytes, stop) in [(needed, false), (needed - 1, false), (needed, true)] {
            let budget = MemoryBudget::new(bytes).with_accounting();
            let interrupt = Interrupt::new();
            let mut ids = (1..=n).map(TermId).collect();
            let mut stats = Stats::default();
            let mut edges = |TermId(x): TermId, from: TermId| {
                if stop && x == 132 {
                    interrupt.cancel();
                }
                let y = TermId(if x.is_multiple_of(8) { x - 7 } else { x + 1 });
                (y >= from).then_some(y)
            };
            let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                Search::<u16>::adaptive(
                    &mut ids,
                    Some(&budget),
                    &mut edges,
                    &|| interrupt.check(),
                    &mut stats,
                )
            }));
            if stop {
                assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
                assert!(budget.report().unwrap().unwound_bytes > 0);
            } else if bytes < needed {
                assert!(result.unwrap().is_none());
                assert!(budget.report().unwrap().refusals > 0);
            } else {
                assert!(result.unwrap().is_some());
                assert_eq!(stats.stack_capacity, 12);
                assert_eq!(stats.scc_bytes, needed);
                assert_eq!(budget.report().unwrap().peak_reserved_bytes, needed);
            }
            assert!(ids.into_iter().eq((1..=n).map(TermId)));
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn a_short_path_can_retain_many_unresolved_ranks() {
        // Each group has one hub and seven leaves with return edges.
        // Only two frames are live at a time, but each returning leaf
        // stays active until the group closes.
        let n = 1024;
        let needed = 6 * n + 8 * 12;
        for bytes in [needed, needed - 1] {
            let budget = MemoryBudget::new(bytes).with_accounting();
            let mut stats = Stats::default();
            let mut ids = (1..=n).map(TermId).collect();
            let mut edges = |TermId(x): TermId, TermId(lo): TermId| {
                let hub = 1 + (x - 1) / 8 * 8;
                let y = if x == hub { (hub + 1).max(lo) } else { hub };
                (lo <= y && y < hub + 8).then_some(TermId(y))
            };
            let result =
                Search::<u16>::adaptive(&mut ids, Some(&budget), &mut edges, &|| {}, &mut stats);
            assert_eq!(result.is_some(), bytes == needed);
            if bytes == needed {
                assert_eq!(stats.stack_capacity, 12);
                assert_eq!(budget.report().unwrap().peak_reserved_bytes, needed);
            } else {
                assert!(budget.report().unwrap().refusals > 0);
            }
            assert!(ids.into_iter().eq((1..=n).map(TermId)));
            assert_eq!(budget.used(), 0);
        }
    }
}

#[cfg(test)]
mod refusal {
    use super::*;

    #[test]
    fn unpaid_marks_do_not_appear_as_reserved_bytes() {
        let budget = MemoryBudget::new(5).with_accounting();
        let mut stats = Stats::default();
        let mut ids = vec![TermId(1)];
        assert!(
            Search::<u16>::adaptive(
                &mut ids,
                Some(&budget),
                &mut |_, _| unreachable!(),
                &|| {},
                &mut stats,
            )
            .is_none()
        );
        assert_eq!(
            (stats.scc_bytes, stats.rank_bytes, stats.stack_capacity),
            (0, 0, 0)
        );
        let report = budget.report().unwrap();
        assert_eq!(report.peak_reserved_bytes, 0);
        assert_eq!(report.refusals, 1);
        assert_eq!(budget.used(), 0);
    }
}
