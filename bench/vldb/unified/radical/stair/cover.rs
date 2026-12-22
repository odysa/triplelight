//! Unit steps allow one staircase to visit adjacent occupied cells
//! without crossing another. Matching chooses independent predecessor
//! and successor slots. The physical order comes from both axes.
mod price;
pub use price::Balance;
use std::collections::VecDeque;

pub(super) type Cell = [usize; 2];
const STEPS: [Cell; 3] = [[0, 1], [1, 0], [1, 1]];
const NONE: usize = usize::MAX;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Method {
    /// Best two-direction matching with one greedy completion pass.
    Pair,
    /// Augment to the minimum number of unit staircases.
    Exact,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Report {
    pub cells: usize,
    pub candidates: [usize; 3],
    pub pair_savings: [usize; 3],
    pub filled: usize,
    pub phases: usize,
    pub chains: usize,
    pub constraints: usize,
}

struct Neighbors<const WIDTH: usize = 3>(Vec<[usize; WIDTH]>);

impl Neighbors {
    fn new(cells: &[Cell], bill: &mut Report) -> Self {
        let mut near = vec![[NONE; 3]; cells.len()];
        // Translation preserves row-major order. No transpose is needed.
        for (k, [di, dj]) in STEPS.into_iter().enumerate() {
            let mut t = 0;
            for (i, &[x, y]) in cells.iter().enumerate() {
                let aim = [x + di, y + dj];
                while t < cells.len() && cells[t] < aim {
                    t += 1;
                }
                if cells.get(t) == Some(&aim) {
                    near[i][k] = t;
                    bill.candidates[k] += 1;
                }
            }
        }
        Self(near)
    }

    fn seed(&self, bill: &mut Report) -> Links {
        let mut best = None;
        for skip in 0..3 {
            let mut trial = Links::empty(self.0.len());
            for (x, adj) in self.0.iter().enumerate() {
                for (d, &y) in adj.iter().enumerate() {
                    if d != skip && trial.take(x, y) {
                        break;
                    }
                }
            }
            bill.pair_savings[skip] = trial.savings;
            for (x, adj) in self.0.iter().enumerate() {
                trial.take(x, adj[skip]);
            }
            if best
                .as_ref()
                .is_none_or(|old: &Links| trial.savings > old.savings)
            {
                best = Some(trial);
            }
        }
        let seed = best.unwrap();
        bill.filled = seed.savings;
        seed
    }
}

impl<const WIDTH: usize> Neighbors<WIDTH> {
    fn complete(&self, links: &mut Links, bill: &mut Report) -> Vec<usize> {
        let n = self.0.len();
        let mut distance = vec![NONE; n];
        let mut queue = VecDeque::new();
        let mut stack = Vec::new();
        loop {
            distance.fill(NONE);
            queue.clear();
            for (i, &post) in links.next.iter().enumerate() {
                if post == NONE {
                    distance[i] = 0;
                    queue.push_back(i);
                }
            }
            let mut finish = NONE;
            while let Some(x) = queue.pop_front() {
                if distance[x] >= finish {
                    break;
                }
                for y in self.0[x] {
                    if y == NONE {
                        continue;
                    }
                    let other = links.previous[y];
                    if other == NONE {
                        finish = distance[x] + 1;
                    } else if distance[other] == NONE {
                        distance[other] = distance[x] + 1;
                        queue.push_back(other);
                    }
                }
            }
            if finish == NONE {
                return distance;
            }
            bill.phases += 1;
            for x in 0..n {
                if distance[x] == 0 {
                    self.augment(x, finish, links, &mut distance, &mut stack);
                }
            }
        }
    }

    // Each left vertex is entered at most once per phase. Edges along
    // an augmenting path are flipped back from the free right endpoint.
    fn augment(
        &self,
        root: usize,
        finish: usize,
        links: &mut Links,
        distance: &mut [usize],
        stack: &mut Vec<(usize, usize)>,
    ) {
        stack.push((root, 0));
        while let Some((x, edge)) = stack.pop() {
            if edge == WIDTH {
                distance[x] = NONE;
                continue;
            }
            stack.push((x, edge + 1));
            let mut y = self.0[x][edge];
            if y == NONE {
                continue;
            }
            let other = links.previous[y];
            if other == NONE {
                if distance[x] + 1 != finish {
                    continue;
                }
                while let Some((v, _)) = stack.pop() {
                    links.previous[y] = v;
                    y = std::mem::replace(&mut links.next[v], y);
                    distance[v] = NONE;
                }
                links.savings += 1;
                return;
            }
            if distance[x] + 1 < finish && distance[other] == distance[x] + 1 {
                stack.push((other, 0));
            }
        }
    }
}

struct Links {
    next: Vec<usize>,
    previous: Vec<usize>,
    savings: usize,
}
impl Links {
    fn empty(n: usize) -> Self {
        Self {
            next: vec![NONE; n],
            previous: vec![NONE; n],
            savings: 0,
        }
    }

    fn take(&mut self, x: usize, y: usize) -> bool {
        if y == NONE || self.next[x] != NONE || self.previous[y] != NONE {
            return false;
        }
        self.next[x] = y;
        self.previous[y] = x;
        self.savings += 1;
        true
    }

    fn starts(&self, cells: &[Cell], bill: &mut Report) -> Vec<usize> {
        let mut starts = Vec::with_capacity(cells.len() - self.savings);
        let mut part = vec![NONE; cells.len()];
        for (i, &p) in self.previous.iter().enumerate() {
            if p == NONE {
                starts.push(i);
                part[i] = starts.len() - 1;
            } else {
                part[i] = part[p];
            }
        }
        bill.chains = starts.len();
        let columns = cells.iter().map(|x| x[1] + 1).max().unwrap_or_default();
        let mut previous = vec![NONE; columns];
        let mut before = vec![0; starts.len()];
        let mut next = vec![Vec::new(); starts.len()];
        // Increasing label order in each row. Decreasing row order in
        // each label. Parallel constraints are harmless and charged.
        let mut edge = |a: usize, b: usize| {
            if a != NONE && b != NONE && a != b {
                before[b] += 1usize;
                next[a].push(b);
                bill.constraints += 1;
            }
        };
        for (i, &[x, y]) in cells.iter().enumerate() {
            if i > 0 && cells[i - 1][0] == x {
                edge(part[i - 1], part[i]);
            }
            edge(part[i], std::mem::replace(&mut previous[y], part[i]));
        }
        let mut queue = VecDeque::new();
        for (i, &d) in before.iter().enumerate() {
            if d == 0 {
                queue.push_back(i);
            }
        }
        let mut order = Vec::with_capacity(starts.len());
        while let Some(a) = queue.pop_front() {
            order.push(starts[a]);
            for &b in &next[a] {
                before[b] -= 1;
                if before[b] == 0 {
                    queue.push_back(b);
                }
            }
        }
        assert_eq!(
            order.len(),
            starts.len(),
            "noncrossing staircases have a joint order"
        );
        order
    }
}

/// Emit maximal paths in one common order. The callback must consume
/// each path before returning. A single cell buffer suffices.
pub(super) fn emit(cells: &[Cell], method: Method, path: impl FnMut(&[Cell])) -> Report {
    debug_assert!(cells.windows(2).all(|a| a[0] < a[1]));
    let mut bill = Report {
        cells: cells.len(),
        ..Report::default()
    };
    let near = Neighbors::new(cells, &mut bill);
    let mut links = near.seed(&mut bill);
    if method == Method::Exact {
        near.complete(&mut links, &mut bill);
    }
    drop(near);
    deliver(links, cells, &mut bill, path);
    bill
}

pub(super) fn mixed(
    cells: &[Cell],
    toll: u8,
    mut path: impl FnMut(&[Cell]),
    mut residual: impl FnMut(&[Cell]),
) -> Balance {
    assert!(toll > 0);
    let mut info = Report::default();
    let near = Neighbors::new(cells, &mut info);
    let (links, mut result) = price::solve(near, toll, &mut info);
    deliver(links, cells, &mut info, |chain| {
        if chain.len() >= toll as usize {
            result.chains += 1;
            path(chain);
        } else {
            assert_eq!(chain.len(), 1);
            result.points += 1;
            residual(chain);
        }
    });
    result.phases = info.phases;
    assert_eq!(
        result.chains * toll as usize + result.points,
        *result.costs.last().unwrap()
    );
    result
}

fn deliver(links: Links, cells: &[Cell], bill: &mut Report, mut path: impl FnMut(&[Cell])) {
    let order = links.starts(cells, bill);
    let mut active = Vec::new();
    for mut v in order {
        active.clear();
        while v != NONE {
            active.push(cells[v]);
            v = links.next[v];
        }
        path(&active);
    }
}

#[cfg(test)]
mod tests;
