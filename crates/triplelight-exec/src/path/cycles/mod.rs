//! A repeated endpoint asks for the diagonal of the path relation. For
//! one-or-more links, only a vertex on a directed cycle can contribute.
//! Work on the intersection of the predicate's subject and object IDs.
//! No incoming/outgoing edge of a cycle can leave this candidate set.

pub(super) mod union;

use crate::{MemoryBudget, UNBOUND, storage_failure};
use crate::model::TermId;
use crate::storage::Probe;

/// Every stored number is a candidate rank or a stack position. The
/// only one-past-the-end value is a seek cursor. It fits even when
/// the candidate count equals the maximum representable rank code.
/// A missing stack or component uses that same code, in a different field.
trait Rank: Copy + Ord + TryFrom<usize> + TryInto<usize> {
    const NONE: Self;
    fn encode(value: usize) -> Self {
        Self::try_from(value).ok().expect("rank exceeds selected layout")
    }
    fn index(self) -> usize {
        self.try_into().ok().expect("rank exceeds native index")
    }
}

impl Rank for usize { const NONE: Self = usize::MAX; }
impl Rank for u32 { const NONE: Self = u32::MAX; }
impl Rank for u16 { const NONE: Self = u16::MAX; }

struct Frame<R> {
    entry: R,
    low: R,
    next: R,
}

struct Mark<R> {
    stack: R,
    successor: R,
    // The representative rank of a cyclic component, if any.
    component: R,
}

impl<R: Rank> Mark<R> {
    fn fresh(i: usize) -> Self {
        Self { stack: R::NONE, successor: R::encode(i), component: R::NONE }
    }
}

/// A mark belongs to a candidate ID. The active stack keeps unresolved
/// components, while the path only keeps frames requiring another seek.
struct Search<R> {
    marks: Vec<Mark<R>>,
    active: Vec<R>,
    path: Vec<Frame<R>>,
}

impl<R: Rank> Search<R> {
    fn bytes(size: usize) -> u64 {
        let unit = size_of::<Mark<R>>() + size_of::<R>() + size_of::<Frame<R>>();
        (size as u64).saturating_mul(unit as u64)
    }

    fn retain(
        ids: &mut Vec<TermId>, p: TermId, edges: &mut dyn Probe, budget: Option<&MemoryBudget>,
        label: impl FnMut(usize), check: impl Fn(),
    ) -> Option<()> {
        // Preflight both stacks and all marks before allocating.
        let bytes = Self::bytes(ids.len());
        let _scratch = match budget { Some(b) => Some(b.try_charge(bytes).ok()?), None => None };
        let mut search = Self::new(ids.len(), &check);
        search.run(ids, &mut |x, from| {
            edges.seek(&[p, x], from).unwrap_or_else(|e| storage_failure(e))
        }, &check);
        search.compact(ids, label, &check);
        Some(())
    }

    fn new(size: usize, check: &impl Fn()) -> Self {
        assert!(size <= R::NONE.index());
        let marks = (0..size).map(|i| {
            if i.is_multiple_of(4096) { check() }
            Mark::fresh(i)
        }).collect();
        Self { marks, active: Vec::with_capacity(size), path: Vec::with_capacity(size) }
    }

    fn open(&mut self, rank: usize, root: usize) {
        let index = R::encode(self.active.len());
        self.marks[rank].stack = index;
        self.marks[rank].successor = R::encode(rank + 1);
        self.active.push(R::encode(rank));
        // All candidates before this root are already finalized.
        self.path.push(Frame { entry: index, low: index, next: R::encode(root) });
    }

    /// A component contains a cycle iff it is nontrivial or its single
    /// member has a self-edge. Unresolved children lower their parent.
    fn close(&mut self, check: &impl Fn()) {
        let frame = self.path.pop().unwrap();
        if frame.entry == frame.low {
            let first = frame.entry.index();
            let representative = self.active[first];
            let multi = self.active.len() > first + 1;
            for (n, rank) in self.active.drain(first..).enumerate() {
                if n != 0 && n.is_multiple_of(4096) { check() }
                self.marks[rank.index()].stack = R::NONE;
                if multi { self.marks[rank.index()].component = representative }
            }
        } else {
            let parent = self.path.last_mut().unwrap();
            parent.low = parent.low.min(frame.low);
        }
    }

