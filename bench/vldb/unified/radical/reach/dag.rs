//! Condense the query-local graph first. Source or target masks then
//! propagate once in topological order, with no recursion or closure table.
use crate::contract::Work;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Failure {
    Budget { bound: u128, limit: usize },
    Overflow,
}

pub(super) fn admit(bound: u128, limit: usize) -> Result<usize, Failure> {
    if bound > limit as u128 {
        Err(Failure::Budget { bound, limit })
    } else {
        Ok(bound as usize)
    }
}

#[derive(Default, Debug, Clone, Copy)]
pub struct Wavefront {
    pub scratch_bound: usize,
    pub vertices: usize,
    pub arcs: usize,
    pub components: usize,
    pub live_components: usize,
    pub source_components: usize,
    pub target_components: usize,
    pub batches: usize,
    pub reverse: bool,
    pub mask_arcs: u64,
}

/// Compressed sparse row adjacency with a transient write cursor at
/// each row end. Filling backwards restores the canonical row starts.
struct Edges {
    offsets: Vec<usize>,
    ids: Vec<usize>,
}

impl Edges {
    fn empty(n: usize) -> Self {
        Self {
            offsets: vec![0; n + 1],
            ids: Vec::new(),
        }
    }
    fn allocate(&mut self) {
        let mut total = 0;
        for n in &mut self.offsets {
            total += *n;
            *n = total;
        }
        self.ids = vec![0; total];
    }
    fn put(&mut self, from: usize, to: usize) {
        self.offsets[from] -= 1;
        self.ids[self.offsets[from]] = to;
    }
    fn next(&self, from: usize) -> &[usize] {
        &self.ids[self.offsets[from]..self.offsets[from + 1]]
    }

    /// Iterative Kosaraju, including isolated vertices. Component numbers
    /// increase strictly across every non-loop edge of the condensation.
    fn components(&self, transpose: &Self, w: &mut Work) -> (Vec<usize>, usize) {
        let n = self.offsets.len() - 1;
        let mut visited = vec![false; n];
        let mut finish = Vec::with_capacity(n);
        let mut dfs = Vec::with_capacity(n);
        for start in 0..n {
            if visited[start] {
                continue;
            }
            visited[start] = true;
            dfs.push((start, 0usize));
            while let Some((v, at)) = dfs.last_mut() {
                if let Some(&neighbor) = self.next(*v).get(*at) {
                    *at += 1;
                    if !visited[neighbor] {
                        visited[neighbor] = true;
                        dfs.push((neighbor, 0));
                    }
                } else {
                    finish.push(*v);
                    dfs.pop();
                }
            }
        }
        let mut assigned = vec![usize::MAX; n];
        let mut stack = Vec::with_capacity(n);
        let mut count = 0;
        for &v in finish.iter().rev() {
            if assigned[v] != usize::MAX {
                continue;
            }
            assigned[v] = count;
            stack.push(v);
            while let Some(current) = stack.pop() {
                for &other in transpose.next(current) {
                    if assigned[other] == usize::MAX {
                        assigned[other] = count;
                        stack.push(other);
                    }
                }
            }
            count += 1;
        }
        w.buffered += 5 * n as u64;
        (assigned, count)
    }

    fn condense(&self, ids: &[usize], count: usize) -> Self {
        let mut out = Self::empty(count);
        let each = |emit: &mut dyn FnMut(usize, usize)| {
            for (v, &a) in ids.iter().enumerate() {
                for &other in self.next(v) {
                    let b = ids[other];
                    if a != b {
                        debug_assert!(a < b);
                        emit(a, b);
                    }
                }
            }
        };
        each(&mut |from, _| out.offsets[from] += 1);
        out.allocate();
        each(&mut |from, to| out.put(from, to));
        out
    }
}

pub(super) struct Solver {
    assignment: Vec<usize>,
    dag: Edges,
    source: Vec<u128>,
    target: Vec<u128>,
    observations: Wavefront,
}

