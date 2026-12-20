//! Optional flow proposal for large weighted cuts. Same input and output
//! as ../prefixes/flow.rs. The Python caller checks the entire proposal.
use std::collections::VecDeque;
use std::error::Error;
use std::io::{self, Read, Write};

struct Network {
    edges: Vec<Vec<usize>>,
    to: Vec<usize>,
    residual: Vec<u64>,
}

impl Network {
    fn add(&mut self, u: usize, v: usize, capacity: u64) {
        let e = self.to.len();
        self.edges[u].push(e);
        self.edges[v].push(e + 1);
        self.to.extend([v, u]);
        self.residual.extend([capacity, 0]);
    }

    // First find residual distances to the sink. Excess in the remaining
    // region must return to the source, so label those vertices from it.
    fn distances(&self, s: usize, t: usize, height: &mut [usize]) {
        height.fill(usize::MAX);
        height[t] = 0;
        height[s] = height.len();
        for terminal in [t, s] {
            let mut queue = VecDeque::from([terminal]);
            while let Some(v) = queue.pop_front() {
                for &e in &self.edges[v] {
                    let u = self.to[e];
                    if self.residual[e ^ 1] != 0 && height[u] == usize::MAX {
                        height[u] = height[v] + 1;
                        queue.push_back(u);
                    }
                }
            }
        }
    }

    fn solve(&mut self, s: usize, t: usize) -> Result<(), &'static str> {
        let n = self.edges.len();
        // Many individually valid u64 arcs can converge at one vertex.
        let mut excess = vec![0u128; n];
        for &e in &self.edges[s] {
            let v = self.to[e];
            if v != s {
                let amount = self.residual[e];
                excess[v] += u128::from(amount);
                self.residual[e ^ 1] += amount;
                self.residual[e] = 0;
            }
        }
        let mut active: VecDeque<_> = (0..n)
            .filter(|&v| v != s && v != t && excess[v] > 0)
            .collect();
        let mut height = vec![0; n];
        let mut next = vec![0; n];
        // Refresh after a full residual-graph scan's worth of local work.
        // This affects performance only, never the acceptable flow value.
        let scan = n + self.to.len();
        let mut work = scan;
        while let Some(u) = active.pop_front() {
            if work >= scan {
                self.distances(s, t, &mut height);
                next.fill(0);
                work = 0;
            }
            while excess[u] != 0 {
                if next[u] == self.edges[u].len() {
                    let best = self.edges[u]
                        .iter()
                        .copied()
                        .filter(|&e| self.residual[e] > 0 && self.to[e] != u)
                        .map(|e| height[self.to[e]])
                        .min()
                        .ok_or("stranded preflow")?;
                    height[u] = best.checked_add(1).ok_or("missing return path")?;
                    next[u] = 0;
                    work += self.edges[u].len();
                }
                let e = self.edges[u][next[u]];
                let v = self.to[e];
                work += 1;
                if self.residual[e] == 0 || height[v].checked_add(1) != Some(height[u]) {
                    next[u] += 1;
                    continue;
                }
                if excess[v] == 0 && v != s && v != t {
                    active.push_back(v);
                }
                let amount = excess[u].min(u128::from(self.residual[e]));
                excess[u] -= amount;
                excess[v] += amount;
                self.residual[e] -= amount as u64;
                self.residual[e ^ 1] += amount as u64;
            }
        }
        Ok(())
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes)?;
    if bytes.len() < 24 || !bytes.len().is_multiple_of(24) {
        return Err("expected little-endian triples".into());
    }
    let mut triples = bytes.chunks_exact(24).map(|record| {
        let word = |i| u64::from_le_bytes(record[i..i + 8].try_into().unwrap());
        (word(0), word(8), word(16))
    });
    let (n, s, t) = triples.next().unwrap();
    if n > 8_000_000 || s >= n || t >= n || s == t {
        return Err("invalid network or terminals".into());
    }
    let mut net = Network {
        edges: vec![Vec::new(); n as usize],
        to: Vec::new(),
        residual: Vec::new(),
    };
    for (u, v, capacity) in triples {
        if u >= n || v >= n {
            return Err("invalid edge endpoint".into());
        }
        net.add(u as usize, v as usize, capacity);
    }
    drop(bytes);
    net.solve(s as usize, t as usize)?;
    let mut output = io::BufWriter::new(io::stdout().lock());
    for pair in net.residual.chunks_exact(2) {
        output.write_all(&pair[1].to_le_bytes())?;
    }
    output.flush()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn converging_arc_capacity_exceeds_one_word() {
        let mut net = Network {
            edges: vec![Vec::new(); 3],
            to: Vec::new(),
            residual: Vec::new(),
        };
        net.add(0, 2, u64::MAX);
        net.add(0, 2, u64::MAX);
        net.add(2, 1, 13);
        net.solve(0, 1).unwrap();
        assert_eq!(net.residual[1] + net.residual[3], 13);
        assert_eq!(net.residual[5], 13);
    }

    #[test]
    fn all_cuts_on_small_directed_networks() {
        let mut seed = 1729u64;
        for n in 2..10 {
            for _ in 0..128 {
                let mut net = Network {
                    edges: vec![Vec::new(); n],
                    to: Vec::new(),
                    residual: Vec::new(),
                };
                let mut arcs = Vec::new();
                for _ in 0..(n * n) {
                    seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
                    let u = (seed >> 32) as usize % n;
                    let v = (seed >> 16) as usize % n;
                    let capacity = seed % 31;
                    arcs.push((u, v, capacity));
                    net.add(u, v, capacity);
                }
                let optimum = (0..1 << n)
                    .filter(|s: &usize| s & 1 != 0 && s & 2 == 0)
                    .map(|s| {
                        arcs.iter()
                            .filter(|&&(u, v, _)| s & (1 << u) != 0 && s & (1 << v) == 0)
                            .map(|&(_, _, c)| c as i64)
                            .sum::<i64>()
                    })
                    .min()
                    .unwrap();
                net.solve(0, 1).unwrap();
                let mut balance = vec![0i64; n];
                for (i, &(u, v, c)) in arcs.iter().enumerate() {
                    let sent = net.residual[2 * i + 1];
                    assert!(sent <= c);
                    balance[u] -= sent as i64;
                    balance[v] += sent as i64;
                }
                balance[0] += optimum;
                balance[1] -= optimum;
                assert!(balance.iter().all(|&x| x == 0));
            }
        }
    }
}
