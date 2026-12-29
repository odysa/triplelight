//! Cycle membership with an inverse index only for unresolved vertices.
//! Rank order is immutable. DFS returns may leave vertices on the active
//! stack, so the inverse must outlive the corresponding DFS frames.
use super::{
    Candidates, Fresh, Ids, MAX_ACTIVE, MemoryBudget, SELF, Stats, Survivors, TermId,
    next_candidate, slots,
};

const EMPTY: u16 = u16::MAX;
const GROUP: usize = 64;

struct Visit {
    next: u32,
    entry: u16,
    low: u16,
}

// One rank (including a self-loop bit), one bucket link and at most
// one live DFS frame per unresolved vertex. Separate vectors avoid padding.
const LINK: u64 = size_of::<u16>() as u64;
const SLOT: u64 = LINK + size_of::<u32>() as u64 + size_of::<Visit>() as u64;

pub(super) fn select<'a>(
    ids: Ids<'a>,
    budget: Option<&'a MemoryBudget>,
    seek: &mut impl FnMut(usize, TermId, TermId) -> Option<TermId>,
    check: &impl Fn(),
    stats: &mut Stats,
) -> Option<Survivors<'a>> {
    check();
    let n = ids.len();
    if n > MAX_ACTIVE {
        return None;
    }
    let bitmap = Fresh::bytes(n);
    let heads = n.div_ceil(GROUP);
    let fixed = bitmap.checked_mul(2)?.checked_add(LINK * heads as u64)?;
    let room = budget.map_or(u64::MAX, MemoryBudget::available);
    // Request at least one slot on a nonempty domain. An initial refusal
    // and a later exhaustion of an admitted stack are different outcomes.
    let affordable = room.saturating_sub(fixed) / SLOT;
    let cap = n.min(affordable.clamp(1, u64::from(EMPTY)) as usize);
    let stack = SLOT * cap as u64;
    let bytes = fixed.checked_add(stack)?;
    let mut held = budget.map(|b| b.try_charge(bytes)).transpose().ok()?;
    stats.scc_bytes = bytes;
    stats.stack_capacity = cap;
    stats.stack_bytes = stack;
    // Only the possible-members bitmap survives into materialization.
    stats.fresh_bytes = bitmap;

    let mut remaining = Fresh::new(n, check)?;
    let mut head = slots(heads)?;
    while head.len() < heads {
        check();
        head.resize((head.len() + 4096).min(heads), EMPTY);
    }
    let search = Search {
        fresh: Fresh::new(n, check)?,
        head,
        prev: slots(cap)?,
        active: slots(cap)?,
        path: slots(cap)?,
    };
    // run consumes the search. All its vectors have gone before resize.
    let count = search.run(&ids, &mut remaining, seek, check, stats)?;
    check();
    if let Some(reservation) = &mut held {
        reservation.try_resize(bitmap).ok()?;
    }
    Some(Survivors {
        ids,
        count,
        remaining,
        _held: held,
    })
}

struct Search {
    fresh: Fresh,
    head: Vec<u16>,
    prev: Vec<u16>,
    active: Vec<u32>,
    path: Vec<Visit>,
}

impl Search {
    fn open(&mut self, rank: usize, root: usize, stats: &mut Stats) -> Option<()> {
        if self.active.len() == self.active.capacity() {
            stats.stack_full = true;
            return None;
        }
        let entry = self.active.len() as u16;
        self.fresh.remove(rank);
        let head = &mut self.head[rank / GROUP];
        self.prev.push(*head);
        *head = entry;
        self.active.push(rank as u32);
        self.path.push(Visit {
            next: root as u32,
            entry,
            low: entry,
        });
        stats.active_peak = stats.active_peak.max(self.active.len());
        stats.depth_peak = stats.depth_peak.max(self.path.len());
        Some(())
    }

    // Each rank opens once. The distinct ranks of a bucket give a hard
    // bound of GROUP comparisons, independent of the depth of the DFS.
    fn position(&self, rank: usize, stats: &mut Stats) -> Option<u16> {
        let mut at = self.head[rank / GROUP];
        let mut steps = 0;
        while at != EMPTY {
            steps += 1;
            let slot = usize::from(at);
            if self.active[slot] & !SELF == rank as u32 {
                break;
            }
            at = self.prev[slot];
        }
        stats.bucket_peak = stats.bucket_peak.max(steps);
        (at != EMPTY).then_some(at)
    }

    // The suffix is one SCC. Popping it in reverse order also pops every
    // affected bucket in reverse insertion order, even across siblings.
    fn close(&mut self, entry: usize, check: &impl Fn()) -> Option<bool> {
        let cyclic = self.active.len() > entry + 1 || self.active[entry] & SELF != 0;
        while self.active.len() > entry {
            if self.active.len().is_multiple_of(4096) {
                check();
            }
            let rank = (self.active.pop()? & !SELF) as usize;
            let head = &mut self.head[rank / GROUP];
            if usize::from(*head) != self.active.len() {
                return None;
            }
            *head = self.prev.pop()?;
        }
        Some(cyclic)
    }