impl Solver {
    pub fn build(
        n: usize,
        capture: usize,
        limit: usize,
        enumerate: impl Fn(&mut dyn FnMut(usize, usize)),
        w: &mut Work,
    ) -> Result<Self, Failure> {
        let mut arcs = 0;
        enumerate(&mut |_, _| arcs += 1usize);
        // Includes both CSR directions, a duplicate-preserving DAG, and
        // all traversal arrays even when their lifetimes do not overlap.
        let scratch_bound = admit(
            capture as u128 + 128 * n as u128 + 24 * arcs as u128 + 256,
            limit,
        )?;
        let mut graph = Edges::empty(n);
        let mut transpose = Edges::empty(n);
        enumerate(&mut |u, v| {
            graph.offsets[u] += 1;
            transpose.offsets[v] += 1;
        });
        graph.allocate();
        transpose.allocate();
        enumerate(&mut |u, v| {
            graph.put(u, v);
            transpose.put(v, u);
        });
        let (assignment, components) = graph.components(&transpose, w);
        let dag = graph.condense(&assignment, components);
        w.buffered += (2 * (n + 1 + arcs) + dag.ids.len() + 3 * components + 1) as u64;
        let observations = Wavefront {
            scratch_bound,
            vertices: n,
            arcs,
            components,
            ..Wavefront::default()
        };
        Ok(Self {
            assignment,
            dag,
            source: vec![0; components],
            target: vec![0; components],
            observations,
        })
    }

    pub fn add_source(&mut self, node: usize, count: u64) {
        self.source[self.assignment[node]] += u128::from(count);
    }
    pub fn add_target(&mut self, node: usize, count: u128) {
        self.target[self.assignment[node]] += count;
    }

    /// Keep exactly the components on a source-to-target path.
    fn live(&self, w: &mut Work) -> Vec<bool> {
        let mut from = self.source.iter().map(|&v| v > 0).collect::<Vec<_>>();
        for i in 0..from.len() {
            if from[i] {
                for &v in self.dag.next(i) {
                    from[v] = true;
                }
            }
        }
        for i in (0..from.len()).rev() {
            from[i] = from[i] && (self.target[i] > 0 || self.dag.next(i).iter().any(|&v| from[v]));
        }
        w.buffered += from.len() as u64;
        from
    }

    pub fn solve(mut self, w: &mut Work) -> Result<(u128, Wavefront), Failure> {
        let live = self.live(w);
        let info = &mut self.observations;
        for (i, &used) in live.iter().enumerate() {
            if used {
                info.live_components += 1;
                info.source_components += usize::from(self.source[i] != 0);
                info.target_components += usize::from(self.target[i] != 0);
            }
        }
        if info.source_components == 0 || info.target_components == 0 {
            return Ok((0, *info));
        }
        info.reverse = info.target_components < info.source_components;
        let (seed, weight) = if info.reverse {
            (&self.target, &self.source)
        } else {
            (&self.source, &self.target)
        };
        let mut seeds = Vec::with_capacity(info.target_components.min(info.source_components));
        seeds.extend((0..seed.len()).filter(|&i| live[i] && seed[i] != 0));
        let mut masks = vec![0u64; live.len()];
        w.buffered += (seeds.len() + masks.len()) as u64;
        let mut count = 0u128;
        for batch in seeds.chunks(64) {
            info.batches += 1;
            masks.fill(0);
            for (bit, &node) in batch.iter().enumerate() {
                masks[node] = 1u64 << bit;
            }
            if info.reverse {
                for i in (0..live.len()).rev() {
                    if live[i] {
                        for &v in self.dag.next(i) {
                            if live[v] {
                                masks[i] |= masks[v];
                                info.mask_arcs += 1;
                            }
                        }
                    }
                }
            } else {
                for i in 0..live.len() {
                    if live[i] && masks[i] != 0 {
                        for &v in self.dag.next(i) {
                            if live[v] {
                                masks[v] |= masks[i];
                                info.mask_arcs += 1;
                            }
                        }
                    }
                }
            }
            let all = u64::MAX >> (64 - batch.len());
            let mass: u128 = batch.iter().map(|&i| seed[i]).sum();
            for (i, &factor) in weight.iter().enumerate() {
                if factor == 0 || masks[i] == 0 {
                    continue;
                }
                let mut amount = 0u128;
                let mut bits = masks[i];
                if bits == all {
                    amount = mass;
                } else {
                    while bits != 0 {
                        amount += seed[batch[bits.trailing_zeros() as usize]];
                        bits &= bits - 1;
                    }
                }
                count = count
                    .checked_add(amount.checked_mul(factor).ok_or(Failure::Overflow)?)
                    .ok_or(Failure::Overflow)?;
            }
        }
        Ok((count, *info))
    }
}
