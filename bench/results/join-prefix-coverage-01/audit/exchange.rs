//! Exchange components from an observed assignment, without sorting
//! column frequencies or using a sequence of tight cuts.
#[derive(Debug)]
pub(super) struct Cell {
    pub rank: usize,
    pub weights: [u32; 2],
}

// Store only occupied incidences, in both directions. Row vertices
// precede label vertices. Neighbor lists are already ordered.
struct Graph {
    rows: usize,
    offsets: Vec<usize>,
    adjacent: Vec<usize>,
}

impl Graph {
    fn new(ends: &[usize], labels: &[usize], width: usize) -> Self {
        assert!(!ends.is_empty() && ends.last() == Some(&labels.len()));
        let rows = ends.len();
        let mut offsets = vec![0; rows + width + 1];
        offsets[1..=rows].copy_from_slice(ends);
        for &label in labels {
            offsets[rows + label + 1] += 1;
        }
        for i in rows..rows + width {
            offsets[i + 1] += offsets[i];
        }
        let mut adjacent = vec![0; 2 * labels.len()];
        let mut next = offsets[rows..].to_vec();
        for i in 0..rows {
            let row = &labels[offsets[i]..offsets[i + 1]];
            assert!(!row.is_empty() && row.windows(2).all(|x| x[0] < x[1]));
            for (pos, &label) in row.iter().enumerate() {
                adjacent[offsets[i] + pos] = rows + label;
                adjacent[next[label]] = i;
                next[label] += 1;
            }
        }
        Self {
            rows,
            offsets,
            adjacent,
        }
    }

    fn edges(&self, u: usize) -> &[usize] {
        &self.adjacent[self.offsets[u]..self.offsets[u + 1]]
    }

    fn components(&self) -> Vec<usize> {
        let n = self.offsets.len() - 1;
        let mut out = Tour::new(n, false);
        for u in 0..n {
            out.visit(self, u, u);
        }
        let mut back = Tour::new(n, true);
        for u in out.finished.into_iter().rev() {
            back.visit(self, u, u);
        }
        back.root
    }
}

// In the forward pass rows point to occupied labels. Labels point to
// unoccupied rows. Reverse both for the second pass. A successor set
// skips visited vertices inside unoccupied intervals in either pass.
struct Tour {
    reversed: bool,
    root: Vec<usize>,
    next: Vec<usize>,
    finished: Vec<usize>,
}

impl Tour {
    fn new(n: usize, reversed: bool) -> Self {
        Self {
            reversed,
            root: vec![usize::MAX; n],
            next: (0..=n).collect(),
            finished: Vec::with_capacity(n),
        }
    }

    fn unseen(&mut self, mut i: usize) -> usize {
        while self.next[i] != i {
            self.next[i] = self.next[self.next[i]];
            i = self.next[i];
        }
        i
    }

    fn visit(&mut self, graph: &Graph, u: usize, component: usize) {
        if self.root[u] != usize::MAX {
            return;
        }
        self.root[u] = component;
        self.next[u] = self.unseen(u + 1);
        let row = u < graph.rows;
        if row != self.reversed {
            for &v in graph.edges(u) {
                self.visit(graph, v, component);
            }
        } else {
            let (mut lo, end) = if row {
                (graph.rows, self.root.len())
            } else {
                (0, graph.rows)
            };
            for &blocked in graph.edges(u).iter().chain([&end]) {
                loop {
                    let v = self.unseen(lo);
                    if v >= blocked {
                        break;
                    }
                    self.visit(graph, v, component);
                }
                lo = blocked + 1;
            }
        }
        self.finished.push(u);
    }
}

#[derive(Default)]
pub(super) struct Observation {
    pub kind: [usize; 3],
    pub mobile_rows: u64,
    pub mobile_slots: u64,
    pub margin: u64,
    pub ids: u64,
    pub residual: [u64; 3],
    labels: u64,
    components: u64,
    mobile: u64,
    fixed_inside: u64,
    positive: [u64; 2],
    both: u64,
    mass: [u64; 2],
}

fn width(n: usize) -> u64 {
    assert!(n > 0);
    if n == 1 {
        0
    } else {
        (n - 1).ilog2() as u64 + 1
    }
}

fn gamma(x: usize) -> u64 {
    2 * x.ilog2() as u64 + 1
}

fn colors(ids: &[usize], labels: &[&Cell], profile: usize) -> usize {
    let mut colors: Vec<_> = ids
        .iter()
        .map(|&id| {
            let [a, b] = labels[id].weights;
            match profile {
                0 => (a, 0),
                1 => (0, b),
                _ => (a, b),
            }
        })
        .collect();
    colors.sort_unstable();
    colors.dedup();
    colors.len()
}

