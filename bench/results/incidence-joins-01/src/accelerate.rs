//! Smooth the wedge maximum and restrict one common even-head threshold.
//! All grid positions, endpoint loads and certificates use exact integers.
//! The precision parameter is h, the smoothing parameter is H = h + 1.
use super::{Edge, Plan, Result, Ring, ensure, invalid};
use std::cmp::Reverse;

const SCALE: u64 = 12;
const MAX_EDGES: u64 = 6 * u32::MAX as u64;

struct Schedule {
    sharp: u64,
    grid: u64,
    rounds: u64,
}

impl Schedule {
    fn new(edges: usize, precision: usize) -> Result<Self> {
        // Three possibly repeated predicates, two incidence lists each.
        // With m < 2^35, H <= 65 and T <= 193 we have grid < 2^45,
        // j(j+1)/2 < 2^15 and grid times this mass < 2^60. Working
        // products and sums over windows and certificates fit 128 bits.
        ensure(edges as u64 <= MAX_EDGES, "accelerated support limit")?;
        ensure((1..=64).contains(&precision), "accelerated precision limit")?;
        let h = precision as u64;
        let sharp = h + 1;
        let mut rounds = 1;
        while rounds * (rounds + 1) < 8 * h * sharp {
            rounds += 1;
        }
        Ok(Self {
            sharp,
            grid: 4 * (edges as u64).max(1) * (rounds + 2),
            rounds,
        })
    }
}

// Opposite degrees at the even and odd endpoints, independent of part order.
fn charges(graph: &Ring, e: Edge) -> [u64; 2] {
    let [a, b] = graph.fees(e).map(|v| v as u64);
    if e.even() { [a, b] } else { [b, a] }
}

#[derive(Default)]
struct State {
    force: i128,
    assigned: [u64; 2],
    z: u64,
    sum: u64,
}

impl State {
    fn new([a, b]: [u64; 2], grid: u64) -> Self {
        let d = u128::from(a + b).max(1);
        let z = ((grid as u128 * b as u128 + d / 2) / d) as u64;
        Self {
            z,
            ..Self::default()
        }
    }

    // The two passes need different weighted averages, never simultaneously.
    // Store the extrapolated position during assignment, then replace the
    // provisional last term with the projected position before the sweep.
    fn extrapolate(&mut self, round: u64) {
        self.sum += round * self.z;
    }

    fn advance(&mut self, [a, b]: [u64; 2], schedule: &Schedule, round: u64) {
        // Zero-cheap choices are already optimal endpoints. Their neighbor
        // contributions still count in the gradient on every free edge.
        if a != 0 && b != 0 {
            self.sum -= round * self.z;
            let denominator = (2 * schedule.sharp * (a + b) * (round + 1)) as i128;
            let raw = denominator * self.z as i128 - self.force;
            // Clip and round to nearest, resolving ties toward +infinity.
            self.z = ((raw.clamp(0, denominator * schedule.grid as i128) + denominator / 2)
                / denominator) as u64;
            self.sum += round * self.z;
        }
        self.force = 0;
    }

    fn load(&self, [a, b]: [u64; 2], sharp: u64) -> u64 {
        let bonus = SCALE * sharp;
        (self.assigned[0] + bonus * a).min(self.assigned[1] + bonus * b)
    }
}

// Assign each wedge to its two incident edges with Huber derivative weights.
// The two slices are sorted by the same extrapolated numerator. For x the
// current scaled numerator, neighbors in (x-L,x+L) contribute x-y, while
// saturated neighbors contribute +/-L. Every pointer only moves forward.
fn assign(
    state: &mut [State],
    edges: &[usize],
    neighbors: &[usize],
    parity: usize,
    sharp: i128,
    length: i128,
    unit: i128,
) {
    let key = |s: &State| s.sum as i128 * sharp;
    let count = neighbors.len() as i128;
    let (mut lo, mut hi, mut window) = (0, 0, 0i128);
    for &e in edges {
        let x = key(&state[e]);
        while hi < neighbors.len() && key(&state[neighbors[hi]]) < x + length {
            window += key(&state[neighbors[hi]]);
            hi += 1;
        }
        while lo < hi && key(&state[neighbors[lo]]) <= x - length {
            window -= key(&state[neighbors[lo]]);
            lo += 1;
        }
        let delta = (lo as i128 + hi as i128 - count) * length + (hi - lo) as i128 * x - window;
        let numerator = count * length + if parity == 0 { delta } else { -delta };
        debug_assert!((0..=2 * count * length).contains(&numerator));
        let slot = &mut state[e];
        slot.force += if parity == 0 { numerator } else { -numerator };
        // Floor the endpoint total once, after including every incident pair.
        slot.assigned[parity] += (SCALE as i128 * numerator / unit) as u64;
    }
}