    /// Successor with deletion on candidate ranks. An undiscovered rank
    /// points to itself. Opening it links it to the following rank. Shorten
    /// these links on lookup so dense components skip entire visited runs.
    fn undiscovered(&mut self, mut rank: usize, check: &impl Fn()) -> usize {
        let mut steps = 0usize;
        while rank < self.marks.len() {
            steps += 1;
            if steps.is_multiple_of(4096) { check() }
            let next = self.marks[rank].successor.index();
            if next == rank { break }
            if next < self.marks.len() { self.marks[rank].successor = self.marks[next].successor }
            rank = self.marks[rank].successor.index();
        }
        rank
    }

    /// Find the next edge inside the candidate set, co-seeking the
    /// sorted IDs and the outgoing posting list. At lowlink zero no
    /// edge to an open or finalized vertex can lower the lowlink.
    /// Still test the root's own rank once to catch a self-loop.
    fn neighbor(
        &mut self, ids: &[TermId], seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>, check: &impl Fn(),
    ) -> Option<usize> {
        let frame = self.path.last().unwrap();
        let x = ids[self.active[frame.entry.index()].index()];
        let skip = frame.low.index() == 0;
        let root = self.active[0].index();
        let next = frame.next.index();
        let rank = next_candidate(ids, x, next, seek, check, |i| {
            if skip && i > root { self.undiscovered(i, check) } else { i }
        })?;
        self.path.last_mut().unwrap().next = R::encode(rank + 1);
        Some(rank)
    }

    fn follow(&mut self, rank: usize) {
        let frame = self.path.last_mut().unwrap();
        if self.active[frame.entry.index()].index() == rank { self.marks[rank].component = R::encode(rank) }
        if self.marks[rank].successor.index() == rank { self.open(rank, self.active[0].index()) }
        else { frame.low = frame.low.min(self.marks[rank].stack) }
    }

    fn run(
        &mut self, ids: &[TermId], seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>, check: &impl Fn(),
    ) {
        for root in 0..ids.len() {
            if root.is_multiple_of(4096) { check() }
            if self.marks[root].successor.index() != root { continue }
            self.open(root, root);
            while !self.path.is_empty() {
                match self.neighbor(ids, seek, check) {
                    Some(rank) => self.follow(rank),
                    None => self.close(check),
                }
            }
        }
    }

    fn compact(self, ids: &mut Vec<TermId>, mut label: impl FnMut(usize), check: &impl Fn()) {
        let mut verdicts = self.marks.into_iter().enumerate();
        ids.retain(|_| {
            let (i, mark) = verdicts.next().unwrap();
            if i.is_multiple_of(4096) { check() }
            if mark.component == R::NONE { return false }
            label(mark.component.index());
            true
        });
    }
}

/// The union caller admits the complete layout before any allocation.
/// Keep exactly that capacity, including both worst-case DFS stacks.
fn slots<T>(count: usize) -> Option<Vec<T>> {
    let mut v = Vec::new();
    v.try_reserve_exact(count).ok()?;
    (v.capacity() == count).then_some(v)
}

impl Search<u32> {
    fn packed(
        ids: &mut Vec<TermId>, seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>, check: &impl Fn(),
    ) -> Option<()> {
        let n = ids.len();
        u32::try_from(n).ok()?;
        let mut search = Self { marks: slots(n)?, active: slots(n)?, path: slots(n)? };
        for i in 0..n {
            if i.is_multiple_of(4096) { check() }
            search.marks.push(Mark::fresh(i));
        }
        search.run(ids, seek, check);
        search.compact(ids, |_| {}, check);
        Some(())
    }
}

/// Immutable ordered IDs. Selection fails only on exhaustion. A lower
/// bound returns the first rank at or after start, or the column length.
trait Candidates {
    fn select(&self, rank: usize) -> Option<TermId>;
    fn lower_bound(&self, start: usize, id: TermId) -> usize;
}

