//! Intersecting chords conflict, including two sharing an endpoint.
//! Freeze segment-tree ranges as directed subgraphs only when requested.
use super::super::flow::Network;
use super::GeometryWork;

pub(super) type Chord = (usize, usize, usize);
const EMPTY: usize = usize::MAX;
const DIRTY: usize = usize::MAX - 1;

#[derive(Clone, Copy)]
struct Branch {
    id: usize,
    count: usize,
}

struct Ranges {
    nodes: Vec<Branch>,
    base: usize,
}

impl Ranges {
    fn new(n: usize) -> Self {
        let base = n.next_power_of_two();
        Self {
            nodes: vec![
                Branch {
                    id: EMPTY,
                    count: 0
                };
                2 * base
            ],
            base,
        }
    }

    fn replace(&mut self, index: usize, id: usize) {
        let mut i = self.base + index;
        self.nodes[i] = Branch {
            id,
            count: usize::from(id != EMPTY),
        };
        while i > 1 {
            i /= 2;
            self.nodes[i].id = DIRTY;
        }
    }

    fn freeze(&mut self, i: usize, graph: &mut Network) -> Branch {
        if self.nodes[i].id == DIRTY {
            let a = self.freeze(i * 2, graph);
            let b = self.freeze(i * 2 + 1, graph);
            self.nodes[i] = if a.id == EMPTY {
                b
            } else if b.id == EMPTY {
                a
            } else {
                Branch {
                    id: graph.union(a.id, b.id),
                    count: a.count + b.count,
                }
            };
        }
        self.nodes[i]
    }

    fn connect(&mut self, start: usize, end: usize, from: usize, graph: &mut Network) -> usize {
        let mut total = 0;
        let (mut i, mut j) = (self.base + start, self.base + end);
        let mut link = |node| {
            let branch = self.freeze(node, graph);
            if branch.id != EMPTY {
                graph.link(from, branch.id);
                total += branch.count;
            }
        };
        while i < j {
            if i % 2 == 1 {
                link(i);
                i += 1;
            }
            if j % 2 == 1 {
                j -= 1;
                link(j);
            }
            i /= 2;
            j /= 2;
        }
        total
    }
}

/// All segments are sorted by supporting line. Starts precede queries,
/// which precede ends at ties, so coincident endpoints count.
pub(super) fn choose(
    vertical: &[Chord],
    horizontal: &[Chord],
    unit: u128,
    costs: &[u128],
    report: &mut GeometryWork,
) -> Vec<Chord> {
    weighted(
        vertical,
        horizontal,
        costs,
        &vec![unit; horizontal.len()],
        report,
    )
}

/// Both chord families may have nonuniform prices. A finite upper
/// bound on the cut is either side's entire weight.
pub(super) fn weighted(
    vertical: &[Chord],
    horizontal: &[Chord],
    costs: &[u128],
    opposite: &[u128],
    report: &mut GeometryWork,
) -> Vec<Chord> {
    debug_assert_eq!(costs.len(), vertical.len());
    debug_assert_eq!(opposite.len(), horizontal.len());
    report.savings = costs.iter().sum();
    if vertical.is_empty() || horizontal.is_empty() {
        return vertical
            .iter()
            .copied()
            .zip(costs)
            .filter_map(|(v, &c)| (c > 0).then_some(v))
            .collect();
    }
    let mut events = Vec::with_capacity(vertical.len() + 2 * horizontal.len());
    for (i, &(_, lo, hi)) in horizontal.iter().enumerate() {
        events.extend([(lo, 0u8, i), (hi, 2, i)]);
    }
    for (i, &(x, _, _)) in vertical.iter().enumerate() {
        events.push((x, 1, i));
    }
    events.sort_unstable();
    let max_cut = report.savings.min(opposite.iter().sum());
    let mut graph = Network::new(horizontal.len() + vertical.len(), max_cut);
    let mut ranges = Ranges::new(horizontal.len());
    let mut roots = Vec::with_capacity(vertical.len());
    for (_, action, id) in events {
        match action {
            0 => ranges.replace(id, graph.destination(opposite[id])),
            2 => ranges.replace(id, EMPTY),
            _ => {
                let root = graph.source(costs[id]);
                roots.push(root);
                let (_, low, high) = vertical[id];
                let start = horizontal.partition_point(|&(y, _, _)| y < low);
                let end = horizontal.partition_point(|&(y, _, _)| y <= high);
                report.conflicts += ranges.connect(start, end, root, &mut graph) as u128;
            }
        }
    }
    let cut = graph.cut();
    report.nodes = cut.reachable.len();
    report.links = cut.arcs;
    report.flow = cut.value;
    report.savings -= cut.value;
    report.phases = cut.phases;
    vertical
        .iter()
        .copied()
        .zip(roots)
        .filter_map(|(v, node)| cut.reachable[node].then_some(v))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn touches(&(x, a, b): &Chord, &(y, c, d): &Chord) -> bool {
        a <= y && y <= b && c <= x && x <= d
    }

    // This oracle only sees explicit segment pairs and enumerates all
    // vertical subsets. It cannot share the range tree or flow code.
    fn check(v: &[Chord], h: &[Chord]) {
        let mut work = GeometryWork::default();
        let chosen = choose(v, h, 1, &vec![1; v.len()], &mut work);
        let conflicts = v
            .iter()
            .map(|x| h.iter().filter(|y| touches(x, y)).count() as u128)
            .sum::<u128>();
        assert_eq!(work.conflicts, conflicts);
        let optimum = (0..1usize << v.len())
            .map(|mask| {
                let kept = h
                    .iter()
                    .filter(|y| {
                        v.iter()
                            .enumerate()
                            .all(|(i, x)| mask >> i & 1 == 0 || !touches(x, y))
                    })
                    .count();
                kept + mask.count_ones() as usize
            })
            .max()
            .unwrap();
        assert_eq!(v.len() + h.len() - work.flow as usize, optimum);
        assert_eq!(
            chosen.len()
                + h.iter()
                    .filter(|y| chosen.iter().all(|x| !touches(x, y)))
                    .count(),
            optimum
        );
    }

    #[test]
    fn range_network_matches_explicit_minimum_cover_with_endpoint_ties() {
        check(&[(1, 1, 4)], &[(1, 1, 2)]);
        check(&[(1, 1, 4), (2, 1, 4)], &[(1, 1, 2), (2, 1, 2), (4, 1, 2)]);
        let mut state = 37u64;
        let mut next = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            (state >> 32) as usize
        };
        for _ in 0..600 {
            let mut sample = |n| {
                let mut out = Vec::new();
                for _ in 0..n {
                    let x = next() % 15;
                    let a = next() % 14;
                    let b = a + 1 + next() % (14 - a);
                    out.push((x, a, b));
                }
                out.sort_unstable();
                out
            };
            check(&sample(8), &sample(11));
        }
    }

    #[test]
    fn complete_conflict_grid_has_linear_network() {
        let n = 4096;
        let all = (0..n).map(|x| (x, 0, n)).collect::<Vec<_>>();
        let mut work = GeometryWork::default();
        let chosen = choose(&all, &all, 1, &vec![1; n], &mut work);
        assert!(chosen.is_empty());
        assert_eq!(work.flow, n as u128);
        assert_eq!(work.conflicts, n as u128 * n as u128);
        assert_eq!(work.nodes, 3 * n + 1);
        assert_eq!(work.links, 5 * n - 2);
        assert_eq!(work.phases, 1);
    }
}
