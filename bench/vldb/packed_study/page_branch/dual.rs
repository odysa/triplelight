//! Conditional support after commitment to a prefix. Reprice only future
//! events. Completed costs and remaining budget use the same suffix clock.
use super::{Graph, Starts, TABLE, UNIT};

const INF: i128 = 1 << 110;

pub(super) struct Bound {
    before: Vec<i128>,
    further: Vec<usize>,
    fresh: Vec<i128>,
    offset: Vec<usize>,
    extend: Vec<i128>,
}

impl Bound {
    pub(super) fn new(g: &Graph, rates: &[i128]) -> Self {
        let n = g.n();
        let mut before = vec![0];
        let mut offset = vec![0];
        for (i, &rate) in rates.iter().enumerate() {
            assert!((0..=UNIT).contains(&rate));
            before.push(before[i] + rate);
            offset.push(offset[i] + g.last[i] - i);
        }
        assert_eq!(before.len(), n + 1);
        assert!(offset[n] <= TABLE);
        let mut extend = vec![0; offset[n]];
        let mut fresh = vec![0; n];
        let mut further = vec![0; n];
        for s in (0..n).rev() {
            let end = g.ends[g.chain[s]];
            let last = g.last[s];
            if last + 1 < end {
                further[s] = 1 + further[last + 1];
            }
            // R(s,k) assumes a continuation past k. Minimize completion
            // at k+1 versus a second continuation, excluding setup of s.
            let mut next = INF;
            for k in (s..last).rev() {
                let hold = (before[g.at[k + 1]] - before[g.at[k]]) * g.bytes(s, k + 1) as i128;
                let append = if g.staged {
                    rates[g.at[k + 1]] * g.bytes(s, k + 2) as i128
                } else {
                    0
                };
                let suffix = if k + 2 == end { 0 } else { UNIT + fresh[k + 2] };
                next = hold + next.min(append + suffix);
                extend[offset[s] + k - s] = next;
            }
            if s + 1 < end {
                fresh[s] = next.min(UNIT + fresh[s + 1]);
            }
        }
        Self {
            before,
            further,
            fresh,
            offset,
            extend,
        }
    }

    pub(super) fn arcs(&self) -> usize {
        self.extend.len()
    }

    pub(super) fn bytes(&self) -> usize {
        (self.extend.capacity() + self.fresh.capacity() + self.before.capacity())
            * size_of::<i128>()
            + (self.further.capacity() + self.offset.capacity()) * size_of::<usize>()
    }

    pub(super) fn evaluate(
        &self,
        g: &Graph,
        starts: &Starts,
        time: usize,
        cuts: usize,
    ) -> (usize, i128) {
        let mut capacity = g.ends.len() + cuts;
        let mut value =
            capacity as i128 * UNIT - (self.before[g.n()] - self.before[time]) * g.budget as i128;
        for (c, &end) in g.ends.iter().enumerate() {
            let k = g.clock[time][c] as usize;
            if k == end {
                continue;
            }
            let s = starts[c] as usize;
            assert!(s <= k);
            capacity += self.further[s];
            if s == k {
                value += self.fresh[s];
            } else {
                assert!(g.last[s] >= k - 1);
                let terminate = UNIT + self.fresh[k];
                let extend = if g.last[s] < k {
                    INF
                } else {
                    let expired = self.before[time] - self.before[g.at[k - 1]];
                    self.extend[self.offset[s] + k - 1 - s] - expired * g.bytes(s, k) as i128
                };
                value += terminate.min(extend);
            }
        }
        (capacity, value)
    }
}
