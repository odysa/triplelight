//! Immutable IDs allow membership to live in a rank bitmap. The sparse
//! traversal indexes only the active stack. Dense layouts use one state
//! word per rank, optionally with the same fresh-rank successor skips.
mod fresh;
mod sparse;

use super::super::Candidates;
use super::{Arm, Layout, span::Route};
use super::{FRESH, Frame, MAX_ACTIVE, NO, SELF, Stats, TermId, YES, next_candidate, slots};
use super::{Links, Members, Perm, Scope, Snapshot, adjacent, cursors, merge, span::Ids};
use crate::{MemoryBudget, limits::Reservation};
use fresh::Fresh;

const RANK: u64 = size_of::<u32>() as u64;
const FRAME: u64 = size_of::<Frame<u32>>() as u64;
const PAIR: u64 = RANK + FRAME;

pub(super) fn retain<const INDEX: bool>(
    ids: &mut Vec<TermId>,
    budget: Option<&MemoryBudget>,
    seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>,
    check: &impl Fn(),
    stats: &mut Stats,
) -> Option<()> {
    let mut search = Membership::<INDEX>::new(ids.len(), budget, check, stats)?;
    search.run(ids.as_slice(), &mut |_, node, from| seek(node, from), check)?;
    let kept = search.finish(Selection::Compact(ids), check)?;
    ids.truncate(kept);
    Some(())
}

// Exactly one in-place destination. The rank directory is empty after
// traversal and can be reused when the candidate IDs are immutable.
enum Selection<'v> {
    Compact(&'v mut [TermId]),
    ReuseIndex,
}

/// Once every rank has left the fresh set, reuse its hierarchy to
/// enumerate exactly the cycle members still awaiting an output arm.
pub(super) struct Survivors<'a> {
    ids: Ids<'a>,
    count: usize,
    remaining: Fresh,
    _held: Option<Reservation<'a>>,
}

impl Members for Survivors<'_> {
    fn count(&self) -> usize {
        self.count
    }

    fn take(
        &mut self,
        check: &impl Fn(),
        mut emit: impl FnMut(TermId) -> Option<bool>,
    ) -> Option<()> {
        let mut rank = self.remaining.next(0);
        let mut visits = 0usize;
        while rank < self.ids.len() {
            if visits.is_multiple_of(4096) {
                check();
            }
            if emit(self.ids.select(rank)?)? {
                self.remaining.remove(rank);
            }
            rank = self.remaining.next(rank + 1);
            visits += 1;
        }
        Some(())
    }
}

