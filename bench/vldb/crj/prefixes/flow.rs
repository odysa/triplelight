//! Optional blocking flow kernel for large, untimed cut audits. The caller
//! checks feasibility and constructs the residual cut from the flow alone.
//! No paths, graph IDs, certificate thresholds or project crates are used.
use std::collections::VecDeque;
use std::io::{self, Read, Write};

struct Network {
    arcs: Vec<Vec<usize>>,
    to: Vec<usize>,
    residual: Vec<u64>,
}

impl Network {
    fn new(n: usize) -> Self {
        Self {
            arcs: vec![Vec::new(); n],
            to: Vec::new(),
            residual: Vec::new(),
        }
    }

    fn add(&mut self, u: usize, v: usize, capacity: u64) {
        let i = self.to.len();
        self.arcs[u].push(i);
        self.arcs[v].push(i + 1);
        self.to.extend([v, u]);
        self.residual.extend([capacity, 0]);
    }

    fn levels(&self, source: usize, sink: usize) -> Vec<usize> {
        let mut dist = vec![usize::MAX; self.arcs.len()];
        let mut q = VecDeque::from([source]);
        dist[source] = 0;
        while let Some(u) = q.pop_front() {
            if dist[u] >= dist[sink] {
                break;
            }
            for &e in &self.arcs[u] {
                let v = self.to[e];
                if self.residual[e] > 0 && dist[v] == usize::MAX {
                    dist[v] = dist[u] + 1;
                    q.push_back(v);
                }
            }
        }
        dist
    }

    // An explicit stack also handles very long chains of prefix implications.
    fn block(&mut self, source: usize, sink: usize, dist: &[usize]) {
        let mut next = vec![0; self.arcs.len()];
        let mut path: Vec<usize> = Vec::new();
        let mut u = source;
        loop {
            if u == sink {
                let amount = path.iter().map(|&e| self.residual[e]).min().unwrap();
                for e in path.drain(..) {
                    self.residual[e] -= amount;
                    self.residual[e ^ 1] += amount;
                }
                u = source;
            }
            while let Some(&i) = self.arcs[u].get(next[u]) {
                if self.residual[i] != 0 && dist[self.to[i]] == dist[u] + 1 {
                    break;
                }
                next[u] += 1;
            }
            if let Some(&e) = self.arcs[u].get(next[u]) {
                path.push(e);
                u = self.to[e];
            } else if let Some(e) = path.pop() {
                u = self.to[e ^ 1];
                next[u] += 1;
            } else {
                return;
            }
        }
    }

    fn solve(&mut self, source: usize, sink: usize) {
        loop {
            let levels = self.levels(source, sink);
            if levels[sink] == usize::MAX {
                return;
            }
            self.block(source, sink, &levels);
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data)?;
    if data.len() < 24 || !data.len().is_multiple_of(24) {
        return Err("invalid arc record".into());
    }
    let mut words = data
        .chunks_exact(8)
        .map(|v| u64::from_le_bytes(v.try_into().unwrap()));
    let n = usize::try_from(words.next().unwrap())?;
    let s = usize::try_from(words.next().unwrap())?;
    let t = usize::try_from(words.next().unwrap())?;
    if n > 8_000_000 || s >= n || t >= n || s == t {
        return Err("invalid network".into());
    }
    let mut net = Network::new(n);
    while let Some(from) = words.next() {
        let u = usize::try_from(from)?;
        let v = usize::try_from(words.next().unwrap())?;
        if u >= n || v >= n {
            return Err("invalid arc".into());
        }
        net.add(u, v, words.next().unwrap());
    }
    net.solve(s, t);
    let mut output = io::BufWriter::new(io::stdout().lock());
    for arc in net.residual.chunks_exact(2) {
        output.write_all(&arc[1].to_le_bytes())?;
    }
    output.flush()?;
    Ok(())
}
