//! Offline control solver. Input is a small authenticated ordinal trace
//! projected to inverse completion order and body lengths by the driver.
#[path = "page_cut/partition.rs"]
mod partition;
#[path = "page_cut/residue.rs"]
mod residue;
#[cfg(test)]
#[path = "page_cut/tests.rs"]
mod tests;
use std::io::{self, Read};

const UNIT: i128 = 1 << 46;
const SPACE: usize = 496 * 512;
const LIMIT: usize = 8192;

struct Graph {
    at: Vec<usize>,
    total: Vec<usize>,
    mass: Vec<i128>,
    area: Vec<i128>,
    fees: Vec<i128>,
    last: Vec<usize>,
    staged: bool,
}

impl Graph {
    fn read(mut input: impl Read, n: usize, staged: bool) -> Self {
        assert!((1..=LIMIT).contains(&n));
        let mut at = Vec::with_capacity(n);
        let mut arrivals = vec![0i128; n];
        let mut total = vec![0usize];
        let mut fees = vec![0i128];
        for i in 0..n {
            let mut record = [0; 6];
            input.read_exact(&mut record).unwrap();
            let time = u32::from_le_bytes(record[..4].try_into().unwrap()) as usize;
            let body = u16::from_le_bytes(record[4..].try_into().unwrap()) as usize;
            assert!(arrivals[time] == 0 && (22..=6171).contains(&body));
            at.push(time);
            total.push(total[i] + body + 36);
            let width = (body + 36) as i128;
            arrivals[time] = width;
            fees.push(fees[i] + width * width);
        }
        assert_eq!(input.read(&mut [0]).unwrap(), 0);
        for i in 1..n {
            let previous = arrivals[i - 1];
            arrivals[i] += previous;
        }
        let mass: Vec<_> = at.iter().map(|&t| arrivals[t]).collect();
        let mut area = vec![0i128];
        for i in 0..n {
            area.push(area[i] + (total[i + 1] - total[i]) as i128 * mass[i]);
        }
        let mut g = Self {
            at,
            total,
            mass,
            area,
            fees,
            last: Vec::new(),
            staged,
        };
        let mut right = 0;
        for i in 0..n {
            right = right.max(i);
            while right + 1 < n
                && g.at[right] < g.at[right + 1]
                && g.charge(i, right + 1 + usize::from(staged), true) <= SPACE
            {
                right += 1;
            }
            g.last.push(right);
        }
        g
    }

    fn len(&self) -> usize {
        self.at.len()
    }

    fn body(&self, i: usize) -> usize {
        self.total[i] - 36 * i
    }

    fn floor(&self, i: usize) -> usize {
        512 * (self.body(i) / 512 + 36 * i / 512)
    }

    fn charge(&self, s: usize, after: usize, rounded: bool) -> usize {
        if rounded {
            512 * ((self.body(after) - self.body(s)).div_ceil(512)
                + (36 * (after - s)).div_ceil(512))
        } else {
            self.total[after] - self.total[s]
        }
    }

    fn vacancy(&self, s: usize, j: usize) -> i128 {
        let bytes = (self.total[j] - self.total[s]) as i128;
        let append = if self.staged {
            (self.total[j + 1] - self.total[j]) as i128
        } else {
            0
        };
        2 * (bytes * self.mass[j] - (self.area[j] - self.area[s])) + self.fees[j] - self.fees[s]
            + bytes * bytes
            + 2 * append * (bytes + append)
    }
}

#[derive(Clone)]
struct Prices {
    cuts: Vec<u64>,
    rate: i128,
    rounded: bool,
}

struct Point {
    value: i128,
    split: usize,
    excess: Vec<i128>,
    slope: i128,
    evaluated: usize,
}