impl Observation {
    pub fn inspect(ends: &[usize], cells: &[&Cell], alphabet: usize) -> Self {
        assert!(!cells.is_empty() && cells.len() <= 1536);
        let mut labels = cells.to_vec();
        labels.sort_unstable_by_key(|v| v.rank);
        labels.dedup_by_key(|v| v.rank);
        let m = labels.len();
        let slots: Vec<_> = cells
            .iter()
            .map(|c| labels.binary_search_by_key(&c.rank, |v| v.rank).unwrap())
            .collect();
        let graph = Graph::new(ends, &slots, m);
        let id = graph.components();
        let mut groups: Vec<Vec<usize>> = (0..id.len()).map(|_| Vec::new()).collect();
        for (v, &group) in id.iter().enumerate() {
            groups[group].push(v);
        }
        let mut value = Self {
            labels: m as u64,
            ..Self::default()
        };
        let mut varied = [false; 3];
        let mut previous = 0;
        let mut gap_bits = 0;
        for (i, label) in labels.iter().enumerate() {
            let size = graph.edges(graph.rows + i).len();
            gap_bits += gamma(label.rank + 1 - previous);
            previous = label.rank + 1;
            if m < cells.len() && i + 1 < m {
                value.margin += gamma(size);
            }
            for (d, &w) in label.weights.iter().enumerate() {
                value.positive[d] += if w == 0 { 0 } else { size as u64 };
                value.mass[d] += size as u64 * w as u64;
                varied[d] |= w != labels[0].weights[d];
            }
            if !label.weights.contains(&0) {
                value.both += size as u64;
            }
        }
        varied[2] = varied[0] || varied[1];
        value.margin += gamma(m) + 1 + gap_bits.min(m as u64 * width(alphabet));

        let mut row_sum_changes = [false; 3];
        for group in groups.iter().filter(|g| !g.is_empty()) {
            let split = group.partition_point(|&u| u < graph.rows);
            let (rows, objects) = group.split_at(split);
            if objects.is_empty() {
                continue;
            }
            value.components += 1;
            if rows.is_empty() {
                assert_eq!(objects.len(), 1);
                continue;
            }
            assert!(rows.len() >= 2 && objects.len() >= 2);
            value.mobile += 1;

            // A full rectangular domain makes every external occupied
            // neighbor of one component row mandatory for all its rows.
            let classes = &id;
            let outside = |row: usize| {
                graph
                    .edges(row)
                    .iter()
                    .copied()
                    .filter(move |&v| classes[v] != classes[row])
            };
            let fixed: Vec<_> = outside(rows[0]).collect();
            let mut support: Vec<_> = objects.iter().map(|v| v - graph.rows).collect();
            for (d, changes) in row_sum_changes.iter_mut().enumerate() {
                *changes |= colors(&support, &labels, d) > 1;
            }
            let low = objects[0];
            let high = *objects.last().unwrap();
            support.extend(
                fixed
                    .iter()
                    .filter(|&&v| low < v && v < high)
                    .map(|v| v - graph.rows),
            );
            let bridges = support.len() - objects.len();
            value.fixed_inside += bridges as u64;
            let costs = [0, 1, 2].map(|d| width(colors(&support, &labels, d)));
            for &row in rows {
                assert!(outside(row).eq(fixed.iter().copied()));
                let used = graph.edges(row).len() - fixed.len();
                assert!(used > 0 && used < objects.len());
                let bits = used.min(objects.len() - used) as u64 * width(objects.len());
                value.ids += bits;
                value.mobile_rows += 1;
                value.mobile_slots += used as u64;
                for (d, per_symbol) in costs.iter().enumerate() {
                    value.residual[d] += bits.min((used + bridges) as u64 * per_symbol);
                }
            }
        }
        for d in 0..3 {
            value.kind[d] = match (
                varied[d],
                value.mobile > 0,
                row_sum_changes[d],
                value.residual[d],
            ) {
                (false, false, _, _) => 0,
                (false, true, _, _) => 1,
                (true, false, _, _) => 2,
                (_, _, true, _) => 5,
                (_, _, _, 0) => 3,
                _ => 4,
            };
            assert_eq!(value.residual[d] == 0, value.kind[d] < 4);
        }
        value
    }

    pub fn fields(&self, rows: usize, slots: usize, target: usize, profile: usize) -> [u64; 24] {
        let [a, b] = self.mass;
        [
            1,
            rows as u64,
            slots as u64,
            self.labels,
            self.components,
            self.mobile,
            self.mobile_rows,
            self.mobile_slots,
            self.fixed_inside,
            self.positive[0],
            self.positive[1],
            self.both,
            a,
            b,
            u64::from(a != 0),
            u64::from(b != 0),
            u64::from(a != 0 && b != 0),
            u64::from(a != 0 || b != 0),
            self.margin,
            self.ids,
            self.residual[profile],
            u64::from(slots > target),
            u64::from(rows == 1),
            slots as u64,
        ]
    }
}