// Both lists of each vertex occupy consecutive runs. Reuse the insertion
// cursors as per-side counts during the global threshold sweeps.
struct Lists {
    edges: Vec<usize>,
    seen: Vec<[usize; 2]>,
}

impl Lists {
    fn new(graph: &Ring) -> Self {
        let mut start = 0;
        let mut seen = Vec::with_capacity(graph.ids.len());
        for &[a, b] in &graph.degrees {
            seen.push([start, start + a]);
            start += a + b;
        }
        let mut edges = vec![0; start];
        for (i, e) in graph.edges.iter().enumerate() {
            edges[seen[e.a][1]] = i;
            edges[seen[e.b][0]] = i;
            seen[e.a][1] += 1;
            seen[e.b][0] += 1;
        }
        Self { edges, seen }
    }

    fn visit(
        &mut self,
        graph: &Ring,
        mut work: impl FnMut(usize, &mut [usize], &mut [usize]) -> Result<()>,
    ) -> Result<()> {
        let mut start = 0;
        for (part, ids) in graph.parts.iter().enumerate() {
            for v in ids.clone() {
                let [a, b] = graph.degrees[v];
                let (left, right) = self.edges[start..start + a + b].split_at_mut(a);
                work(part % 2, left, right)?;
                start += a + b;
            }
        }
        Ok(())
    }
}

// Verify all row/column subset capacities at a vertex. At fixed row count
// i, choose the largest i row loads and every column whose marginal demand
// exceeds the remaining capacity. This latter prefix can only grow with i.
fn check_grid(left: &mut [usize], right: &mut [usize], loads: &[u64], scale: u64) -> Result<()> {
    left.sort_unstable_by_key(|&e| Reverse(loads[e]));
    right.sort_unstable_by_key(|&e| Reverse(loads[e]));
    let (mut sum, mut j) = (0u128, 0);
    for i in 0..=left.len() {
        if i > 0 {
            sum += loads[left[i - 1]] as u128;
        }
        let rows = (left.len() - i) as u128;
        while j < right.len() && loads[right[j]] as u128 > rows * scale as u128 {
            sum += loads[right[j]] as u128;
            j += 1;
        }
        let capacity = (i as u128 * right.len() as u128 + rows * j as u128) * scale as u128;
        ensure(sum <= capacity, "accelerated certificate overload")?;
    }
    Ok(())
}

struct Certificate {
    loads: Vec<u64>,
    scale: u64,
}

impl Certificate {
    fn new(graph: &Ring) -> Self {
        let loads = graph
            .edges
            .iter()
            .map(|&e| {
                let [a, b] = charges(graph, e);
                a.min(b)
            })
            .collect();
        Self { loads, scale: 2 }
    }

    fn verify(&self, graph: &Ring, lists: &mut Lists, plan: &Plan, h: u128) -> Result<()> {
        let total = self.loads.iter().map(|&x| x as u128).sum::<u128>();
        ensure(
            self.scale != 0 && self.loads.len() == graph.edges.len(),
            "accelerated proof size",
        )?;
        ensure(
            total.div_ceil(self.scale as u128) == plan.lower,
            "accelerated bound drift",
        )?;
        ensure(plan.lower <= plan.cost && plan.tight(h), "accelerated gap")?;
        ensure(
            plan.cw.len() == graph.edges.len() && graph.price(&plan.cw).0 == plan.cost,
            "accelerated cost drift",
        )?;
        lists.visit(graph, |_, left, right| {
            check_grid(left, right, &self.loads, self.scale)
        })
    }
}

struct Search {
    schedule: Schedule,
    state: Vec<State>,
    order: Vec<usize>,
    lists: Lists,
    all_even: u128,
    best: Certificate,
}

impl Search {
    fn new(graph: &Ring, h: usize) -> Result<Self> {
        let schedule = Schedule::new(graph.edges.len(), h)?;
        let state = graph
            .edges
            .iter()
            .map(|&e| State::new(charges(graph, e), schedule.grid))
            .collect();
        let all_even = graph.parts[0]
            .clone()
            .chain(graph.parts[2].clone())
            .map(|v| {
                let [a, b] = graph.degrees[v];
                a as u128 * b as u128
            })
            .sum();
        Ok(Self {
            schedule,
            state,
            order: (0..graph.edges.len()).collect(),
            lists: Lists::new(graph),
            all_even,
            best: Certificate::new(graph),
        })
    }

