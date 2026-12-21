//! Online shortest paths on the nonsingleton staircase. In each ascending
//! chain keep the first real terminal where a start reaches the lower envelope.
use super::{Graph, Prices, UNIT, residue::Histogram};
use std::collections::VecDeque;

struct Cuts {
    price_before: Vec<u64>,
    area: Vec<i128>,
    residues: Option<[Histogram; 2]>,
}

impl Cuts {
    fn new(g: &Graph, prices: &Prices) -> Self {
        let n = g.len();
        let mut sum = 0u64;
        let clock: Vec<u64> = prices
            .cuts
            .iter()
            .map(|&h| {
                let previous = sum;
                sum += h;
                previous
            })
            .collect();
        let price_before: Vec<u64> = g.at.iter().map(|&t| clock[t]).collect();
        let mut area = vec![0];
        let mut residues =
            (prices.rounded && sum != 0).then(|| [Histogram::new(n), Histogram::new(n)]);
        for i in 0..n {
            let gap = if i + 1 < n {
                price_before[i + 1].saturating_sub(price_before[i])
            } else {
                0
            };
            let bytes = match &mut residues {
                Some([payload, entries]) => {
                    payload.push(g.body(i + 1), gap);
                    entries.push(36 * (i + 1), gap);
                    g.floor(i + 1)
                }
                None => g.total[i + 1],
            };
            area.push(area[i] + bytes as i128 * i128::from(gap));
        }
        Self {
            price_before,
            area,
            residues,
        }
    }

    fn cost(&self, g: &Graph, prices: &Prices, s: usize, j: usize) -> i128 {
        let mass = i128::from(self.price_before[j] - self.price_before[s]);
        let mut cost = self.area[j] - self.area[s];
        if let Some([body, entries]) = &self.residues {
            cost += 512 * (body.above(s, j, g.body(s)) + entries.above(s, j, 36 * s))
                - g.floor(s) as i128 * mass;
        } else {
            cost -= g.total[s] as i128 * mass;
        }
        if g.staged {
            cost += g.charge(s, j + 1, prices.rounded) as i128 * i128::from(prices.cuts[g.at[j]]);
        }
        cost
    }
}

#[derive(Clone, Copy)]
struct Candidate {
    start: usize,
    begins: usize,
}

pub(super) fn minimize(g: &Graph, prices: &Prices) -> (i128, Vec<usize>, usize) {
    let cuts = Cuts::new(g, prices);
    let mut value = vec![0i128];
    let mut parent = Vec::with_capacity(g.len());
    let mut live = VecDeque::<Candidate>::new();
    let mut evaluated = 0;
    for end in 0..g.len() {
        let mut best = (value[end] + UNIT, end);
        if end == 0 || g.at[end] < g.at[end - 1] {
            live.clear();
        } else {
            let mut objective = |s: usize, j: usize| {
                evaluated += 1;
                value[s] + UNIT + cuts.cost(g, prices, s, j) + prices.rate * g.vacancy(s, j)
            };
            while live.front().is_some_and(|x| g.last[x.start] < end)
                || live.get(1).is_some_and(|x| x.begins <= end)
            {
                live.pop_front();
            }
            let start = end - 1;
            let mut begins = end;
            while let Some(&old) = live.back() {
                let mut wins = |j: usize| objective(start, j) <= objective(old.start, j);
                let mut low = end.max(old.begins);
                if wins(low) {
                    live.pop_back();
                    continue;
                }
                let mut high = g.last[old.start] + 1;
                while high > low + 1 {
                    let mid = (high + low) / 2;
                    if wins(mid) {
                        high = mid;
                    } else {
                        low = mid;
                    }
                }
                begins = high;
                break;
            }
            if begins <= g.last[start] {
                live.push_back(Candidate { start, begins });
            }
            let first = live[0].start;
            let cost = objective(first, end);
            if cost < best.0 {
                best = (cost, first);
            }
        }
        value.push(best.0);
        parent.push(best.1);
    }
    (value[g.len()], parent, evaluated)
}
