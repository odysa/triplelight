//! Alternative for a functional owner with few contiguous equal values.
//! Inverse runs are derived on read. No duplicate target stream is stored.
use crate::{Axis, Input, KEY, MAX, Out, Result, WORD, check};
pub struct Segments {
    p: u64,
    n: usize,
    x: Axis,
    runs: Vec<(u32, u32)>,
    back: Vec<(u32, u32)>,
}
impl Segments {
    pub fn emit(p: u64, a: &[u64]) -> Result<Vec<u8>> {
        let mut v = Out(Vec::new());
        let mut runs = Vec::new();
        let mut keys = Vec::with_capacity(a.len());
        for (j, &k) in a.iter().enumerate() {
            let x = k >> WORD;
            let y = (k & KEY) as u32;
            if keys.last().is_some_and(|&q| q >= x) {
                return Err("multi");
            }
            keys.push(x);
            if runs.last().is_none_or(|&(_, r)| y != r) {
                runs.push((j, y));
                if runs.len() > a.len().div_ceil(32) {
                    return Err("fragmented");
                }
            }
        }
        v.long(p);
        v.number(a.len());
        v.number(runs.len());
        Axis::emit(&mut v, &keys)?;
        for (start, y) in runs {
            v.number(start);
            v.number(y as usize)
        }
        Ok(v.0)
    }
    pub fn read(raw: &[u8]) -> Result<Self> {
        let mut b = Input(raw);
        let p = b.long()?;
        let n = b.number()?;
        let r = b.number()?;
        check(p <= KEY && (1..=MAX).contains(&n) && 1 <= r && r <= n.div_ceil(32))?;
        let x = Axis::read(&mut b, n)?;
        check(x.at(n - 1) <= KEY && b.0.len() == 8 * r)?;
        let mut runs = Vec::with_capacity(r);
        for _ in 0..r {
            let start = b.number()?;
            let y = b.number()?;
            check(start < n && y <= KEY as usize)?;
            runs.push((start as u32, y as u32));
        }
        check(runs[0].0 == 0 && runs.windows(2).all(|v| v[0].0 < v[1].0 && v[0].1 != v[1].1))?;
        let mut back: Vec<_> = (0..r as u32).map(|i| (0u32, i)).collect();
        back.sort_unstable_by_key(|&(_, j)| (runs[j as usize].1, j));
        let mut total = 0;
        for (at, id) in &mut back {
            let i = *id as usize;
            *at = total;
            total += runs.get(i + 1).map_or(n as u32, |a| a.0) - runs[i].0;
        }
        check(total == n as u32)?;
        Ok(Self {
            p,
            n,
            x,
            runs,
            back,
        })
    }
    pub fn owner(&self) -> (u64, usize) {
        (self.p, self.n)
    }
    pub fn retained(&self) -> usize {
        size_of::<Self>() + self.x.heap() + 8 * (self.runs.capacity() + self.back.capacity())
    }
    pub fn at(&self, reverse: bool, j: usize) -> [u64; 2] {
        if !reverse {
            let k = self.runs.partition_point(|a| a.0 as usize <= j) - 1;
            [self.x.at(j), u64::from(self.runs[k].1)]
        } else {
            let k = self.back.partition_point(|a| a.0 as usize <= j) - 1;
            let (at, source) = self.back[k];
            let (s, y) = self.runs[source as usize];
            [u64::from(y), self.x.at(s as usize + (j - at as usize))]
        }
    }
    pub fn lower(&self, reverse: bool, pair: [u64; 2]) -> usize {
        if !reverse {
            let k = self.x.lower(pair[0]);
            k + usize::from(k < self.n && self.at(false, k) < pair)
        } else {
            let pos = self.x.lower(pair[1]);
            let stop = |i: usize| self.runs.get(i + 1).map_or(self.n, |r| r.0 as usize);
            let j = self.back.partition_point(|&(_, q)| {
                let i = q as usize;
                let y = u64::from(self.runs[i].1);
                y < pair[0] || y == pair[0] && stop(i) <= pos
            });
            if j == self.back.len() {
                return self.n;
            }
            let (base, id) = self.back[j];
            let (s, y) = self.runs[id as usize];
            base as usize
                + if u64::from(y) == pair[0] {
                    pos.saturating_sub(s as usize)
                } else {
                    0
                }
        }
    }
}