    fn update(&mut self, graph: &Ring, round: u64, length: u64) -> Result<u128> {
        let state = &mut self.state;
        for s in state.iter_mut() {
            s.extrapolate(round);
        }
        let sharp = self.schedule.sharp as i128;
        let unit = (self.schedule.grid * (round + 1)) as i128;
        self.lists.visit(graph, |parity, left, right| {
            if !left.is_empty() && !right.is_empty() {
                left.sort_unstable_by_key(|&i| state[i].sum);
                right.sort_unstable_by_key(|&i| state[i].sum);
                assign(state, left, right, parity, sharp, length as i128, unit);
                assign(state, right, left, parity, sharp, length as i128, unit);
            }
            Ok(())
        })?;
        let mut total = 0u128;
        for (s, &e) in state.iter_mut().zip(&graph.edges) {
            let capacity = charges(graph, e);
            s.advance(capacity, &self.schedule, round);
            total += s.load(capacity, self.schedule.sharp) as u128;
        }
        Ok(total)
    }

    // Try only open intervals intersecting (1/(4H),1-1/(4H)).
    // The average, rather than the extrapolated probe, supplies the cut.
    fn sweep(&mut self, graph: &Ring, length: u64, plan: &mut Plan) -> Result<u128> {
        let margin = length / (4 * self.schedule.sharp);
        let (mut phi, mut prev) = (self.all_even, 0);
        let (mut lowest, mut split) = (u128::MAX, 0);
        let state = &self.state;
        // An entire tie group crosses together. Its internal order cannot
        // affect the selected bits or the first minimum across intervals.
        self.order.sort_unstable_by_key(|&i| state[i].sum);
        let seen = &mut self.lists.seen;
        seen.fill([0, 0]);
        for (rank, &i) in self.order.iter().enumerate() {
            let value = state[i].sum;
            if prev < value && value > margin && prev < length - margin && phi < lowest {
                (lowest, split) = (phi, rank);
            }
            let e = graph.edges[i];
            let (u, v, side) = if e.even() {
                (e.a, e.b, 0)
            } else {
                (e.b, e.a, 1)
            };
            let loss = seen[u][side];
            let gain = graph.degrees[v][1 - side] - seen[v][1 - side];
            phi = phi + gain as u128 - loss as u128;
            seen[u][1 - side] += 1;
            seen[v][side] += 1;
            prev = value;
        }
        if prev < length - margin && phi < lowest {
            (lowest, split) = (phi, self.order.len());
        }
        ensure(lowest != u128::MAX, "accelerated empty threshold interval")?;
        if lowest < plan.cost {
            let mut arrows: Vec<_> = graph.edges.iter().map(|e| !e.even()).collect();
            for &i in &self.order[..split] {
                arrows[i] = !arrows[i];
            }
            plan.accept(lowest, "accelerated", arrows);
        }
        Ok(lowest)
    }

    fn step(&mut self, graph: &Ring, round: u64, plan: &mut Plan) -> Result<()> {
        let mass = round * (round + 1) / 2;
        let length = self.schedule.grid * mass;
        let total = self.update(graph, round, length)?;
        let threshold = self.sweep(graph, length, plan)?;

        // The per-head degree bonus costs at most twice per retained wedge.
        let sharp = self.schedule.sharp;
        let bonus = SCALE * sharp;
        let scale = SCALE * mass + 2 * bonus;
        if round == self.schedule.rounds {
            ensure(
                (2 * sharp - 1) as u128 * (SCALE * mass) as u128 * threshold
                    <= (2 * sharp) as u128 * total,
                "accelerated terminal inequality",
            )?;
        }
        let lower = total.div_ceil(scale as u128);
        if lower > plan.lower {
            plan.lower = lower;
            self.best.scale = scale;
            for ((load, s), &e) in self
                .best
                .loads
                .iter_mut()
                .zip(&self.state)
                .zip(&graph.edges)
            {
                *load = s.load(charges(graph, e), sharp);
            }
        }
        plan.rounds = round as usize;
        ensure(plan.lower <= plan.cost, "accelerated bound exceeds cost")
    }
}

impl Ring {
    pub(super) fn accelerate(&self, plan: &mut Plan, h: usize) -> Result<()> {
        let mut search = Search::new(self, h)?;
        for round in 1..=search.schedule.rounds {
            search.step(self, round, plan)?;
            if plan.tight(h as u128) {
                return search.best.verify(self, &mut search.lists, plan, h as u128);
            }
        }
        Err(invalid("accelerated certificate inconclusive"))
    }
}

