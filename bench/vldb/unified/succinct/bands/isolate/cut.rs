//! Maximum-weight implications by an integral s-t cut. A finite cut may
//! not violate an implication, since cutting every profit is cheaper.
//! Choose the inclusion-minimal optimum by residual reachability.
const SOURCE: usize = 0;
const SINK: usize = 1;
const END: usize = usize::MAX;

struct Arc {
    to: usize,
    next: usize,
    capacity: i64,
}

struct Flow {
    head: Vec<usize>,
    arcs: Vec<Arc>,
}

impl Flow {
    fn edge(&mut self, from: usize, to: usize, capacity: i64) {
        self.arcs.push(Arc {
            to,
            next: self.head[from],
            capacity,
        });
        self.head[from] = self.arcs.len() - 1;
        self.arcs.push(Arc {
            to: from,
            next: self.head[to],
            capacity: 0,
        });
        self.head[to] = self.arcs.len() - 1;
    }

    fn layer(&self, d: &mut [usize], queue: &mut Vec<usize>) -> bool {
        d.fill(END);
        queue.clear();
        queue.push(SOURCE);
        d[SOURCE] = 0;
        let mut i = 0;
        while i < queue.len() {
            let v = queue[i];
            if d[v] == d[SINK] {
                break;
            }
            let mut a = self.head[v];
            while a != END {
                let edge = &self.arcs[a];
                if edge.capacity > 0 && d[edge.to] == END {
                    d[edge.to] = d[v] + 1;
                    queue.push(edge.to);
                }
                a = edge.next;
            }
            i += 1;
        }
        d[SINK] != END
    }

    // A residual augmenting path can alternate between many unrelated
    // rows even though the implication graph itself has bounded depth.
    fn block(&mut self, d: &[usize], cursor: &mut [usize], path: &mut Vec<usize>) -> i64 {
        cursor.copy_from_slice(&self.head);
        path.clear();
        let mut total = 0;
        let mut v = SOURCE;
        loop {
            if v == SINK {
                let amount = path.iter().map(|&i| self.arcs[i].capacity).min().unwrap();
                for i in path.drain(..) {
                    self.arcs[i].capacity -= amount;
                    self.arcs[i ^ 1].capacity += amount;
                }
                total += amount;
                v = SOURCE;
                continue;
            }
            let advance = &mut cursor[v];
            while *advance != END {
                let edge = &self.arcs[*advance];
                if d[edge.to] == d[v] + 1 && edge.capacity > 0 {
                    break;
                }
                *advance = edge.next;
            }
            if *advance != END {
                path.push(*advance);
                v = self.arcs[*advance].to;
            } else if let Some(incoming) = path.pop() {
                v = self.arcs[incoming ^ 1].to;
                cursor[v] = self.arcs[incoming].next;
            } else {
                return total;
            }
        }
    }

    fn solve(&mut self) -> (i64, Vec<usize>) {
        let mut distance = vec![END; self.head.len()];
        let mut cursor = Vec::with_capacity(self.head.len());
        let mut path = Vec::new();
        let mut value = 0;
        while self.layer(&mut distance, &mut cursor) {
            cursor.resize(self.head.len(), END);
            value += self.block(&distance, &mut cursor, &mut path);
        }
        (value, distance)
    }
}

pub(super) fn closure(weights: &[i64], requires: &[(usize, usize)]) -> (i64, Vec<bool>) {
    let mut flow = Flow {
        head: vec![END; weights.len() + 2],
        arcs: Vec::with_capacity(2 * (weights.len() + requires.len())),
    };
    let mut profit = 0;
    for (i, &value) in weights.iter().enumerate() {
        if value > 0 {
            flow.edge(SOURCE, i + 2, value);
            profit += value;
        } else if value < 0 {
            flow.edge(i + 2, SINK, -value);
        }
    }
    for &(u, v) in requires {
        flow.edge(u + 2, v + 2, profit + 1);
    }
    let (spent, d) = flow.solve();
    let accepted: Vec<_> = d[2..].iter().map(|&v| v != END).collect();
    assert!(requires.iter().all(|&(u, v)| !accepted[u] || accepted[v]));
    assert_eq!(
        profit - spent,
        weights
            .iter()
            .enumerate()
            .filter_map(|(i, &cost)| accepted[i].then_some(cost))
            .sum::<i64>()
    );
    (profit - spent, accepted)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn arbitrary_dependencies_match_brute_force_including_tied_minimal_side() {
        let mut state = 13u64;
        let mut sample = || {
            state = state
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1);
            state >> 32
        };
        for n in 0..=10 {
            for _ in 0..100 {
                let weights: Vec<_> = (0..n).map(|_| (sample() % 13) as i64 - 6).collect();
                let requires: Vec<_> = (0..n)
                    .flat_map(|u| (0..n).map(move |v| (u, v)))
                    .filter(|_| sample() % 5 == 1)
                    .collect();
                let mut best = 0;
                let mut minimal = 0;
                for mask in 0usize..1 << n {
                    let selected = |i: usize| mask & (1 << i) != 0;
                    if requires.iter().any(|&(u, v)| selected(u) && !selected(v)) {
                        continue;
                    }
                    let score = (0..n).filter(|&i| selected(i)).map(|i| weights[i]).sum();
                    if score > best {
                        best = score;
                        minimal = mask;
                    } else if score == best {
                        minimal &= mask;
                    }
                }
                let (score, chosen) = closure(&weights, &requires);
                assert_eq!(score, best);
                for (i, &x) in chosen.iter().enumerate() {
                    assert_eq!(x, minimal & (1 << i) != 0);
                }
            }
        }
    }
}
