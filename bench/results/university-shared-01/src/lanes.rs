//! The ordered target stream is successively partitioned by source runs.
//! Children are stable subsequences. A leaf is already sorted.
use crate::{Input, Out, Plane, Result, check};
use std::ops::Range;
#[derive(Debug)]
pub struct Lanes {
    cuts: Vec<u32>,
    levels: Vec<Plane>,
}
#[derive(Default, Debug)]
pub struct Visits {
    pub nodes: usize,
    pub bulk: usize,
    pub boundaries: usize,
}
impl Lanes {
    pub fn emit(out: &mut Out, values: &[u64], flat: bool, mut ac: Vec<u32>) {
        let n = values.len();
        let mut cuts = vec![0];
        for i in 1..n {
            if flat || values[i] < values[i - 1] {
                cuts.push(i)
            }
        }
        cuts.push(n);
        let r = cuts.len() - 1;
        out.number(if flat { 0 } else { r });
        if !flat {
            for &k in &cuts[1..r] {
                out.number(k)
            }
        }
        assert_eq!(ac.len(), n);
        let mut dest = vec![0u32; n];
        let mut sel = vec![0u64; n.div_ceil(64)];
        let mut w = r.next_power_of_two();
        while w > 1 {
            sel.fill(0);
            for g in (0..r).step_by(w) {
                let s = cuts[g];
                let m = cuts[(g + w / 2).min(r)];
                let e = cuts[(g + w).min(r)];
                let mut a = s;
                let mut b = m;
                for i in s..e {
                    let q = ac[i];
                    if (q as usize) < m {
                        dest[a] = q;
                        a += 1
                    } else {
                        dest[b] = q;
                        b += 1;
                        sel[i / 64] |= 1u64 << (i % 64)
                    }
                }
                assert_eq!((a, b), (m, e))
            }
            Plane::emit(out, n, &sel);
            std::mem::swap(&mut ac, &mut dest);
            w /= 2
        }
        assert!(ac.iter().enumerate().all(|(i, &k)| i == k as usize))
    }
    pub fn read(input: &mut Input<'_>, n: usize) -> Result<Self> {
        let code = input.number()?;
        check(code <= n)?;
        let r = if code == 0 { n } else { code };
        let mut cuts = Vec::new();
        if code > 0 {
            check(4 * (r - 1) <= input.0.len())?;
            cuts.reserve_exact(r + 1);
            cuts.push(0);
            for _ in 1..r {
                let q = input.number()?;
                check(q < n && q > *cuts.last().unwrap() as usize)?;
                cuts.push(q as u32)
            }
            cuts.push(n as u32);
        }
        let mut w = r.next_power_of_two();
        let mut result = Self {
            cuts,
            levels: Vec::with_capacity(w.ilog2() as usize),
        };
        while w > 1 {
            let p = Plane::read(input, n)?;
            check(p.len() == n)?;
            let mut prior = 0;
            for g in (0..r).step_by(w) {
                let end = result.edge((g + w).min(r));
                let mid = result.edge((g + w / 2).min(r));
                let now = p.prefix(end);
                check(now - prior == end - mid)?;
                prior = now
            }
            result.levels.push(p);
            w /= 2
        }
        if code > 0 {
            for &x in &result.cuts[1..r] {
                let x = x as usize;
                check(result.forward(x - 1, n) > result.forward(x, n))?
            }
        }
        Ok(result)
    }
    pub fn runs(&self, n: usize) -> usize {
        if self.cuts.is_empty() {
            n
        } else {
            self.cuts.len() - 1
        }
    }
    pub fn guide_cost(&self) -> usize {
        self.levels.iter().map(Plane::guide_cost).sum()
    }
    pub fn guide(&mut self) {
        for level in &mut self.levels {
            level.guide()
        }
    }
    pub fn heap(&self) -> usize {
        self.cuts.capacity() * 4
            + self.levels.capacity() * size_of::<Plane>()
            + self.levels.iter().map(Plane::size).sum::<usize>()
    }
    #[inline]
    fn edge(&self, g: usize) -> usize {
        if self.cuts.is_empty() {
            g
        } else {
            self.cuts[g] as usize
        }
    }
    #[inline]
    fn prefix(&self, p: &Plane, i: usize) -> usize {
        if self.cuts.is_empty() {
            i >> 1
        } else {
            p.prefix(i)
        }
    }
    pub fn forward(&self, x: usize, n: usize) -> usize {
        let lane = if self.cuts.is_empty() {
            x
        } else {
            self.cuts.partition_point(|&a| a <= x as u32) - 1
        };
        let r = self.runs(n);
        let mut cursor = x;
        for (k, p) in self.levels.iter().rev().enumerate() {
            let w = 2 << k;
            let src = lane & !(w - 1);
            let side = lane & (w / 2) != 0;
            let base = self.edge(src);
            let end = self.edge((src + w).min(r));
            let prior = self.prefix(p, base);
            let local = cursor - self.edge(if side { src + w / 2 } else { src });
            cursor = p.seek(
                local + if side { prior } else { base - prior },
                side,
                base,
                end,
            )
        }
        cursor
    }
    pub fn reverse(&self, j: usize) -> usize {
        let (mut lane, mut rank) = (0, j);
        let mut w = 1 << self.levels.len();
        for p in &self.levels {
            w >>= 1;
            let base = self.edge(lane);
            let i = base + rank;
            let above = p.prefix(i) - self.prefix(p, base);
            if p.bit(i) {
                lane += w;
                rank = above
            } else {
                rank -= above
            }
        }
        self.edge(lane) + rank
    }
    pub fn count(
        &self,
        n: usize,
        source: Range<usize>,
        dest: Range<usize>,
        stats: &mut Visits,
    ) -> usize {
        self.node(0, 0, self.runs(n), &source, dest, stats)
    }
    fn node(
        &self,
        level: usize,
        lane: usize,
        r: usize,
        x: &Range<usize>,
        y: Range<usize>,
        stats: &mut Visits,
    ) -> usize {
        stats.nodes += 1;
        if y.is_empty() || lane >= r {
            return 0;
        }
        let w = 1 << (self.levels.len() - level);
        let base = self.edge(lane);
        let end = self.edge((lane + w).min(r));
        if x.start >= end || x.end <= base {
            return 0;
        }
        if x.start <= base && x.end >= end {
            stats.bulk += 1;
            return y.len();
        }
        if w == 1 || y.len() == end - base {
            stats.bulk += 1;
            return x
                .end
                .min(base + y.end)
                .saturating_sub(x.start.max(base + y.start));
        }
        let p = &self.levels[level];
        let prior = self.prefix(p, base);
        let a = p.prefix(base + y.start) - prior;
        let b = p.prefix(base + y.end) - prior;
        self.node(level + 1, lane, r, x, y.start - a..y.end - b, stats)
            + self.node(level + 1, lane + w / 2, r, x, a..b, stats)
    }
}