#[cfg(test)]
mod tests {
    use super::super::Cell;
    use super::*;

    fn example() -> Ring {
        let mut sides: [Vec<Cell>; 4] = Default::default();
        for (p, x, y) in [
            (0, 0, 0),
            (0, 0, 1),
            (0, 1, 1),
            (0, 2, 2),
            (1, 0, 0),
            (1, 0, 2),
            (1, 1, 0),
            (1, 1, 1),
            (1, 2, 2),
            (2, 0, 0),
            (2, 1, 1),
            (2, 2, 1),
            (2, 2, 2),
            (3, 0, 0),
            (3, 1, 1),
            (3, 2, 2),
        ] {
            sides[p].push(Cell(x, y, 1 + x + 2 * y));
        }
        Ring::new(&sides)
    }

    #[test]
    fn selectors_and_initial_ties() {
        let g = example();
        for bad in ["fast", "fast-", "fast-0", "fast-65", "fast-2x", "fast--1"] {
            assert!(g.plan(bad).is_err());
        }
        let original = g.plan("sweep").unwrap();
        let cheap = g.plan("fast-1").unwrap();
        assert_eq!(cheap.rounds, 0);
        assert_eq!(cheap.cw, original.cw);
        assert_eq!(cheap.variant, original.variant);
        let active = g.plan("fast-16").unwrap();
        assert_eq!(
            (original.cost, active.variant, active.rounds),
            (11, "accelerated", 6)
        );
        assert_eq!((active.cost, active.lower), (10, 10));
        let enumerate = |plan: &Plan| {
            let mut rows = Vec::new();
            let work = g
                .each(plan, |row| {
                    rows.push(row);
                    Ok(())
                })
                .unwrap();
            rows.sort_unstable();
            (rows, work.answer)
        };
        assert_eq!(enumerate(&active), enumerate(&original));
        let high = g.plan("fast-64").unwrap();
        assert_eq!((high.cost, high.lower), (10, 10));
        assert_eq!(
            g.count(&high).unwrap().answer,
            g.count(&cheap).unwrap().answer
        );
        let empty = Ring::new(&Default::default()).plan("fast-64").unwrap();
        assert_eq!((empty.variant, empty.cost, empty.rounds), ("local", 0, 0));
    }

    #[test]
    fn every_round_and_independent_integer_loads() {
        // Fixed 16-edge support. The independent integer reference has
        // these exact per-edge numerators with scale 1,200 in round 11.
        let g = example();
        let mut search = Search::new(&g, 16).unwrap();
        assert_eq!(search.schedule.rounds, 47);
        let mut p = g.plan("local").unwrap();
        for round in 1..=search.schedule.rounds {
            search.step(&g, round, &mut p).unwrap();
            if round == 11 {
                let proof = Certificate {
                    loads: search
                        .state
                        .iter()
                        .zip(&g.edges)
                        .map(|(s, &e)| s.load(charges(&g, e), 17))
                        .collect(),
                    scale: 1200,
                };
                assert_eq!(
                    proof.loads,
                    [
                        674, 996, 751, 381, 725, 996, 996, 774, 814, 596, 420, 996, 814, 602, 439,
                        381,
                    ]
                );
                assert_eq!(p.cost, 10);
                proof.verify(&g, &mut search.lists, &p, 16).unwrap();
            }
        }
        assert_eq!(p.variant, "accelerated");
        search.best.verify(&g, &mut search.lists, &p, 16).unwrap();
        p.cw.fill(false);
        assert!(search.best.verify(&g, &mut search.lists, &p, 16).is_err());
    }

    #[test]
    fn fixed_coordinates_through_terminal_sweep() {
        // Force every round even on instances the initial witness settles.
        // Isolated and pendant edges have d=0 and c=0 respectively.
        for sizes in [[1, 17, 1, 17], [3, 3, 3, 3], [2, 1, 13, 3], [0, 2, 0, 5]] {
            let mut sides: [Vec<Cell>; 4] = std::array::from_fn(|i| {
                let mut cells = Vec::new();
                for x in 0..sizes[i] {
                    for y in 0..sizes[(i + 1) % 4] {
                        cells.push(Cell(x, y, 1));
                    }
                }
                cells
            });
            sides[0].extend([Cell(u64::MAX - 1, 0, 2), Cell(u64::MAX, u64::MAX, 3)]);
            let g = Ring::new(&sides);
            let mut p = g.plan("local").unwrap();
            let expected = sizes.iter().map(|&n| n as u128).product::<u128>();
            let mut search = Search::new(&g, 64).unwrap();
            for j in 1..=search.schedule.rounds {
                search.step(&g, j, &mut p).unwrap();
                assert_eq!(g.price(&p.cw).0, p.cost);
            }
            search.best.verify(&g, &mut search.lists, &p, 64).unwrap();
            assert_eq!(g.count(&p).unwrap().answer, expected);
        }
    }

