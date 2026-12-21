//! Rank-normalize the two physical catalogs. Each present cell owns the
//! price of the adjoining vertical edge on its left and horizontal edge
//! above it. Nonadjacent cells cannot share a seam.
use super::super::Probe;
use super::{Cell, Goal};
use crate::contract::Triple;

struct Regions {
    parent: Vec<usize>,
    size: Vec<usize>,
}

impl Regions {
    fn new(n: usize) -> Self {
        Self {
            parent: (0..n).collect(),
            size: vec![1; n],
        }
    }
    fn find(&mut self, mut i: usize) -> usize {
        while i != self.parent[i] {
            self.parent[i] = self.parent[self.parent[i]];
            i = self.parent[i];
        }
        i
    }
    fn connect(&mut self, i: usize, j: usize) {
        let (mut a, mut b) = (self.find(i), self.find(j));
        if a == b {
            return;
        }
        if self.size[a] < self.size[b] {
            std::mem::swap(&mut a, &mut b);
        }
        self.parent[b] = a;
        self.size[a] += self.size[b];
    }

    /// The variable part of a query includes a unit charge only when
    /// both neighbors lie in the query. Difference events are over
    /// occupied ranks and do not span an unoccupied key gap.
    fn charge<K: Ord, T: Ord>(
        &mut self,
        cells: &mut [Cell],
        order: &[usize],
        axis: usize,
        keys: &[K],
        values: &[T],
        probes: &[Probe<K, T>],
    ) -> u128 {
        let mut base = 0u128;
        let mut changes = vec![0i128; order.len() + 1];
        for q in probes {
            let Ok(key) = keys.binary_search(&q.key) else {
                continue;
            };
            let low = values.partition_point(|v| v < &q.low);
            let high = q
                .high
                .as_ref()
                .map_or(values.len(), |b| values.partition_point(|v| v < b));
            let bound = |rank| {
                order.partition_point(|&i| {
                    let point = cells[i].point;
                    (point[axis], point[1 - axis]) < (key, rank)
                })
            };
            let (a, b) = (bound(low), bound(high));
            if a < b {
                base += (b - a) as u128 * u128::from(q.weight);
                changes[a + 1] += i128::from(q.weight);
                changes[b] -= i128::from(q.weight);
            }
        }
        let mut active = 0;
        for (i, pair) in order.windows(2).enumerate() {
            let (u, v) = (pair[0], pair[1]);
            active += changes[i + 1];
            debug_assert!(active >= 0);
            let (p, q) = (cells[u].point, cells[v].point);
            if p[axis] == q[axis] && p[1 - axis] + 1 == q[1 - axis] {
                self.connect(u, v);
                cells[v].price[axis] = Some(active as u128);
                base -= active as u128;
            }
        }
        base
    }
}

pub(super) struct Input {
    pub subjects: Vec<u64>,
    pub labels: Vec<[u64; 2]>,
    pub cells: Vec<Cell>,
    pub regions: Vec<(usize, usize)>,
    pub base: u128,
}

pub(super) fn prepare(rows: &[Triple], goal: &Goal<'_>) -> Input {
    let mut subjects: Vec<_> = rows.iter().map(|r| r[0]).collect();
    subjects.dedup();
    let mut labels: Vec<_> = rows.iter().map(|r| [r[1], r[2]]).collect();
    labels.sort_unstable();
    labels.dedup();
    let mut cells = Vec::with_capacity(rows.len());
    let mut previous = None;
    for &[s, p, o] in rows {
        let point = [
            subjects.binary_search(&s).unwrap(),
            labels.binary_search(&[p, o]).unwrap(),
        ];
        if previous != Some(point) {
            cells.push(Cell {
                point,
                price: [None, None],
            });
            previous = Some(point);
        }
    }
    let mut tags = Regions::new(cells.len());
    let mut order = (0..cells.len()).collect::<Vec<_>>();
    let outgoing = tags.charge(&mut cells, &order, 0, &subjects, &labels, goal.subjects);
    order.sort_unstable_by_key(|&i| {
        let [y, x] = cells[i].point;
        (x, y)
    });
    let incoming = tags.charge(&mut cells, &order, 1, &labels, &subjects, goal.labels);
    drop(order);
    let mut regions: Vec<_> = (0..cells.len()).map(|i| (tags.find(i), i)).collect();
    regions.sort_unstable();
    Input {
        subjects,
        labels,
        cells,
        regions,
        base: outgoing + incoming,
    }
}