    fn run(
        mut self,
        ids: &Ids<'_>,
        remaining: &mut Fresh,
        seek: &mut impl FnMut(usize, TermId, TermId) -> Option<TermId>,
        check: &impl Fn(),
        stats: &mut Stats,
    ) -> Option<usize> {
        let n = ids.len();
        let mut count = n;
        let mut root = self.fresh.next(0);
        while root < n {
            self.open(root, root, stats)?;
            while let Some(frame) = self.path.last_mut() {
                let entry = usize::from(frame.entry);
                let x = (self.active[entry] & !SELF) as usize;
                // At lowlink zero, visited targets cannot lower it. Keep
                // the root itself eligible to witness a singleton loop.
                let skip = frame.low == 0;
                let y = next_candidate(
                    ids,
                    ids.select(x)?,
                    frame.next as usize,
                    &mut |node, from| seek(x, node, from),
                    check,
                    |i| {
                        if skip && i > root {
                            self.fresh.next(i)
                        } else {
                            i
                        }
                    },
                );
                if let Some(y) = y {
                    frame.next = y as u32 + 1;
                    if self.fresh.contains(y) {
                        self.open(y, root, stats)?;
                    } else if x == y {
                        self.active[entry] |= SELF;
                    } else if !skip && let Some(position) = self.position(y, stats) {
                        let frame = self.path.last_mut()?;
                        frame.low = frame.low.min(position);
                    }
                } else {
                    let done = self.path.pop()?;
                    if done.low != done.entry {
                        let parent = self.path.last_mut()?;
                        parent.low = parent.low.min(done.low);
                    } else if !self.close(entry, check)? {
                        // The only negative verdict is a closed singleton
                        // with no self-loop. All other members stay set.
                        remaining.remove(x);
                        count = count.checked_sub(1)?;
                    }
                }
            }
            root = self.fresh.next(root + 1);
        }
        (self.active.is_empty() && self.prev.is_empty() && self.fresh.next(0) == n).then_some(count)
    }
}

#[cfg(test)]
mod tests {
    use super::super::Route;
    use super::*;
    use crate::Interrupt;