impl Candidates for [TermId] {
    fn select(&self, rank: usize) -> Option<TermId> { self.get(rank).copied() }
    fn lower_bound(&self, start: usize, id: TermId) -> usize {
        start + self[start..].partition_point(|&x| x < id)
    }
}

/// Intersect one outgoing list with the candidate suffix. A layout may
/// additionally skip a proved irrelevant prefix before each seek.
fn next_candidate(
    ids: &(impl Candidates + ?Sized), x: TermId, mut next: usize,
    seek: &mut impl FnMut(TermId, TermId) -> Option<TermId>, check: &impl Fn(),
    mut advance: impl FnMut(usize) -> usize,
) -> Option<usize> {
    loop {
        check();
        next = advance(next);
        let from = ids.select(next)?;
        let y = seek(x, from)?;
        if y == from { return Some(next) }
        next = ids.lower_bound(next, y);
        if ids.select(next) == Some(y) { return Some(next) }
    }
}

/// Intersect the two sorted endpoints without enumerating adjacency lists.
pub(super) fn candidates(
    p: TermId, forward: &mut dyn Probe, backward: &mut dyn Probe,
    mut emit: impl FnMut(TermId) -> Option<()>, check: impl Fn(),
) -> Option<()> {
    let mut target = UNBOUND;
    while let Some(x) = forward.seek(&[p], target).unwrap_or_else(|e| storage_failure(e)) {
        check();
        let Some(y) = backward.seek(&[p], x).unwrap_or_else(|e| storage_failure(e)) else { break };
        if y == x {
            emit(x)?;
            let Some(next) = x.0.checked_add(1) else { break };
            target = TermId(next);
        } else { target = y }
    }
    Some(())
}

/// Iterative Tarjan search over sorted candidate IDs. The stack index
/// substitutes for discovery time while a vertex remains unresolved.
pub(super) fn retain(
    ids: &mut Vec<TermId>, p: TermId, edges: &mut dyn Probe, budget: Option<&MemoryBudget>,
    label: impl FnMut(usize), check: impl Fn(),
) -> Option<()> {
    Search::<usize>::retain(ids, p, edges, budget, label, check)
}

/// Select once per support build. Term IDs and downstream row order never
/// use the packed representation. Native ranks remain the ordinary path.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Layout { Native, Narrow, Medium }

impl Layout {
    pub(super) fn packed(size: usize) -> Self {
        if u16::try_from(size).is_ok() { Self::Narrow }
        else if u32::try_from(size).is_ok() { Self::Medium }
        else { Self::Native }
    }

    pub(super) fn costs(self, size: usize) -> (usize, u64) {
        match self {
            Self::Narrow => (size_of::<u16>(), Search::<u16>::bytes(size)),
            Self::Medium => (size_of::<u32>(), Search::<u32>::bytes(size)),
            Self::Native => (size_of::<usize>(), Search::<usize>::bytes(size)),
        }
    }

