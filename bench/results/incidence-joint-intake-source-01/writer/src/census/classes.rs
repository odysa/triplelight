//! Charge each degree its edge mass. A small direct table handles short
//! lists. There can be at most n / SMALL longer rows or columns in a frame.
use crate::{ensure, fill, reserve};
use std::io;

const SMALL: usize = 4096;
pub(super) struct Histogram {
    low: Vec<u32>,
    high: Vec<(u32, u32)>,
}

pub(super) struct Classes {
    pairs: Vec<(u32, u32)>,
    ids: Vec<u16>,
}

impl Histogram {
    pub(super) fn new(edges: usize) -> io::Result<Self> {
        Ok(Self {
            low: fill((edges + 1).min(SMALL), 0)?,
            high: reserve(edges / SMALL)?,
        })
    }

    #[inline]
    pub(super) fn add(&mut self, degree: u32, mass: u32) {
        if (degree as usize) < SMALL {
            self.low[degree as usize] += mass;
        } else {
            self.high.push((degree, mass));
        }
    }
    pub(super) fn finish(mut self, edges: usize) -> io::Result<Classes> {
        self.high.sort_unstable_by_key(|&(d, _)| d);
        let mut pairs = reserve(self.low.len() + self.high.len())?;
        let mut ids = fill(self.low.len(), u16::MAX)?;
        ensure(self.low[0] == 0, "zero-degree endpoint")?;
        for (d, mass) in self.low.into_iter().enumerate() {
            if mass > 0 {
                ids[d] = pairs.len() as u16;
                pairs.push((d as u32, mass));
            }
        }
        for (d, m) in self.high {
            match pairs.last_mut() {
                Some((k, x)) if *k == d => *x += m,
                _ => pairs.push((d, m)),
            }
        }
        let r = pairs.len();
        ensure(
            r > 0
                && r * (r + 1) / 2 <= edges
                && r < u16::MAX as usize
                && pairs.iter().map(|p| p.1 as usize).sum::<usize>() == edges
                && pairs.iter().all(|&(d, m)| m.is_multiple_of(d)),
            "degree margin",
        )?;
        Ok(Classes { pairs, ids })
    }
}

impl Classes {
    #[inline]
    pub(super) fn find(&self, d: u32) -> usize {
        if (d as usize) < SMALL {
            self.ids[d as usize] as usize
        } else {
            self.pairs
                .binary_search_by_key(&d, |&(x, _)| x)
                .expect("enrolled endpoint degree")
        }
    }

    pub(super) fn len(&self) -> usize {
        self.pairs.len()
    }
    pub(super) fn values(&self) -> &[(u32, u32)] {
        &self.pairs
    }

    pub(super) fn pivot(&self) -> usize {
        self.pairs
            .iter()
            .enumerate()
            .max_by_key(|&(_, &(d, m))| (m, std::cmp::Reverse(d)))
            .expect("nonempty relation")
            .0
    }
}