    #[test]
    fn joint_grid_capacity() {
        let mut left = [0, 1, 2];
        let mut right = [3, 4, 5];
        let mut loads = [0, 0, 3, 0, 2, 0];
        check_grid(&mut left, &mut right, &loads, 1).unwrap();
        // Each head fits by itself. Together they overbook their shared cell.
        loads[4] = 3;
        assert!(check_grid(&mut left, &mut right, &loads, 1).is_err());
        // Independently enumerate every covered-cell union on a 2 by 3 grid.
        for pattern in 0..1024u32 {
            let load: [u64; 5] = std::array::from_fn(|i| ((pattern >> (2 * i)) & 3) as u64);
            let feasible = (0..32usize).all(|mask| {
                let selected = |i: usize| mask & (1 << i) != 0;
                let demand: u64 = (0..5).filter(|&i| selected(i)).map(|i| load[i]).sum();
                let cells = (0..6)
                    .filter(|&i| selected(i / 3) || selected(2 + i % 3))
                    .count();
                demand <= cells as u64
            });
            assert_eq!(
                check_grid(&mut [0, 1], &mut [2, 3, 4], &load, 1).is_ok(),
                feasible
            );
        }
    }

    #[test]
    fn explicit_wedges_against_sorted_windows() {
        let probes = [0, 1, 4, 4, 8, 12, 0, 1, 3, 4, 6, 8, 11, 12];
        let left = [0, 1, 2, 3, 4, 5];
        let right = [6, 7, 8, 9, 10, 11, 12, 13];
        for parity in 0..2 {
            let mut state = probes.map(|probe| State {
                sum: probe,
                ..State::default()
            });
            assign(&mut state, &left, &right, parity, 3, 12, 17);
            for i in left {
                let mut actual = 0i128;
                for j in right {
                    let x = 3 * (probes[i] as i128 - probes[j] as i128);
                    actual += 12 + (if parity == 0 { x } else { -x }).clamp(-12, 12);
                }
                assert_eq!(state[i].force, if parity == 0 { actual } else { -actual });
                assert_eq!(state[i].assigned[parity], (12 * actual / 17) as u64);
            }
        }
    }

    #[test]
    fn thresholds_respect_ties_and_margin() {
        let g = example();
        let mut search = Search::new(&g, 1).unwrap();
        let mut p = g.plan("local").unwrap();
        for values in [
            [0, 8, 9, 31, 32, 55, 56, 57, 64, 8, 0, 32, 55, 56, 56, 32],
            [32; 16],
            [0; 16],
            [64; 16],
        ] {
            for (s, val) in search.state.iter_mut().zip(values) {
                s.sum = val;
            }
            let direct = (9..=56)
                .map(|cut| {
                    let cw: Vec<_> = g
                        .edges
                        .iter()
                        .zip(values)
                        .map(|(e, v)| e.even() != (v >= cut))
                        .collect();
                    g.price(&cw).0
                })
                .min()
                .unwrap();
            assert_eq!(search.sweep(&g, 64, &mut p).unwrap(), direct);
        }
    }

    #[test]
    fn maximum_width_clipping_without_allocating_the_graph() {
        let limit = MAX_EDGES as usize;
        assert!(Schedule::new(limit + 1, 64).is_err());
        let s = Schedule::new(limit, 64).unwrap();
        let j = s.rounds;
        let length = s.grid * (j * (j + 1) / 2);
        let force = 2 * (MAX_EDGES - 1) as i128 * length as i128;
        let mut lower = State::new([MAX_EDGES - 1, 1], s.grid);
        let mut upper = State::new([1, MAX_EDGES - 1], s.grid);
        lower.force = force;
        upper.force = -force;
        lower.extrapolate(j);
        upper.extrapolate(j);
        lower.advance([MAX_EDGES - 1, 1], &s, j);
        upper.advance([1, MAX_EDGES - 1], &s, j);
        assert_eq!((lower.z, upper.z), (0, s.grid));
        for h in 1..=64 {
            let t = Schedule::new(limit, h).unwrap().rounds as usize;
            assert!(
                t <= 3 * h + 1 && t * (t + 1) >= 8 * h * (h + 1) && t * (t - 1) < 8 * h * (h + 1)
            );
        }
    }
}
