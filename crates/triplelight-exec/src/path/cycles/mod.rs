//! A repeated endpoint asks for the diagonal of the path relation. For
//! one-or-more links, only a vertex on a directed cycle can contribute.
//! Work on the intersection of the predicate's subject and object IDs.
//! No incoming/outgoing edge of a cycle can leave this candidate set.
mod closed;

use crate::{MemoryBudget, UNBOUND, storage_failure};
use crate::model::TermId;
use crate::storage::Probe;

struct Frame {
    index: usize,
    low: usize,
    next: usize,
}

struct Mark {
    stack: usize,
    successor: usize,
    // The representative rank of a cyclic component, if any.
    component: usize,
}

/// A mark belongs to a candidate ID. The active stack keeps unresolved
/// components, while the path only keeps frames requiring another seek.
struct Search {
    marks: Vec<Mark>,
    active: Vec<usize>,
    path: Vec<Frame>,
}

impl Search {
    fn new(size: usize, check: &impl Fn()) -> Self {
        let marks = (0..size).map(|i| {
            if i.is_multiple_of(4096) { check() }
            Mark { stack: usize::MAX, successor: i, component: usize::MAX }
        }).collect();
        Self { marks, active: Vec::with_capacity(size), path: Vec::with_capacity(size) }
    }

    fn open(&mut self, rank: usize, root: usize) {
        let index = self.active.len();
        self.marks[rank].stack = index;
        self.marks[rank].successor = rank + 1;
        self.active.push(rank);
        // All candidates before this root are already finalized.
        self.path.push(Frame { index, low: index, next: root });
    }

    /// A component contains a cycle iff it is nontrivial or its single
    /// member has a self-edge. Unresolved children lower their parent.
    fn close(&mut self, check: &impl Fn()) {
        let frame = self.path.pop().unwrap();
        if frame.index == frame.low {
            let representative = self.active[frame.index];
            let multi = self.active.len() > frame.index + 1;
            for (n, rank) in self.active.drain(frame.index..).enumerate() {
                if n != 0 && n.is_multiple_of(4096) { check() }
                self.marks[rank].stack = usize::MAX;
                if multi { self.marks[rank].component = representative }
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
            let next = self.marks[rank].successor;
            if next == rank { break }
            if next < self.marks.len() { self.marks[rank].successor = self.marks[next].successor }
            rank = self.marks[rank].successor;
        }
        rank
    }

    /// Find the next edge inside the candidate set, co-seeking the
    /// sorted IDs and the outgoing posting list. At lowlink zero no
    /// edge to an open or finalized vertex can lower the lowlink.
    /// Still test the root's own rank once to catch a self-loop.
    fn neighbor(&mut self, ids: &[TermId], p: TermId, edges: &mut dyn Probe, check: &impl Fn()) -> Option<usize> {
        let frame = self.path.last().unwrap();
        let x = ids[self.active[frame.index]];
        let skip = frame.low == 0;
        let mut next = frame.next;
        loop {
            check();
            if skip && next > self.active[0] { next = self.undiscovered(next, check) }
            let from = *ids.get(next)?;
            let y = edges.seek(&[p, x], from).unwrap_or_else(|e| storage_failure(e))?;
            if y != from {
                next += ids[next..].partition_point(|&id| id < y);
                if ids.get(next) != Some(&y) { continue }
            }
            self.path.last_mut().unwrap().next = next + 1;
            return Some(next);
        }
    }

    fn follow(&mut self, rank: usize) {
        let frame = self.path.last_mut().unwrap();
        if self.active[frame.index] == rank { self.marks[rank].component = rank }
        if self.marks[rank].successor == rank { self.open(rank, self.active[0]) }
        else { frame.low = frame.low.min(self.marks[rank].stack) }
    }

    fn run(&mut self, ids: &[TermId], p: TermId, edges: &mut dyn Probe, check: &impl Fn()) {
        for root in 0..ids.len() {
            if root.is_multiple_of(4096) { check() }
            if self.marks[root].successor != root { continue }
            self.open(root, root);
            while !self.path.is_empty() {
                match self.neighbor(ids, p, edges, check) {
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
            if mark.component == usize::MAX { return false }
            label(mark.component);
            true
        });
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
    // The candidate count bounds both stacks. Preflight the full
    // workspace before allocating it. Tiny budgets may still admit the
    // ordinary traversal on a relation of many isolated self-loops.
    let unit = size_of::<Mark>() + size_of::<usize>() + size_of::<Frame>();
    let bytes = (ids.len() as u64).saturating_mul(unit as u64);
    let _scratch = match budget { Some(b) => Some(b.try_charge(bytes).ok()?), None => None };
    let mut search = Search::new(ids.len(), &check);
    search.run(ids, p, edges, &check);
    search.compact(ids, label, &check);
    Some(())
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
    fn dense_components_seek_only_a_linear_number_of_neighbors() {
        let ids: Vec<_> = (0..64).map(id).collect();
        let mut graph = Graph { edges: vec![ids.clone(); ids.len()], seeks: 0 };
        assert_eq!(cycles(&mut graph), ids);
        assert!(graph.seeks <= 3 * ids.len(), "{}", graph.seeks);
    }
}
