//! Fractional orientations and a dual lower bound. A sweep sorts edges once
//! by their fraction directed into the even endpoint. Each wedge is charged
//! to a maximizing edge, with a deterministic choice for a tie.
use super::{Plan, Result, Ring, ensure};

struct Fraction {
    pos: i128,
    denominator: i128,
    cheap_even: bool,
    // Endpoint 0 is even. Capacity is the opposite support degree.
    capacity: [u128; 2],
    assigned: [u128; 2],
}
impl Fraction {
    fn even(&self) -> i128 {
        if self.cheap_even {
            self.denominator - self.pos
        } else {
            self.pos
        }
    }
    fn advance(&mut self, seen: [u128; 2]) {
        let [a, b] = seen;
        self.assigned[0] += a;
        self.assigned[1] += b;
        let g = if self.cheap_even {
            b as i128 - a as i128
        } else {
            a as i128 - b as i128
        };
        self.pos = (self.pos - g).clamp(0, self.denominator);
    }
    fn lower(&self, h: u128) -> u128 {
        (self.assigned[0] + h * self.capacity[0]).min(self.assigned[1] + h * self.capacity[1])
    }
}
impl Ring {
    pub(super) fn refine(&self, plan: &mut Plan, h: usize) -> Result<()> {
        let scale = 2 * h as i128;
        let mut state: Vec<_> = self
            .edges
            .iter()
            .map(|&e| {
                let [a, b] = self.fees(e);
                let (low, high) = (a.min(b) as i128, a.max(b) as i128);
                // When both costs vanish, direction is immaterial.
                let denominator = (scale * (low + high)).max(1);
                let pos = (scale * low - (high - low)).max(0);
                let capacity = if e.even() {
                    [a as u128, b as u128]
                } else {
                    [b as u128, a as u128]
                };
                Fraction {
                    pos,
                    denominator,
                    cheap_even: self.local(e) != e.even(),
                    capacity,
                    assigned: [0; 2],
                }
            })
            .collect();
        let mut order: Vec<_> = (0..self.edges.len()).collect();
        let mut swept = vec![[0usize; 2]; self.ids.len()];
        let initial = self.parts[0]
            .clone()
            .chain(self.parts[2].clone())
            .map(|i| {
                let [a, b] = self.degrees[i];
                a as u128 * b as u128
            })
            .sum::<u128>();
        for round in 1..=2 * h * h {
            order.sort_unstable_by(|&i, &j| {
                let (a, b) = (&state[i], &state[j]);
                (a.even() * b.denominator)
                    .cmp(&(b.even() * a.denominator))
                    .then_with(|| i.cmp(&j))
            });
            swept.fill([0, 0]);
            let (mut phi, mut lowest, mut upto) = (initial, initial, 0);
            for (i, &index) in order.iter().enumerate() {
                let e = self.edges[index];
                let (v, w, opposite) = if e.even() {
                    (e.a, e.b, 0)
                } else {
                    (e.b, e.a, 1)
                };
                // The first endpoint is even. A threshold sweep changes
                // incoming from even to odd one edge at a time.
                let even = swept[v][opposite] as u128;
                let odd = (self.degrees[w][1 - opposite] - swept[w][1 - opposite]) as u128;
                phi = phi + odd - even;
                swept[v][1 - opposite] += 1;
                swept[w][opposite] += 1;
                // Splitting ties is valid too. This is an actual orientation.
                if phi < lowest {
                    lowest = phi;
                    upto = i + 1
                }
                state[index].advance([even, odd]);
            }
            if lowest < plan.cost {
                let mut arrows: Vec<bool> = self.edges.iter().map(|e| !e.even()).collect();
                for &i in &order[..upto] {
                    arrows[i] = !arrows[i]
                }
                ensure(
                    self.price(&arrows).0 == lowest,
                    "threshold orientation drift",
                )?;
                plan.accept(lowest, "projected", arrows);
            }
            plan.rounds = round;
            // Assigned counts are valid endpoint charges. Adding h times
            // the full degree charges costs at most 2h times any plan.
            for lambda in [0, h as u128] {
                let total = state.iter().map(|e| e.lower(lambda)).sum::<u128>();
                let lower = total.div_ceil(round as u128 + 2 * lambda);
                plan.lower = plan.lower.max(lower);
            }
            ensure(plan.lower <= plan.cost, "invalid dual bound")?;
            if plan.tight(h as u128) {
                return Ok(());
            }
        }
        Ok(())
    }
}
