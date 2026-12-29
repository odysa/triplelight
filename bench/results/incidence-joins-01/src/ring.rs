//! Four typed parts in clockwise order. Arrows only select evaluation work.
use super::{Result, contract::Cell, ensure, invalid};
use std::ops::Range;
#[derive(Clone, Copy)]
struct Edge {
    part: usize,
    a: usize,
    b: usize,
    w: u64,
}
impl Edge {
    fn even(self) -> bool {
        self.part.is_multiple_of(2)
    }
}
pub struct Ring {
    ids: Vec<u64>,
    parts: [Range<usize>; 4],
    degrees: Vec<[usize; 2]>,
    edges: Vec<Edge>,
}

#[derive(Debug)]
pub struct Plan {
    cw: Vec<bool>,
    pub variant: &'static str,
    pub cost: u128,
    pub charge: u128,
    pub lower: u128,
    pub rounds: usize,
}
impl Plan {
    fn accept(&mut self, cost: u128, tag: &'static str, arrows: Vec<bool>) {
        if cost < self.cost {
            self.cost = cost;
            self.variant = tag;
            self.cw = arrows;
        }
    }
    fn tight(&self, h: u128) -> bool {
        self.cost * h <= self.lower * (h + 1)
    }
}

impl Ring {
    pub fn new(links: &[Vec<Cell>; 4]) -> Self {
        let mut ids = Vec::new();
        let parts = std::array::from_fn(|i| {
            let mut terms: Vec<_> = links[i]
                .iter()
                .map(|c| c.0)
                .chain(links[(i + 3) % 4].iter().map(|c| c.1))
                .collect();
            terms.sort_unstable();
            terms.dedup();
            let start = ids.len();
            ids.extend(terms);
            start..ids.len()
        });
        let mut degrees = vec![[0, 0]; ids.len()];
        let mut edges = Vec::with_capacity(links.iter().map(Vec::len).sum());
        let ordinal = |part: usize, t| {
            parts[part].start + ids[parts[part].clone()].binary_search(&t).unwrap()
        };
        for (i, side) in links.iter().enumerate() {
            for &Cell(x, y, w) in side {
                let a = ordinal(i, x);
                let b = ordinal((i + 1) % 4, y);
                degrees[a][1] += 1;
                degrees[b][0] += 1;
                edges.push(Edge { part: i, a, b, w });
            }
        }
        Self {
            ids,
            parts,
            degrees,
            edges,
        }
    }
    pub fn size(&self) -> (usize, usize) {
        (self.ids.len(), self.edges.len())
    }

    /// Cost of pointing counterclockwise and clockwise, respectively.
    /// The destination pays one charge per opposite-side extension.
    fn fees(&self, e: Edge) -> [usize; 2] {
        [self.degrees[e.a][0], self.degrees[e.b][1]]
    }
    fn local(&self, e: Edge) -> bool {
        let [a, b] = self.fees(e);
        b < a || (a == b && e.even())
    }
    fn degree(&self, id: usize) -> (usize, usize) {
        (self.degrees[id].iter().sum(), id)
    }

