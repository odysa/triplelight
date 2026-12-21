//! Bounded traversal of one ordinary (unfolded) stabbing query.
//! Each step visits one logical directory node. The right subtree
//! stays pending while we visit the left, matching the eager DFS.
use super::Spans;
use crate::contract::Work;

#[derive(Clone, Copy, Default)]
enum Mode {
    #[default]
    End,
    Implicit,
    Parent(usize),
    Cross,
}

#[derive(Clone, Default)]
pub(in crate::radical) struct Point {
    rank: usize,
    mode: Mode,
    depth: usize,
    // A midpoint tree on at most 2^32-1 nodes has at most 32 levels.
    pending: [(u32, u32); 32],
}
impl Point {
    pub fn done(&self) -> bool {
        matches!(self.mode, Mode::End)
    }
    fn push(&mut self, start: usize, end: usize) {
        if start < end {
            self.pending[self.depth] = (start as u32, end as u32);
            self.depth += 1;
        }
    }
}
impl Spans {
    pub fn begin_point(&self, state: &mut Point, rank: usize, w: &mut Work) {
        debug_assert!(state.done() && state.depth == 0 && self.index().is_none());
        debug_assert!(self.starts.len() <= u32::MAX as usize);
        state.rank = rank;
        state.mode = if self.implicit() {
            Mode::Implicit
        } else if self.crossing {
            state.push(0, self.starts.len());
            Mode::Cross
        } else {
            let (mut lo, mut hi) = (0, self.starts.len());
            while hi - lo > 1 {
                let mid = lo + (hi - lo) / 2;
                if self.starts.get(mid, w) <= rank as u64 {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
            Mode::Parent(lo)
        };
    }
    pub fn point_step(&self, state: &mut Point, w: &mut Work) -> Option<usize> {
        let rank = state.rank;
        match state.mode {
            Mode::End => None,
            Mode::Implicit => {
                state.mode = Mode::End;
                Some(rank)
            }
            Mode::Parent(i) => {
                let delta = self.links.get(i, w) as usize;
                state.mode = if delta == 0 {
                    Mode::End
                } else {
                    Mode::Parent(i - delta)
                };
                self.raw(i, w).contains(&rank).then_some(i)
            }
            Mode::Cross => {
                state.depth -= 1;
                let (lo, hi) = state.pending[state.depth];
                let (lo, hi) = (lo as usize, hi as usize);
                let mid = lo + (hi - lo) / 2;
                let here = self.raw(mid, w);
                let active = here.end + self.links.get(mid, w) as usize > rank;
                if active {
                    if here.start <= rank {
                        state.push(mid + 1, hi);
                    }
                    state.push(lo, mid);
                }
                if state.depth == 0 {
                    state.mode = Mode::End;
                }
                (active && here.contains(&rank)).then_some(mid)
            }
        }
    }
}
