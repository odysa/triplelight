//! Multi-source positive reachability over an oriented CSR. The caller
//! supplies only ordered keys, an interrupt poll and a callback for hits.
//! The propagation never reads or retains witness rows.
use crate::path::{Csr, TermId};
use std::collections::VecDeque;

const EDGE_BUDGET: usize = 1 << 25;

// Arrived tracks a path with at least one edge. Sent includes a departure
// from an origin, which alone cannot prove that a cycle exists.
#[derive(Default, Clone, Copy)]
struct Mask {
    arrived: u128,
    waiting: u128,
    sent: u128,
}

#[derive(Default)]
pub(super) struct Propagation {
    visits: usize,
    blocks: usize,
}

impl Propagation {
    pub(super) fn counts(&self) -> (usize, usize) {
        (self.visits, self.blocks)
    }

    pub(super) fn run(
        &mut self,
        graph: &Csr,
        roots: &[TermId],
        goals: &[TermId],
        poll: impl Fn(),
        mut emit: impl FnMut(usize, usize) -> Option<()>,
    ) -> Option<()> {
        let mut state = vec![Mask::default(); graph.nodes.len()];
        let mut ready = VecDeque::new();
        let mut ends = Vec::with_capacity(goals.len());
        for (j, &id) in goals.iter().enumerate() {
            if j.is_multiple_of(2048) {
                poll()
            }
            if let Some(v) = graph.dense(id) {
                ends.push((j, v));
            }
        }
        for (block, chunk) in roots.chunks(128).enumerate() {
            poll();
            self.blocks += 1;
            if block != 0 {
                state.fill(Mask::default());
            }
            for (i, &id) in chunk.iter().enumerate() {
                if let Some(v) = graph.dense(id) {
                    let key = &mut state[v as usize];
                    if key.waiting == 0 {
                        ready.push_back(v);
                    }
                    key.waiting |= 1u128 << i;
                }
            }
            let mut pops = 0usize;
            while let Some(u) = ready.pop_front() {
                if pops.is_multiple_of(1024) {
                    poll()
                }
                pops += 1;
                let src = &mut state[u as usize];
                let active = std::mem::take(&mut src.waiting);
                src.sent |= active;
                let next = graph.nbrs(u);
                let before = self.visits;
                self.visits = self.visits.checked_add(next.len())?;
                if self.visits > EDGE_BUDGET {
                    return None;
                }
                for (k, &v) in next.iter().enumerate() {
                    // Many lists can fit below the per-list polling interval.
                    if (before + k + 1).is_multiple_of(2048) {
                        poll()
                    }
                    let to = &mut state[v as usize];
                    to.arrived |= active;
                    let fresh = active & !to.sent;
                    if fresh != 0 {
                        if to.waiting == 0 {
                            ready.push_back(v);
                        }
                        to.waiting |= fresh;
                    }
                }
            }
            let mut hits = 0usize;
            for (ordinal, &(j, v)) in ends.iter().enumerate() {
                if ordinal.is_multiple_of(128) {
                    poll()
                }
                let mut reached = state[v as usize].arrived;
                while reached != 0 {
                    hits += 1;
                    if hits.is_multiple_of(2048) {
                        poll();
                    }
                    emit(128 * block + reached.trailing_zeros() as usize, j)?;
                    reached &= reached - 1;
                }
            }
        }
        Some(())
    }
}