    fn price(&self, arrows: &[bool]) -> (u128, Vec<[usize; 2]>) {
        let mut out = vec![[0, 0]; self.ids.len()];
        for (&e, &cw) in self.edges.iter().zip(arrows) {
            if cw {
                out[e.a][1] += 1
            } else {
                out[e.b][0] += 1
            }
        }
        let n = self
            .degrees
            .iter()
            .zip(&out)
            .map(|(d, o)| d[0] as u128 * d[1] as u128 - o[0] as u128 * o[1] as u128)
            .sum();
        (n, out)
    }
    fn improve(&self, plan: &mut Plan) {
        let (mut cost, mut out) = self.price(&plan.cw);
        for _ in 0..2 {
            let was = cost;
            for (e, cw) in self.edges.iter().zip(&mut plan.cw) {
                let (u, v, side) = if *cw { (e.a, e.b, 0) } else { (e.b, e.a, 1) };
                let loss = out[u][side];
                let gain = out[v][1 - side];
                if gain > loss {
                    out[u][1 - side] -= 1;
                    out[v][side] += 1;
                    cost -= (gain - loss) as u128;
                    *cw = !*cw;
                }
            }
            if cost == was {
                break;
            }
        }
        if cost < plan.cost {
            plan.variant = "sweep";
            plan.cost = cost
        }
        debug_assert_eq!(self.price(&plan.cw).0, cost);
    }
    pub fn plan(&self, mode: &str) -> Result<Plan> {
        let fast = mode.strip_prefix("fast-");
        let h = mode
            .strip_prefix("near-")
            .or(fast)
            .map(|s| s.parse::<usize>().unwrap_or(0));
        let all = matches!(mode, "best" | "sweep") || h.is_some();
        if h.is_some_and(|d| !(1..=64).contains(&d)) {
            return Err(invalid("precision denominator 1..64"));
        }
        let mut plan = Plan {
            cw: Vec::new(),
            variant: "none",
            cost: u128::MAX,
            charge: 0,
            lower: 0,
            rounds: 0,
        };
        for name in ["local", "degree", "even", "odd"] {
            if !all && name != mode {
                continue;
            }
            let arrows: Vec<_> = self
                .edges
                .iter()
                .map(|&e| match name {
                    "local" => self.local(e),
                    "degree" => self.degree(e.a) > self.degree(e.b),
                    "even" => e.even(),
                    _ => !e.even(),
                })
                .collect();
            plan.accept(self.price(&arrows).0, name, arrows);
        }
        ensure(plan.variant != "none", "unknown orientation")?;
        for &e in &self.edges {
            let [a, b] = self.fees(e);
            plan.charge += a.min(b) as u128;
        }
        plan.lower = plan.charge.div_ceil(2);
        if mode == "sweep" || h.is_some() {
            self.improve(&mut plan)
        }
        if let Some(d) = h {
            if !plan.tight(d as u128) {
                if fast.is_some() {
                    self.accelerate(&mut plan, d)?
                } else {
                    self.refine(&mut plan, d)?
                }
            }
            ensure(plan.tight(d as u128), "unverified approximation")?;
        }
        ensure(plan.lower <= plan.cost, "lower bound exceeds orientation")?;
        Ok(plan)
    }
}

#[path = "accelerate.rs"]
mod accelerate;
#[path = "refine.rs"]
mod refine;
#[path = "visit.rs"]
mod visit;

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn arbitrary_arrows_and_dual_certificate() {
        let mut seed = 11362478137u64;
        let mut next = || {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(11);
            seed >> 32
        };
        for _ in 0..380 {
            let mut v: [Vec<Cell>; 4] = Default::default();
            while v.iter().map(Vec::len).sum::<usize>() < 10 {
                let p = next() as usize % 4;
                let e = Cell(next() % 3, next() % 3, 1);
                if !v[p].contains(&e) {
                    v[p].push(e)
                }
            }
            let g = Ring::new(&v);
            let mut p = g.plan("local").unwrap();
            let n = g.count(&p).unwrap().answer;
            let mut best = p.cost;
            for mask in 0..1024usize {
                for (i, arrow) in p.cw.iter_mut().enumerate() {
                    *arrow = mask & (1 << i) != 0
                }
                p.cost = g.price(&p.cw).0;
                best = best.min(p.cost);
                assert_eq!(g.count(&p).unwrap().answer, n);
            }
            for h in [1, 2, 4, 8] {
                let mut q = g.plan("local").unwrap();
                g.refine(&mut q, h).unwrap();
                assert!(q.lower <= best && best <= q.cost);
                assert!(q.tight(h as u128));
                assert_eq!(g.count(&q).unwrap().answer, n);
                let mut f = g.plan("local").unwrap();
                g.accelerate(&mut f, h).unwrap();
                assert!(f.lower <= best && best <= f.cost);
                assert!(f.tight(h as u128) && f.rounds <= 3 * h + 1);
                assert_eq!(g.count(&f).unwrap().answer, n);
            }
        }
    }
}