    pub(super) fn retain(
        self, ids: &mut Vec<TermId>, p: TermId, edges: &mut dyn Probe, budget: Option<&MemoryBudget>,
        label: impl FnMut(usize), check: impl Fn(),
    ) -> Option<()> {
        match self {
            Self::Narrow => Search::<u16>::retain(ids, p, edges, budget, label, check),
            Self::Medium => Search::<u32>::retain(ids, p, edges, budget, label, check),
            Self::Native => retain(ids, p, edges, budget, label, check),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::storage::StorageError;

    /// Sorted outgoing edges with noncandidate sinks between candidate
    /// IDs. A seek must cross holes without treating a sink as a vertex.
    struct Graph {
        edges: Vec<Vec<TermId>>,
        seeks: usize,
    }

    impl Probe for Graph {
        fn count(&mut self, _: &[TermId]) -> Result<u64, StorageError> { unreachable!() }
        fn seek(&mut self, prefix: &[TermId], target: TermId) -> Result<Option<TermId>, StorageError> {
            self.seeks += 1;
            let list = &self.edges[prefix[1].0 as usize / 3 - 1];
            Ok(list.get(list.partition_point(|&id| id < target)).copied())
        }
    }

    fn id(i: usize) -> TermId { TermId(3 * (i as u64 + 1)) }

    fn cycles(graph: &mut Graph) -> Vec<TermId> {
        let mut ids: Vec<_> = (0..graph.edges.len()).map(id).collect();
        retain(&mut ids, TermId(1), graph, None, |_| {}, || {}).unwrap();
        ids
    }

    #[test]
    fn all_four_vertex_graphs_match_transitive_closure() {
        for bits in 0u32..=0xffff {
            let mut edges = vec![Vec::new(); 4];
            let mut reach = [0u32; 4];
            for (i, row) in edges.iter_mut().enumerate() {
                reach[i] = (bits >> (4 * i)) & 15;
                for j in 0..4 {
                    if reach[i] & (1 << j) != 0 { row.push(id(j)) }
                    row.push(TermId(id(j).0 + 1));
                }
            }
            for k in 0..4 {
                let through = reach[k];
                for row in &mut reach {
                    if *row & (1 << k) != 0 { *row |= through }
                }
            }
            let expected: Vec<_> = (0..4).filter(|&i| reach[i] & (1 << i) != 0).map(id).collect();
            let mut graph = Graph { edges, seeks: 0 };
            let mut ids: Vec<_> = (0..4).map(id).collect();
            let mut labels = Vec::new();
            retain(&mut ids, TermId(1), &mut graph, None, |label| labels.push(label), || {}).unwrap();
            let visits = graph.seeks;
            for layout in [Layout::Narrow, Layout::Medium] {
                graph.seeks = 0;
                let mut compact: Vec<_> = (0..4).map(id).collect();
                let mut partition = Vec::new();
                layout.retain(&mut compact, TermId(1), &mut graph, None, |x| partition.push(x), || {}).unwrap();
                assert_eq!(compact, ids, "{layout:?} {bits:x}");
                assert_eq!(partition, labels, "{layout:?} {bits:x}");
                assert_eq!(graph.seeks, visits, "{layout:?} {bits:x}");
            }
            assert_eq!(ids, expected, "{bits:x}");
            assert_eq!(ids.len(), labels.len());
            for (&x, &a) in ids.iter().zip(&labels) {
                for (&y, &b) in ids.iter().zip(&labels) {
                    let i = (x.0 / 3 - 1) as usize;
                    let j = (y.0 / 3 - 1) as usize;
                    let mutual = reach[i] & (1 << j) != 0 && reach[j] & (1 << i) != 0;
                    assert_eq!(a == b, mutual, "{bits:x}: {i}, {j}");
                }
            }
        }
    }

    #[test]
    fn packed_boundary_keeps_the_one_past_cursor_and_rejects_an_undersized_reservation() {
        for (size, width) in [(65535, 2), (65536, 4)] {
            let layout = Layout::packed(size);
            let bytes = (7 * size * width) as u64;
            assert_eq!(layout.costs(size), (width, bytes));
            let mut graph = Graph {
                edges: (0..size).map(|i| vec![id((i + 1) % size)]).collect(),
                seeks: 0,
            };
            let mut ids: Vec<_> = (0..size).map(id).collect();
            let budget = MemoryBudget::new(bytes);
            let one = budget.try_charge(1).unwrap();
            let run = |graph: &mut Graph, ids: &mut Vec<_>| {
                layout.retain(ids, TermId(1), graph, Some(&budget), |x| assert_eq!(x, 0), || {})
            };
            assert!(run(&mut graph, &mut ids).is_none());
            assert_eq!(graph.seeks, 0);
            drop(one);
            run(&mut graph, &mut ids).unwrap();
            assert_eq!(ids.len(), size);
            assert_eq!(budget.used(), 0);
        }
        #[cfg(target_pointer_width = "64")]
        assert_eq!(Layout::packed(u32::MAX as usize + 1), Layout::Native);
    }

    #[test]
    fn dense_components_seek_only_a_linear_number_of_neighbors() {
        let ids: Vec<_> = (0..64).map(id).collect();
        let mut graph = Graph { edges: vec![ids.clone(); ids.len()], seeks: 0 };
        assert_eq!(cycles(&mut graph), ids);
        assert!(graph.seeks <= 3 * ids.len(), "{}", graph.seeks);
    }
}
