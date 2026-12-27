//! A strictly increasing support. Sparse offsets compete with a checked
//! presence plane. Both expose the same gap-safe predecessor operation.
use crate::{Input, MAX, Out, Plane, Result, check, limits, mask};

enum Repr {
    Sparse(Vec<u32>),
    Dense(Plane),
}
pub struct Axis {
    base: u64,
    data: Repr,
}
impl Axis {
    pub fn emit(out: &mut Out, values: &[u64]) -> Result<()> {
        let (lo, w) = limits(values)?;
        let mut p = Out(Vec::new());
        Plane::emit(&mut p, w, &mask(lo, values, w)?);
        out.long(lo);
        if p.0.len() <= 4 * values.len() {
            out.number(0);
            out.0.extend_from_slice(&p.0)
        } else {
            let mut d: Vec<_> = values.iter().map(|&v| (v - lo) as u32).collect();
            d.sort_unstable();
            out.number(1);
            for k in d {
                out.number(k as usize)
            }
        }
        Ok(())
    }
    pub fn read(b: &mut Input<'_>, n: usize) -> Result<Self> {
        check((1..=MAX).contains(&n))?;
        let base = b.long()?;
        let (width, data) = match b.number()? {
            0 => {
                let p = Plane::read(b, 2 * MAX)?;
                check(p.bit(0) && p.bit(p.len() - 1) && p.ones() == n)?;
                (p.len(), Repr::Dense(p))
            }
            1 => {
                let v = b
                    .take(4 * n)?
                    .chunks_exact(4)
                    .map(|x| u32::from_le_bytes(x.try_into().unwrap()))
                    .collect::<Vec<_>>();
                check(
                    v[0] == 0 && v.windows(2).all(|a| a[0] < a[1]) && v[n - 1] < (2 * MAX) as u32,
                )?;
                (v[n - 1] as usize + 1, Repr::Sparse(v))
            }
            _ => return Err("axis width"),
        };
        check(base.checked_add((width - 1) as u64).is_some())?;
        Ok(Self { base, data })
    }
    pub fn heap(&self) -> usize {
        match &self.data {
            Repr::Sparse(v) => v.capacity() * 4,
            Repr::Dense(p) => p.size(),
        }
    }
    pub fn at(&self, q: usize) -> u64 {
        self.base
            + match &self.data {
                Repr::Sparse(v) => v[q] as u64,
                Repr::Dense(p) => p.select(q, true) as u64,
            }
    }
    pub fn lower(&self, key: u64) -> usize {
        let diff = key.saturating_sub(self.base);
        match &self.data {
            Repr::Sparse(v) => v.partition_point(|&m| u64::from(m) < diff),
            Repr::Dense(p) => p.prefix(diff.min(p.len() as u64) as usize),
        }
    }
}