    fn column(n: usize, budget: Option<&MemoryBudget>) -> Ids<'_> {
        Ids::collect::<false>(budget, &|| {}, &mut 0, |emit| {
            (1..=n as u64).try_for_each(|x| emit(TermId(x), Route::Either))
        })
        .unwrap()
    }

    #[test]
    fn all_four_vertex_graphs_match_positive_walks() {
        // The shortest positive return has length at most four. Compute
        // each walk layer independently of discovery order and lowlinks.
        for graph in 0..=u16::MAX {
            let edges = |x: usize| (graph >> (4 * x)) & 15;
            let mut expected = 0u16;
            for x in 0..4 {
                let mut layer = 1 << x;
                for _ in 0..4 {
                    layer = (0..4)
                        .filter(|&v| layer & (1 << v) != 0)
                        .fold(0, |next, v| next | edges(v));
                    expected |= layer & (1 << x);
                }
            }
            let mut stats = Stats::default();
            let answer = select(
                column(4, None),
                None,
                &mut |x, _, from| {
                    (0..4)
                        .find(|&v| edges(x) & (1 << v) != 0 && v + 1 >= from.0)
                        .map(|v| TermId(v + 1))
                },
                &|| {},
                &mut stats,
            )
            .unwrap();
            assert_eq!(answer.count, expected.count_ones() as usize, "{graph:x}");
            for x in 0..4 {
                assert_eq!(
                    answer.remaining.contains(x),
                    expected & (1 << x) != 0,
                    "{graph:x}/{x}"
                );
            }
            assert!(stats.active_peak <= stats.depth_peak + answer.count);
        }
    }

    #[test]
    fn returned_siblings_remain_indexed_until_the_component_closes() {
        // 0 -> 1 -> 0 and 0 -> 2 -> 1. At the last edge, 1 is active
        // even though its frame already returned. Rank 3 reaches only a
        // finalized component and must be removed from possible members.
        let edges: [&[u64]; 4] = [&[2, 3], &[1], &[2], &[1]];
        let id_bytes = column(4, None).bytes();
        let fixed = 2 * Fresh::bytes(4) + LINK;
        assert_eq!(SLOT, 14);
        for extra in [SLOT - 1, 2 * SLOT, 3 * SLOT] {
            let budget = MemoryBudget::new(id_bytes + fixed + extra).with_accounting();
            let mut stats = Stats::default();
            let result = select(
                column(4, Some(&budget)),
                Some(&budget),
                &mut |rank, _, from| {
                    edges[rank]
                        .iter()
                        .copied()
                        .map(TermId)
                        .find(|&id| id >= from)
                },
                &|| {},
                &mut stats,
            );
            let report = budget.report().unwrap();
            if extra < SLOT {
                assert!(result.is_none());
                assert!(!stats.stack_full);
                assert_eq!(stats.scc_bytes, 0);
                assert!(report.refusals > 0);
            } else {
                assert_eq!(id_bytes + stats.scc_bytes, report.peak_reserved_bytes);
                assert_eq!(stats.stack_bytes, extra);
                assert_eq!(stats.stack_full, extra == 2 * SLOT);
                if stats.stack_full {
                    assert!(result.is_none());
                } else {
                    let answer = result.unwrap();
                    assert_eq!((stats.active_peak, stats.depth_peak), (3, 2));
                    assert_eq!(budget.used(), id_bytes + Fresh::bytes(4));
                    assert_eq!(answer.count, 3);
                    assert!(!answer.remaining.contains(3));
                    drop(answer);
                }
            }
            assert_eq!(budget.used(), 0);
        }
    }

    #[test]
    fn only_active_slots_have_a_sixteen_bit_limit() {
        let limit = usize::from(EMPTY);
        for n in [limit, limit + 1] {
            let mut stats = Stats::default();
            let result = select(
                column(n, None),
                None,
                &mut |x, _, from| {
                    let next = TermId(((x + 1) % n + 1) as u64);
                    (next >= from).then_some(next)
                },
                &|| {},
                &mut stats,
            );
            assert_eq!(stats.active_peak, limit);
            assert_eq!(stats.stack_full, n > limit);
            if n == limit {
                assert_eq!(result.unwrap().count, n);
                assert_eq!(stats.bucket_peak, GROUP);
            } else {
                assert!(result.is_none());
            }
        }
        // A shallow domain can exceed the sentinel. Keep a self-loop
        // on rank 65536 and a two-cycle across the rank boundary.
        let n = limit + 2;
        let mut stats = Stats::default();
        let result = select(
            column(n, None),
            None,
            &mut |x, _, from| {
                let next = match x {
                    0 => TermId(limit as u64 + 1),
                    x if x == limit => TermId(1),
                    x if x == limit + 1 => TermId(n as u64),
                    _ => return None,
                };
                (next >= from).then_some(next)
            },
            &|| {},
            &mut stats,
        )
        .unwrap();
        assert_eq!(stats.active_peak, 2);
        assert_eq!(result.count, 3);
        for rank in [0, limit, limit + 1] {
            assert!(result.remaining.contains(rank));
        }
    }

    #[test]
    fn shallow_gapped_column_fits_one_mib_and_releases_search_before_output() {
        // Synthetic IDs and an edge beyond each rank, outside the domain.
        // Only the first 235 have a positive self-edge.
        let n = 179_616;
        let budget = MemoryBudget::new(1 << 20).with_accounting();
        let mut stats = Stats::default();
        let ids = Ids::collect::<false>(Some(&budget), &|| {}, &mut stats.id_peak_bytes, |emit| {
            (0..n).try_for_each(|x| emit(TermId(1 + x as u64 * 2049), Route::Either))
        })
        .unwrap();
        stats.id_bytes = ids.bytes();
        let answer = select(
            ids,
            Some(&budget),
            &mut |x, id, from| {
                let y = if x < 235 { id } else { TermId(id.0 + 1) };
                (y >= from).then_some(y)
            },
            &|| {},
            &mut stats,
        )
        .unwrap();
        assert_eq!(answer.count, 235);
        assert_eq!((stats.active_peak, stats.depth_peak), (1, 1));
        assert_eq!(stats.scc_bytes - stats.stack_bytes, 51_246);
        assert_eq!(
            budget.report().unwrap().peak_reserved_bytes,
            stats.component_peak_bytes()
        );
        assert_eq!(budget.used(), stats.id_bytes + stats.fresh_bytes);
        drop(answer);
        assert_eq!(budget.used(), 0);
    }

    #[test]
    fn cancellation_releases_ids_and_private_search() {
        let budget = MemoryBudget::new(65536).with_accounting();
        let interrupt = Interrupt::new();
        let mut stats = Stats::default();
        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            select(
                column(32, Some(&budget)),
                Some(&budget),
                &mut |_, _, _| {
                    interrupt.cancel();
                    Some(TermId(2))
                },
                &|| interrupt.check(),
                &mut stats,
            )
            .is_some()
        }));
        assert!(result.unwrap_err().is::<crate::limits::Interrupted>());
        assert!(budget.report().unwrap().unwound_bytes >= stats.scc_bytes);
        assert_eq!(budget.used(), 0);
    }
}