impl Point {
    // Reprice the chosen partition in chronological order. The occupancy
    // charged at a staged terminal precedes release of the appended run.
    fn solve(g: &Graph, prices: &Prices) -> Self {
        let (cost, path, evaluated) = partition::minimize(g, prices);
        let mut deltas = vec![(0i128, 0i128, 0i128, 0i128); g.len()];
        let (mut end, mut split) = (g.len(), 0);
        while end > 0 {
            let s = path[end - 1];
            let mut prior = 0;
            for i in s..end {
                let width = (g.total[i + 1] - g.total[i]) as i128;
                let pending = (g.total[i] - g.total[s]) as i128;
                let terminal = i + 1 == end;
                let staged = terminal && g.staged && s < i;
                let after = if terminal {
                    0
                } else {
                    g.charge(s, i + 1, prices.rounded) as i128
                };
                let charged = if staged {
                    g.charge(s, i + 1, prices.rounded) as i128
                } else {
                    after
                };
                let delta = if terminal { -pending } else { width };
                let fee = delta * delta
                    + if staged {
                        2 * width * (width + pending)
                    } else {
                        0
                    };
                deltas[g.at[i]] = (charged - prior, after - prior, delta, fee);
                prior = after;
            }
            assert!(g.last[s] >= end - 1);
            split += 1;
            end = s;
        }
        let mut order = vec![0; g.len()];
        for (i, &t) in g.at.iter().enumerate() {
            order[t] = (g.total[i + 1] - g.total[i]) as i128;
        }
        let mut excess = Vec::with_capacity(g.len());
        let (mut physical, mut virtual_bytes, mut static_cost, mut energy) = (0, 0, 0, 0);
        for (t, &(issue, next, delta, fee)) in deltas.iter().enumerate() {
            let live = physical + issue;
            static_cost += live * i128::from(prices.cuts[t]);
            excess.push(live - SPACE as i128);
            physical += next;
            energy += 2 * order[t] * virtual_bytes + fee;
            virtual_bytes += delta;
            assert!(live >= 0 && physical >= 0 && virtual_bytes >= 0);
        }
        assert_eq!((physical, virtual_bytes), (0, 0));
        assert_eq!(
            cost,
            UNIT * split as i128 + static_cost + prices.rate * energy
        );
        let slope = energy - 2 * SPACE as i128 * g.total[g.len()] as i128;
        let value = UNIT * split as i128
            + slope * prices.rate
            + excess
                .iter()
                .zip(&prices.cuts)
                .map(|(d, &h)| d * i128::from(h))
                .sum::<i128>();
        Self {
            value,
            split,
            excess,
            slope,
            evaluated,
        }
    }
}

impl Prices {
    fn advance(
        &mut self,
        point: Point,
        gap: i128,
        decay: i128,
        weight: i128,
        adjust: bool,
    ) -> bool {
        let slope = if adjust && (self.rate > 0 || point.slope > 0) {
            point.slope
        } else {
            0
        };
        let direction: Vec<_> = point
            .excess
            .iter()
            .zip(&self.cuts)
            .map(|(&d, &h)| if h == 0 { d.max(0) } else { d })
            .collect();
        let norm =
            direction.iter().map(|d| d * d).sum::<i128>() + (slope * slope + weight - 1) / weight;
        if norm == 0 {
            return false;
        }
        let step = gap * decay / (1 << 20);
        for (cost, d) in self.cuts.iter_mut().zip(direction) {
            *cost = (i128::from(*cost) + (step * d).div_euclid(norm)).clamp(0, UNIT) as u64;
        }
        if adjust {
            self.rate =
                (self.rate + (step * slope).div_euclid(weight * norm)).clamp(0, (1 << 22) - 1);
        }
        true
    }
}

fn search(g: &Graph, mode: &str, feasible: i128, frozen: i128) {
    let fixed = matches!(mode, "fractional" | "pages");
    let seed = if fixed {
        feasible / (SPACE * g.len()) as i128
    } else {
        0
    };
    let mut prices = Prices {
        cuts: vec![seed as u64; g.len()],
        rate: if fixed { 0 } else { frozen },
        rounded: mode != "fractional",
    };
    let mut selected = (i128::MIN, 0, prices.clone());
    let mut decay = 3 << 19;
    for step in 0..40 {
        let point = Point::solve(g, &prices);
        let gap = feasible - point.value;
        assert!(gap >= 0, "price exceeds feasible schedule");
        if point.value > selected.0 {
            selected = (point.value, step, prices.clone());
        }
        println!(
            "trial {mode} {step} {} {} {} {}",
            point.value, point.split, point.evaluated, prices.rate
        );
        if mode == "coupled"
            || gap < UNIT
            || step == 39
            || !prices.advance(point, gap, decay, 4 * g.fees[g.len()], mode == "joint")
        {
            break;
        }
        decay = decay * 23 / 25;
    }
    let (value, step, best) = selected;
    let replay = Point::solve(g, &best);
    assert_eq!(replay.value, value);
    print!("best {mode} {step} {value} {}", best.rate);
    for (time, h) in best.cuts.into_iter().enumerate() {
        if h != 0 {
            print!(" {time}={h}");
        }
    }
    println!();
}

fn main() {
    let args: Vec<usize> = std::env::args()
        .skip(1)
        .map(|a| a.parse().unwrap())
        .collect();
    assert!(
        args.len() == 4 && args[1] <= 1 && (1..=args[0]).contains(&args[2]) && args[3] < 1 << 22
    );
    let input = Graph::read(io::stdin().lock(), args[0], args[1] == 1);
    for mode in ["coupled", "fractional", "pages", "joint"] {
        search(&input, mode, args[2] as i128 * UNIT, args[3] as i128);
    }
}
