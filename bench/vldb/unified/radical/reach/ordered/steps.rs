//! Cooperatively interruptible version of the ordinary reverse-image
//! reader. Preserve lookup order, including all unsuccessful searches,
//! so a complete sliced traversal pays the same packed reads.
use super::{Exploration, Relation};
use crate::{
    contract::Work,
    radical::{partition, run, spans::Point, Routing},
};
use std::ops::Range;

#[derive(Default, Clone, Copy)]
enum Phase {
    #[default]
    Idle,
    Window {
        start: usize,
    },
    Lower {
        lo: usize,
        hi: usize,
        end: usize,
        want: usize,
    },
    Upper {
        lo: usize,
        hi: usize,
        first: usize,
    },
    Label(usize),
    Owners {
        rank: usize,
        t: usize,
        x: u64,
        upper: usize,
    },
    Skip {
        rank: usize,
        t: usize,
        upper: usize,
    },
    Compare {
        i: usize,
        end: usize,
        t: usize,
    },
    Posting {
        i: usize,
        end: usize,
        t: usize,
        at: usize,
        stop: usize,
        x: u64,
    },
}

#[derive(Default, Clone)]
pub(super) struct Stream {
    phase: Phase,
    scan: Point,
}

impl Stream {
    pub fn idle(&self) -> bool {
        matches!(self.phase, Phase::Idle)
    }
}

impl Phase {
    fn upper(first: usize, hi: usize, unbounded: bool) -> Self {
        if first >= hi {
            Self::Idle
        } else if unbounded {
            Self::Label(first)
        } else {
            Self::Upper {
                lo: first,
                hi,
                first,
            }
        }
    }
}

impl Relation {
    pub(super) fn interruptible(&self) -> bool {
        self.stride().is_none()
            && self.ranges.index().is_none()
            && self.receivers.implicit()
            && matches!(self.mapping.routing(), Routing::Reverse)
            && [
                self.heads(),
                self.subjects.len(),
                self.mapping.len(),
                self.o.len(),
            ]
            .into_iter()
            .all(|n| u32::try_from(n).is_ok())
    }

    /// A single subject-head step returns at most one transition. The
    /// current head stays incomplete until the stream becomes idle.
    pub(super) fn forward_step(
        &self,
        st: &mut Stream,
        head: usize,
        terms: &Range<usize>,
        seen: &mut Exploration,
        w: &mut Work,
    ) -> Option<(usize, u64)> {
        use Phase::*;
        let mut offered = None;
        let unbounded = terms.end == self.p.len();
        st.phase = match st.phase {
            Idle | Window { .. } => {
                let want = if let Window { start } = st.phase {
                    start
                } else {
                    terms.start
                };
                let span = run(&self.by_subject, head, w);
                if span.len() == 1 {
                    let label = self.local_label(span.start, w);
                    if (want..terms.end).contains(&label) {
                        Label(span.start)
                    } else {
                        Idle
                    }
                } else if want == 0 {
                    Phase::upper(span.start, span.end, unbounded)
                } else {
                    Lower {
                        lo: span.start,
                        hi: span.end,
                        end: span.end,
                        want,
                    }
                }
            }
            Lower {
                mut lo,
                mut hi,
                end,
                want,
            } => {
                let mid = lo + (hi - lo) / 2;
                if self.local_label(mid, w) < want {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
                if lo == hi {
                    Phase::upper(lo, end, unbounded)
                } else {
                    Lower { lo, hi, end, want }
                }
            }
            Upper {
                mut lo,
                mut hi,
                first,
            } => {
                let mid = lo + (hi - lo) / 2;
                if self.local_label(mid, w) < terms.end {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
                if lo < hi {
                    Upper { lo, hi, first }
                } else if first < lo {
                    Label(first)
                } else {
                    Idle
                }
            }
            Label(slot) => {
                let t = self.local_label(slot, w);
                seen.probes += 1;
                let x = self.o.get(t, w);
                let rank = self.rank(x, w);
                if rank == self.subjects.len() {
                    Idle
                } else if self.subjects.at(rank, w) == x {
                    self.ranges.begin_point(&mut st.scan, rank, w);
                    Owners {
                        rank,
                        t,
                        x,
                        upper: self.subjects.len(),
                    }
                } else {
                    Skip {
                        rank,
                        t,
                        upper: rank,
                    }
                }
            }
            Owners {
                rank,
                t,
                x,
                mut upper,
            } => {
                if let Some(g) = self.ranges.point_step(&mut st.scan, w) {
                    if upper > rank + 1 {
                        upper = upper.min(self.series(g, w).end);
                    }
                    seen.transitions += 1;
                    offered = Some((g, x));
                }
                if st.scan.done() {
                    Skip { rank, t, upper }
                } else {
                    Owners { rank, t, x, upper }
                }
            }
            Skip { rank, t, mut upper } => {
                if upper > rank + 1 {
                    upper = upper.min(self.next_start(rank, w));
                    seen.jumps += u64::from(upper > rank + 1);
                }
                if upper == self.subjects.len() {
                    Idle
                } else {
                    let floor = self.subjects.at(upper, w);
                    let start = partition(t + 1..terms.end, |i| self.o.get(i, w) < floor);
                    if start < terms.end {
                        Window { start }
                    } else {
                        Idle
                    }
                }
            }
            Compare { .. } | Posting { .. } => unreachable!("single cursor direction"),
        };
        offered
    }

    /// The reverse side pauses after initialization, each lower-bound
    /// comparison with a jump, and each inverse posting separately.
    pub(super) fn reverse_step(
        &self,
        st: &mut Stream,
        head: usize,
        terms: &Range<usize>,
        seen: &mut Exploration,
        w: &mut Work,
    ) -> Option<(usize, u64)> {
        use Phase::*;
        let mut offered = None;
        let again = |i, end, t| {
            if i < end && t < terms.end {
                Compare { i, end, t }
            } else {
                Idle
            }
        };
        st.phase = match st.phase {
            Idle => {
                let owners = self.series(head, w);
                again(owners.start, owners.end, terms.start)
            }
            Compare { i, end, t } => {
                let s = self.subjects.at(i, w);
                let o = self.o.get(t, w);
                seen.probes += 1;
                if s < o {
                    let next = partition(i + 1..end, |k| self.subjects.at(k, w) < o);
                    seen.jumps += u64::from(next > i + 1);
                    again(next, end, t)
                } else if s > o {
                    let next = partition(t + 1..terms.end, |k| self.o.get(k, w) < s);
                    seen.jumps += u64::from(next > t + 1);
                    again(i, end, next)
                } else {
                    let posts = run(&self.by_label, t, w);
                    Posting {
                        i,
                        end,
                        t,
                        at: posts.start,
                        stop: posts.end,
                        x: s,
                    }
                }
            }
            Posting {
                i,
                end,
                t,
                at,
                stop,
                x,
            } => {
                seen.transitions += 1;
                offered = Some((self.mapping.owner(at, &self.by_subject, w), x));
                if at + 1 < stop {
                    Posting {
                        i,
                        end,
                        t,
                        at: at + 1,
                        stop,
                        x,
                    }
                } else {
                    again(i + 1, end, t + 1)
                }
            }
            _ => unreachable!("single cursor direction"),
        };
        offered
    }
}
