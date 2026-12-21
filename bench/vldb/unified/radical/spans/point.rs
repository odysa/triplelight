//! Bounded traversal of one ordinary (unfolded) stabbing query.
//! Point owns traversal state. The range index chooses how to read
//! the three values requested at each node and in what order.
use super::Spans;
use crate::{contract::Work, radical::packed::Permit};
use std::ops::Range;

#[derive(Clone, Copy, Default)]
enum Mode {
    #[default]
    End,
    Implicit,
    Parent(usize),
    Cross,
}

enum Request {
    Done(Option<usize>),
    Parent(usize),
    Tree(usize),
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
    fn start(&mut self, rank: usize, mode: Mode, n: usize) {
        debug_assert!(self.done() && self.depth == 0 && n <= u32::MAX as usize);
        self.rank = rank;
        self.mode = mode;
        if matches!(mode, Mode::Cross) {
            self.push(0, n);
        }
    }
    fn push(&mut self, start: usize, end: usize) {
        if start < end {
            self.pending[self.depth] = (start as u32, end as u32);
            self.depth += 1;
        }
    }
    fn request(&mut self) -> Request {
        match self.mode {
            Mode::End => Request::Done(None),
            Mode::Implicit => {
                self.mode = Mode::End;
                Request::Done(Some(self.rank))
            }
            Mode::Parent(i) => Request::Parent(i),
            Mode::Cross => {
                let (a, b) = self.pending[self.depth - 1];
                Request::Tree((a + (b - a) / 2) as usize)
            }
        }
    }
    fn visit(&mut self, i: usize, span: Range<usize>, delta: usize) -> Option<usize> {
        match self.mode {
            Mode::Parent(_) => {
                self.mode = if delta == 0 {
                    Mode::End
                } else {
                    Mode::Parent(i - delta)
                };
            }
            Mode::Cross => {
                self.depth -= 1;
                let (lo, hi) = self.pending[self.depth];
                if span.end + delta > self.rank {
                    if span.start <= self.rank {
                        self.push(i + 1, hi as usize);
                    }
                    self.push(lo as usize, i);
                }
                if self.depth == 0 {
                    self.mode = Mode::End;
                }
            }
            _ => unreachable!("point visit without an outstanding node"),
        }
        span.contains(&self.rank).then_some(i)
    }
}
impl Spans {
    fn direct_mode(&self) -> Option<Mode> {
        debug_assert!(self.index().is_none());
        if self.implicit() {
            Some(Mode::Implicit)
        } else if self.crossing {
            Some(Mode::Cross)
        } else {
            None
        }
    }
    pub fn begin_point(&self, state: &mut Point, rank: usize, w: &mut Work) {
        let mode = self.direct_mode().unwrap_or_else(|| {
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
        });
        state.start(rank, mode, self.starts.len());
    }
    pub fn point_step(&self, state: &mut Point, w: &mut Work) -> Option<usize> {
        match state.request() {
            Request::Done(hit) => hit,
            Request::Parent(i) => {
                let delta = self.links.get(i, w) as usize;
                state.visit(i, self.raw(i, w), delta)
            }
            Request::Tree(i) => {
                let span = self.raw(i, w);
                state.visit(i, span, self.links.get(i, w) as usize)
            }
        }
    }
    pub async fn funded_begin(&self, rank: usize, fee: &Permit) -> Point {
        let mode = if let Some(direct) = self.direct_mode() {
            direct
        } else {
            let (mut lo, mut hi) = (0, self.starts.len());
            while hi - lo > 1 {
                let mid = lo + (hi - lo) / 2;
                if fee.get(&self.starts, mid).await <= rank as u64 {
                    lo = mid;
                } else {
                    hi = mid;
                }
            }
            Mode::Parent(lo)
        };
        let mut state = Point::default();
        state.start(rank, mode, self.starts.len());
        state
    }
    pub async fn funded_hit(&self, state: &mut Point, fee: &Permit) -> Option<usize> {
        match state.request() {
            Request::Done(hit) => hit,
            Request::Parent(i) => {
                let delta = fee.get(&self.links, i).await as usize;
                state.visit(i, self.funded_span(i, fee).await, delta)
            }
            Request::Tree(i) => {
                let span = self.funded_span(i, fee).await;
                state.visit(i, span, fee.get(&self.links, i).await as usize)
            }
        }
    }
}