// A lower bound greater than id or exhaustion rules out an edge from
// this subject. A smaller key is stale, never evidence of absence. The
// two-arm domain hit itself guarantees at least one outgoing edge.
fn classify(arms: &mut [Arm<'_>], id: TermId, survey: bool, extra: &mut u64) -> Route {
    let [left, right] = arms else {
        return Route::Either;
    };
    if survey {
        left.endpoint(id, extra);
        right.endpoint(id, extra);
    }
    let possible = |arm: &Arm<'_>| arm.next.is_some_and(|key| key <= id);
    match (possible(left), possible(right)) {
        (true, false) => Route::Left,
        (false, true) => Route::Right,
        _ => Route::Either,
    }
}

pub(super) fn compressed<'a, const ROUTE: bool, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    links: &Links,
    layout: Layout,
    stats: &mut Stats,
) -> Option<Survivors<'a>> {
    let check = || scope.check();
    let survey = layout == Layout::Survey;
    // Only the dense inverse requires a state word per rank. The
    // compressed column itself charges all growth in both layouts.
    let limit = if layout == Layout::Sparse {
        MAX_ACTIVE
    } else {
        let room = scope.budget.map_or(u64::MAX, MemoryBudget::available);
        usize::try_from(room / RANK)
            .unwrap_or(usize::MAX)
            .min(MAX_ACTIVE)
    };
    let ids = Ids::collect::<ROUTE>(scope.budget, &check, &mut stats.id_peak_bytes, |emit| {
        merge(scope, links, &mut stats.fill_seeks, |id, subjects| {
            stats.candidates = stats.candidates.checked_add(1)?;
            if stats.candidates > limit {
                return None;
            }
            let route = if ROUTE {
                classify(subjects, id, survey, &mut stats.survey_seeks)
            } else {
                Route::Either
            };
            stats.singleton += u64::from(route != Route::Either);
            emit(id, route)
        })
    })?;
    stats.domain_complete = true;
    stats.id_bytes = ids.bytes();
    let n = ids.len();
    if n == 0 {
        return Some(Survivors {
            ids,
            count: 0,
            remaining: Fresh::new(0, &check)?,
            _held: None,
        });
    }
    let mut arms = cursors(scope, links, Perm::Pso)?;
    let mut edges = 0;
    if layout == Layout::Sparse {
        let result = sparse::select(
            ids,
            scope.budget,
            &mut |_, node, from| adjacent(&mut arms.values, node, from, &mut edges),
            &check,
            stats,
        );
        stats.edge_seeks = edges;
        return result;
    }
    let mut search = Membership::<true>::new(n, scope.budget, &check, stats)?;
    let mut directed = 0;
    let run = search.run(
        &ids,
        &mut |rank, node, from| {
            let probes = arms.values.as_mut_slice();
            let choice = if ROUTE {
                ids.route(rank)
            } else {
                Route::Either
            };
            let probes = match choice {
                Route::Left => {
                    directed += 1;
                    &mut probes[..1]
                }
                Route::Right => {
                    directed += 1;
                    &mut probes[1..]
                }
                Route::Either => probes,
            };
            adjacent(probes, node, from, &mut edges)
        },
        &check,
    );
    drop(arms);
    let result = run.and_then(|()| search.survivors(ids, &check));
    stats.edge_seeks = edges;
    stats.directed = directed;
    result
}

struct Membership<'a, 's, const INDEX: bool> {
    state: Vec<u32>,
    fresh: Fresh,
    active: Vec<u32>,
    frames: Vec<Frame<u32>>,
    held: Option<Reservation<'a>>,
    budget: Option<&'a MemoryBudget>,
    stats: &'s mut Stats,
}

impl<'a> Membership<'a, '_, true> {
    fn survivors(mut self, ids: Ids<'a>, check: &impl Fn()) -> Option<Survivors<'a>> {
        let count = self.finish(Selection::ReuseIndex, check)?;
        drop(self.state);
        drop(self.active);
        drop(self.frames);
        if let Some(held) = &mut self.held {
            held.try_resize(self.stats.fresh_bytes).ok()?;
        }
        Some(Survivors {
            ids,
            count,
            remaining: self.fresh,
            _held: self.held,
        })
    }
}

impl<'a, 's, const INDEX: bool> Membership<'a, 's, INDEX> {
    fn new(
        n: usize,
        budget: Option<&'a MemoryBudget>,
        check: &impl Fn(),
        stats: &'s mut Stats,
    ) -> Option<Self> {
        if n > MAX_ACTIVE {
            return None;
        }
        let indexed = if INDEX { n } else { 0 };
        let fixed = RANK * n as u64 + Fresh::bytes(indexed);
        let full = fixed + PAIR * n as u64;
        let cap = if budget.is_some_and(|b| b.available() < full) {
            0
        } else {
            n
        };
        let initial = fixed + PAIR * cap as u64;
        let held = budget.map(|b| b.try_charge(initial)).transpose().ok()?;
        stats.scc_bytes = initial;
        stats.fresh_bytes = Fresh::bytes(indexed);
        stats.stack_bytes = initial - fixed;
        let mut state = slots(n)?;
        while state.len() < n {
            check();
            state.resize((state.len() + 4096).min(n), FRESH);
        }
        Some(Self {
            state,
            fresh: Fresh::new(indexed, check)?,
            active: slots(cap)?,
            frames: slots(cap)?,
            held,
            budget,
            stats,
        })
    }

    /// One pass translates completed SCCs into rank-ordered membership.
    /// Both representations reject unfinished decisions. A destination
    /// position never exceeds its source rank, so copying cannot clobber
    /// an unread ID.
    fn finish(&mut self, mut output: Selection<'_>, check: &impl Fn()) -> Option<usize> {
        if !self.active.is_empty()
            || !self.frames.is_empty()
            || (INDEX && self.fresh.next(0) != self.state.len())
        {
            return None;
        }
        match &output {
            Selection::Compact(ids) if ids.len() != self.state.len() => return None,
            Selection::ReuseIndex if !INDEX => return None,
            _ => {}
        }
        let mut count = 0;
        for (rank, &verdict) in self.state.iter().enumerate() {
            if rank.is_multiple_of(4096) {
                check();
            }
            match verdict {
                NO => continue,
                YES => match &mut output {
                    Selection::Compact(ids) => ids[count] = ids[rank],
                    Selection::ReuseIndex => self.fresh.insert(rank),
                },
                _ => return None,
            }
            count += 1;
        }
        Some(count)
    }

    // Each frame has a distinct unresolved active rank. Grow frames first,
    // so the old frames have gone by the time we replace the active stack.
    fn grow(&mut self) -> Option<()> {
        let old = self.active.capacity();
        let n = self.state.len();
        let fixed = RANK * n as u64 + self.stats.fresh_bytes;
        let room = self.budget?.available().min(PAIR * (n - old) as u64);
        // With next <= 2*old and nonzero old, the frame move dominates.
        let affordable = room / if old == 0 { PAIR } else { FRAME };
        let target = if old == 0 { 4 } else { 2 * old };
        let next = target.min(n).min(affordable as usize).max(old + 1);
        let moving_frames = PAIR * old as u64 + FRAME * next as u64;
        let moving_active = RANK * old as u64 + PAIR * next as u64;
        let peak = moving_frames.max(moving_active);
        if peak > PAIR * n as u64 {
            return None;
        }
        let held = self.held.as_mut()?;
        held.try_resize(fixed + peak).ok()?;
        // Record every successful charge, even if an allocation then fails.
        self.stats.stack_bytes = self.stats.stack_bytes.max(peak);
        self.stats.scc_bytes = fixed + self.stats.stack_bytes;
        self.frames
            .try_reserve_exact(next - self.frames.len())
            .ok()?;
        if self.frames.capacity() != next {
            return None;
        }
        self.active
            .try_reserve_exact(next - self.active.len())
            .ok()?;
        if self.active.capacity() != next {
            return None;
        }
        held.try_resize(fixed + PAIR * next as u64).ok()?;
        Some(())
    }

    fn open(&mut self, rank: usize, root: usize) -> Option<()> {
        if self.active.len() == self.active.capacity() {
            self.grow()?;
        }
        if INDEX {
            self.fresh.remove(rank);
        }
        let entry = self.active.len() as u32;
        self.state[rank] = entry;
        self.active.push(rank as u32);
        self.frames.push(Frame {
            entry,
            low: entry,
            next: root as u32,
        });
        Some(())
    }

    fn run(
        &mut self,
        ids: &(impl Candidates + ?Sized),
        seek: &mut impl FnMut(usize, TermId, TermId) -> Option<TermId>,
        check: &impl Fn(),
    ) -> Option<()> {
        for root in 0..self.state.len() {
            if root.is_multiple_of(4096) {
                check()
            }
            if self.state[root] != FRESH {
                continue;
            }
            self.open(root, root)?;
            while let Some(frame) = self.frames.last_mut() {
                let entry = frame.entry as usize;
                let x = self.active[entry] as usize;
                // At zero no old edge lowers lowlink. Always test root
                // itself once, since a singleton may have a self-loop.
                let skip = INDEX && frame.low == 0;
                let advance = |i| {
                    if skip && i > root {
                        self.fresh.next(i)
                    } else {
                        i
                    }
                };
                if let Some(y) = next_candidate(
                    ids,
                    ids.select(x)?,
                    frame.next as usize,
                    &mut |node, from| seek(x, node, from),
                    check,
                    advance,
                ) {
                    frame.next = y as u32 + 1;
                    match self.state[y] {
                        FRESH => self.open(y, root)?,
                        YES | NO => {}
                        _ if x == y => self.state[x] |= SELF,
                        slot => frame.low = frame.low.min(slot & !SELF),
                    }
                } else {
                    let done = self.frames.pop()?;
                    if done.entry == done.low {
                        let cyclic = self.active.len() > entry + 1 || self.state[x] & SELF != 0;
                        for (i, rank) in self.active.drain(entry..).enumerate() {
                            if i.is_multiple_of(4096) {
                                check()
                            }
                            self.state[rank as usize] = if cyclic { YES } else { NO };
                        }
                    } else {
                        let parent = self.frames.last_mut()?;
                        parent.low = parent.low.min(done.low);
                    }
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
    fn no_output_from_unresolved_or_incompatible_membership() {
        let check = || ();
        let mut stats = Stats::default();
        let mut ids = [TermId(9), TermId(15)];
        let mut unresolved = Membership::<false>::new(ids.len(), None, &check, &mut stats).unwrap();
        assert_eq!(
            unresolved.finish(Selection::Compact(&mut ids), &check),
            None
        );
        let mut visited = Membership::<true>::new(ids.len(), None, &check, &mut stats).unwrap();
        assert_eq!(visited.finish(Selection::ReuseIndex, &check), None);
        let mut search = Membership::<false>::new(ids.len(), None, &check, &mut stats).unwrap();
        search.run(&ids[..], &mut |_, _, _| None, &check).unwrap();
        assert_eq!(search.finish(Selection::ReuseIndex, &check), None);
        assert_eq!(
            search.finish(Selection::Compact(&mut ids[..1]), &check),
            None
        );
        assert_eq!(search.finish(Selection::Compact(&mut ids), &check), Some(0));
    }

    #[test]
    fn partial_growth_and_cancellation_release_the_exact_reservation() {
        let n = 1024;
        let fixed = 4 * n as u64 + Fresh::bytes(n);
        // Cycles of eight ranks. At four -> eight move the frames
        // (4*16 + 8*12 = 160), then active (4*4 + 8*16 = 144).
        let peak = fixed + 160;
        for (bytes, stop) in [
            (fixed - 1, false),
            (peak - 1, false),
            (peak, false),
            (peak, true),
        ] {
            let budget = MemoryBudget::new(bytes).with_accounting();
            let mut ids = (1..=n as u64).map(TermId).collect();
            let mut stats = Stats::default();
            let interrupt = Interrupt::new();
            let mut edges = |TermId(x): TermId, from: TermId| {
                if stop && x == 132 {
                    interrupt.cancel();
                }
                let y = TermId(if x.is_multiple_of(8) { x - 7 } else { x + 1 });
                (y >= from).then_some(y)
            };
            let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                retain::<true>(
                    &mut ids,
                    Some(&budget),
                    &mut edges,
                    &|| interrupt.check(),
                    &mut stats,
                )
            }));
            let report = budget.report().unwrap();
            if stop {
                assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
                assert!(report.unwound_bytes > 0);
            } else if bytes < peak {
                assert!(result.unwrap().is_none());
                assert!(report.refusals > 0);
            } else {
                assert!(result.unwrap().is_some());
                assert_eq!(stats.stack_bytes, 160);
            }
            assert_eq!(stats.scc_bytes, report.peak_reserved_bytes);
            assert_eq!(
                stats.scc_bytes,
                if bytes < fixed {
                    0
                } else if bytes < peak {
                    fixed + 148
                } else {
                    peak
                }
            );
            assert!(ids.into_iter().eq((1..=n as u64).map(TermId)));
            assert_eq!(budget.used(), 0);
        }
    }
}
